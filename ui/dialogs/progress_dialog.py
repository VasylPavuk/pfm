"""
Діалог відображення прогресу фонових операцій (копіювання, переміщення, видалення).
Розташування елементів виключно за допомогою методу grid.
"""
import threading
import tkinter as tk
from tkinter import ttk
from typing import Dict, Any

from ui.dialogs.window_utils import center_window

class ProgressDialog(tk.Toplevel):
    """Вікно прогресу виконання операції."""

    def __init__(self, parent, title: str, cancel_event: threading.Event, theme: Dict[str, Any]):
        super().__init__(parent)
        self.parent = parent
        self.cancel_event = cancel_event
        self.theme = theme
        self.title(title)
        self.resizable(False, False)
        self.configure(bg=theme["bg"])

        self.transient(parent)
        self.grab_set()

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_ui()
        center_window(self, parent, width=540, height=230)

        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

    def _build_ui(self):
        t = self.theme
        font_family = t.get("font_family", "Segoe UI")
        font_size = t.get("font_size", 10)
        font_bold = (font_family, font_size, "bold")
        font_main = (font_family, font_size)
        font_small = (font_family, font_size - 1)

        frame = tk.Frame(self, bg=t["panel_bg"], padx=18, pady=14, relief="groove", borderwidth=1)
        frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        frame.grid_columnconfigure(0, weight=1)

        # 1. Верхній блок: Прогрес поточного файлу
        file_header = tk.Frame(frame, bg=t["panel_bg"])
        file_header.grid(row=0, column=0, sticky="ew", pady=(0, 2))
        file_header.grid_columnconfigure(0, weight=1)

        self.lbl_file = tk.Label(
            file_header,
            text="📄 Файл: ініціалізація...",
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            font=font_bold,
            anchor="w"
        )
        self.lbl_file.grid(row=0, column=0, sticky="ew")

        self.lbl_file_pct = tk.Label(
            file_header,
            text="0%",
            bg=t["panel_bg"],
            fg=t.get("active_panel_border", t.get("fkey_fg", "#00FFFF")),
            font=font_bold,
            anchor="e"
        )
        self.lbl_file_pct.grid(row=0, column=1, sticky="e", padx=(6, 0))

        self.prog_file = ttk.Progressbar(frame, orient="horizontal", mode="determinate")
        self.prog_file.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        # 2. Нижній блок: Загальний прогрес операції
        total_header = tk.Frame(frame, bg=t["panel_bg"])
        total_header.grid(row=2, column=0, sticky="ew", pady=(0, 2))
        total_header.grid_columnconfigure(0, weight=1)

        self.lbl_total = tk.Label(
            total_header,
            text="📊 Загальний прогрес...",
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            font=font_main,
            anchor="w"
        )
        self.lbl_total.grid(row=0, column=0, sticky="ew")

        self.lbl_total_pct = tk.Label(
            total_header,
            text="0%",
            bg=t["panel_bg"],
            fg=t.get("active_panel_border", t.get("fkey_fg", "#00FFFF")),
            font=font_bold,
            anchor="e"
        )
        self.lbl_total_pct.grid(row=0, column=1, sticky="e", padx=(6, 0))

        self.prog_total = ttk.Progressbar(frame, orient="horizontal", mode="determinate")
        self.prog_total.grid(row=3, column=0, sticky="ew", pady=(0, 14))

        # Зворотна сумісність для існуючих викликів
        self.lbl_status = self.lbl_file
        self.prog_bar = self.prog_total

        # 3. Кнопка скасування
        btn_box = tk.Frame(frame, bg=t["panel_bg"])
        btn_box.grid(row=4, column=0, sticky="e")

        self.btn_cancel = tk.Button(
            btn_box,
            text="Скасувати операцію (Esc)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=font_small,
            command=self._on_cancel,
            relief="groove",
            padx=14,
            pady=3,
            cursor="hand2"
        )
        self.btn_cancel.grid(row=0, column=0)
        self.bind("<Escape>", lambda e: self._on_cancel())

    def update_progress(
        self,
        message: str,
        fraction: float,
        file_fraction: Any = None,
        file_message: Any = None
    ):
        """Оновлення прогресу для верхнього (поточний файл) та нижнього (загальний) індикаторів."""
        tot_val = max(0.0, min(1.0, float(fraction)))
        tot_pct = int(round(tot_val * 100))
        self.prog_total["value"] = tot_pct
        self.lbl_total.configure(text=f"📊 {message}")
        self.lbl_total_pct.configure(text=f"{tot_pct}%")

        if file_fraction is not None:
            f_val = max(0.0, min(1.0, float(file_fraction)))
        else:
            f_val = tot_val

        f_pct = int(round(f_val * 100))
        self.prog_file["value"] = f_pct
        self.lbl_file_pct.configure(text=f"{f_pct}%")

        f_text = file_message if file_message is not None else message
        self.lbl_file.configure(text=f"📄 {f_text}")

    def _on_cancel(self):
        self.cancel_event.set()
        self.lbl_file.configure(text="Переривання операції...")
        self.lbl_total.configure(text="Скасування за запитом користувача...")
        try:
            self.btn_cancel.configure(state="disabled", text="Переривання...")
        except Exception:
            pass
