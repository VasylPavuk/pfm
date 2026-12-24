"""
Асинхронний виконавець операцій копіювання, переміщення та видалення у фоновому потоці.
Забезпечує:
- Захист від нескінченної рекурсії (is_inside).
- Вирішення колізій імен (on_conflict callback).
- Видалення файлів з атрибутом Read-Only на Windows.
- Потокобезпечні оновлення UI через core.ui_dispatch.
"""
import os
import stat
import shutil
import threading
from pathlib import Path
from typing import List, Callable, Optional, Tuple, Dict, Any
from core import ui_dispatch
from services.fs_service import (
    is_inside,
    same_path,
    is_link_or_junction,
    copy_link_or_junction,
    FileSystemService,
    should_overwrite_file,
    get_unique_target_path,
    resolve_copy_target
)

def _force_remove_readonly(func, path, exc_info):
    """Обробник помилок rmtree: знімає атрибут Read-Only і повторює спробу."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception:
        pass


def _rmtree_force(path) -> None:
    """Видаляє дерево каталогів з примусовим зняттям Read-Only атрибутів на Windows."""
    import sys
    if sys.version_info >= (3, 12):
        def _onexc(func, p, exc):
            try:
                os.chmod(p, stat.S_IWRITE)
                func(p)
            except Exception:
                pass
        shutil.rmtree(path, onexc=_onexc)
    else:
        shutil.rmtree(path, onerror=_force_remove_readonly)


def _dispatch_progress(
    on_progress: Optional[Callable],
    total_message: str,
    total_fraction: float,
    file_fraction: Optional[float] = None,
    file_message: Optional[str] = None
):
    """
    Потокобезпечне надсилання прогресу в UI через ui_dispatch.
    Підтримує як сигнатуру (text, fraction, file_fraction, file_message),
    так і застарілу (text, fraction).
    """
    if not on_progress:
        return

    def _call():
        try:
            on_progress(total_message, total_fraction, file_fraction, file_message)
        except TypeError:
            on_progress(total_message, total_fraction)

    ui_dispatch.post(_call)


CHUNK_SIZE = 1024 * 1024  # 1 MB блоки для миттєвої перевірки скасування


def copy_file_cancellable(
    src: Path,
    target: Path,
    cancel_event: threading.Event,
    on_chunk_copied: Optional[Callable[[int, int], None]] = None
) -> bool:
    """
    Копіює файл блоками по 1 МБ з підтримкою миттєвого переривання.
    Якщо cancel_event встановлено під час копіювання:
    - перериває операцію негайно;
    - видаляє частково записаний цільовий файл;
    - повертає False.
    При успішному завершенні копіює метадані (copystat) та повертає True.
    """
    if cancel_event.is_set():
        return False

    try:
        total_size = src.stat().st_size
    except Exception:
        total_size = 0

    if target.exists():
        try:
            os.chmod(target, stat.S_IWRITE)
        except Exception:
            pass

    copied_bytes = 0
    try:
        with open(src, "rb") as f_src, open(target, "wb") as f_dst:
            while True:
                if cancel_event.is_set():
                    break

                chunk = f_src.read(CHUNK_SIZE)
                if not chunk:
                    break

                f_dst.write(chunk)
                copied_bytes += len(chunk)

                if on_chunk_copied and total_size > 0:
                    on_chunk_copied(copied_bytes, total_size)

        if cancel_event.is_set():
            try:
                target.unlink(missing_ok=True)
            except Exception:
                pass
            return False

        try:
            shutil.copystat(src, target)
        except Exception:
            pass

        return True

    except Exception:
        if cancel_event.is_set():
            try:
                target.unlink(missing_ok=True)
            except Exception:
                pass
            return False
        raise


def calculate_total_size_and_files(items: List[Path], cancel_event: Optional[threading.Event] = None) -> Tuple[int, int]:
    """
    Рекурсивно підраховує загальний розмір у байтах та загальну кількість файлів.
    Повертає (total_bytes, total_files).
    """
    total_bytes = 0
    total_files = 0
    for src in items:
        if cancel_event and cancel_event.is_set():
            return 0, 0
        try:
            if src.is_dir() and not is_link_or_junction(src):
                for root, dirs, files in os.walk(src):
                    if cancel_event and cancel_event.is_set():
                        return 0, 0
                    for f in files:
                        p = Path(root) / f
                        try:
                            if not is_link_or_junction(p):
                                total_bytes += p.stat().st_size
                        except (OSError, PermissionError):
                            pass
                        total_files += 1
            else:
                try:
                    total_bytes += src.stat().st_size
                except (OSError, PermissionError):
                    pass
                total_files += 1
        except (OSError, PermissionError):
            pass

    return total_bytes, max(1, total_files)


class CopyProgressTracker:
    """Відстежує глобальний та файловий прогрес на основі реальних скопійованих байтів."""

    def __init__(self, total_bytes: int, total_files: int, on_progress: Callable):
        self.total_bytes = total_bytes
        self.total_files = max(1, total_files)
        self.on_progress = on_progress
        self.copied_bytes_total = 0
        self.files_completed = 0
        self.skipped_bytes_total = 0
        self.files_skipped = 0
        self.current_file_prev_copied = 0

    def start_file(self, file_path: Path, file_size: int):
        self.current_file_prev_copied = 0
        f_size_fmt = FileSystemService.format_size(file_size)
        file_msg = f"{file_path.name} (0.0 / {f_size_fmt})"
        self._dispatch(file_path.name, 0.0, file_msg)

    def on_chunk(self, file_path: Path, chunk_copied: int, file_size: int):
        delta = chunk_copied - self.current_file_prev_copied
        self.current_file_prev_copied = chunk_copied
        self.copied_bytes_total += max(0, delta)

        file_frac = (chunk_copied / file_size) if file_size > 0 else 1.0
        c_fmt = FileSystemService.format_size(chunk_copied)
        t_fmt = FileSystemService.format_size(file_size)
        file_msg = f"{file_path.name} ({c_fmt} / {t_fmt})"
        self._dispatch(file_path.name, file_frac, file_msg)

    def finish_file(self, file_path: Path, file_size: int):
        delta = file_size - self.current_file_prev_copied
        if delta > 0:
            self.copied_bytes_total += delta
        self.current_file_prev_copied = 0
        self.files_completed += 1
        self._dispatch(file_path.name, 1.0, f"{file_path.name} (100%)")

    def skip_items(self, bytes_count: int, files_count: int):
        self.skipped_bytes_total += bytes_count
        self.files_skipped += files_count
        self._dispatch("Пропущено", 1.0, "Пропущено")

    def _dispatch(self, cur_file_name: str, file_frac: float, file_msg: str):
        processed_bytes = self.copied_bytes_total + self.skipped_bytes_total
        processed_files = self.files_completed + self.files_skipped
        if self.total_bytes > 0:
            tot_frac = min(1.0, processed_bytes / self.total_bytes)
            c_tot_fmt = FileSystemService.format_size(self.copied_bytes_total)
            t_tot_fmt = FileSystemService.format_size(self.total_bytes)
            file_idx_str = f"({min(processed_files + 1, self.total_files)}/{self.total_files})"
            tot_msg = f"Загалом: {c_tot_fmt} / {t_tot_fmt} {file_idx_str}"
        else:
            tot_frac = min(1.0, (processed_files + file_frac) / self.total_files)
            tot_msg = f"Загалом: {min(processed_files + 1, self.total_files)}/{self.total_files} файлів"

        _dispatch_progress(self.on_progress, tot_msg, tot_frac, file_frac, file_msg)


def copy_dir_cancellable(
    src_dir: Path,
    target_dir: Path,
    cancel_event: threading.Event,
    on_file_progress: Optional[Callable] = None,
    item_idx: int = 1,
    total_items: int = 1,
    tracker: Optional[CopyProgressTracker] = None,
    conflict_state: Optional[Dict[str, Any]] = None,
    ask_conflict_callback: Optional[Callable[[Path, Path], str]] = None
) -> bool:
    """
    Рекурсивно копіює дерево каталогів із перевіркою cancel_event для кожного файлу.
    Якщо передано tracker — прогрес точно відстежується в байтах.
    Підтримує обробку конфліктів (skip, skip_all, overwrite, overwrite_all) для файлів у підпапках.
    Якщо скасовано — зупиняє копіювання та повертає False.
    """
    if cancel_event.is_set():
        return False

    if conflict_state is None:
        conflict_state = {"mode": "overwrite_all"}

    target_dir.mkdir(parents=True, exist_ok=True)

    for root, dirs, files in os.walk(src_dir):
        if cancel_event.is_set():
            return False

        rel_path = Path(root).relative_to(src_dir)
        dest_root = target_dir / rel_path
        dest_root.mkdir(parents=True, exist_ok=True)

        for d in list(dirs):
            sub_d = Path(root) / d
            if is_link_or_junction(sub_d):
                sub_target = dest_root / d
                copy_link_or_junction(sub_d, sub_target)
                dirs.remove(d)
                if tracker:
                    tracker.finish_file(sub_d, 0)

        for filename in files:
            if cancel_event.is_set():
                return False

            sub_src = Path(root) / filename
            sub_target = dest_root / filename

            if is_link_or_junction(sub_src):
                copy_link_or_junction(sub_src, sub_target)
                if tracker:
                    tracker.finish_file(sub_src, 0)
                continue

            try:
                sub_size = sub_src.stat().st_size
            except Exception:
                sub_size = 0

            # Перевірка колізії для файлу всередині каталогу
            if sub_target.exists():
                mode = conflict_state.get("mode", "ask")
                if mode in ("skip", "skip_all"):
                    if tracker:
                        tracker.skip_items(sub_size, 1)
                    continue
                elif mode == "rename_new":
                    sub_target = get_unique_target_path(sub_target)
                elif mode == "overwrite_all":
                    if sub_target.is_dir() and not is_link_or_junction(sub_target):
                        _rmtree_force(sub_target)
                elif mode in ("overwrite_older", "overwrite_smaller", "overwrite_different"):
                    if should_overwrite_file(sub_src, sub_target, mode):
                        if sub_target.is_dir() and not is_link_or_junction(sub_target):
                            _rmtree_force(sub_target)
                    else:
                        if tracker:
                            tracker.skip_items(sub_size, 1)
                        continue
                else:  # "ask"
                    if ask_conflict_callback:
                        choice = ask_conflict_callback(sub_src, sub_target)
                        if choice == "cancel" or cancel_event.is_set():
                            cancel_event.set()
                            return False
                        elif choice in ("skip", "skip_all"):
                            if choice == "skip_all":
                                conflict_state["mode"] = "skip_all"
                            if tracker:
                                tracker.skip_items(sub_size, 1)
                            continue
                        elif choice == "rename_new":
                            conflict_state["mode"] = "rename_new"
                            sub_target = get_unique_target_path(sub_target)
                        elif choice in ("overwrite", "overwrite_all"):
                            if choice == "overwrite_all":
                                conflict_state["mode"] = "overwrite_all"
                            if sub_target.is_dir() and not is_link_or_junction(sub_target):
                                _rmtree_force(sub_target)
                        elif choice in ("overwrite_older", "overwrite_smaller", "overwrite_different"):
                            conflict_state["mode"] = choice
                            if should_overwrite_file(sub_src, sub_target, choice):
                                if sub_target.is_dir() and not is_link_or_junction(sub_target):
                                    _rmtree_force(sub_target)
                            else:
                                if tracker:
                                    tracker.skip_items(sub_size, 1)
                                continue

            if tracker:
                tracker.start_file(sub_src, sub_size)
                def on_chunk(copied, total, s_path=sub_src):
                    tracker.on_chunk(s_path, copied, total)
            else:
                def on_chunk(copied, total, s_path=sub_src):
                    if on_file_progress:
                        file_pct = copied / total if total > 0 else 1.0
                        tot_frac = (item_idx - 1 + file_pct) / total_items
                        c_mb = copied / (1024 * 1024)
                        t_mb = total / (1024 * 1024)
                        tot_msg = f"Копіювання {item_idx}/{total_items}: {src_dir.name}"
                        file_msg = f"{s_path.name} ({c_mb:.1f}/{t_mb:.1f} MB)"
                        try:
                            on_file_progress(tot_msg, tot_frac, file_pct, file_msg)
                        except TypeError:
                            on_file_progress(tot_msg, tot_frac)

            success = copy_file_cancellable(sub_src, sub_target, cancel_event, on_chunk)
            if not success or cancel_event.is_set():
                return False

            if tracker:
                tracker.finish_file(sub_src, sub_size)

    try:
        shutil.copystat(src_dir, target_dir)
    except Exception:
        pass

    return True


class TaskRunner:
    """Виконує важкі файлові операції у фоновому потоці з діалогом прогресу."""

    @staticmethod
    def copy_items(
        items: List[Path],
        dest_folder: Path,
        conflict_mode: str,  # "ask", "overwrite_all", "skip_all"
        ask_conflict_callback: Callable[[Path, Path], str],  # повертає: overwrite, overwrite_all, skip, skip_all, cancel
        on_progress: Callable,
        on_complete: Callable[[bool, Optional[str]], None],
        cancel_event: threading.Event
    ):
        """Копіює файли та каталоги у фоновому потоці з точним підрахунком розміру."""
        def run():
            try:
                # 1. Перевірка цільового каталогу
                if not dest_folder.exists():
                    dest_folder.mkdir(parents=True, exist_ok=True)

                conflict_state = {"mode": conflict_mode}

                # 2. Попередній підрахунок загального обсягу та кількості файлів (включаючи рекурсивно папки)
                _dispatch_progress(
                    on_progress,
                    "Підготовка: підрахунок загального обсягу даних...",
                    0.0,
                    0.0,
                    "Сканування вмісту..."
                )
                total_bytes, total_files = calculate_total_size_and_files(items, cancel_event)
                if cancel_event.is_set():
                    ui_dispatch.post(lambda: on_complete(False, "Операцію скасовано користувачем."))
                    return

                tracker = CopyProgressTracker(total_bytes, total_files, on_progress)

                for idx, src in enumerate(items, 1):
                    if cancel_event.is_set():
                        ui_dispatch.post(lambda: on_complete(False, "Операцію скасовано користувачем."))
                        return

                    target = dest_folder / src.name

                    # 3. Захист від копіювання папки в саму себе або власну підпапку
                    if src.is_dir() and is_inside(dest_folder, src):
                        ui_dispatch.post(lambda s=src.name: on_complete(
                            False, f"Помилка: неможливо скопіювати папку «{s}» всередину самої себе або власної підпапки!"
                        ))
                        return

                    # 4. Перевірка копіювання в те саме місце
                    target = resolve_copy_target(src, dest_folder)

                    # 5. Обробка колізій імен на верхньому рівні
                    # Якщо обидва об'єкти — звичайні каталоги, вони об'єднуються без конфлікту на рівні папки,
                    # а конфлікти перевіряються для кожного вкладеного файлу всередині!
                    both_dirs = src.is_dir() and target.exists() and target.is_dir() and not is_link_or_junction(src) and not is_link_or_junction(target)

                    if target.exists() and not both_dirs:
                        mode = conflict_state["mode"]
                        if mode in ("skip", "skip_all"):
                            skip_bytes, skip_files = calculate_total_size_and_files([src])
                            tracker.skip_items(skip_bytes, skip_files)
                            continue
                        elif mode == "rename_new":
                            target = get_unique_target_path(target)
                        elif mode == "overwrite_all":
                            if target.is_dir() and not is_link_or_junction(target):
                                _rmtree_force(target)
                            else:
                                target.unlink(missing_ok=True)
                        elif mode in ("overwrite_older", "overwrite_smaller", "overwrite_different"):
                            if should_overwrite_file(src, target, mode):
                                if target.is_dir() and not is_link_or_junction(target):
                                    _rmtree_force(target)
                                else:
                                    target.unlink(missing_ok=True)
                            else:
                                skip_bytes, skip_files = calculate_total_size_and_files([src])
                                tracker.skip_items(skip_bytes, skip_files)
                                continue
                        else:  # "ask"
                            choice = ask_conflict_callback(src, target)
                            if choice == "cancel" or cancel_event.is_set():
                                cancel_event.set()
                                ui_dispatch.post(lambda: on_complete(False, "Операцію перервано користувачем."))
                                return
                            elif choice in ("skip", "skip_all"):
                                if choice == "skip_all":
                                    conflict_state["mode"] = "skip_all"
                                skip_bytes, skip_files = calculate_total_size_and_files([src])
                                tracker.skip_items(skip_bytes, skip_files)
                                continue
                            elif choice == "rename_new":
                                conflict_state["mode"] = "rename_new"
                                target = get_unique_target_path(target)
                            elif choice in ("overwrite", "overwrite_all"):
                                if choice == "overwrite_all":
                                    conflict_state["mode"] = "overwrite_all"
                                if target.is_dir() and not is_link_or_junction(target):
                                    _rmtree_force(target)
                                else:
                                    target.unlink(missing_ok=True)
                            elif choice in ("overwrite_older", "overwrite_smaller", "overwrite_different"):
                                conflict_state["mode"] = choice
                                if should_overwrite_file(src, target, choice):
                                    if target.is_dir() and not is_link_or_junction(target):
                                        _rmtree_force(target)
                                    else:
                                        target.unlink(missing_ok=True)
                                else:
                                    skip_bytes, skip_files = calculate_total_size_and_files([src])
                                    tracker.skip_items(skip_bytes, skip_files)
                                    continue

                    # 6. Власне копіювання
                    if is_link_or_junction(src):
                        copy_link_or_junction(src, target)
                        tracker.finish_file(src, 0)
                    elif src.is_dir():
                        success = copy_dir_cancellable(
                            src,
                            target,
                            cancel_event,
                            tracker=tracker,
                            conflict_state=conflict_state,
                            ask_conflict_callback=ask_conflict_callback
                        )
                        if not success or cancel_event.is_set():
                            ui_dispatch.post(lambda: on_complete(False, "Операцію скасовано користувачем."))
                            return
                    else:
                        try:
                            f_size = src.stat().st_size
                        except Exception:
                            f_size = 0

                        tracker.start_file(src, f_size)
                        def on_chunk(copied, total, s_file=src):
                            tracker.on_chunk(s_file, copied, total)

                        success = copy_file_cancellable(src, target, cancel_event, on_chunk)
                        if not success or cancel_event.is_set():
                            ui_dispatch.post(lambda: on_complete(False, "Операцію скасовано користувачем."))
                            return
                        tracker.finish_file(src, f_size)

                if cancel_event.is_set():
                    ui_dispatch.post(lambda: on_complete(False, "Операцію скасовано користувачем."))
                else:
                    c_fmt = FileSystemService.format_size(tracker.copied_bytes_total)
                    if tracker.files_skipped > 0:
                        tot_finish_msg = f"Завершено: скопійовано {c_fmt} ({tracker.files_completed} файлів), пропущено: {tracker.files_skipped}"
                    else:
                        tot_finish_msg = f"Завершено: скопійовано {c_fmt} ({tracker.files_completed} файлів)"
                    _dispatch_progress(on_progress, tot_finish_msg, 1.0, 1.0, "Завершено (100%)")
                    ui_dispatch.post(lambda: on_complete(True, None))
            except Exception as e:
                if cancel_event.is_set():
                    ui_dispatch.post(lambda: on_complete(False, "Операцію скасовано користувачем."))
                else:
                    err_str = str(e)
                    ui_dispatch.post(lambda err=err_str: on_complete(False, err))

        t = threading.Thread(target=run, daemon=True)
        t.start()

    @staticmethod
    def move_items(
        items: List[Path],
        dest_folder: Path,
        conflict_mode: str,
        ask_conflict_callback: Callable[[Path, Path], str],
        on_progress: Callable,
        on_complete: Callable[[bool, Optional[str]], None],
        cancel_event: threading.Event
    ):
        """Переміщує файли та каталоги у фоновому потоці."""
        def run():
            try:
                if not dest_folder.exists():
                    dest_folder.mkdir(parents=True, exist_ok=True)

                conflict_state = {"mode": conflict_mode}
                total_items = len(items)

                for idx, src in enumerate(items, 1):
                    if cancel_event.is_set():
                        ui_dispatch.post(lambda: on_complete(False, "Операцію скасовано користувачем."))
                        return

                    target = dest_folder / src.name

                    # Захист від переміщення в себе
                    if same_path(src, target):
                        continue

                    if src.is_dir() and is_inside(dest_folder, src):
                        ui_dispatch.post(lambda s=src.name: on_complete(
                            False, f"Помилка: неможливо перемістити папку «{s}» всередину власної підпапки!"
                        ))
                        return

                    # Обробка колізій
                    if target.exists():
                        mode = conflict_state["mode"]
                        if mode in ("skip", "skip_all"):
                            continue
                        elif mode == "rename_new":
                            target = get_unique_target_path(target)
                        elif mode == "overwrite_all":
                            pass
                        elif mode in ("overwrite_older", "overwrite_smaller", "overwrite_different"):
                            if not should_overwrite_file(src, target, mode):
                                continue
                        else:  # "ask"
                            choice = ask_conflict_callback(src, target)
                            if choice == "cancel" or cancel_event.is_set():
                                cancel_event.set()
                                ui_dispatch.post(lambda: on_complete(False, "Операцію перервано користувачем."))
                                return
                            elif choice in ("skip", "skip_all"):
                                if choice == "skip_all":
                                    conflict_state["mode"] = "skip_all"
                                continue
                            elif choice == "rename_new":
                                conflict_state["mode"] = "rename_new"
                                target = get_unique_target_path(target)
                            elif choice in ("overwrite", "overwrite_all"):
                                if choice == "overwrite_all":
                                    conflict_state["mode"] = "overwrite_all"
                            elif choice in ("overwrite_older", "overwrite_smaller", "overwrite_different"):
                                conflict_state["mode"] = choice
                                if not should_overwrite_file(src, target, choice):
                                    continue

                        # Видаляємо цільовий файл перед переміщенням поверх (якщо він все ще існує)
                        if target.exists():
                            if target.is_dir() and not is_link_or_junction(target):
                                _rmtree_force(target)
                            else:
                                try:
                                    os.chmod(target, stat.S_IWRITE)
                                except Exception:
                                    pass
                                target.unlink(missing_ok=True)

                    progress_pct = (idx - 1) / total_items
                    msg = f"Переміщення {idx}/{total_items}: {src.name}"
                    _dispatch_progress(on_progress, msg, progress_pct, 0.0, f"{src.name} (підготовка...)")

                    if cancel_event.is_set():
                        ui_dispatch.post(lambda: on_complete(False, "Операцію скасовано користувачем."))
                        return

                    # Переміщення: спочатку швидке перейменування os.replace
                    try:
                        os.replace(src, target)
                        finish_pct = idx / total_items
                        _dispatch_progress(
                            on_progress,
                            f"Переміщено {idx}/{total_items}: {src.name}",
                            finish_pct,
                            1.0,
                            f"{src.name} (переміщено)"
                        )
                    except OSError:
                        # Різні файлові системи / диски (EXDEV): копіюємо з підтримкою скасування, потім видаляємо джерело
                        if is_link_or_junction(src):
                            copy_link_or_junction(src, target)
                            try:
                                src.unlink(missing_ok=True)
                            except Exception:
                                try:
                                    os.rmdir(src)
                                except Exception:
                                    pass
                        elif src.is_dir():
                            ok = copy_dir_cancellable(
                                src,
                                target,
                                cancel_event,
                                on_file_progress=lambda m, p, fp=None, fm=None: _dispatch_progress(on_progress, m, p, fp, fm),
                                item_idx=idx,
                                total_items=total_items
                            )
                            if not ok or cancel_event.is_set():
                                ui_dispatch.post(lambda: on_complete(False, "Операцію скасовано користувачем."))
                                return
                            _rmtree_force(src)
                        else:
                            def on_move_chunk(copied, total):
                                file_frac = (copied / total) if total > 0 else 1.0
                                tot_frac = (idx - 1 + file_frac) / total_items if total > 0 else idx / total_items
                                c_mb = copied / (1024 * 1024)
                                t_mb = total / (1024 * 1024)
                                tot_m = f"Переміщення {idx}/{total_items}: {src.name}"
                                file_m = f"{src.name} ({c_mb:.1f}/{t_mb:.1f} MB)"
                                _dispatch_progress(on_progress, tot_m, tot_frac, file_frac, file_m)

                            ok = copy_file_cancellable(src, target, cancel_event, on_move_chunk)
                            if not ok or cancel_event.is_set():
                                ui_dispatch.post(lambda: on_complete(False, "Операцію скасовано користувачем."))
                                return
                            src.unlink(missing_ok=True)

                        finish_pct = idx / total_items
                        _dispatch_progress(
                            on_progress,
                            f"Переміщено {idx}/{total_items}: {src.name}",
                            finish_pct,
                            1.0,
                            f"{src.name} (переміщено)"
                        )

                if cancel_event.is_set():
                    ui_dispatch.post(lambda: on_complete(False, "Операцію скасовано користувачем."))
                else:
                    ui_dispatch.post(lambda: on_complete(True, None))
            except Exception as e:
                if cancel_event.is_set():
                    ui_dispatch.post(lambda: on_complete(False, "Операцію скасовано користувачем."))
                else:
                    err_str = str(e)
                    ui_dispatch.post(lambda err=err_str: on_complete(False, err))

        t = threading.Thread(target=run, daemon=True)
        t.start()

    @staticmethod
    def delete_items(
        items: List[Path],
        on_progress: Callable,
        on_complete: Callable[[bool, Optional[str]], None],
        cancel_event: threading.Event
    ):
        """Безпечне безповоротне видалення файлів (знімає атрибут Read-Only при блокуванні)."""
        def run():
            try:
                total_items = len(items)
                for idx, src in enumerate(items, 1):
                    if cancel_event.is_set():
                        ui_dispatch.post(lambda: on_complete(False, "Видалення скасовано користувачем."))
                        return

                    progress_pct = (idx - 1) / total_items
                    msg = f"Видалення {idx}/{total_items}: {src.name}"
                    _dispatch_progress(on_progress, msg, progress_pct, 0.0, f"{src.name} (видалення...)")

                    if not src.exists() and not is_link_or_junction(src):
                        finish_pct = idx / total_items
                        _dispatch_progress(on_progress, f"Видалено {idx}/{total_items}: {src.name}", finish_pct, 1.0, f"{src.name} (пропущено)")
                        continue

                    if src.is_dir() and not is_link_or_junction(src):
                        # rmtree з обробкою read-only файлів (наприклад, .git)
                        _rmtree_force(src)
                    else:
                        try:
                            os.chmod(src, stat.S_IWRITE)
                        except Exception:
                            pass
                        src.unlink(missing_ok=True)

                    finish_pct = idx / total_items
                    _dispatch_progress(on_progress, f"Видалено {idx}/{total_items}: {src.name}", finish_pct, 1.0, f"{src.name} (видалено)")

                ui_dispatch.post(lambda: on_complete(True, None))
            except Exception as e:
                err_str = str(e)
                ui_dispatch.post(lambda err=err_str: on_complete(False, err))

        t = threading.Thread(target=run, daemon=True)
        t.start()

