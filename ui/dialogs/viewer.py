"""
F3: Розумний переглядач файлів (Text + Hex Viewer).
Використовує виключно grid для розташування віджетів.
"""
import sys
import gc
import tkinter as tk
from tkinter import ttk
from pathlib import Path
from typing import Dict, Any

from core.text_codec import is_binary, decode_text, ENCODING_NAMES
from ui.dialogs.window_utils import center_window
from services.fs_service import release_unused_memory

class FileViewerDialog(tk.Toplevel):
    """Вікно перегляду файлу з підтримкою текстового та HEX режимів."""

    def __init__(self, parent, file_path: Path, theme: Dict[str, Any]):
        super().__init__(parent)
        self.parent = parent
        self.file_path = file_path
        self.theme = theme
        self.title(f"F3 Перегляд: {file_path.name}")
        self.minsize(600, 400)
        self.configure(bg=theme["bg"])

        # Налаштування grid для кореневого вікна діалогу
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._check_file_type()
        self._build_ui()
        self._load_content()
        center_window(self, parent, width=900, height=600)

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Escape>", lambda e: self._on_close())
        self.bind("<F10>", lambda e: self._on_close())
        self.focus_set()

    def _check_file_type(self):
        try:
            with open(self.file_path, "rb") as f:
                header = f.read(8192)
            self.is_binary = is_binary(header)
        except Exception:
            self.is_binary = False

    def _build_ui(self):
        t = self.theme

        # Рядок 0: Інформаційна панель
        info_frame = tk.Frame(self, bg=t["header_bg"], padx=8, pady=4)
        info_frame.grid(row=0, column=0, sticky="ew")
        info_frame.grid_columnconfigure(1, weight=1)

        mode_str = "HEX Режим (Бінарний файл)" if self.is_binary else "Текстовий Режим"
        size_str = f"{self.file_path.stat().st_size:,} байт" if self.file_path.exists() else ""
        self.lbl_info = tk.Label(
            info_frame,
            text=f"Файл: {self.file_path.name} | Розмір: {size_str} | Режим: {mode_str}",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=(t["font_family"], t["font_size"], "bold"),
            anchor="w"
        )
        self.lbl_info.grid(row=0, column=0, sticky="w")

        btn_close = tk.Button(
            info_frame,
            text="✕ Закрити (Esc)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"] - 1),
            command=self.destroy,
            relief="groove"
        )
        btn_close.grid(row=0, column=2, sticky="e")

        # Рядок 1: Текстова область зі скролбаром
        content_frame = tk.Frame(self, bg=t["panel_bg"])
        content_frame.grid(row=1, column=0, sticky="nsew", padx=4, pady=4)
        content_frame.grid_rowconfigure(0, weight=1)
        content_frame.grid_columnconfigure(0, weight=1)

        self.text_area = tk.Text(
            content_frame,
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            insertbackground=t["panel_fg"],
            font=("Consolas", 10),
            wrap="none",
            borderwidth=0
        )
        self.text_area.grid(row=0, column=0, sticky="nsew")

        scroll_y = tk.Scrollbar(content_frame, orient="vertical", command=self.text_area.yview)
        scroll_y.grid(row=0, column=1, sticky="ns")

        scroll_x = tk.Scrollbar(content_frame, orient="horizontal", command=self.text_area.xview)
        scroll_x.grid(row=1, column=0, sticky="ew")

        self.text_area.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

    def _load_content(self):
        self.text_area.delete("1.0", tk.END)
        try:
            if self.is_binary:
                # Відображення Hex Viewer (перші 64 КБ для швидкодії)
                with open(self.file_path, "rb") as f:
                    data = f.read(65536)
                lines = []
                for offset in range(0, len(data), 16):
                    chunk = data[offset:offset+16]
                    hex_str = " ".join(f"{b:02X}" for b in chunk)
                    ascii_str = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)
                    lines.append(f"{offset:08X}  {hex_str:<48}  |{ascii_str}|")
                self.text_area.insert("1.0", "\n".join(lines))
                if self.file_path.stat().st_size > 65536:
                    self.text_area.insert(tk.END, "\n\n... [Показано перші 64 КБ файлу] ...")
            else:
                with open(self.file_path, "rb") as f:
                    raw_data = f.read(500000)  # перші 500 КБ для швидкого відкриття
                content, enc = decode_text(raw_data, allow_replace=True)
                self.text_area.insert("1.0", content)
                if self.file_path.stat().st_size > 500000:
                    self.text_area.insert(tk.END, "\n\n... [Показано перші 500 КБ файлу] ...")

                enc_name = ENCODING_NAMES.get(enc, enc.upper())
                size_str = f"{self.file_path.stat().st_size:,} байт"
                self.lbl_info.configure(
                    text=f"Файл: {self.file_path.name} | Розмір: {size_str} | {enc_name}"
                )
        except Exception as e:
            self.text_area.insert("1.0", f"Помилка читання файлу: {e}")

        self.text_area.configure(state="disabled")
 
    def _cleanup_memory(self):
        """Очищення вмісту віджетів та повернення пам'яті операційній системі."""
        try:
            self.text_area.configure(state="normal")
            self.text_area.delete("1.0", tk.END)
        except Exception:
            pass
        release_unused_memory()

    def _on_close(self):
        self._cleanup_memory()
        self.destroy()
