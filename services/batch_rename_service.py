"""
Сервіс пакетного перейменування файлів за допомогою регулярних виразів (RegEx).
Забезпечує:
- Пошук та заміну за регулярними виразами (re.sub з підтримкою груп \\1, \\2 тощо).
- Двоетапну оцінку процесу:
    1) Перевірка, що кілька файлів не перейменуються в один (колізії).
    2) Перевірка, що перейменування не призведе до вже існуючого файлу на диску.
    3) Валідація обмежень файлової системи Windows (заборонені символи, зарезервовані імена, завершальні крапки/пробіли).
- Безпечне двоетапне виконання перейменування через тимчасові файли (захист від циклічних колізій).
- Можливість відкату (Undo).
"""
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple, Optional, Dict, Set
from services.fs_service import same_path

# Заборонені символи в іменах файлів Windows
INVALID_WIN_CHARS = set(r'\/:*?"<>|')
RESERVED_WIN_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9"
}


@dataclass
class RenamePlan:
    """Заплановане перейменування для одного файлу."""
    original_path: Path
    new_path: Path
    original_name: str
    new_name: str


@dataclass
class RenameConflict:
    """Опис виявленого конфлікту при перейменуванні."""
    original_path: Path
    original_name: str
    new_name: str
    conflict_type: str  # "COLLISION", "EXISTS_ON_DISK", "INVALID_NAME", "REGEX_ERROR"
    reason: str


