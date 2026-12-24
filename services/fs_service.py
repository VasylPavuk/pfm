"""
Сервіс роботи з файловою системою: диски, сканування папок, Кошик, допоміжні перевірки шляхів.
"""
import os
import sys
import stat
import shutil
import string
import ctypes
import fnmatch
from pathlib import Path
from typing import List, Tuple, Optional, Dict, Any, Callable
from core.models import FileItem


def format_display_path(path_str: str, max_len: int = 80) -> str:
    """Скорочує довгий шлях по середині для акуратного відображення в рядку стану."""
    if len(path_str) <= max_len:
        return path_str
    half = (max_len - 3) // 2
    return path_str[:half] + "..." + path_str[-half:]


def matches_pattern_mask(name: str, mask_input: str, is_dir: bool = False, include_dirs: bool = True) -> bool:
    """
    Перевіряє відповідність імені елемента масці або списку масок
    (розділених ';', ',', або пробілом; стандарти Total Commander / Far Manager):
    - '*.*' та '*' виділяють усі елементи (з розширенням і без, папки та файли).
    - '*.' виділяє елементи без розширення (README, Makefile тощо).
    - Шаблони виду 'name.*' збігаються з 'name' або 'name.ext'.
    """
    if is_dir and not include_dirs:
        return False

    name_lower = name.lower()
    raw_masks = [m.strip() for m in mask_input.replace(";", " ").replace(",", " ").split() if m.strip()]
    if not raw_masks:
        raw_masks = ["*.*"]

    for m in raw_masks:
        m_lower = m.lower()
        if m_lower in ("*.*", "*"):
            return True
        if m_lower == "*.":
            if "." not in name:
                return True
            continue
        if fnmatch.fnmatch(name_lower, m_lower):
            return True
        if m_lower.endswith(".*"):
            base_m = m_lower[:-2]
            if fnmatch.fnmatch(name_lower, base_m) or fnmatch.fnmatch(name_lower, m_lower):
                return True
    return False


def is_hidden_fs_entry(path: Path, st: Optional[os.stat_result] = None) -> bool:
    """
    True, якщо файл або папка приховані:
    - на Windows перевіряє атрибути FILE_ATTRIBUTE_HIDDEN та FILE_ATTRIBUTE_SYSTEM;
    - на всіх ОС перевіряє ім'я на початок з крапки (крім '.' та '..').
    Якщо `st` передано, уникає повторного виклику stat().
    """
    try:
        p = Path(path)
        if st is None:
            st = p.stat()
        attrs = getattr(st, "st_file_attributes", 0)
        hidden_mask = getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 2) | getattr(stat, "FILE_ATTRIBUTE_SYSTEM", 4)
        if attrs & hidden_mask:
            return True
    except (OSError, PermissionError):
        pass

    try:
        name = Path(path).name
        return name.startswith(".") and name not in (".", "..")
    except Exception:
        return False


def is_link_or_junction(path) -> bool:
    """True для символічних посилань і NTFS junctions (їх не можна обходити рекурсивно)."""
    try:
        if os.path.islink(path):
            return True
        isjunction = getattr(os.path, "isjunction", None)  # Python 3.12+
        if isjunction is not None and isjunction(path):
            return True
    except OSError:
        pass
    return False


