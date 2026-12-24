"""
F4: Текстовий редактор файлів.
Розташування елементів виключно за допомогою методу grid.
"""
import tkinter as tk
from tkinter import messagebox
from pathlib import Path
from typing import Dict, Any, Callable, Optional

from core.text_codec import (
    is_binary,
    decode_text,
    detect_newline,
    normalize_newlines,
    ENCODING_NAMES,
    NEWLINE_NAMES,
)
from ui.dialogs.window_utils import center_window

class FileEditorDialog(tk.Toplevel):
    """Вікно редагування текстового файлу."""

    def __init__(self, parent, file_path: Path, theme: Dict[str, Any], on_saved: Optional[Callable] = None):
        super().__init__(parent)
        self.parent = parent
        self.file_path = file_path
        self.theme = theme
        self.on_saved = on_saved
        self.detected_encoding = "utf-8"
        self.detected_newline = "\r\n"
        self.initial_content = ""

        self.title(f"F4 Редагування: {file_path.name}")
        self.minsize(600, 400)
        self.configure(bg=theme["bg"])

        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_ui()
        self._load_file()
        center_window(self, parent, width=900, height=600)

        self.bind("<Control-s>", lambda e: self.save_file())
        self.bind("<Escape>", lambda e: self._on_close())
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.focus_set()

    def _build_ui(self):
        t = self.theme

        # Рядок 0: Панель дій
        top_bar = tk.Frame(self, bg=t["header_bg"], padx=8, pady=4)
        top_bar.grid(row=0, column=0, sticky="ew")
        top_bar.grid_columnconfigure(1, weight=1)

        self.lbl_title = tk.Label(
            top_bar,
            text=f"Файл: {self.file_path.name}",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=(t["font_family"], t["font_size"], "bold")
        )
        self.lbl_title.grid(row=0, column=0, sticky="w")

        btn_box = tk.Frame(top_bar, bg=t["header_bg"])
        btn_box.grid(row=0, column=2, sticky="e")

        btn_save = tk.Button(
            btn_box,
            text="💾 Зберегти (Ctrl+S)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"] - 1),
            command=self.save_file,
            relief="groove",
            padx=8
        )
        btn_save.grid(row=0, column=0, padx=4)

        btn_cancel = tk.Button(
            btn_box,
            text="✕ Закрити (Esc)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"] - 1),
            command=self._on_close,
            relief="groove",
            padx=8
        )
        btn_cancel.grid(row=0, column=1)

        # Рядок 1: Текстове поле зі скролбаром
        content_frame = tk.Frame(self, bg=t["panel_bg"])
        content_frame.grid(row=1, column=0, sticky="nsew", padx=4, pady=4)
        content_frame.grid_rowconfigure(0, weight=1)
        content_frame.grid_columnconfigure(0, weight=1)

        self.text_editor = tk.Text(
            content_frame,
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            insertbackground=t["panel_fg"],
            font=("Consolas", 11),
            wrap="none",
            undo=True,
            borderwidth=0
        )
        self.text_editor.grid(row=0, column=0, sticky="nsew")

        scroll_y = tk.Scrollbar(content_frame, orient="vertical", command=self.text_editor.yview)
        scroll_y.grid(row=0, column=1, sticky="ns")

        scroll_x = tk.Scrollbar(content_frame, orient="horizontal", command=self.text_editor.xview)
        scroll_x.grid(row=1, column=0, sticky="ew")

        self.text_editor.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        # Рядок 2: Статус-бар
        self.status_bar = tk.Label(
            self,
            text="Готово до редагування",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"] - 1),
            anchor="w",
            padx=8,
            pady=2
        )
        self.status_bar.grid(row=2, column=0, sticky="ew")

    def _load_file(self):
        try:
            with open(self.file_path, "rb") as f:
                raw_bytes = f.read()

            if is_binary(raw_bytes):
                if not messagebox.askyesno(
                    "Увага: бінарний файл",
                    f"Файл «{self.file_path.name}» схожий на бінарний. Відкриття в текстовому редакторі може пошкодити файл при збереженні.\n\nПродовжити?",
                    parent=self
                ):
                    self.destroy()
                    return

            text, enc = decode_text(raw_bytes, allow_replace=False)
            nl = detect_newline(text)
            self.detected_encoding = enc
            self.detected_newline = nl

            norm_text = normalize_newlines(text)
            self.text_editor.delete("1.0", tk.END)
            self.text_editor.insert("1.0", norm_text)
            self.initial_content = self.text_editor.get("1.0", "end - 1c")

            enc_name = ENCODING_NAMES.get(enc, enc.upper())
            nl_name = NEWLINE_NAMES.get(nl, "CRLF")
            self.lbl_title.configure(text=f"Файл: {self.file_path.name} | {enc_name} | {nl_name}")
            self.status_bar.configure(text=f"Завантажено: {len(norm_text)} символів")
        except Exception as e:
            self.status_bar.configure(text=f"Помилка відкриття: {e}")
            messagebox.showerror("Помилка читання", str(e), parent=self)

    def save_file(self) -> bool:
        try:
            content = self.text_editor.get("1.0", "end - 1c")
            # Відновлюємо оригінальні закінчення рядків перед збереженням
            if self.detected_newline != "\n":
                content = content.replace("\n", self.detected_newline)

            raw_bytes = content.encode(self.detected_encoding, errors="replace")
            with open(self.file_path, "wb") as f:
                f.write(raw_bytes)

            self.initial_content = self.text_editor.get("1.0", "end - 1c")
            self.status_bar.configure(text=f"Файл успішно збережено ({len(raw_bytes):,} байт)")
            if self.on_saved:
                self.on_saved()
            return True
        except Exception as e:
            messagebox.showerror("Помилка", f"Не вдалося зберегти файл: {e}", parent=self)
            return False

    def _on_close(self):
        current_content = self.text_editor.get("1.0", "end - 1c")
        if current_content != self.initial_content:
            res = messagebox.askyesnocancel("Незбережені зміни", "Зберегти зміни перед закриттям?", parent=self)
            if res is True:
                if self.save_file():
                    self.destroy()
            elif res is False:
                self.destroy()
            # res is None (Cancel) -> нічого не робимо
            return
        self.destroy()
