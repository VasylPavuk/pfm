"""
Потокобезпечна передача викликів із фонових потоків у головний потік Tkinter.

Tkinter не є потокобезпечним: фонові потоки НІКОЛИ не повинні звертатися
до віджетів напряму. Замість цього вони викликають post(fn), а головний
потік періодично виконує накопичені виклики.
"""
import queue
import traceback
import tkinter as tk
from typing import Callable, Optional

_queue: "queue.Queue[Callable[[], None]]" = queue.Queue()
_root: Optional[tk.Misc] = None

# Обмеження кількості викликів за один «тік», щоб не блокувати інтерфейс
_MAX_CALLS_PER_TICK = 500


def post(fn: Callable[[], None]) -> None:
    """Поставити виклик у чергу. Безпечно з будь-якого потоку."""
    _queue.put(fn)


def install(root: tk.Misc, interval_ms: int = 30) -> None:
    """Запустити обробку черги в головному циклі вказаного вікна."""
    global _root
    if _root is root:
        return
    if _root is not None:
        try:
            if _root.winfo_exists():
                return
        except Exception:
            pass
    _root = root

    def pump():
        processed = 0
        try:
            while processed < _MAX_CALLS_PER_TICK:
                fn = _queue.get_nowait()
                processed += 1
                try:
                    fn()
                except tk.TclError:
                    # Віджет уже знищено (наприклад, діалог закрили) — ігноруємо
                    pass
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        try:
            root.after(interval_ms, pump)
        except tk.TclError:
            pass  # головне вікно знищено

    root.after(interval_ms, pump)