def copy_link_or_junction(src: Path, target: Path) -> bool:
    """
    Потокобезпечне та кросплатформне копіювання символічного посилання або NTFS junction.
    На Windows для directory junctions використовує _winapi.CreateJunction.
    Для символічних посилань намагається створити посилання (з target_is_directory для папок).
    Якщо створення символічного посилання на Windows неможливе через обмеження прав (WinError 1314),
    створює junction (для папок) або копіює за вмістом (для файлів).
    """
    try:
        raw_target = os.readlink(src)
    except Exception:
        # Не вдалося прочитати лінк (наприклад, пошкоджене посилання)
        try:
            if src.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                shutil.copy2(src, target, follow_symlinks=True)
            return True
        except Exception:
            return False

    link_target = raw_target
    if link_target.startswith(("\\\\?\\", "\\??\\")):
        link_target = link_target[4:]

    is_dir = src.is_dir()
    is_junction = getattr(os.path, "isjunction", lambda p: False)(src)

    # Якщо target вже існує — видаляємо перед створенням нового посилання
    try:
        if is_link_or_junction(target):
            target.unlink(missing_ok=True)
        elif target.exists():
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink(missing_ok=True)
    except Exception:
        pass

    # Переконуємось, що батьківська директорія цілі існує
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass

    if sys.platform == "win32":
        if is_junction:
            try:
                import _winapi
                _winapi.CreateJunction(str(link_target), str(target))
                return True
            except Exception:
                pass

        try:
            os.symlink(raw_target, target, target_is_directory=is_dir)
            return True
        except OSError:
            if is_dir:
                try:
                    import _winapi
                    _winapi.CreateJunction(str(link_target), str(target))
                    return True
                except Exception:
                    pass
            # Fallback: якщо створення посилання не вдалося через права
            try:
                if is_dir:
                    shutil.copytree(src, target, dirs_exist_ok=True)
                else:
                    shutil.copy2(src, target, follow_symlinks=True)
                return True
            except Exception:
                return False
    else:
        try:
            os.symlink(raw_target, target)
            return True
        except Exception:
            return False


def same_path(a, b) -> bool:
    """Порівняння шляхів без урахування регістру (Windows) і без розкриття посилань."""
    return os.path.normcase(os.path.abspath(str(a))) == os.path.normcase(os.path.abspath(str(b)))


def is_inside(child, parent) -> bool:
    """True, якщо child збігається з parent або лежить всередині нього (посилання розкриваються)."""
    try:
        c = os.path.normcase(str(Path(child).resolve()))
        p = os.path.normcase(str(Path(parent).resolve()))
    except (OSError, RuntimeError):
        c = os.path.normcase(os.path.abspath(str(child)))
        p = os.path.normcase(os.path.abspath(str(parent)))
    try:
        return os.path.commonpath([c, p]) == p
    except ValueError:  # різні диски
        return False


def should_overwrite_file(
    src: Path,
    target: Path,
    mode: str,
    src_stat: Optional[os.stat_result] = None,
    target_stat: Optional[os.stat_result] = None
) -> bool:
    """
    Визначає, чи слід перезаписувати цільовий файл відповідно до режиму:
    - 'overwrite', 'overwrite_all': завжди перезаписувати (True)
    - 'skip', 'skip_all': завжди пропускати (False)
    - 'overwrite_older': перезаписувати, якщо джерело новіше за ціль (ціль старіша)
    - 'overwrite_smaller': перезаписувати, якщо ціль менша за розміром, ніж джерело
    - 'overwrite_different': перезаписувати, якщо відрізняється розмір або час модифікації
    """
    if mode in ("overwrite", "overwrite_all"):
        return True
    if mode in ("skip", "skip_all"):
        return False

    try:
        if src_stat is None:
            src_stat = src.stat()
        if target_stat is None:
            target_stat = target.stat()
    except Exception:
        return False

    if mode == "overwrite_older":
        # Джерело новіше за ціль мінімум на 1 секунду (з урахуванням роздільної здатності FAT32/NTFS)
        return src_stat.st_mtime > (target_stat.st_mtime + 1.0)

    if mode == "overwrite_smaller":
        # Цільовий файл менший за вихідний файл
        return target_stat.st_size < src_stat.st_size

    if mode == "overwrite_different":
        # Відрізняється розмір або mtime більше ніж на 1 секунду
        if src_stat.st_size != target_stat.st_size:
            return True
        return abs(src_stat.st_mtime - target_stat.st_mtime) > 1.0

    return False


