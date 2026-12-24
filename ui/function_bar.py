"""
Рядок 3: Нижня панель функціональних клавіш F1–F12.
Контрастні номери клавіш, дублювання гарячих клавіш з можливістю кліку.
Розташування виключно за допомогою методу grid.
"""
import tkinter as tk
from typing import Dict, Any, Callable

F_KEYS = [
    ("1", "Довідка", "F1"),
    ("2", "Оновити", "F2"),
    ("3", "Перегляд", "F3"),
    ("4", "Редагувати", "F4"),
    ("5", "Копіювати", "F5"),
    ("6", "Перемістити", "F6"),
    ("7", "Створити", "F7"),
    ("8", "Видалити", "F8"),
    ("9", "Пошук", "Alt+F7"),
    ("10", "Вихід", "F10"),
    ("11", "Консоль", "F11"),
    ("12", "Утиліти", "F12"),
]

class FunctionBar(tk.Frame):
    """Нижня панель функціональних клавіш F1..F12."""

    def __init__(self, parent, theme: Dict[str, Any], actions: Dict[str, Callable]):
        super().__init__(parent, bg=theme["fbar_bg"], padx=2, pady=2)
        self.theme = theme
        self.actions = actions
        self._button_items = []

        self.grid_rowconfigure(0, weight=1)
        for c in range(12):
            self.grid_columnconfigure(c, weight=1)

        self._build_ui()

    def _build_ui(self):
        t = self.theme
        self._button_items.clear()
        for idx, (num, label, hotkey) in enumerate(F_KEYS):
            # Контейнер кнопки з двох частин: номер + підпис
            btn_frame = tk.Frame(self, bg=t["ftext_bg"], relief="raised", borderwidth=1, cursor="hand2")
            btn_frame.grid(row=0, column=idx, sticky="nsew", padx=1, pady=1)
            btn_frame.grid_rowconfigure(0, weight=1)
            btn_frame.grid_columnconfigure(1, weight=1)

            # Номер клавіші (наприклад, 1, 2, ... 12)
            lbl_num = tk.Label(
                btn_frame,
                text=num,
                bg=t["fkey_bg"],
                fg=t["fkey_fg"],
                font=(t["font_family"], t["font_size"] - 1, "bold"),
                padx=4
            )
            lbl_num.grid(row=0, column=0, sticky="ns")

            # Підпис дії
            lbl_text = tk.Label(
                btn_frame,
                text=label,
                bg=t["ftext_bg"],
                fg=t["ftext_fg"],
                font=(t["font_family"], t["font_size"] - 1),
                padx=2
            )
            lbl_text.grid(row=0, column=1, sticky="nsew")

            self._button_items.append((btn_frame, lbl_num, lbl_text))

            # Прив'язка кліку
            cmd = self.actions.get(f"F{num}")
            if cmd:
                for widget in (btn_frame, lbl_num, lbl_text):
                    widget.bind("<Button-1>", lambda e, c=cmd: c())

    def update_theme(self, theme: Dict[str, Any]):
        """Оновлення кольорів кнопок на місці без перестворення віджетів."""
        self.theme = theme
        self.configure(bg=theme["fbar_bg"])
        t = theme
        for btn_frame, lbl_num, lbl_text in self._button_items:
            btn_frame.configure(bg=t["ftext_bg"])
            lbl_num.configure(
                bg=t["fkey_bg"],
                fg=t["fkey_fg"],
                font=(t["font_family"], t["font_size"] - 1, "bold")
            )
            lbl_text.configure(
                bg=t["ftext_bg"],
                fg=t["ftext_fg"],
                font=(t["font_family"], t["font_size"] - 1)
            )
