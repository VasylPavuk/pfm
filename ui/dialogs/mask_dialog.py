"""
Діалог виділення або зняття виділення за маскою (+ / -).
Розташування елементів виключно за допомогою методу grid.
"""
import tkinter as tk
from typing import Dict, Any, Callable

from ui.dialogs.window_utils import center_window

class MaskSelectDialog(tk.Toplevel):
    """Міні-діалог введення маски для виділення файлів з центруванням над вікном."""

    def __init__(self, parent, is_select: bool, theme: Dict[str, Any], on_confirm: Callable[[str], None]):
        super().__init__(parent)
        self.parent = parent
        self.is_select = is_select
        self.theme = theme
        self.on_confirm = on_confirm

        action_name = "Виділити за маскою (+)" if is_select else "Зняти виділення (-)"
        self.title(action_name)
        self.resizable(False, False)
        self.configure(bg=theme["bg"])

        self.transient(parent)
        self.grab_set()

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_ui()
        center_window(self, parent, width=440, height=215)

        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Return>", lambda e: self._apply())
        self.entry.focus_set()

    def _build_ui(self):
        t = self.theme
        frame = tk.Frame(self, bg=t["panel_bg"], padx=18, pady=16, relief="groove", borderwidth=1)
        frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        frame.grid_columnconfigure(0, weight=1)

        title_text = "✨ Введіть маску для виділення файлів/папок:" if self.is_select else "❌ Введіть маску для зняття виділення:"
        lbl = tk.Label(
            frame,
            text=title_text,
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
        self.entry.grid(row=1, column=0, sticky="ew", pady=(0, 10), ipady=3)
        self.entry.insert(0, "*.*")
        self.entry.select_range(0, tk.END)
        self.entry.focus_set()

        # Прапорець для включення каталогів/папок
        self.var_include_dirs = tk.BooleanVar(value=True)
        self.chk_dirs = tk.Checkbutton(
            frame,
            text="📁 Включати каталоги (папки)",
            variable=self.var_include_dirs,
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            selectcolor=t["bg"],
            activebackground=t["panel_bg"],
            activeforeground=t["panel_fg"],
            font=(t["font_family"], t["font_size"]),
            cursor="hand2"
        )
        self.chk_dirs.grid(row=2, column=0, sticky="w", pady=(0, 14))

        btn_box = tk.Frame(frame, bg=t["panel_bg"])
        btn_box.grid(row=3, column=0, sticky="e")

        btn_ok = tk.Button(
            btn_box,
            text="Застосувати (↵)",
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
        mask = self.entry.get().strip()
        if not mask:
            mask = "*.*"
        include_dirs = self.var_include_dirs.get()
        try:
            self.on_confirm(mask, include_dirs)
        except TypeError:
            self.on_confirm(mask)
        self.destroy()