def get_unique_target_path(target: Path) -> Path:
    """
    Повертає унікальний шлях у тій же папці, якщо target вже існує:
    file (1).ext, file (2).ext тощо (для файлів)
    folder (1), folder (2) тощо (для папок).
    """
    if not target.exists():
        return target

    parent = target.parent
    if target.is_dir() and not is_link_or_junction(target):
        stem = target.name
        suffix = ""
    else:
        stem = target.stem
        suffix = target.suffix

    counter = 1
    while True:
        candidate = parent / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def resolve_copy_target(src: Path, dest_folder: Path) -> Path:
    """
    Повертає цільовий шлях для копіювання.
    Якщо ціль збігається з джерелом (копіювання в те саме місце, same_path),
    створює назву з суфіксом ' - Копія' (або ' - Копія (2)' тощо).
    Для папок розширення не виділяється (наприклад, 'my.project.v1 - Копія').
    Для файлів суфікс додається перед розширенням (наприклад, 'file - Копія.txt').
    """
    target = dest_folder / src.name
    if same_path(src, target):
        if src.is_dir() and not is_link_or_junction(src):
            stem = src.name
            suffix = ""
        else:
            stem = src.stem
            suffix = src.suffix

        candidate = dest_folder / f"{stem} - Копія{suffix}"
        counter = 2
        while candidate.exists():
            candidate = dest_folder / f"{stem} - Копія ({counter}){suffix}"
            counter += 1
        return candidate
    return target


def evaluate_copy_scope_and_conflicts(
    items: List[Path],
    dest_dir: Path,
    cancel_check: Optional[Callable[[], bool]] = None
) -> Optional[Dict[str, Any]]:
    """
    Оцінює скоуп копіювання/переміщення та наявні колізії в цільовому каталозі.
    Повертає словник або None, якщо операцію скасовано через cancel_check.
    """
    total_files = 0
    total_dirs = 0
    total_bytes = 0
    conflict_files = 0
    conflict_bytes = 0
    conflict_older = 0
    conflict_smaller = 0
    conflict_different = 0

    try:
        dest_exists = dest_dir.exists()
    except Exception:
        dest_exists = False

    for src in items:
        if cancel_check and cancel_check():
            return None
        try:
            target = resolve_copy_target(src, dest_dir)
            if is_link_or_junction(src):
                total_files += 1
                if dest_exists:
                    try:
                        if target.exists() or is_link_or_junction(target):
                            conflict_files += 1
                    except Exception:
                        pass
            elif src.is_dir():
                total_dirs += 1
                target_folder = target
                for root, dirs, files in os.walk(src):
                    if cancel_check and cancel_check():
                        return None
                    total_dirs += len(dirs)
                    try:
                        rel_root = Path(root).relative_to(src)
                    except Exception:
                        rel_root = Path(".")

                    for f in files:
                        p = Path(root) / f
                        try:
                            st = p.stat()
                            f_size = st.st_size
                            f_mtime = st.st_mtime
                        except Exception:
                            f_size = 0
                            f_mtime = 0
                        total_files += 1
                        total_bytes += f_size

                        if dest_exists:
                            f_target = target_folder / rel_root / f
                            try:
                                if f_target.exists() and not f_target.is_dir():
                                    conflict_files += 1
                                    t_st = f_target.stat()
                                    conflict_bytes += t_st.st_size
                                    if f_mtime > (t_st.st_mtime + 1.0):
                                        conflict_older += 1
                                    if t_st.st_size < f_size:
                                        conflict_smaller += 1
                                    if t_st.st_size != f_size or abs(f_mtime - t_st.st_mtime) > 1.0:
                                        conflict_different += 1
                            except Exception:
                                pass
            else:
                try:
                    st = src.stat()
                    f_size = st.st_size
                    f_mtime = st.st_mtime
                except Exception:
                    f_size = 0
                    f_mtime = 0
                total_files += 1
                total_bytes += f_size

                if dest_exists:
                    try:
                        if target.exists() and not target.is_dir():
                            conflict_files += 1
                            t_st = target.stat()
                            conflict_bytes += t_st.st_size
                            if f_mtime > (t_st.st_mtime + 1.0):
                                conflict_older += 1
                            if t_st.st_size < f_size:
                                conflict_smaller += 1
                            if t_st.st_size != f_size or abs(f_mtime - t_st.st_mtime) > 1.0:
                                conflict_different += 1
                    except Exception:
                        pass
        except Exception:
            pass

    return {
        "total_files": total_files,
        "total_dirs": total_dirs,
        "total_bytes": total_bytes,
        "conflict_files": conflict_files,
        "conflict_bytes": conflict_bytes,
        "conflict_older": conflict_older,
        "conflict_smaller": conflict_smaller,
        "conflict_different": conflict_different,
        "dest_exists": dest_exists
    }


