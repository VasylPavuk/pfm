import sys
import tkinter as tk
import ctypes

def enable_titlebar_buttons(dialog: tk.Toplevel, maximize: bool = True, minimize: bool = True):
    """
    Гарантовано вмикає системні кнопки розгортання на весь екран (Maximize)
    та згортання (Minimize) у системному заголовку вікна на ОС Windows.
    """
    if sys.platform != "win32":
        return
    try:
        dialog.update()
        hwnd = ctypes.windll.user32.GetParent(dialog.winfo_id())
        if not hwnd:
            hwnd = dialog.winfo_id()
        GWL_STYLE = -16
        WS_MAXIMIZEBOX = 0x00010000
        WS_MINIMIZEBOX = 0x00020000
        SWP_NOSIZE = 0x0001
        SWP_NOMOVE = 0x0002
        SWP_NOZORDER = 0x0004
        SWP_FRAMECHANGED = 0x0020

        style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_STYLE)
        if maximize:
            style |= WS_MAXIMIZEBOX
        if minimize:
            style |= WS_MINIMIZEBOX
        ctypes.windll.user32.SetWindowLongW(hwnd, GWL_STYLE, style)
        ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED)
    except Exception:
        pass

def center_window(dialog: tk.Toplevel, parent: tk.Misc, width: int = None, height: int = None, make_transient: bool = True):
    """
    Центрує діалогове вікно точно над батьківським вікном на будь-якому моніторі.
    Забезпечує коректне відображення в мультимоніторних системах (включно з від'ємними координатами екранів).
    Якщо make_transient=True, вікно закріплюється поверх батьківського і не ховається за ним.
    Якщо вікно resizable, автоматично вмикаються системні кнопки розгортання на весь екран (Maximize/Zoom).
    """
    try:
        # Знаходимо вікно верхнього рівня (Toplevel / Tk) для батьківського віджета
        top_parent = parent.winfo_toplevel() if hasattr(parent, "winfo_toplevel") else parent
        top_parent.update_idletasks()

        if make_transient:
            try:
                dialog.transient(top_parent)
            except Exception:
                pass

        if width is None:
            dialog.update_idletasks()
            width = dialog.winfo_width()
            if width <= 1:
                width = dialog.winfo_reqwidth()
        if height is None:
            dialog.update_idletasks()
            height = dialog.winfo_height()
            if height <= 1:
                height = dialog.winfo_reqheight()

        pw = top_parent.winfo_width()
        ph = top_parent.winfo_height()
        px = top_parent.winfo_rootx()
        py = top_parent.winfo_rooty()

        if pw <= 1:
            pw = top_parent.winfo_reqwidth()
        if ph <= 1:
            ph = top_parent.winfo_reqheight()

        # Центруємо точно по середині батьківського вікна на поточному моніторі
        x = px + (pw - width) // 2
        y = py + (ph - height) // 2

        # Застосовуємо розраховану геометрію.
        # ВАЖЛИВО: ЖОДНИХ max(10, x) чи max(10, y), оскільки в мультимоніторних конфігураціях
        # монітори ліворуч або вище основного мають ВІД'ЄМНІ системні координати (наприклад, x = -1920..0).
        dialog.geometry(f"{width}x{height}+{x}+{y}")
    except Exception:
        if width and height:
            dialog.geometry(f"{width}x{height}")

    # Вмикаємо системні кнопки Maximize/Minimize у заголовку для вікон із підтримкою resizable
    try:
        if getattr(dialog, "resizable", None) and dialog.resizable() != (False, False):
            enable_titlebar_buttons(dialog, maximize=True, minimize=True)
    except Exception:
        pass

    try:
        dialog.lift()
        dialog.focus_set()
    except Exception:
        pass
