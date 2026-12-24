"""
Сервіс пошуку дублікатів файлів (DuplicateFinderService).
Багаторівневий каскадний алгоритм для максимальної продуктивності I/O:
1. Фаза 1: Сканування та групування за точним розміром файлу (відсіює ~90% файлів без читання).
2. Фаза 2: Швидкий частковий хеш перших 8 KB (Partial Hash).
3. Фаза 3: Повний SHA-256 хеш для остаточного підтвердження дублікатів.
Підтримка безпечного скасування та оновлення прогресу.
"""
import os
import sys
import stat
import fnmatch
import hashlib
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional, Callable, Set, Tuple

from services.fs_service import FileSystemService, is_link_or_junction, is_hidden_fs_entry, matches_pattern_mask


@dataclass
class DuplicateFileInfo:
    """Інформація про окремий файл у групі дублікатів."""
    path: Path
    name: str
    size: int
    modified: float
    formatted_size: str
    formatted_date: str
    is_marked: bool = False


@dataclass
class DuplicateGroup:
    """Група однакових файлів-дублікатів."""
    group_id: int
    file_size: int
    hash_value: str
    formatted_size: str
    files: List[DuplicateFileInfo] = field(default_factory=list)

    @property
    def wasted_size(self) -> int:
        """Зайвий дисковий простір (розмір усіх копій крім однієї)."""
        if len(self.files) <= 1:
            return 0
        return self.file_size * (len(self.files) - 1)


