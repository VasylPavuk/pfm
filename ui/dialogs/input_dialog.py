"""
Діалог введення тексту (F7 Нова папка, Перейменування тощо).
Розташування елементів виключно за допомогою методу grid.
"""
import tkinter as tk
from typing import Dict, Any, Callable, Optional

from ui.dialogs.window_utils import center_window

class InputDialog(tk.Toplevel):
    """Універсальне модальне вікно введення рядка з центруванням над батьківським вікном."""

    def __init__(
        self,
        parent,
        title: str,
        prompt: str,
        initial_value: str,
        theme: Dict[str, Any],
        on_confirm: Callable[[str], None]
    ):
        super().__init__(parent)
        self.parent = parent
        self.title(title)
        self.prompt = prompt
        self.theme = theme
        self.on_confirm = on_confirm
        self.resizable(False, False)
        self.configure(bg=theme["bg"])

        self.transient(parent)
        self.grab_set()

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_ui(initial_value)
        center_window(self, parent, width=450, height=175)

        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Return>", lambda e: self._apply())
        self.entry.focus_set()

    def _build_ui(self, initial_value: str):
        t = self.theme
        frame = tk.Frame(self, bg=t["panel_bg"], padx=18, pady=16, relief="groove", borderwidth=1)
        frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        frame.grid_columnconfigure(0, weight=1)

        lbl = tk.Label(
            frame,
            text=self.prompt,
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            font=(t["font_family"], t["font_size"], "bold"),
            anchor="w"
        )
        lbl.grid(row=0, column=0, sticky="w", pady=(0, 8))

        self.entry = tk.Entry(
            frame,
            font=(t["font_family"], t["font_size"] + 1),
            bg=t["bg"],
            fg=t["fg"],
            insertbackground=t["fg"],
            relief="solid",
            borderwidth=1
        )
        self.entry.grid(row=1, column=0, sticky="ew", pady=(0, 14), ipady=3)
        self.entry.insert(0, initial_value)
        self.entry.select_range(0, tk.END)

        btn_box = tk.Frame(frame, bg=t["panel_bg"])
        btn_box.grid(row=2, column=0, sticky="e")

        btn_ok = tk.Button(
            btn_box,
            text="Гаразд (↵)",
            bg=t["select_bg"],
            fg=t["select_fg"],
            font=(t["font_family"], t["font_size"], "bold"),
            command=self._apply,
            padx=14,
            pady=3,
            relief="raised",
            cursor="hand2"
        )
        btn_ok.grid(row=0, column=0, padx=4)

        btn_cancel = tk.Button(
            btn_box,
            text="Скасувати (Esc)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"]),
            command=self.destroy,
            padx=12,
            pady=3,
            relief="groove",
            cursor="hand2"
        )
        btn_cancel.grid(row=0, column=1)

    def _apply(self):
        val = self.entry.get().strip()
        if val:
            self.on_confirm(val)
        self.destroy()