class BatchRenameService:
    """Сервіс оцінки та виконання перейменування за регулярними виразами."""

    @classmethod
    def evaluate(
        cls,
        paths: List[Path],
        search_regex: str,
        replace_template: str,
        case_sensitive: bool = False
    ) -> Tuple[List[RenamePlan], List[RenameConflict]]:
        """
        Крок 1: Оцінка процесу перейменування.
        Повертає (plans, conflicts).
        """
        if not search_regex:
            return [], []

        flags = 0 if case_sensitive else re.IGNORECASE
        try:
            pattern = re.compile(search_regex, flags)
        except re.error as e:
            return [], [
                RenameConflict(
                    original_path=Path(""),
                    original_name="",
                    new_name="",
                    conflict_type="REGEX_ERROR",
                    reason=f"Помилка регулярного виразу: {e}"
                )
            ]

        candidates: List[Tuple[Path, str, str]] = []  # (original_path, original_name, new_name)
        conflicts: List[RenameConflict] = []

        # 1. Застосування регулярного виразу
        for p in paths:
            orig_name = p.name
            try:
                if not pattern.search(orig_name):
                    continue

                new_name = pattern.sub(replace_template, orig_name)
            except re.error as e:
                conflicts.append(
                    RenameConflict(
                        original_path=p,
                        original_name=orig_name,
                        new_name="",
                        conflict_type="REGEX_ERROR",
                        reason=f"Помилка шаблону заміни: {e}"
                    )
                )
                continue

            # Якщо ім'я не змінилося
            if new_name == orig_name:
                continue

            candidates.append((p, orig_name, new_name))

        # 2. Валідація коректності імені Windows
        valid_candidates: List[Tuple[Path, str, str]] = []
        for p, orig_name, new_name in candidates:
            # Порожнє ім'я
            if not new_name.strip():
                conflicts.append(
                    RenameConflict(
                        original_path=p,
                        original_name=orig_name,
                        new_name=new_name,
                        conflict_type="INVALID_NAME",
                        reason="Нове ім'я файлу не може бути порожнім"
                    )
                )
                continue

            # Довжина більше 255 символів
            if len(new_name) > 255:
                conflicts.append(
                    RenameConflict(
                        original_path=p,
                        original_name=orig_name,
                        new_name=new_name,
                        conflict_type="INVALID_NAME",
                        reason=f"Довжина імені ({len(new_name)}) перевищує ліміт Windows (255)"
                    )
                )
                continue

            # Завершальні пробіл або крапка
            if new_name.endswith(" ") or new_name.endswith("."):
                conflicts.append(
                    RenameConflict(
                        original_path=p,
                        original_name=orig_name,
                        new_name=new_name,
                        conflict_type="INVALID_NAME",
                        reason="Ім'я у Windows не може закінчуватися пробілом або крапкою"
                    )
                )
                continue

            # Заборонені символи та недруковані ASCII (< 32)
            invalid_chars = [c for c in new_name if c in INVALID_WIN_CHARS or ord(c) < 32]
            if invalid_chars:
                readable = [repr(c) if ord(c) < 32 else c for c in sorted(set(invalid_chars))]
                conflicts.append(
                    RenameConflict(
                        original_path=p,
                        original_name=orig_name,
                        new_name=new_name,
                        conflict_type="INVALID_NAME",
                        reason=f"Заборонені символи Windows: {' '.join(readable)}"
                    )
                )
                continue

            # Зарезервовані системні імена Windows
            base_device = new_name.split(".")[0].strip().upper()
            if base_device in RESERVED_WIN_NAMES:
                conflicts.append(
                    RenameConflict(
                        original_path=p,
                        original_name=orig_name,
                        new_name=new_name,
                        conflict_type="INVALID_NAME",
                        reason=f"Зарезервоване системне ім'я Windows ({base_device})"
                    )
                )
                continue

            valid_candidates.append((p, orig_name, new_name))

        # 3. Перевірка колізій: кілька файлів не повинні перейменуватися в одне ім'я в одній папці
        names_count_per_dir: Dict[Path, Dict[str, int]] = {}
        for p, orig_name, new_name in valid_candidates:
            d = p.parent
            if d not in names_count_per_dir:
                names_count_per_dir[d] = {}
            low = new_name.lower()
            names_count_per_dir[d][low] = names_count_per_dir[d].get(low, 0) + 1

        non_collision_candidates: List[Tuple[Path, str, str]] = []
        for p, orig_name, new_name in valid_candidates:
            d = p.parent
            low = new_name.lower()
            if names_count_per_dir[d].get(low, 0) > 1:
                conflicts.append(
                    RenameConflict(
                        original_path=p,
                        original_name=orig_name,
                        new_name=new_name,
                        conflict_type="COLLISION",
                        reason=f"Колізія: кілька файлів отримають однакове ім'я «{new_name}»"
                    )
                )
                continue
            non_collision_candidates.append((p, orig_name, new_name))

        # 4. Перевірка, що перейменування не призведе до вже існуючого файлу на диску
        plans: List[RenamePlan] = []
        for p, orig_name, new_name in non_collision_candidates:
            target_path = p.parent / new_name
            if not same_path(p, target_path) and target_path.exists():
                conflicts.append(
                    RenameConflict(
                        original_path=p,
                        original_name=orig_name,
                        new_name=new_name,
                        conflict_type="EXISTS_ON_DISK",
                        reason=f"Цільовий файл «{new_name}» уже існує на диску"
                    )
                )
                continue

            plans.append(
                RenamePlan(
                    original_path=p,
                    new_path=target_path,
                    original_name=orig_name,
                    new_name=new_name
                )
            )

        return plans, conflicts

    @classmethod
    def execute_rename(
        cls,
        plans: List[RenamePlan]
    ) -> Tuple[int, List[str], List[Tuple[Path, Path]]]:
        """
        Крок 2: Виконання перейменування.
        Двоетапне безпечне виконання через тимчасові файли (UUID)
        для захисту від циклічних колізій (наприклад, a->b і b->a).
        Повертає (success_count, errors, transactions_for_undo).
        """
        if not plans:
            return 0, [], []

        success_count = 0
        errors: List[str] = []
        transactions: List[Tuple[Path, Path]] = []
        temp_map: List[Tuple[RenamePlan, Path]] = []
        uid = uuid.uuid4().hex[:8]

        # Етап 1: Перейменування у тимчасові унікальні імена
        for idx, plan in enumerate(plans):
            temp_name = f"__pfm_tmp_{uid}_{idx}__.tmp"
            temp_path = plan.original_path.parent / temp_name
            try:
                plan.original_path.rename(temp_path)
                temp_map.append((plan, temp_path))
            except Exception as e:
                errors.append(f"Помилка тимчасового перейменування {plan.original_name}: {e}")

        # Етап 2: Перейменування з тимчасових імен у фінальні
        for plan, temp_path in temp_map:
            try:
                temp_path.rename(plan.new_path)
                success_count += 1
                transactions.append((plan.original_path, plan.new_path))
            except Exception as e:
                # Спроба відновити назад
                try:
                    temp_path.rename(plan.original_path)
                except Exception:
                    pass
                errors.append(f"Не вдалося перейменувати {plan.original_name} -> {plan.new_name}: {e}")

        return success_count, errors, transactions

    @classmethod
    def rollback(cls, transactions: List[Tuple[Path, Path]]) -> Tuple[int, List[str]]:
        """Відкат перейменування (повернення вихідних назв)."""
        success = 0
        errors = []
        for orig_path, new_path in reversed(transactions):
            try:
                if new_path.exists():
                    new_path.rename(orig_path)
                    success += 1
            except Exception as e:
                errors.append(f"Не вдалося відновити {new_path.name} -> {orig_path.name}: {e}")
        return success, errors