class DuplicateFinderService:
    """Сервіс каскадного пошуку та обробки дублікатів."""

    @staticmethod
    def _matches_masks(filename: str, masks_str: str) -> bool:
        """Перевірка імені файлу за масками (через централізовану функцію matches_pattern_mask)."""
        return matches_pattern_mask(filename, masks_str)

    @staticmethod
    def _calc_partial_hash(file_path: Path, read_bytes: int = 8192) -> Optional[str]:
        """Швидкий частковий хеш перших 8 KB файлу."""
        try:
            with open(file_path, "rb") as f:
                chunk = f.read(read_bytes)
                return hashlib.md5(chunk).hexdigest()
        except (OSError, PermissionError):
            return None

    @staticmethod
    def _calc_full_hash(
        file_path: Path,
        chunk_size: int = 128 * 1024,
        cancel_check: Optional[Callable[[], bool]] = None,
        progress_hook: Optional[Callable[[int], None]] = None
    ) -> Optional[str]:
        """Потоковий розрахунок повного SHA-256 хешу файлу."""
        h = hashlib.sha256()
        try:
            with open(file_path, "rb") as f:
                while True:
                    if cancel_check and cancel_check():
                        return None
                    chunk = f.read(chunk_size)
                    if not chunk:
                        break
                    h.update(chunk)
                    if progress_hook:
                        progress_hook(len(chunk))
            return h.hexdigest().lower()
        except (OSError, PermissionError):
            return None

    @classmethod
    def find_duplicates(
        cls,
        search_dirs: List[Path],
        name_mask: str = "*.*",
        min_size_bytes: int = 1,
        max_size_bytes: Optional[int] = None,
        match_criteria: str = "content",  # "content", "name_content", "name_size"
        include_subfolders: bool = True,
        skip_hidden: bool = True,
        skip_links: bool = True,
        progress_callback: Optional[Callable[[str, str, float, int, str], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None
    ) -> List[DuplicateGroup]:
        """
        Головний метод каскадного пошуку дублікатів.
        Повертає список груп дублікатів `DuplicateGroup`.
        """
        path_dirs = [Path(p) if not isinstance(p, Path) else p for p in search_dirs]
        # Нормалізуємо та видаляємо дублікати директорій (з урахуванням регістру ОС)
        unique_dirs: List[Path] = []
        seen_dir_keys: Set[str] = set()
        for d in path_dirs:
            if not d.exists() or not d.is_dir():
                continue
            norm_k = os.path.normcase(os.path.abspath(str(d)))
            if norm_k in seen_dir_keys:
                continue
            seen_dir_keys.add(norm_k)
            unique_dirs.append(d)

        # Якщо увімкнено сканування підпапок, відсіюємо дочірні папки, які вже входять у батьківські
        if include_subfolders and len(unique_dirs) > 1:
            filtered_dirs: List[Path] = []
            for d in unique_dirs:
                d_abs = os.path.normcase(os.path.abspath(str(d)))
                is_sub = False
                for other in unique_dirs:
                    if other == d:
                        continue
                    other_abs = os.path.normcase(os.path.abspath(str(other)))
                    try:
                        rel = os.path.relpath(d_abs, other_abs)
                        if not rel.startswith("..") and rel != ".":
                            is_sub = True
                            break
                    except ValueError:
                        pass
                if not is_sub:
                    filtered_dirs.append(d)
            valid_dirs = filtered_dirs
        else:
            valid_dirs = unique_dirs

        if not valid_dirs:
            return []

        # =====================================================================
        # ФАЗА 1: Сканування та первинне групування за розміром
        # =====================================================================
        if progress_callback:
            progress_callback("scan", "Сканування каталогів...", 0.0, 0, "")

        # Ключ групування: розмір або (ім'я, розмір)
        size_candidates: Dict[Any, List[Path]] = {}
        file_meta: Dict[Path, Tuple[int, float]] = {}  # кеш (size, mtime) для усунення повторних системних stat()
        seen_files: Set[str] = set()  # захист від повторного сканування однакових файлів
        scanned_count = 0
        last_progress_time = time.time()

        for s_dir in valid_dirs:
            if cancel_check and cancel_check():
                return []

            if include_subfolders:
                walker = os.walk(str(s_dir))
            else:
                try:
                    entries = [e.name for e in s_dir.iterdir() if e.is_file()]
                    walker = [(str(s_dir), [], entries)]
                except (OSError, PermissionError):
                    walker = []

            for root_str, dirs, files in walker:
                if cancel_check and cancel_check():
                    return []

                root_path = Path(root_str)

                # Пропуск прихованих каталогів
                if skip_hidden:
                    dirs[:] = [d for d in dirs if not is_hidden_fs_entry(root_path / d)]

                # Пропуск символічних посилань на каталоги
                if skip_links:
                    dirs[:] = [d for d in dirs if not is_link_or_junction(str(root_path / d))]

                for fname in files:
                    scanned_count += 1
                    now = time.time()
                    if now - last_progress_time > 0.08 and progress_callback:
                        last_progress_time = now
                        progress_callback("scan", f"Сканування: {fname}", 0.0, scanned_count, str(root_path / fname))

                    if not cls._matches_masks(fname, name_mask):
                        continue

                    if skip_hidden and fname.startswith(".") and fname not in (".", ".."):
                        continue

                    f_path = root_path / fname
                    norm_file_key = os.path.normcase(os.path.abspath(str(f_path)))
                    if norm_file_key in seen_files:
                        continue
                    seen_files.add(norm_file_key)

                    try:
                        st = f_path.stat()
                        f_size = st.st_size
                        f_mtime = st.st_mtime
                    except (OSError, PermissionError):
                        continue

                    if skip_hidden and is_hidden_fs_entry(f_path, st=st):
                        continue

                    if skip_links and (stat.S_ISLNK(st.st_mode) or is_link_or_junction(str(f_path))):
                        continue

                    if f_size < min_size_bytes:
                        continue
                    if max_size_bytes is not None and f_size > max_size_bytes:
                        continue

                    file_meta[f_path] = (f_size, f_mtime)

                    # Визначаємо ключ групування
                    if match_criteria in ("name_content", "name_size"):
                        group_key = (fname.lower(), f_size)
                    else:
                        group_key = f_size

                    if group_key not in size_candidates:
                        size_candidates[group_key] = []
                    size_candidates[group_key].append(f_path)

        # Відсіюємо одинаків (унікальний розмір / ім'я+розмір)
        potential_groups = [paths for paths in size_candidates.values() if len(paths) >= 2]
        total_potential_files = sum(len(paths) for paths in potential_groups)

        if total_potential_files == 0:
            if progress_callback:
                progress_callback("done", "Пошук завершено. Дублікатів не знайдено.", 100.0, scanned_count, "")
            return []

        # Якщо критерій — тільки ім'я + розмір (без хешування вмісту)
        if match_criteria == "name_size":
            groups_result = []
            gid = 1
            for paths in potential_groups:
                file_infos = []
                for p in paths:
                    meta = file_meta.get(p)
                    if not meta:
                        try:
                            st = p.stat()
                            meta = (st.st_size, st.st_mtime)
                            file_meta[p] = meta
                        except (OSError, PermissionError):
                            continue
                    f_size, f_mtime = meta
                    file_infos.append(DuplicateFileInfo(
                        path=p,
                        name=p.name,
                        size=f_size,
                        modified=f_mtime,
                        formatted_size=FileSystemService.format_size(f_size),
                        formatted_date=datetime.fromtimestamp(f_mtime).strftime("%Y-%m-%d %H:%M:%S")
                    ))
                unique_file_infos: List[DuplicateFileInfo] = []
                seen_in_group: Set[str] = set()
                for fi in file_infos:
                    pk = os.path.normcase(os.path.abspath(str(fi.path)))
                    if pk not in seen_in_group:
                        seen_in_group.add(pk)
                        unique_file_infos.append(fi)

                if len(unique_file_infos) >= 2:
                    sz = unique_file_infos[0].size
                    groups_result.append(DuplicateGroup(
                        group_id=gid,
                        file_size=sz,
                        hash_value="—",
                        formatted_size=FileSystemService.format_size(sz),
                        files=unique_file_infos
                    ))
                    gid += 1
            return groups_result

        # =====================================================================
        # ФАЗА 2: Швидкий частковий хеш (перші 8 KB)
        # =====================================================================
        if progress_callback:
            progress_callback("partial_hash", "Аналіз сигнатур файлів (частковий хеш)...", 10.0, scanned_count, "")

        partial_map: Dict[Tuple[Any, str], List[Path]] = {}
        processed_candidates = 0

        for paths in potential_groups:
            if cancel_check and cancel_check():
                return []

            for p in paths:
                if cancel_check and cancel_check():
                    return []
                processed_candidates += 1
                now = time.time()
                if now - last_progress_time > 0.08 and progress_callback:
                    last_progress_time = now
                    pct = 10.0 + (processed_candidates / total_potential_files * 30.0)
                    progress_callback("partial_hash", f"Аналіз: {p.name}", pct, scanned_count, str(p))

                part_h = cls._calc_partial_hash(p)
                if not part_h:
                    continue

                meta = file_meta.get(p)
                if not meta:
                    try:
                        st = p.stat()
                        meta = (st.st_size, st.st_mtime)
                        file_meta[p] = meta
                    except (OSError, PermissionError):
                        continue
                f_size = meta[0]

                if match_criteria == "name_content":
                    key = (p.name.lower(), f_size, part_h)
                else:
                    key = (f_size, part_h)

                if key not in partial_map:
                    partial_map[key] = []
                partial_map[key].append(p)

        # Відсіюємо файли з різним частковим хешем
        full_hash_groups = [paths for paths in partial_map.values() if len(paths) >= 2]
        files_for_full_hash = sum(len(paths) for paths in full_hash_groups)

        if files_for_full_hash == 0:
            if progress_callback:
                progress_callback("done", "Пошук завершено. Дублікатів не знайдено.", 100.0, scanned_count, "")
            return []

        # =====================================================================
        # ФАЗА 3: Повний SHA-256 хеш
        # =====================================================================
        if progress_callback:
            progress_callback("full_hash", "Розрахунок повного хешу SHA-256...", 40.0, scanned_count, "")

        final_map: Dict[Tuple[Any, str], List[Path]] = {}
        full_processed = 0

        for paths in full_hash_groups:
            if cancel_check and cancel_check():
                return []

            for p in paths:
                if cancel_check and cancel_check():
                    return []

                full_processed += 1
                now = time.time()
                if now - last_progress_time > 0.08 and progress_callback:
                    last_progress_time = now
                    pct = 40.0 + (full_processed / files_for_full_hash * 58.0)
                    progress_callback("full_hash", f"Хешування SHA-256: {p.name}", pct, scanned_count, str(p))

                full_h = cls._calc_full_hash(p, cancel_check=cancel_check)
                if not full_h:
                    continue

                meta = file_meta.get(p)
                if not meta:
                    try:
                        st = p.stat()
                        meta = (st.st_size, st.st_mtime)
                        file_meta[p] = meta
                    except (OSError, PermissionError):
                        continue
                f_size = meta[0]

                if match_criteria == "name_content":
                    key = (p.name.lower(), f_size, full_h)
                else:
                    key = (f_size, full_h)

                if key not in final_map:
                    final_map[key] = []
                final_map[key].append(p)

        # =====================================================================
        # Формування підсумкових груп дублікатів
        # =====================================================================
        confirmed_groups: List[DuplicateGroup] = []
        group_counter = 1

        for key, paths in final_map.items():
            if len(paths) < 2:
                continue

            file_infos = []
            for p in paths:
                meta = file_meta.get(p)
                if not meta:
                    try:
                        st = p.stat()
                        meta = (st.st_size, st.st_mtime)
                        file_meta[p] = meta
                    except (OSError, PermissionError):
                        continue
                f_size, f_mtime = meta
                file_infos.append(DuplicateFileInfo(
                    path=p,
                    name=p.name,
                    size=f_size,
                    modified=f_mtime,
                    formatted_size=FileSystemService.format_size(f_size),
                    formatted_date=datetime.fromtimestamp(f_mtime).strftime("%Y-%m-%d %H:%M:%S")
                ))

            unique_file_infos: List[DuplicateFileInfo] = []
            seen_in_group: Set[str] = set()
            for fi in file_infos:
                pk = os.path.normcase(os.path.abspath(str(fi.path)))
                if pk not in seen_in_group:
                    seen_in_group.add(pk)
                    unique_file_infos.append(fi)

            if len(unique_file_infos) >= 2:
                # Сортуємо файли в групі за часом модифікації (старіші спочатку)
                unique_file_infos.sort(key=lambda x: x.modified)
                f_size = unique_file_infos[0].size
                h_val = key[-1] if isinstance(key, tuple) else "—"

                confirmed_groups.append(DuplicateGroup(
                    group_id=group_counter,
                    file_size=f_size,
                    hash_value=h_val,
                    formatted_size=FileSystemService.format_size(f_size),
                    files=unique_file_infos
                ))
                group_counter += 1

        # Сортуємо групи за спаданням марно зайнятого місця (найбільші дублікати зверху)
        confirmed_groups.sort(key=lambda g: g.wasted_size, reverse=True)

        if progress_callback:
            progress_callback(
                "done",
                f"Пошук завершено: знайдено {len(confirmed_groups)} груп дублікатів.",
                100.0,
                scanned_count,
                ""
            )

        return confirmed_groups

    # =========================================================================
    # Операції над знайденими дублікатами
    # =========================================================================
    @staticmethod
    def delete_duplicates(
        files_to_delete: List[Path],
        to_recycle_bin: bool = True
    ) -> Tuple[int, int, List[str]]:
        """
        Видалення обраних файлів дублікатів.
        Повертає (success_count, error_count, error_messages).
        """
        success = 0
        errors: List[str] = []

        if to_recycle_bin and sys.platform == "win32":
            # Пакетне переміщення в Кошик через FileSystemService
            existing_paths = [p for p in files_to_delete if p.exists()]
            if not existing_paths:
                return (0, 0, [])

            err = FileSystemService.send_to_recycle_bin(existing_paths)
            if err:
                # Якщо виникла помилка Кошика, повертаємо її
                return (0, len(existing_paths), [err])
            return (len(existing_paths), 0, [])
        else:
            # Пряме видалення через os.remove
            for p in files_to_delete:
                try:
                    if p.exists():
                        p.unlink()
                        success += 1
                except Exception as e:
                    errors.append(f"{p.name}: {e}")

        return (success, len(errors), errors)

    @staticmethod
    def move_duplicates(
        files_to_move: List[Path],
        destination_dir: Path
    ) -> Tuple[int, int, List[str]]:
        """
        Переміщення дублікатів у вибрану цільову папку (ізоляція/карантин).
        """
        import shutil
        destination_dir.mkdir(parents=True, exist_ok=True)
        success = 0
        errors: List[str] = []

        for p in files_to_move:
            try:
                if not p.exists():
                    continue
                target = destination_dir / p.name
                # Якщо файл з таким ім'ям вже є в папці карантину — додаємо суфікс
                if target.exists():
                    base = p.stem
                    ext = p.suffix
                    idx = 1
                    while target.exists():
                        target = destination_dir / f"{base}_{idx}{ext}"
                        idx += 1
                shutil.move(str(p), str(target))
                success += 1
            except Exception as e:
                errors.append(f"{p.name}: {e}")

        return (success, len(errors), errors)

    @staticmethod
    def export_report_to_text(groups: List[DuplicateGroup], output_file: Path):
        """Експорт текстового звіту про знайдені дублікати."""
        lines = [
            "================================================================================",
            "PFM: ЗВІТ ПРО ЗНАЙДЕНІ ДУБЛІКАТИ ФАЙЛІВ",
            f"Дата створення: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"Всього груп: {len(groups)}",
            f"Загальний марно зайнятий простір: {FileSystemService.format_size(sum(g.wasted_size for g in groups))}",
            "================================================================================\n",
        ]
        for g in groups:
            lines.append(f"Група #{g.group_id} [Файлів: {len(g.files)}, Розмір: {g.formatted_size}, SHA-256: {g.hash_value}]")
            for f in g.files:
                lines.append(f"  - {f.path}  ({f.formatted_date})")
            lines.append("")

        output_file.write_text("\n".join(lines), encoding="utf-8")
