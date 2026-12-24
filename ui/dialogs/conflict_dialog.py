"""
Діалог вирішення колізій імен файлів (файл уже існує).
Підтримує варіанти: Замінити, Замінити всі, Пропустити, Пропустити всі, Скасувати.
Розташування елементів виключно за допомогою методу grid.
"""
import tkinter as tk
from pathlib import Path
from datetime import datetime
from typing import Dict, Any

from services.fs_service import FileSystemService
from ui.dialogs.window_utils import center_window

class ConflictDialog(tk.Toplevel):
    """
    Модальний діалог вирішення конфлікту імен файлів при копіюванні/переміщенні.
    Центрується над батьківським вікном та містить порівняльні картки файлів.
    """

    def __init__(
        self,
        parent,
        src_path: Path,
        dest_path: Path,
        theme: Dict[str, Any]
    ):
        super().__init__(parent)
        self.parent = parent
        self.src_path = src_path
        self.dest_path = dest_path
        self.theme = theme
        self.result = "skip"

        self.title("Увага: конфлікт імен файлів")
        self.minsize(580, 360)
        self.configure(bg=theme["bg"])

        self.transient(parent)
        self.grab_set()

        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_ui()

        # Центрування над головним вікном
        center_window(self, parent, width=620, height=370)

        self.bind("<Escape>", lambda e: self._choose("cancel"))
        self.protocol("WM_DELETE_WINDOW", lambda: self._choose("cancel"))

    def _get_file_info(self, path: Path):
        try:
            st = path.stat()
            size_str = FileSystemService.format_size(st.st_size)
            date_str = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            return st.st_size, size_str, st.st_mtime, date_str
        except Exception:
            return 0, "Недоступно", 0, "Недоступно"

    def _build_ui(self):
        t = self.theme

        # --- Рядок 0: Шапка попередження ---
        header_frame = tk.Frame(self, bg=t["header_bg"], padx=14, pady=10)
        header_frame.grid(row=0, column=0, sticky="ew")
        header_frame.grid_columnconfigure(1, weight=1)

        lbl_icon = tk.Label(
            header_frame,
            text="⚠️",
            bg=t["header_bg"],
            font=(t["font_family"], t["font_size"] + 6)
        )
        lbl_icon.grid(row=0, column=0, rowspan=2, padx=(0, 10))

        lbl_header = tk.Label(
            header_frame,
            text=f"Файл «{self.dest_path.name}» уже існує!",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=(t["font_family"], t["font_size"] + 2, "bold"),
            anchor="w"
        )
        lbl_header.grid(row=0, column=1, sticky="w")

        lbl_sub = tk.Label(
            header_frame,
            text="Оберіть дію для вирішення колізії:",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=(t["font_family"], t["font_size"] - 1),
            anchor="w"
        )
        lbl_sub.grid(row=1, column=1, sticky="w")

        # --- Рядок 1: Порівняльні картки файлів ---
        body = tk.Frame(self, bg=t["panel_bg"], padx=14, pady=10, relief="groove", borderwidth=1)
        body.grid(row=1, column=0, sticky="nsew", padx=10, pady=8)
        body.grid_columnconfigure(0, weight=1)

        src_sz, src_sz_str, src_mtime, src_dt_str = self._get_file_info(self.src_path)
        dst_sz, dst_sz_str, dst_mtime, dst_dt_str = self._get_file_info(self.dest_path)

        # Картка 1: Новий файл (Джерело)
        card_src = tk.Frame(body, bg=t["bg"], padx=10, pady=8, relief="solid", borderwidth=1)
        card_src.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        card_src.grid_columnconfigure(1, weight=1)

        tk.Label(
            card_src,
            text="📥 Новий файл (джерело):",
            bg=t["bg"],
            fg=t.get("marked_fg", t["fg"]),
            font=(t["font_family"], t["font_size"], "bold"),
            anchor="w"
        ).grid(row=0, column=0, sticky="w")

        src_badge = " [Новіший]" if src_mtime > dst_mtime else (" [Старіший]" if src_mtime < dst_mtime else "")
        tk.Label(
            card_src,
            text=f"Розмір: {src_sz_str} ({src_sz:,} Б)  |  Змінено: {src_dt_str}{src_badge}",
            bg=t["bg"],
            fg=t["fg"],
            font=(t["font_family"], t["font_size"] - 1),
            anchor="w"
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

        # Картка 2: Існуючий файл (Ціль)
        card_dst = tk.Frame(body, bg=t["bg"], padx=10, pady=8, relief="solid", borderwidth=1)
        card_dst.grid(row=1, column=0, sticky="ew")
        card_dst.grid_columnconfigure(1, weight=1)

        tk.Label(
            card_dst,
            text="💾 Існуючий файл (ціль):",
            bg=t["bg"],
            fg=t.get("terminal_error", t["fg"]),
            font=(t["font_family"], t["font_size"], "bold"),
            anchor="w"
        ).grid(row=0, column=0, sticky="w")

        dst_badge = " [Новіший]" if dst_mtime > src_mtime else (" [Старіший]" if dst_mtime < src_mtime else "")
        tk.Label(
            card_dst,
            text=f"Розмір: {dst_sz_str} ({dst_sz:,} Б)  |  Змінено: {dst_dt_str}{dst_badge}",
            bg=t["bg"],
            fg=t["fg"],
            font=(t["font_family"], t["font_size"] - 1),
            anchor="w"
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

        # --- Рядок 2: Кнопки вибору (Action Buttons) ---
        btn_bar = tk.Frame(self, bg=t["toolbar_bg"], padx=10, pady=10)
        btn_bar.grid(row=2, column=0, sticky="ew")
        for col_idx in range(4):
            btn_bar.grid_columnconfigure(col_idx, weight=1)

        def make_btn(text, action_val, row, col, columnspan=1, is_primary=False):
            bg_col = t["select_bg"] if is_primary else t["toolbar_btn_bg"]
            fg_col = t["select_fg"] if is_primary else t["toolbar_fg"]
            b = tk.Button(
                btn_bar,
                text=text,
                bg=bg_col,
                fg=fg_col,
                font=(t["font_family"], t["font_size"] - 1, "bold" if is_primary else "normal"),
                command=lambda: self._choose(action_val),
                relief="raised" if is_primary else "groove",
                padx=4,
                pady=4,
                cursor="hand2"
            )
            b.grid(row=row, column=col, columnspan=columnspan, padx=3, pady=3, sticky="ew")
            return b

        make_btn("Замінити", "overwrite", row=0, col=0, is_primary=True)
        make_btn("Замінити всі", "overwrite_all", row=0, col=1)
        make_btn("Тільки старіші", "overwrite_older", row=0, col=2)
        make_btn("Зберегти обидва", "rename_new", row=0, col=3)

        make_btn("Пропустити", "skip", row=1, col=0)
        make_btn("Пропустити всі", "skip_all", row=1, col=1)
        make_btn("Скасувати (Esc)", "cancel", row=1, col=2, columnspan=2)

    def _choose(self, choice: str):
        self.result = choice
        self.destroy()
