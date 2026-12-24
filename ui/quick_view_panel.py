"""
Компонент швидкого перегляду QuickView (Ctrl+Q).
Відображається як динамічна вкладка у пасивній панелі:
- 1-секундний дебаунс (debounce) з плашкою очікування.
- Загальна статистика для папок (папки, файли, розмір, дисковий простір) з асинхронним скануванням.
- Попередній перегляд файлів:
  * Текст та вихідний код (з підсвічуванням рядків, моноширинним шрифтом).
  * Зображення (PNG, JPG, GIF, BMP, WEBP, ICO тощо з масштабуванням).
  * Бінарні файли (Hex-дамп: offset, hex bytes, ascii).
- Усі віджети скомпоновані виключно методом grid.
"""
import os
import sys
import threading
import tkinter as tk
from tkinter import ttk
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, Optional, Callable

from services.fs_service import FileSystemService, calculate_folder_stats
from core.text_codec import is_binary, decode_text, ENCODING_NAMES
from core import ui_dispatch

try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

IMAGE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp",
    ".ico", ".tiff", ".tif", ".ppm", ".pgm"
}

CODE_AND_TEXT_EXTENSIONS = {
    ".txt", ".py", ".pyw", ".json", ".xml", ".html", ".htm",
    ".css", ".js", ".mjs", ".ts", ".jsx", ".tsx", ".c", ".cpp",
    ".cc", ".cxx", ".h", ".hpp", ".cs", ".java", ".go", ".rs",
    ".php", ".rb", ".lua", ".md", ".markdown", ".rst", ".log",
    ".ini", ".cfg", ".conf", ".yaml", ".yml", ".toml", ".sh",
    ".bash", ".zsh", ".bat", ".cmd", ".ps1", ".sql", ".csv",
    ".tsv", ".env", ".gitignore", ".gitattributes", ".editorconfig",
    ".dockerfile", ".r", ".swift", ".kt", ".dart", ".vbs"
}


