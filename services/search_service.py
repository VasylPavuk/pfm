"""
Сервіс пошуку файлів та вмісту у файлах (SearchService).
Повністю відокремлений від графічного інтерфейсу Tkinter:
- пошук за масками (matches_pattern_mask)
- підрахунок збігів тексту та RegEx
- автоматичне визначення кодувань та відсіювання бінарних файлів (core.text_codec)
- підтримка скасування (threading.Event) та колбеків прогресу
"""
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Callable, List, Tuple

from core.text_codec import is_binary, detect_encoding
from services.fs_service import matches_pattern_mask, FileSystemService


@dataclass
class SearchResult:
    """Результат пошуку для одного файлу."""
    path: Path
    filename: str
    dir_path: str
    size: int
    formatted_size: str
    matches_count: int


@dataclass
class SearchProgress:
    """Поточний прогрес процесу пошуку."""
    current_folder: str
    found_count: int
    scanned_dirs: int


class SearchService:
    """Сервіс сканування каталогів та пошуку файлів/тексту."""

    @staticmethod
    def count_file_matches(
        path: Path,
        text: str,
        case_sensitive: bool = False,
        use_regex: bool = False,
        pattern: Optional[re.Pattern] = None
    ) -> int:
        """
        Підраховує точну кількість входжень тексту чи регулярного виразу у файлі.
        Використовує core.text_codec для:
        - швидкого відсіювання бінарних файлів (is_binary);
        - автоматичного визначення кодування (UTF-8, UTF-8 BOM, UTF-16, CP1251).
        """
        match_count = 0
        try:
            # 1. Перевірка на бінарний файл за сигнатурою та нульовими байтами (перші 8 КБ)
            with open(path, "rb") as bf:
                head = bf.read(8192)

            if not head or is_binary(head):
                return 0

            # 2. Автоматичне визначення кодування
            enc = detect_encoding(head)
            target_text = text if case_sensitive else text.lower()

            with open(path, "r", encoding=enc, errors="ignore") as f:
                for line in f:
                    if use_regex and pattern:
                        match_count += len(pattern.findall(line))
                    else:
                        line_to_check = line if case_sensitive else line.lower()
                        match_count += line_to_check.count(target_text)
        except Exception:
            pass
        return match_count

    @classmethod
    def search(
        cls,
        search_root: Path,
        mask: str = "*.*",
        search_text: str = "",
        recursive: bool = True,
        case_sensitive: bool = False,
        use_regex: bool = False,
        stop_event: Optional[threading.Event] = None,
        on_item_found: Optional[Callable[[SearchResult, int], None]] = None,
        on_progress: Optional[Callable[[SearchProgress], None]] = None,
        on_finished: Optional[Callable[[int, int, bool, int], None]] = None
    ) -> List[SearchResult]:
        """
        Виконує синхронний пошук файлів за маскою та вмістом (викликати з фонового потоку).
        """
        results: List[SearchResult] = []
        file_count = 0
        total_matches = 0
        scanned_dirs = 0

        regex_pattern: Optional[re.Pattern] = None
        if search_text and use_regex:
            flags = 0 if case_sensitive else re.IGNORECASE
            regex_pattern = re.compile(search_text, flags)

        for root, dirs, files in os.walk(search_root):
            if stop_event and stop_event.is_set():
                break

            scanned_dirs += 1
            if on_progress:
                on_progress(SearchProgress(
                    current_folder=root,
                    found_count=file_count,
                    scanned_dirs=scanned_dirs
                ))

            for filename in files:
                if stop_event and stop_event.is_set():
                    break

                if matches_pattern_mask(filename, mask):
                    file_path = Path(root) / filename
                    matches_count = 0
                    is_match = True

                    if search_text:
                        matches_count = cls.count_file_matches(
                            file_path,
                            text=search_text,
                            case_sensitive=case_sensitive,
                            use_regex=use_regex,
                            pattern=regex_pattern
                        )
                        is_match = (matches_count > 0)

                    if is_match:
                        file_count += 1
                        total_matches += matches_count
                        try:
                            size = file_path.stat().st_size
                            formatted_size = FileSystemService.format_size(size)
                        except Exception:
                            size = 0
                            formatted_size = "?"

                        res = SearchResult(
                            path=file_path,
                            filename=filename,
                            dir_path=str(root),
                            size=size,
                            formatted_size=formatted_size,
                            matches_count=matches_count
                        )
                        results.append(res)
                        if on_item_found:
                            on_item_found(res, file_count)

            if not recursive:
                break

        if on_finished:
            on_finished(file_count, total_matches, bool(search_text), scanned_dirs)

        return results

