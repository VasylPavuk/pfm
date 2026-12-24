"""
Ctrl+Q: Діалог статистики папки (кількість підпапок, файлів та загальний розмір).
Асинхронний підрахунок у фоновому потоці з живим оновленням лічильників.
Розташування елементів виключно за допомогою методу grid.
"""
import os
import sys
import gc
import threading
import tkinter as tk
from tkinter import ttk
from pathlib import Path
from typing import Dict, Any, Optional
from services.fs_service import FileSystemService
from ui.dialogs.window_utils import center_window
from core import ui_dispatch
from services.fs_service import release_unused_memory, calculate_folder_stats, FileSystemService

class FolderStatsDialog(tk.Toplevel):
    """Діалогове вікно підрахунку статистики папки (Ctrl+Q)."""

    def __init__(self, parent, folder_path: Path, theme: Dict[str, Any], poll_interval_ms: Optional[int] = None):
        super().__init__(parent)
        self.parent = parent
        self.folder_path = folder_path
        self.theme = theme

        if poll_interval_ms is None:
            try:
                from config import ConfigManager
                poll_interval_ms = ConfigManager().get("scan_poll_interval_ms", 1000)
            except Exception:
                poll_interval_ms = 1000
        self.poll_interval_ms = max(50, int(poll_interval_ms))

        self.title("Ctrl+Q: Статистика папки")
        self.resizable(False, False)
        self.configure(bg=theme["bg"])

        self.transient(parent)
        self.grab_set()

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.total_dirs = 0
        self.total_files = 0
        self.total_bytes = 0
        self.cancel_event = threading.Event()
        self.is_scanning = True
        self.is_closed = False

        # Атомарні лічильники для опитування GUI (Pull-модель через after)
        self.live_dirs = 0
        self.live_files = 0
        self.live_size = 0
        self._poll_after_id: Optional[str] = None

        self._build_ui()
        center_window(self, parent, width=540, height=290)
        self._start_scanning()

        self.bind("<Escape>", lambda e: self._on_close())
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.focus_set()

    def _build_ui(self):
        t = self.theme

        # Рядок 0: Заголовок
        header_frame = tk.Frame(self, bg=t["header_bg"], padx=10, pady=8)
        header_frame.grid(row=0, column=0, sticky="ew")
        header_frame.grid_columnconfigure(0, weight=1)

        lbl_header = tk.Label(
            header_frame,
            text=f"📁 Статистика папки: {self.folder_path.name}",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=(t["font_family"], t["font_size"] + 1, "bold"),
            anchor="w"
        )
        lbl_header.grid(row=0, column=0, sticky="w")

        # Рядок 1: Повний шлях
        path_frame = tk.Frame(self, bg=t["bg"], padx=15, pady=6)
        path_frame.grid(row=1, column=0, sticky="ew")
        path_frame.grid_columnconfigure(1, weight=1)

        lbl_p_title = tk.Label(path_frame, text="Шлях:", bg=t["bg"], fg=t["fg"], font=(t["font_family"], t["font_size"], "bold"))
        lbl_p_title.grid(row=0, column=0, sticky="w", padx=(0, 6))

        # Поле відображення шляху з гарантованою підтримкою всіх тем (Classic Blue, Dark, Light)
        self.entry_path = tk.Entry(
            path_frame,
            font=(t["font_family"], t["font_size"]),
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            insertbackground=t["panel_fg"],
            readonlybackground=t["panel_bg"],
            disabledbackground=t["panel_bg"],
            disabledforeground=t["panel_fg"],
            relief="solid",
            borderwidth=1
        )
        self.entry_path.grid(row=0, column=1, sticky="ew")
        self.entry_path.insert(0, str(self.folder_path))

        # Забороняємо редагування тексту, але залишаємо можливість виділити та скопіювати (Ctrl+C)
        def _protect_path(e):
            if (e.state & 4) and (e.keysym.lower() in ("c", "cyrillic_es") or e.keysym == "Insert"):
                return None
            if e.keysym in ("Left", "Right", "Home", "End"):
                return None
            return "break"
        self.entry_path.bind("<Key>", _protect_path)

        # Рядок 2: Блок показників статистики
        stats_frame = tk.LabelFrame(
            self,
            text=" Результати підрахунку ",
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            font=(t["font_family"], t["font_size"], "bold"),
            padx=15,
            pady=10,
            relief="groove"
        )
        stats_frame.grid(row=2, column=0, sticky="nsew", padx=15, pady=4)
        stats_frame.grid_columnconfigure(1, weight=1)

        # Рядок: Підпапки
        lbl_dirs_title = tk.Label(stats_frame, text="Кількість підпапок:", bg=t["panel_bg"], fg=t["panel_fg"], font=(t["font_family"], t["font_size"]))
        lbl_dirs_title.grid(row=0, column=0, sticky="w", pady=3)
        self.lbl_dirs_val = tk.Label(stats_frame, text="0", bg=t["panel_bg"], fg=t["marked_fg"] if t.get("marked_fg") else t["panel_fg"], font=(t["font_family"], t["font_size"], "bold"), anchor="e")
        self.lbl_dirs_val.grid(row=0, column=1, sticky="e", pady=3)

        # Рядок: Файли
        lbl_files_title = tk.Label(stats_frame, text="Кількість файлів:", bg=t["panel_bg"], fg=t["panel_fg"], font=(t["font_family"], t["font_size"]))
        lbl_files_title.grid(row=1, column=0, sticky="w", pady=3)
        self.lbl_files_val = tk.Label(stats_frame, text="0", bg=t["panel_bg"], fg=t["panel_fg"], font=(t["font_family"], t["font_size"], "bold"), anchor="e")
        self.lbl_files_val.grid(row=1, column=1, sticky="e", pady=3)

        # Рядок: Загальний розмір
        lbl_size_title = tk.Label(stats_frame, text="Загальний розмір:", bg=t["panel_bg"], fg=t["panel_fg"], font=(t["font_family"], t["font_size"]))
        lbl_size_title.grid(row=2, column=0, sticky="w", pady=3)
        self.lbl_size_val = tk.Label(stats_frame, text="0 B", bg=t["panel_bg"], fg=t["toolbar_fg"] if t.get("toolbar_fg") else t["panel_fg"], font=(t["font_family"], t["font_size"] + 1, "bold"), anchor="e")
        self.lbl_size_val.grid(row=2, column=1, sticky="e", pady=3)

        # Рядок 3: Статус-рядок та кнопка закриття
        bottom_frame = tk.Frame(self, bg=t["bg"], padx=15, pady=8)
        bottom_frame.grid(row=3, column=0, sticky="ew")
        bottom_frame.grid_columnconfigure(0, weight=1)

        self.lbl_status = tk.Label(
            bottom_frame,
            text="⏳ Підрахунок триває...",
            bg=t["bg"],
            fg=t["fg"],
            font=(t["font_family"], t["font_size"] - 1),
            anchor="w"
        )
        self.lbl_status.grid(row=0, column=0, sticky="w")

        self.btn_close = tk.Button(
            bottom_frame,
            text="Закрити (Esc)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"]),
            command=self._on_close,
            padx=12,
            relief="groove"
        )
        self.btn_close.grid(row=0, column=1, sticky="e")

    def _start_scanning(self):
        """Запуск сканування у фоновому потоці з опитуванням через after (Pull-модель)."""
        if self._poll_after_id:
            try:
                self.after_cancel(self._poll_after_id)
            except Exception:
                pass
            self._poll_after_id = None

        self._poll_after_id = self.after(self.poll_interval_ms, self._poll_stats_progress)

        def on_prog(d, f, s):
            self.live_dirs = d
            self.live_files = f
            self.live_size = s

        def worker():
            dirs_count, files_count, size_count = calculate_folder_stats(
                self.folder_path,
                cancel_check=lambda: self.cancel_event.is_set() or self.is_closed,
                on_progress=on_prog
            )
            if not self.is_closed:
                ui_dispatch.post(lambda: self._on_scan_finished(dirs_count, files_count, size_count))

        t = threading.Thread(target=worker, daemon=True)
        t.start()

    def _poll_stats_progress(self):
        """Опитування стану підрахунку з боку GUI через after (Pull-модель)."""
        self._poll_after_id = None
        if not self.is_scanning or self.is_closed:
            return
        try:
            if self.winfo_exists():
                self.lbl_dirs_val.configure(text=f"{self.live_dirs:,}")
                self.lbl_files_val.configure(text=f"{self.live_files:,}")
                formatted_sz = FileSystemService.format_size(self.live_size)
                self.lbl_size_val.configure(text=f"{formatted_sz}  ({self.live_size:,} байт)")
                self._poll_after_id = self.after(self.poll_interval_ms, self._poll_stats_progress)
        except Exception:
            pass

    def _on_scan_finished(self, dirs: int, files: int, size: int):
        if self._poll_after_id:
            try:
                self.after_cancel(self._poll_after_id)
            except Exception:
                pass
            self._poll_after_id = None

        if not self.winfo_exists() or self.is_closed:
            return

        self.is_scanning = False
        self.lbl_dirs_val.configure(text=f"{dirs:,}")
        self.lbl_files_val.configure(text=f"{files:,}")
        formatted_sz = FileSystemService.format_size(size)
        self.lbl_size_val.configure(text=f"{formatted_sz}  ({size:,} байт)")

        if self.cancel_event.is_set():
            self.lbl_status.configure(text="Зупинено користувачем.")
        else:
            self.lbl_status.configure(text="✅ Підрахунок завершено.")

    def _cleanup_memory(self):
        """Ізольоване очищення ресурсів діалогу статистики папки та повернення RAM системі."""
        if self._poll_after_id:
            try:
                self.after_cancel(self._poll_after_id)
            except Exception:
                pass
            self._poll_after_id = None

        self.cancel_event.set()
        release_unused_memory()

    def _on_close(self):
        self.is_closed = True
        self._cleanup_memory()
        self.destroy()