class FileSystemService:
    """Сервіс операцій з файловою системою."""

    @staticmethod
    def get_available_drives() -> List[str]:
        """
        Список логічних дисків. Використовується лише бітова маска GetLogicalDrives —
        без звернення до самих дисків (порожній картрідер / мережевий диск не блокують UI).
        """
        if sys.platform != "win32":
            return ["/"]
        drives = []
        try:
            bitmask = ctypes.windll.kernel32.GetLogicalDrives()
            for letter in string.ascii_uppercase:
                if bitmask & 1:
                    drives.append(f"{letter}:")
                bitmask >>= 1
        except Exception:
            drives = ["C:"]
        return drives or ["C:"]

    @staticmethod
    def get_disk_free_space(path_str: str) -> str:
        """Інформація про вільне місце (викликати у фоновому потоці)."""
        try:
            usage = shutil.disk_usage(path_str)
            free_gb = usage.free / (1024 ** 3)
            total_gb = usage.total / (1024 ** 3)
            return f"{free_gb:.1f} GB вільно з {total_gb:.1f} GB"
        except Exception:
            return ""

    @staticmethod
    def list_directory(folder_path: Path) -> Tuple[List[FileItem], Optional[str]]:
        """
        Сканує каталог і повертає (список FileItem, повідомлення про помилку).
        Першим іде [..], якщо це не корінь — навіть коли доступ до вмісту заборонено,
        щоб користувач міг повернутися назад.
        """
        items: List[FileItem] = []

        if folder_path.parent != folder_path:
            items.append(FileItem(
                name="..",
                path=folder_path.parent,
                is_dir=True,
                size=0,
                modified=0.0,
                is_up_dir=True
            ))

        if not folder_path.exists():
            return items, f"Каталог не знайдено: {folder_path}"

        dirs: List[FileItem] = []
        files: List[FileItem] = []
        try:
            with os.scandir(folder_path) as entries:
                for entry in entries:
                    try:
                        is_dir = entry.is_dir()  # посилання на папки показуємо як папки
                        st = entry.stat(follow_symlinks=False)
                        item = FileItem(
                            name=entry.name,
                            path=Path(entry.path),
                            is_dir=is_dir,
                            size=0 if is_dir else st.st_size,
                            modified=st.st_mtime
                        )
                        (dirs if is_dir else files).append(item)
                    except OSError:
                        continue
        except PermissionError:
            return items, f"Немає прав доступу: {folder_path}"
        except OSError as e:
            return items, f"Помилка відкриття: {e}"

        dirs.sort(key=lambda x: x.name.lower())
        files.sort(key=lambda x: x.name.lower())
        items.extend(dirs)
        items.extend(files)
        return items, None

    @staticmethod
    def format_size(bytes_count: int) -> str:
        """Зручне форматування розміру."""
        if bytes_count < 1024:
            return f"{bytes_count} B"
        elif bytes_count < 1024 ** 2:
            return f"{bytes_count / 1024:.1f} KB"
        elif bytes_count < 1024 ** 3:
            return f"{bytes_count / 1024 ** 2:.1f} MB"
        return f"{bytes_count / 1024 ** 3:.2f} GB"

    @staticmethod
    def send_to_recycle_bin(paths: List[Path]) -> Optional[str]:
        """
        Переміщує файли/папки в Кошик Windows (SHFileOperationW, без сторонніх пакетів).
        Повертає текст помилки або None.
        Якщо диск не має Кошика (мережа, деякі флешки), Windows покаже попередження
        про безповоротне видалення (FOF_WANTNUKEWARNING).
        """
        if sys.platform != "win32":
            return "Кошик підтримується лише у Windows"
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [
                ("hwnd", wintypes.HWND),
                ("wFunc", wintypes.UINT),
                ("pFrom", ctypes.c_wchar_p),
                ("pTo", ctypes.c_wchar_p),
                ("fFlags", ctypes.c_ushort),
                ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", ctypes.c_wchar_p),
            ]

        FO_DELETE = 0x0003
        FOF_SILENT = 0x0004
        FOF_NOCONFIRMATION = 0x0010
        FOF_ALLOWUNDO = 0x0040
        FOF_NOERRORUI = 0x0400
        FOF_WANTNUKEWARNING = 0x4000

        # Абсолютні шляхи БЕЗ resolve(): для junction видаляється саме посилання, а не ціль
        joined = "\0".join(os.path.abspath(str(p)) for p in paths) + "\0\0"
        buffer = (ctypes.c_wchar * len(joined))(*joined)

        op = SHFILEOPSTRUCTW()
        op.hwnd = None
        op.wFunc = FO_DELETE
        op.pFrom = ctypes.cast(buffer, ctypes.c_wchar_p)
        op.pTo = None
        op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI | FOF_WANTNUKEWARNING

        result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if result != 0:
            return f"Не вдалося перемістити в Кошик (код помилки {result:#x})"
        if op.fAnyOperationsAborted:
            return "Видалення в Кошик перервано"
        return None