class QuickViewPanel(tk.Frame):
    """
    Панель швидкого перегляду QuickView для розміщення у пасивній панелі (FilePanel).
    """

    def __init__(
        self,
        parent,
        theme: Dict[str, Any],
        on_close: Optional[Callable[[], None]] = None,
        on_tab_out: Optional[Callable[[], None]] = None
    ):
        super().__init__(parent, bg=theme["panel_bg"])
        self.theme = theme
        self.on_close = on_close
        self.on_tab_out = on_tab_out

        self._debounce_timer: Optional[str] = None
        self._cancel_scan_event = threading.Event()
        self._scan_thread: Optional[threading.Thread] = None
        self._current_path: Optional[Path] = None
        self._current_view: str = "none"

        # Кеш для зображень (щоб запобігти збиранню сміття в Tkinter)
        self._photo_image: Optional[Any] = None
        self._original_pil_img: Optional[Any] = None
        self._last_img_size = (0, 0)

        # Grid структура
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_ui()

    def update_theme(self, theme: Dict[str, Any]):
        """Оновлює кольори теми віджетів перегляду."""
        self.theme = theme
        t = self.theme
        self.configure(bg=t["panel_bg"])
        self.header_frame.configure(bg=t["header_bg"])
        self.lbl_icon.configure(bg=t["header_bg"], fg=t["header_fg"])
        self.lbl_title.configure(bg=t["header_bg"], fg=t["header_fg"])
        self.lbl_subtitle.configure(bg=t["header_bg"], fg=t["header_fg"])
        self.btn_close.configure(bg=t["toolbar_btn_bg"], fg=t["toolbar_fg"])

        self.frame_loading.configure(bg=t["panel_bg"])
        self.loading_card.configure(bg=t["bg"])
        self.lbl_loading_title.configure(bg=t["bg"], fg=t["fg"])
        self.lbl_loading_name.configure(bg=t["bg"], fg=t["fg"])
        self.lbl_loading_hint.configure(bg=t["bg"], fg=t.get("fg", "#FFFFFF"))

        self.frame_folder.configure(bg=t["panel_bg"])
        self.folder_card.configure(bg=t["bg"])
        for lbl in getattr(self, "_folder_title_labels", []):
            lbl.configure(bg=t["bg"], fg=t.get("fg", "#FFFFFF"))
        val_fg = t.get("marked_fg") or t.get("fg", "#FFFF00")
        for lbl in getattr(self, "_folder_value_labels", []):
            lbl.configure(bg=t["bg"], fg=val_fg)
        prompt_col = t.get("terminal_prompt") or t.get("fg", "#00FFFF")
        self.lbl_folder_status.configure(bg=t["bg"], fg=prompt_col)

        self.frame_text.configure(bg=t["panel_bg"])
        self.text_area.configure(bg=t["panel_bg"], fg=t["panel_fg"], insertbackground=t["panel_fg"])

        self.frame_hex.configure(bg=t["panel_bg"])
        self.hex_area.configure(bg=t["panel_bg"], fg=t["panel_fg"], insertbackground=t["panel_fg"])

        self.frame_image.configure(bg=t["panel_bg"])
        self.lbl_image_meta.configure(bg=t["header_bg"], fg=t["header_fg"])
        self.lbl_image.configure(bg=t["panel_bg"])

    def _build_ui(self):
        t = self.theme
        font_family = t.get("font_family", "Segoe UI")
        font_size = t.get("font_size", 10)

        # --- Рядок 0: Шапка QuickView ---
        self.header_frame = tk.Frame(self, bg=t["header_bg"], padx=8, pady=4)
        self.header_frame.grid(row=0, column=0, sticky="ew")
        self.header_frame.grid_columnconfigure(1, weight=1)

        self.lbl_icon = tk.Label(
            self.header_frame,
            text="👁️",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=(font_family, font_size + 4)
        )
        self.lbl_icon.grid(row=0, column=0, rowspan=2, padx=(0, 6), sticky="w")

        self.lbl_title = tk.Label(
            self.header_frame,
            text="Швидкий перегляд",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=(font_family, font_size, "bold"),
            anchor="w"
        )
        self.lbl_title.grid(row=0, column=1, sticky="w")

        self.lbl_subtitle = tk.Label(
            self.header_frame,
            text="Оберіть файл або папку в протилежній панелі",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=(font_family, font_size - 2),
            anchor="w"
        )
        self.lbl_subtitle.grid(row=1, column=1, sticky="w")

        self.btn_close = tk.Button(
            self.header_frame,
            text=" ✕ Закрити (Ctrl+Q) ",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=(font_family, font_size - 1),
            command=self._on_close_clicked,
            relief="groove",
            cursor="hand2",
            padx=6,
            pady=1
        )
        self.btn_close.grid(row=0, column=2, rowspan=2, sticky="e", padx=(4, 0))

        # --- Рядок 1: Контейнер вмісту ---
        self.content_container = tk.Frame(self, bg=t["panel_bg"])
        self.content_container.grid(row=1, column=0, sticky="nsew")
        self.content_container.grid_rowconfigure(0, weight=1)
        self.content_container.grid_columnconfigure(0, weight=1)

        self._build_loading_view()
        self._build_folder_view()
        self._build_text_view()
        self._build_hex_view()
        self._build_image_view()

        self._show_frame(self.frame_loading)

    # --- 1. Відображення Debounce / Loading ---
    def _build_loading_view(self):
        t = self.theme
        font_family = t.get("font_family", "Segoe UI")
        font_size = t.get("font_size", 10)

        self.frame_loading = tk.Frame(self.content_container, bg=t["panel_bg"])
        self.frame_loading.grid(row=0, column=0, sticky="nsew")
        self.frame_loading.grid_rowconfigure(0, weight=1)
        self.frame_loading.grid_columnconfigure(0, weight=1)

        self.loading_card = tk.Frame(self.frame_loading, bg=t["bg"], padx=20, pady=16, relief="solid", borderwidth=1)
        self.loading_card.grid(row=0, column=0)

        self.lbl_loading_icon = tk.Label(
            self.loading_card,
            text="⏳",
            bg=t["bg"],
            fg=t["fg"],
            font=(font_family, font_size + 14)
        )
        self.lbl_loading_icon.grid(row=0, column=0, pady=(0, 6))

        self.lbl_loading_title = tk.Label(
            self.loading_card,
            text="Завантаження перегляду...",
            bg=t["bg"],
            fg=t["fg"],
            font=(font_family, font_size + 1, "bold")
        )
        self.lbl_loading_title.grid(row=1, column=0)

        self.lbl_loading_name = tk.Label(
            self.loading_card,
            text="",
            bg=t["bg"],
            fg=t["fg"],
            font=(font_family, font_size),
            wraplength=360
        )
        self.lbl_loading_name.grid(row=2, column=0, pady=(4, 6))

        self.lbl_loading_hint = tk.Label(
            self.loading_card,
            text="Очікування стабілізації вибору (1с)...",
            bg=t["bg"],
            fg=t.get("fg", "#FFFFFF"),
            font=(font_family, font_size - 2)
        )
        self.lbl_loading_hint.grid(row=3, column=0)

    # --- 2. Відображення Folder Stats ---
    def _build_folder_view(self):
        t = self.theme
        font_family = t.get("font_family", "Segoe UI")
        font_size = t.get("font_size", 10)

        self.frame_folder = tk.Frame(self.content_container, bg=t["panel_bg"], padx=10, pady=10)
        self.frame_folder.grid(row=0, column=0, sticky="nsew")
        self.frame_folder.grid_columnconfigure(0, weight=1)

        self.folder_card = tk.Frame(self.frame_folder, bg=t["bg"], padx=16, pady=14, relief="solid", borderwidth=1)
        self.folder_card.grid(row=0, column=0, sticky="ew")
        self.folder_card.grid_columnconfigure(1, weight=1)

        self._folder_labels = []
        self._folder_title_labels = []
        self._folder_value_labels = []

        lbl_f_title = tk.Label(
            self.folder_card,
            text="📁 Статистика каталогу",
            bg=t["bg"],
            fg=t.get("fg", "#FFFFFF"),
            font=(font_family, font_size + 2, "bold"),
            anchor="w"
        )
        lbl_f_title.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))
        self._folder_labels.append(lbl_f_title)
        self._folder_title_labels.append(lbl_f_title)

        def add_stat_row(row_idx, title_text):
            lbl_t = tk.Label(
                self.folder_card,
                text=title_text,
                bg=t["bg"],
                fg=t.get("fg", "#FFFFFF"),
                font=(font_family, font_size),
                anchor="w"
            )
            lbl_t.grid(row=row_idx, column=0, sticky="w", pady=3)
            val_fg = t.get("marked_fg") or t.get("fg", "#FFFF00")
            lbl_v = tk.Label(
                self.folder_card,
                text="—",
                bg=t["bg"],
                fg=val_fg,
                font=(font_family, font_size, "bold"),
                anchor="w"
            )
            lbl_v.grid(row=row_idx, column=1, sticky="w", padx=(10, 0), pady=3)
            self._folder_labels.extend([lbl_t, lbl_v])
            self._folder_title_labels.append(lbl_t)
            self._folder_value_labels.append(lbl_v)
            return lbl_v

        self.lbl_folder_dirs = add_stat_row(1, "📁 Підпапок:")
        self.lbl_folder_files = add_stat_row(2, "📄 Файлів:")
        self.lbl_folder_size = add_stat_row(3, "📦 Загальний розмір:")
        self.lbl_folder_disk = add_stat_row(4, "💽 Вільне місце на диску:")

        prompt_col = t.get("terminal_prompt") or t.get("fg", "#00FFFF")
        self.lbl_folder_status = tk.Label(
            self.folder_card,
            text="",
            bg=t["bg"],
            fg=prompt_col,
            font=(font_family, font_size - 1, "bold"),
            anchor="w"
        )
        self.lbl_folder_status.grid(row=5, column=0, columnspan=2, sticky="w", pady=(10, 0))
        self._folder_labels.append(self.lbl_folder_status)

    # --- 3. Відображення Text / Code ---
    def _build_text_view(self):
        t = self.theme
        self.frame_text = tk.Frame(self.content_container, bg=t["panel_bg"])
        self.frame_text.grid(row=0, column=0, sticky="nsew")
        self.frame_text.grid_rowconfigure(0, weight=1)
        self.frame_text.grid_columnconfigure(0, weight=1)

        self.text_area = tk.Text(
            self.frame_text,
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            insertbackground=t["panel_fg"],
            selectbackground=t["select_bg"],
            selectforeground=t["select_fg"],
            font=("Consolas", 10),
            wrap="none",
            borderwidth=0
        )
        self.text_area.grid(row=0, column=0, sticky="nsew")

        scroll_y = tk.Scrollbar(self.frame_text, orient="vertical", command=self.text_area.yview)
        scroll_y.grid(row=0, column=1, sticky="ns")

        scroll_x = tk.Scrollbar(self.frame_text, orient="horizontal", command=self.text_area.xview)
        scroll_x.grid(row=1, column=0, sticky="ew")

        self.text_area.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        self.text_area.bind("<Tab>", self._handle_tab_key)

    # --- 4. Відображення Hex View ---
    def _build_hex_view(self):
        t = self.theme
        self.frame_hex = tk.Frame(self.content_container, bg=t["panel_bg"])
        self.frame_hex.grid(row=0, column=0, sticky="nsew")
        self.frame_hex.grid_rowconfigure(0, weight=1)
        self.frame_hex.grid_columnconfigure(0, weight=1)

        self.hex_area = tk.Text(
            self.frame_hex,
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            insertbackground=t["panel_fg"],
            selectbackground=t["select_bg"],
            selectforeground=t["select_fg"],
            font=("Consolas", 10),
            wrap="none",
            borderwidth=0
        )
        self.hex_area.grid(row=0, column=0, sticky="nsew")

        scroll_y = tk.Scrollbar(self.frame_hex, orient="vertical", command=self.hex_area.yview)
        scroll_y.grid(row=0, column=1, sticky="ns")

        scroll_x = tk.Scrollbar(self.frame_hex, orient="horizontal", command=self.hex_area.xview)
        scroll_x.grid(row=1, column=0, sticky="ew")

        self.hex_area.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        self.hex_area.bind("<Tab>", self._handle_tab_key)

    # --- 5. Відображення Зображень (Image View) ---
    def _build_image_view(self):
        t = self.theme
        font_family = t.get("font_family", "Segoe UI")
        font_size = t.get("font_size", 10)

        self.frame_image = tk.Frame(self.content_container, bg=t["panel_bg"])
        self.frame_image.grid(row=0, column=0, sticky="nsew")
        self.frame_image.grid_rowconfigure(1, weight=1)
        self.frame_image.grid_columnconfigure(0, weight=1)

        # Рядок 0: Метадані зображення
        self.lbl_image_meta = tk.Label(
            self.frame_image,
            text="",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=(font_family, font_size - 1, "bold"),
            anchor="w",
            padx=8,
            pady=3
        )
        self.lbl_image_meta.grid(row=0, column=0, sticky="ew")

        # Рядок 1: Полотно відображення
        self.image_container = tk.Frame(self.frame_image, bg=t["panel_bg"])
        self.image_container.grid(row=1, column=0, sticky="nsew", padx=4, pady=4)
        self.image_container.grid_rowconfigure(0, weight=1)
        self.image_container.grid_columnconfigure(0, weight=1)

        self.lbl_image = tk.Label(self.image_container, bg=t["panel_bg"])
        self.lbl_image.grid(row=0, column=0)
        self.image_container.bind("<Configure>", self._on_image_container_resize)

    def _show_frame(self, target_frame: tk.Frame):
        """Ховає всі підфрейми та показує обраний."""
        for frame in (self.frame_loading, self.folder_card.master, self.frame_text, self.frame_hex, self.frame_image):
            frame.grid_remove()
        target_frame.grid()

    # --- Debounce та диспетчеризація вибору ---

    def schedule_preview(self, item, current_path: Path):
        """
        Запускає 1-секундний дебаунс:
        - Миттєво показує статус-плашку очікування з назвою обраного елемента.
        - Через 1 секунду стабільного вибору викликає повноцінне завантаження.
        """
        # Скасовуємо попередній таймер
        if self._debounce_timer:
            try:
                self.after_cancel(self._debounce_timer)
            except Exception:
                pass
            self._debounce_timer = None

        # Зупиняємо попереднє сканування папки
        self._cancel_scan_event.set()

        target_path = item.path if (item and not item.is_up_dir) else current_path
        name = item.name if (item and not item.is_up_dir) else target_path.name
        is_dir = item.is_dir if (item and not item.is_up_dir) else True

        # Відображаємо плашку очікування
        self.lbl_icon.config(text="⏳")
        self.lbl_title.config(text=f"Швидкий перегляд: {name}")
        self.lbl_subtitle.config(text=str(target_path))

        self.lbl_loading_icon.config(text="📁" if is_dir else "📄")
        self.lbl_loading_name.config(text=f"«{name}»\n({target_path})")
        self._show_frame(self.frame_loading)
        self._current_view = "loading"

        # Запускаємо таймер на 1 секунду (1000 мс)
        self._debounce_timer = self.after(1000, lambda: self._execute_preview(item, current_path))

    def _execute_preview(self, item, current_path: Path):
        """Виконує фактичне завантаження перегляду після закінчення паузи дебаунсу."""
        self._debounce_timer = None
        target_path = item.path if (item and not item.is_up_dir) else current_path
        self._current_path = target_path

        if not target_path.exists():
            self._show_error("Об'єкт не знайдено або видалено з диска")
            return

        if target_path.is_dir():
            self._preview_folder(target_path)
        else:
            self._preview_file(target_path)

    # --- Обробка папок ---

    def _preview_folder(self, folder_path: Path):
        self._current_view = "folder"
        self.lbl_icon.config(text="📁")
        self.lbl_title.config(text=f"Папка: {folder_path.name}")
        self.lbl_subtitle.config(text=str(folder_path))

        self.lbl_folder_dirs.config(text="Рахуємо...")
        self.lbl_folder_files.config(text="Рахуємо...")
        self.lbl_folder_size.config(text="Рахуємо...")
        prompt_col = self.theme.get("terminal_prompt") or self.theme.get("fg", "#00FFFF")
        self.lbl_folder_status.config(text="⏳ Йде асинхронний підрахунок...", fg=prompt_col)

        # Вільне місце на диску
        try:
            free_b, total_b = FileSystemService.get_drive_space(str(folder_path))
            free_str = FileSystemService.format_size(free_b)
            total_str = FileSystemService.format_size(total_b)
            self.lbl_folder_disk.config(text=f"{free_str} вільно із {total_str}")
        except Exception:
            self.lbl_folder_disk.config(text="Недоступно")

        self._show_frame(self.frame_folder)

        # Запуск фонового підрахунку
        self._cancel_scan_event = threading.Event()
        cancel_ev = self._cancel_scan_event

        def run_scan():
            def on_prog(dirs_cnt, files_cnt, size_b):
                if cancel_ev.is_set():
                    return
                sz_str = FileSystemService.format_size(size_b)
                ui_dispatch.post(lambda: self._update_folder_progress(dirs_cnt, files_cnt, sz_str))

            dirs, files, total = calculate_folder_stats(folder_path, cancel_check=cancel_ev.is_set, on_progress=on_prog)
            if not cancel_ev.is_set():
                formatted_sz = f"{FileSystemService.format_size(total)} ({total:,} байт)"
                ui_dispatch.post(lambda: self._finish_folder_scan(dirs, files, formatted_sz))

        self._scan_thread = threading.Thread(target=run_scan, daemon=True)
        self._scan_thread.start()

    def _update_folder_progress(self, dirs: int, files: int, size_str: str):
        if self._current_view == "folder":
            self.lbl_folder_dirs.config(text=f"{dirs:,}")
            self.lbl_folder_files.config(text=f"{files:,}")
            self.lbl_folder_size.config(text=size_str)

    def _finish_folder_scan(self, dirs: int, files: int, size_str: str):
        if self._current_view == "folder":
            self.lbl_folder_dirs.config(text=f"{dirs:,}")
            self.lbl_folder_files.config(text=f"{files:,}")
            self.lbl_folder_size.config(text=size_str)
            prompt_col = self.theme.get("terminal_prompt") or self.theme.get("fg", "#98c379")
            self.lbl_folder_status.config(text="✓ Підрахунок успішно завершено", fg=prompt_col)

    # --- Обробка файлів ---

    def _preview_file(self, file_path: Path):
        ext = file_path.suffix.lower()

        # 1. Перевірка на зображення
        if PIL_AVAILABLE and ext in IMAGE_EXTENSIONS:
            if self._preview_image(file_path):
                return

        # 2. Перевірка бінарний чи текстовий
        try:
            with open(file_path, "rb") as f:
                header = f.read(8192)
            binary_mode = is_binary(header)
        except Exception as e:
            self._show_error(f"Помилка читання файлу: {e}")
            return

        # 3. Текст або код
        if not binary_mode or ext in CODE_AND_TEXT_EXTENSIONS:
            self._preview_text(file_path)
        else:
            self._preview_hex(file_path)

    def _preview_image(self, file_path: Path) -> bool:
        if not PIL_AVAILABLE:
            return False
        try:
            pil_img = Image.open(file_path)
            orig_w, orig_h = pil_img.size
            img_format = pil_img.format or file_path.suffix.upper().replace(".", "")
            file_sz = FileSystemService.format_size(file_path.stat().st_size)

            self._original_pil_img = pil_img
            self._current_view = "image"
            self.lbl_icon.config(text="🖼️")
            self.lbl_title.config(text=f"Зображення: {file_path.name}")
            self.lbl_subtitle.config(text=f"{orig_w} × {orig_h} px • {img_format} • {file_sz}")

            meta_info = f"Розміри: {orig_w} × {orig_h} px   •   Формат: {img_format}   •   Колір: {pil_img.mode}   •   Розмір: {file_sz}"
            self.lbl_image_meta.config(text=meta_info)

            self._show_frame(self.frame_image)
            self._render_scaled_image()
            return True
        except Exception:
            return False

    def _on_image_container_resize(self, event):
        if self._current_view == "image" and self._original_pil_img:
            # Змінюємо масштаб лише якщо розмір змінився суттєво (на > 20px)
            if abs(event.width - self._last_img_size[0]) > 20 or abs(event.height - self._last_img_size[1]) > 20:
                self._render_scaled_image()

    def _render_scaled_image(self):
        if not self._original_pil_img or not PIL_AVAILABLE:
            return
        try:
            cont_w = max(100, self.image_container.winfo_width())
            cont_h = max(100, self.image_container.winfo_height())
            self._last_img_size = (cont_w, cont_h)

            orig_w, orig_h = self._original_pil_img.size
            if orig_w <= 0 or orig_h <= 0:
                return

            ratio = min(cont_w / orig_w, cont_h / orig_h)
            new_w = max(1, int(orig_w * ratio))
            new_h = max(1, int(orig_h * ratio))

            resample_filter = getattr(Image, "Resampling", Image).LANCZOS
            resized = self._original_pil_img.copy()
            resized.thumbnail((new_w, new_h), resample_filter)

            self._photo_image = ImageTk.PhotoImage(resized)
            self.lbl_image.config(image=self._photo_image)
        except Exception:
            pass

    def _preview_text(self, file_path: Path):
        self._current_view = "text"
        self.lbl_icon.config(text="📄")
        self.lbl_title.config(text=f"Текст / Код: {file_path.name}")

        self.text_area.configure(state="normal")
        self.text_area.delete("1.0", tk.END)

        try:
            st = file_path.stat()
            file_sz = FileSystemService.format_size(st.st_size)
            date_str = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")

            with open(file_path, "rb") as f:
                raw = f.read(512 * 1024)  # читаємо до 512 КБ для миттєвого рендерингу

            content, enc = decode_text(raw, allow_replace=True)
            enc_name = ENCODING_NAMES.get(enc, enc.upper())

            self.text_area.insert("1.0", content)
            if st.st_size > 512 * 1024:
                self.text_area.insert(tk.END, f"\n\n... [Показано перші 512 КБ файлу з {file_sz}] ...")

            line_count = int(self.text_area.index("end-1c").split(".")[0])
            self.lbl_subtitle.config(text=f"{file_sz} • {enc_name} • {line_count:,} рядків • {date_str}")
        except Exception as e:
            self.text_area.insert("1.0", f"Помилка відкриття файлу: {e}")
            self.lbl_subtitle.config(text=f"Помилка: {e}")

        self.text_area.configure(state="disabled")
        self._show_frame(self.frame_text)

    def _preview_hex(self, file_path: Path):
        self._current_view = "hex"
        self.lbl_icon.config(text="⚙️")
        self.lbl_title.config(text=f"Бінарний файл: {file_path.name}")

        self.hex_area.configure(state="normal")
        self.hex_area.delete("1.0", tk.END)

        try:
            st = file_path.stat()
            file_sz = FileSystemService.format_size(st.st_size)
            date_str = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")

            with open(file_path, "rb") as f:
                data = f.read(65536)  # перші 64 КБ для Hex

            lines = []
            for offset in range(0, len(data), 16):
                chunk = data[offset:offset+16]
                hex_str = " ".join(f"{b:02X}" for b in chunk)
                ascii_str = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)
                lines.append(f"{offset:08X}  {hex_str:<48}  |{ascii_str}|")

            self.hex_area.insert("1.0", "\n".join(lines))
            if st.st_size > 65536:
                self.hex_area.insert(tk.END, f"\n\n... [Показано перші 64 КБ файлу з {file_sz}] ...")

            self.lbl_subtitle.config(text=f"{file_sz} • Hex-дамп • {date_str}")
        except Exception as e:
            self.hex_area.insert("1.0", f"Помилка читання: {e}")
            self.lbl_subtitle.config(text=f"Помилка: {e}")

        self.hex_area.configure(state="disabled")
        self._show_frame(self.frame_hex)

    def _show_error(self, err_text: str):
        self.lbl_icon.config(text="⚠️")
        self.lbl_title.config(text="Помилка перегляду")
        self.lbl_subtitle.config(text=err_text)
        self.lbl_loading_icon.config(text="⚠️")
        self.lbl_loading_title.config(text="Не вдалося відобразити об'єкт")
        self.lbl_loading_name.config(text=err_text)
        self.lbl_loading_hint.config(text="")
        self._show_frame(self.frame_loading)

    def focus_content(self):
        """Передає фокус на контентний віджет для скролінгу клавіатурою (Total Commander style)."""
        if self._current_view == "text":
            self.text_area.focus_set()
        elif self._current_view == "hex":
            self.hex_area.focus_set()
        else:
            self.focus_set()

    def _handle_tab_key(self, event=None):
        """Обробник клавіші Tab всередині QuickView: повертає фокус у список файлів активної панелі."""
        if self.on_tab_out:
            self.on_tab_out()
            return "break"

    def _on_close_clicked(self):
        """Кнопка '✕ Закрити'."""
        self.stop()
        if self.on_close:
            self.on_close()

    def stop(self):
        """Зупиняє таймери та фонові потоки."""
        if self._debounce_timer:
            try:
                self.after_cancel(self._debounce_timer)
            except Exception:
                pass
            self._debounce_timer = None

        self._cancel_scan_event.set()
        self._original_pil_img = None
        self._photo_image = None

