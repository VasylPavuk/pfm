"""
Сервіс аналізу використання дискового простору (DiskAnalyzerService).
Повністю відокремлений від GUI Tkinter:
- обхід файлової системи з захистом від symlinks та junctions
- оптимізований вибір ТОП-50 найбільших файлів через min-heap
- аналітика розподілу файлів за категоріями та розширеннями
- підтримка скасування та поточного прогресу
"""
import os
import sys
import heapq
import threading
from dataclasses import dataclass
from pathlib import Path
from collections import defaultdict
from typing import Dict, Any, List, Optional, Tuple, Callable

from services.fs_service import is_link_or_junction

_isjunction = getattr(os.path, "isjunction", None)


def _is_dir_junction(path_str: str) -> bool:
    """Перевіряє, чи є папка NTFS Junction (без зайвих викликів для звичайних файлів)."""
    if _isjunction is not None:
        try:
            return _isjunction(path_str)
        except OSError:
            return False
    return is_link_or_junction(path_str)


# Категорії розширень для наочної аналітики
EXTENSION_CATEGORIES = {
    # Відео
    ".mp4": "Відео", ".mkv": "Відео", ".avi": "Відео", ".mov": "Відео", ".wmv": "Відео",
    # Аудіо
    ".mp3": "Аудіо", ".flac": "Аудіо", ".wav": "Аудіо", ".aac": "Аудіо", ".ogg": "Аудіо",
    # Архіви
    ".zip": "Архіви", ".rar": "Архіви", ".7z": "Архіви", ".tar": "Архіви", ".gz": "Архіви", ".iso": "Образи / Архіви",
    # Документи
    ".pdf": "Документи", ".docx": "Документи", ".xlsx": "Документи", ".pptx": "Документи", ".txt": "Документи",
    # Програми та бібліотеки
    ".exe": "Програми", ".msi": "Інсталятори", ".dll": "Системні бібліотеки", ".sys": "Системні файли",
    # Розробка
    ".py": "Вихідний код", ".cpp": "Вихідний код", ".h": "Вихідний код", ".js": "Вихідний код", ".html": "Веб",
    # Графіка
    ".png": "Зображення", ".jpg": "Зображення", ".jpeg": "Зображення", ".gif": "Зображення", ".svg": "Зображення",
    # Бази даних та логи
    ".log": "Журнали / Логи", ".db": "Бази даних", ".sqlite": "Бази даних", ".bak": "Резервні копії",
}


class DirNode:
    """Вузол ієрархічного дерева папок для аналізу простору."""
    def __init__(self, name: str, path: Path):
        self.name = name
        self.path = path
        self.size = 0
        self.files_count = 0
        self.dirs_count = 0
        self.subdirs: Dict[str, DirNode] = {}


def _clear_dir_tree(node: Optional[DirNode]) -> None:
    """Швидке ітеративне розірвання циклічних та ієрархічних посилань у дереві DirNode для вивільнення пам'яті."""
    if not node:
        return
    stack = [node]
    while stack:
        curr = stack.pop()
        sub = curr.subdirs
        curr.subdirs = {}
        stack.extend(sub.values())


@dataclass
class DiskAnalyzerProgress:
    """Поточний прогрес сканування диска."""
    current_path: str
    files_count: int
    dirs_count: int
    total_bytes: int


@dataclass
class DiskAnalyzerResult:
    """Повний результат аналізу простору каталогу."""
    root_node: DirNode
    top_files: List[Tuple[int, str, Path]]
    ext_stats: Dict[str, Dict[str, Any]]
    total_size: int
    files_count: int
    dirs_count: int


class DiskAnalyzerService:
    """Сервіс сканування та аналізу використання дискового простору."""

    @classmethod
    def analyze(
        cls,
        target_path: Path,
        cancel_event: Optional[threading.Event] = None,
        on_progress: Optional[Callable[[DiskAnalyzerProgress], None]] = None
    ) -> Optional[DiskAnalyzerResult]:
        """
        Рекурсивно сканує каталог та повертає агреговані результати (викликати з фонового потоку).
        """
        root_node = DirNode(target_path.name or str(target_path), target_path)
        top_heap: List[Tuple[int, str, str]] = []  # min-heap для ТОП-50: (size, name, path_str)
        ext_stats = defaultdict(lambda: {"size": 0, "count": 0})

        scanned_files = 0
        scanned_dirs = 0
        total_size = 0

        def traverse(current_node: DirNode) -> int:
            nonlocal scanned_files, scanned_dirs, total_size
            if cancel_event and cancel_event.is_set():
                return 0

            if on_progress:
                on_progress(DiskAnalyzerProgress(
                    current_path=str(current_node.path),
                    files_count=scanned_files,
                    dirs_count=scanned_dirs,
                    total_bytes=total_size
                ))

            node_size = 0
            try:
                with os.scandir(current_node.path) as entries:
                    for entry in entries:
                        if cancel_event and cancel_event.is_set():
                            break
                        try:
                            # 1. Швидка перевірка на символічне посилання
                            if entry.is_symlink():
                                continue

                            if entry.is_dir(follow_symlinks=False):
                                # Для каталогів перевіряємо Windows NTFS Junction
                                if _is_dir_junction(entry.path):
                                    continue
                                scanned_dirs += 1
                                sub_node = DirNode(entry.name, Path(entry.path))
                                current_node.subdirs[entry.name] = sub_node
                                d_size = traverse(sub_node)
                                node_size += d_size
                                current_node.dirs_count += 1
                            elif entry.is_file(follow_symlinks=False):
                                st = entry.stat(follow_symlinks=False)
                                f_size = st.st_size
                                node_size += f_size
                                scanned_files += 1
                                total_size += f_size
                                current_node.files_count += 1

                                # ТОП-50 файлів через купу (зберігаємо str шляху для економії RAM)
                                if len(top_heap) < 50:
                                    heapq.heappush(top_heap, (f_size, entry.name, entry.path))
                                elif f_size > top_heap[0][0]:
                                    heapq.heappushpop(top_heap, (f_size, entry.name, entry.path))

                                # Статистика розширень: dotfiles класифікуємо як <без розширення>
                                name = entry.name
                                dot_idx = name.rfind(".")
                                if dot_idx > 0:
                                    ext = name[dot_idx:].lower()
                                else:
                                    ext = "<без розширення>"
                                ext_stats[ext]["size"] += f_size
                                ext_stats[ext]["count"] += 1

                        except (PermissionError, OSError):
                            continue
            except (PermissionError, OSError):
                pass

            current_node.size = node_size
            return node_size

        total_bytes = traverse(root_node)

        if cancel_event and cancel_event.is_set():
            _clear_dir_tree(root_node)
            return None

        sorted_top_files = [
            (sz, name, Path(p))
            for sz, name, p in sorted(top_heap, key=lambda x: x[0], reverse=True)
        ]

        return DiskAnalyzerResult(
            root_node=root_node,
            top_files=sorted_top_files,
            ext_stats=ext_stats,
            total_size=total_bytes,
            files_count=scanned_files,
            dirs_count=scanned_dirs
        )