def calculate_folder_stats(
    folder_path: Path,
    cancel_check: Optional[Callable[[], bool]] = None,
    on_progress: Optional[Callable[[int, int, int], None]] = None
) -> Tuple[int, int, int]:
    """
    Високопродуктивний ітеративний підрахунок кількості папок, файлів та загального розміру
    через os.scandir (DirEntry) з захистом від зациклення в NTFS junctions та symlinks.
    Повертає (dirs_count, files_count, total_bytes).
    """
    import time
    dirs_count = 0
    files_count = 0
    total_bytes = 0
    last_report = 0.0

    is_junc_fn = getattr(os.path, "isjunction", None)
    if is_junc_fn is None:
        is_junc_fn = is_link_or_junction

    stack = [str(folder_path)]
    while stack:
        if cancel_check and cancel_check():
            break
        curr = stack.pop()
        try:
            with os.scandir(curr) as it:
                for entry in it:
                    if cancel_check and cancel_check():
                        break
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if not is_junc_fn(entry.path):
                                dirs_count += 1
                                stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            files_count += 1
                            total_bytes += entry.stat(follow_symlinks=False).st_size
                    except (OSError, PermissionError):
                        continue

                    if on_progress:
                        now = time.time()
                        if now - last_report > 0.08:
                            last_report = now
                            on_progress(dirs_count, files_count, total_bytes)
        except (OSError, PermissionError):
            continue

    if on_progress:
        on_progress(dirs_count, files_count, total_bytes)

    return dirs_count, files_count, total_bytes


def release_unused_memory():
    """
    Безпечне та ефективне вивільнення пам'яті процесу після завершення важких операцій:
    1. Виконує повний прохід збирача сміття Python (gc.collect(2)).
    2. На Windows викликає _heapmin() через C-Runtime (ucrtbase.dll / msvcrt.dll),
       що повертає незайняті блоки віртуальної пам'яті операційній системі (MEM_DECOMMIT),
       НЕ витісняючи активний робочий набір та графічний інтерфейс програми у pagefile
       (на відміну від EmptyWorkingSet, який вимивав активний код і спричиняв мікрофрізи).
    """
    import gc
    gc.collect(2)
    if sys.platform == "win32":
        try:
            try:
                ctypes.CDLL("ucrtbase.dll")._heapmin()
            except Exception:
                ctypes.cdll.msvcrt._heapmin()
        except Exception:
            pass


# Експорт функцій форматування та пам'яті на рівні модуля для зручного повторного використання
format_size = FileSystemService.format_size
FileSystemService.format_display_path = staticmethod(format_display_path)
FileSystemService.matches_pattern_mask = staticmethod(matches_pattern_mask)
FileSystemService.release_unused_memory = staticmethod(release_unused_memory)
FileSystemService.calculate_folder_stats = staticmethod(calculate_folder_stats)


