"""
Діалог візуального порівняння двох файлів за вмістом (FileDiffDialog).
- Side-by-Side інтерфейс у стилі Git Diff з номерами рядків;
- Синхронна вертикальна та горизонтальна прокрутка обох панелей;
- Кольорове підсвічування видалених, доданих та змінених рядків;
- Внутрішньорядковий Diff (підсвічування конкретних змінених символів/слів);
- Навігація між відмінностями (F7 — наступна, Shift+F7 — попередня);
- Налаштування: ігнорування пробілів, ігнорування регістру;
- Інформативне порівняння бінарних файлів (розміри, MD5, SHA-256, перший розбіжний байт);
- Розташування елементів виключно методом grid.
"""
import os
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

from core import ui_dispatch
from services.file_diff_service import FileDiffService, DiffResult, DiffLinePair
from services.fs_service import FileSystemService
from ui.dialogs.window_utils import center_window


class FileDiffDialog(tk.Toplevel):
    """Вікно візуального порівняння двох файлів у стилі Git Diff."""

    def __init__(
        self,
        parent,
        left_path: Path,
        right_path: Path,
        theme: Dict[str, Any]
    ):
        super().__init__(parent)
        self.parent = parent
        self.left_path = Path(left_path)
        self.right_path = Path(right_path)
        self.theme = theme

        self.title(f"🔍 Порівняння вмісту: {self.left_path.name} ◀ ══ ▶ {self.right_path.name}")
        self.configure(bg=theme["bg"])
        self.resizable(True, True)

        self.is_fullscreen = False
        self.current_diff_idx = -1
        self.diff_block_indices: List[int] = []
        self.total_diff_rows = 0
        self.last_result: Optional[DiffResult] = None

        # Опції порівняння
        self.var_ignore_whitespace = tk.BooleanVar(value=False)
        self.var_ignore_case = tk.BooleanVar(value=False)

        # Сітка головного вікна
        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_ui()
        center_window(self, parent, width=1150, height=720, make_transient=True)

        # Гарячі клавіші
        self.bind("<F11>", self._toggle_fullscreen)
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<F5>", lambda e: self._start_compare())
        self.bind("<F7>", lambda e: self._navigate_diff(1))
        self.bind("<Shift-F7>", lambda e: self._navigate_diff(-1))
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        # Запуск первинного порівняння
        self._start_compare()

    def _toggle_fullscreen(self, event=None):
        try:
            if self.state() == "zoomed":
                self.state("normal")
                self.is_fullscreen = False
            else:
                self.state("zoomed")
                self.is_fullscreen = True
        except Exception:
            self.is_fullscreen = not self.is_fullscreen
            self.attributes("-fullscreen", self.is_fullscreen)

    def _build_ui(self):
        t = self.theme
        font_main = (t["font_family"], t["font_size"])
        font_bold = (t["font_family"], t["font_size"], "bold")
        font_small = (t["font_family"], t["font_size"] - 1)

        # =====================================================================
        # 1. Верхня панель: Інструменти та параметри порівняння
        # =====================================================================
        top_bar = tk.Frame(self, bg=t["toolbar_bg"], padx=8, pady=6, relief="groove", bd=1)
        top_bar.grid(row=0, column=0, sticky="ew")
        top_bar.grid_columnconfigure(5, weight=1)

        # Кнопки навігації
        self.btn_prev = tk.Button(
            top_bar,
            text="⬆ Попередня (Shift+F7)",
            font=font_small,
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            relief="groove",
            command=lambda: self._navigate_diff(-1)
        )
        self.btn_prev.grid(row=0, column=0, padx=(0, 4))

        self.btn_next = tk.Button(
            top_bar,
            text="⬇ Наступна (F7)",
            font=font_small,
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            relief="groove",
            command=lambda: self._navigate_diff(1)
        )
        self.btn_next.grid(row=0, column=1, padx=(0, 10))

        self.btn_refresh = tk.Button(
            top_bar,
            text="🔄 Оновити (F5)",
            font=font_small,
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            relief="groove",
            command=self._start_compare
        )
        self.btn_refresh.grid(row=0, column=2, padx=(0, 12))

        # Чекбокси опцій
        chk_ws = tk.Checkbutton(
            top_bar,
            text="Ігнорувати пробіли",
            variable=self.var_ignore_whitespace,
            font=font_small,
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            selectcolor=t["panel_bg"],
            activebackground=t["toolbar_bg"],
            activeforeground=t["toolbar_fg"],
            command=self._start_compare
        )
        chk_ws.grid(row=0, column=3, padx=(0, 6))

        chk_case = tk.Checkbutton(
            top_bar,
            text="Ігнорувати регістр",
            variable=self.var_ignore_case,
            font=font_small,
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            selectcolor=t["panel_bg"],
            activebackground=t["toolbar_bg"],
            activeforeground=t["toolbar_fg"],
            command=self._start_compare
        )
        chk_case.grid(row=0, column=4, padx=(0, 10))

        # Бейдж статусу
        self.lbl_status_badge = tk.Label(
            top_bar,
            text="⏳ Порівняння файлів...",
            font=font_bold,
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            anchor="e"
        )
        self.lbl_status_badge.grid(row=0, column=5, sticky="e", padx=6)

        # =====================================================================
        # 2. Рядок заголовків файлів з кнопками вибору
        # =====================================================================
        headers_frame = tk.Frame(self, bg=t["header_bg"], padx=6, pady=4)
        headers_frame.grid(row=1, column=0, sticky="ew")
        headers_frame.grid_columnconfigure(0, weight=1)
        headers_frame.grid_columnconfigure(1, weight=1)

        # Лівий заголовок
        left_box = tk.Frame(headers_frame, bg=t["header_bg"])
        left_box.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        left_box.grid_columnconfigure(1, weight=1)

        self.btn_browse_left = tk.Button(
            left_box,
            text="📂",
            font=font_small,
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            relief="groove",
            command=lambda: self._browse_file("left")
        )
        self.btn_browse_left.grid(row=0, column=0, padx=(0, 4))

        self.lbl_left_info = tk.Label(
            left_box,
            text=str(self.left_path),
            font=font_bold,
            bg=t["header_bg"],
            fg=t["header_fg"],
            anchor="w"
        )
        self.lbl_left_info.grid(row=0, column=1, sticky="w")

        # Правий заголовок
        right_box = tk.Frame(headers_frame, bg=t["header_bg"])
        right_box.grid(row=0, column=1, sticky="ew", padx=(4, 0))
        right_box.grid_columnconfigure(1, weight=1)

        self.btn_browse_right = tk.Button(
            right_box,
            text="📂",
            font=font_small,
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            relief="groove",
            command=lambda: self._browse_file("right")
        )
        self.btn_browse_right.grid(row=0, column=0, padx=(0, 4))

        self.lbl_right_info = tk.Label(
            right_box,
            text=str(self.right_path),
            font=font_bold,
            bg=t["header_bg"],
            fg=t["header_fg"],
            anchor="w"
        )
        self.lbl_right_info.grid(row=0, column=1, sticky="w")

        # =====================================================================
        # 3. Основна область: Двоколонковий текстовий перегляд або бінарна панель
        # =====================================================================
        self.content_container = tk.Frame(self, bg=t["bg"])
        self.content_container.grid(row=2, column=0, sticky="nsew", padx=6, pady=4)
        self.content_container.grid_rowconfigure(0, weight=1)
        self.content_container.grid_columnconfigure(0, weight=1)

        # Контейнер для текстового порівняння
        self.text_diff_frame = tk.Frame(self.content_container, bg=t["bg"])
        self.text_diff_frame.grid(row=0, column=0, sticky="nsew")
        self.text_diff_frame.grid_rowconfigure(0, weight=1)
        self.text_diff_frame.grid_columnconfigure(0, weight=1)
        self.text_diff_frame.grid_columnconfigure(1, weight=0)
        self.text_diff_frame.grid_columnconfigure(2, weight=1)
        self.text_diff_frame.grid_columnconfigure(3, weight=0)

        # Визначаємо палітру diff (адаптується під темну/світлу тему)
        self._setup_diff_colors()

        font_mono = ("Consolas", t["font_size"])

        # --- Ліва колонка ---
        left_col_frame = tk.Frame(self.text_diff_frame, bg=self.col_bg)
        left_col_frame.grid(row=0, column=0, sticky="nsew")
        left_col_frame.grid_rowconfigure(0, weight=1)
        left_col_frame.grid_columnconfigure(1, weight=1)

        self.txt_left_num = tk.Text(
            left_col_frame,
            width=5,
            bg=self.num_bg,
            fg=self.num_fg,
            font=font_mono,
            wrap="none",
            bd=0,
            padx=4,
            pady=2,
            takefocus=False,
            state="disabled",
            cursor="arrow"
        )
        self.txt_left_num.grid(row=0, column=0, sticky="ns")

        self.txt_left = tk.Text(
            left_col_frame,
            bg=self.col_bg,
            fg=self.col_fg,
            font=font_mono,
            wrap="none",
            bd=0,
            padx=4,
            pady=2,
            state="disabled"
        )
        self.txt_left.grid(row=0, column=1, sticky="nsew")

        self.scroll_left_x = tk.Scrollbar(left_col_frame, orient="horizontal", command=self.txt_left.xview)
        self.scroll_left_x.grid(row=1, column=1, sticky="ew")
        self.txt_left.configure(xscrollcommand=self.scroll_left_x.set)

        # Розділювач колонок
        sep_mid = tk.Frame(self.text_diff_frame, width=3, bg=t["header_bg"])
        sep_mid.grid(row=0, column=1, sticky="ns", padx=2)

        # --- Права колонка ---
        right_col_frame = tk.Frame(self.text_diff_frame, bg=self.col_bg)
        right_col_frame.grid(row=0, column=2, sticky="nsew")
        right_col_frame.grid_rowconfigure(0, weight=1)
        right_col_frame.grid_columnconfigure(1, weight=1)

        self.txt_right_num = tk.Text(
            right_col_frame,
            width=5,
            bg=self.num_bg,
            fg=self.num_fg,
            font=font_mono,
            wrap="none",
            bd=0,
            padx=4,
            pady=2,
            takefocus=False,
            state="disabled",
            cursor="arrow"
        )
        self.txt_right_num.grid(row=0, column=0, sticky="ns")

        self.txt_right = tk.Text(
            right_col_frame,
            bg=self.col_bg,
            fg=self.col_fg,
            font=font_mono,
            wrap="none",
            bd=0,
            padx=4,
            pady=2,
            state="disabled"
        )
        self.txt_right.grid(row=0, column=1, sticky="nsew")

        self.scroll_right_x = tk.Scrollbar(right_col_frame, orient="horizontal", command=self.txt_right.xview)
        self.scroll_right_x.grid(row=1, column=1, sticky="ew")
        self.txt_right.configure(xscrollcommand=self.scroll_right_x.set)

        # --- Єдиний вертикальний скролбар для обох колонок ---
        self.scroll_v = tk.Scrollbar(self.text_diff_frame, orient="vertical", command=self._on_sync_vscroll)
        self.scroll_v.grid(row=0, column=3, sticky="ns")

        # Прив'язка синхронної прокрутки колесом мишки
        for w in (self.txt_left, self.txt_right, self.txt_left_num, self.txt_right_num):
            w.bind("<MouseWheel>", self._on_mousewheel)
            w.bind("<Up>", lambda e: self._on_arrow_key(-1))
            w.bind("<Down>", lambda e: self._on_arrow_key(1))
            w.bind("<Prior>", lambda e: self._on_arrow_key(-10))  # Page Up
            w.bind("<Next>", lambda e: self._on_arrow_key(10))   # Page Down

        # Налаштування тегів форматування у текстових полях
        self._configure_tags(self.txt_left)
        self._configure_tags(self.txt_right)
        self._configure_tags(self.txt_left_num)
        self._configure_tags(self.txt_right_num)

        # Контейнер для бінарного порівняння (за замовчуванням прихований)
        self.binary_diff_frame = tk.Frame(self.content_container, bg=t["bg"])
        self.binary_diff_frame.grid_rowconfigure(0, weight=1)
        self.binary_diff_frame.grid_columnconfigure(0, weight=1)

        # =====================================================================
        # 4. Нижній рядок стану
        # =====================================================================
        self.status_bar = tk.Label(
            self,
            text="",
            font=font_small,
            bg=t["header_bg"],
            fg=t["header_fg"],
            anchor="w",
            padx=8,
            pady=3
        )
        self.status_bar.grid(row=3, column=0, sticky="ew")

    def _setup_diff_colors(self):
        """Визначає кольори для підсвічування тексту diff під світлу або темну тему."""
        t = self.theme
        bg_hex = t["panel_bg"].lstrip("#")
        is_dark = False
        try:
            r = int(bg_hex[0:2], 16)
            g = int(bg_hex[2:4], 16)
            b = int(bg_hex[4:6], 16)
            luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
            is_dark = (luminance < 0.5)
        except Exception:
            is_dark = True

        if is_dark:
            self.col_bg = "#0d1117"
            self.col_fg = "#c9d1d9"
            self.num_bg = "#161b22"
            self.num_fg = "#6e7681"

            self.del_bg = "#3c1e1e"
            self.del_fg = "#ffa198"
            self.add_bg = "#12381e"
            self.add_fg = "#7ee787"
            self.mod_bg = "#332211"
            self.mod_fg = "#e3b341"

            self.intra_del_bg = "#6e2020"
            self.intra_del_fg = "#ffffff"
            self.intra_add_bg = "#1f6a33"
            self.intra_add_fg = "#ffffff"

            self.empty_bg = "#161b22"
            self.empty_fg = "#30363d"
        else:
            self.col_bg = "#ffffff"
            self.col_fg = "#24292f"
            self.num_bg = "#f6f8fa"
            self.num_fg = "#8c959f"

            self.del_bg = "#ffebe9"
            self.del_fg = "#cf222e"
            self.add_bg = "#e6ffec"
            self.add_fg = "#1a7f37"
            self.mod_bg = "#fff8c5"
            self.mod_fg = "#9a6700"

            self.intra_del_bg = "#ff8182"
            self.intra_del_fg = "#000000"
            self.intra_add_bg = "#acf2bd"
            self.intra_add_fg = "#000000"

            self.empty_bg = "#eaeef2"
            self.empty_fg = "#afb8c1"

    def _configure_tags(self, text_widget: tk.Text):
        """Реєструє теги підсвічування різниці в Text віджеті."""
        text_widget.tag_configure("equal", background=self.col_bg, foreground=self.col_fg)
        text_widget.tag_configure("delete", background=self.del_bg, foreground=self.del_fg)
        text_widget.tag_configure("insert", background=self.add_bg, foreground=self.add_fg)
        text_widget.tag_configure("replace", background=self.mod_bg, foreground=self.mod_fg)
        text_widget.tag_configure("empty", background=self.empty_bg, foreground=self.empty_fg)
        text_widget.tag_configure("intra_del", background=self.intra_del_bg, foreground=self.intra_del_fg)
        text_widget.tag_configure("intra_add", background=self.intra_add_bg, foreground=self.intra_add_fg)
        text_widget.tag_configure("current_focus", background="#3b82f6", foreground="#ffffff")

    # =========================================================================
    # Синхронізація прокрутки
    # =========================================================================
    def _on_sync_vscroll(self, *args):
        """Синхронна прокрутка обох панелей через вертикальний скролбар."""
        self.txt_left.yview(*args)
        self.txt_right.yview(*args)
        self.txt_left_num.yview(*args)
        self.txt_right_num.yview(*args)
        self._update_vscroll()

    def _on_mousewheel(self, event):
        """Синхронне коліщатко мишки."""
        delta = int(-1 * (event.delta / 120)) if event.delta else 0
        self.txt_left.yview_scroll(delta, "units")
        self.txt_right.yview_scroll(delta, "units")
        self.txt_left_num.yview_scroll(delta, "units")
        self.txt_right_num.yview_scroll(delta, "units")
        self._update_vscroll()
        return "break"

    def _on_arrow_key(self, delta_lines: int):
        """Прокрутка клавішами зі стрілками."""
        self.txt_left.yview_scroll(delta_lines, "units")
        self.txt_right.yview_scroll(delta_lines, "units")
        self.txt_left_num.yview_scroll(delta_lines, "units")
        self.txt_right_num.yview_scroll(delta_lines, "units")
        self._update_vscroll()
        return "break"

    def _update_vscroll(self):
        """Оновлює повзунок вертикального скролбара згідно з поточною позицією."""
        try:
            fraction = self.txt_left.yview()
            self.scroll_v.set(*fraction)
        except Exception:
            pass

    # =========================================================================
    # Виконання порівняння
    # =========================================================================
    def _start_compare(self):
        if not self.left_path.exists() or not self.right_path.exists():
            messagebox.showerror("Помилка", "Один із файлів не знайдено на диску!", parent=self)
            return

        self.lbl_status_badge.configure(text="⏳ Порівняння файлів...", fg=self.theme["toolbar_fg"])
        self.btn_refresh.configure(state="disabled")

        p_left = self.left_path
        p_right = self.right_path
        ign_ws = self.var_ignore_whitespace.get()
        ign_case = self.var_ignore_case.get()

        def worker():
            res = FileDiffService.compare_files(
                p_left, p_right,
                ignore_whitespace=ign_ws,
                ignore_case=ign_case
            )
            ui_dispatch.post(lambda: self._on_compare_completed(res))

        threading.Thread(target=worker, daemon=True).start()

    def _on_compare_completed(self, res: DiffResult):
        if not self.winfo_exists():
            return

        self.btn_refresh.configure(state="normal")
        self.last_result = res
        self.current_diff_idx = -1

        # Оновлюємо підписи файлів
        sz_l = FileSystemService.format_size(res.left_size)
        sz_r = FileSystemService.format_size(res.right_size)
        enc_l = f" [{res.left_encoding}]" if res.left_encoding else ""
        enc_r = f" [{res.right_encoding}]" if res.right_encoding else ""

        self.lbl_left_info.configure(text=f"{res.left_path.name}  ({sz_l}{enc_l})")
        self.lbl_right_info.configure(text=f"{res.right_path.name}  ({sz_r}{enc_r})")

        if res.is_binary:
            self._render_binary_diff(res)
        else:
            self._render_text_diff(res)

    def _render_binary_diff(self, res: DiffResult):
        """Відображає результат бінарного порівняння."""
        self.text_diff_frame.grid_remove()
        self.binary_diff_frame.grid(row=0, column=0, sticky="nsew")

        # Очищуємо старі віджети у binary_diff_frame
        for c in self.binary_diff_frame.winfo_children():
            c.destroy()

        t = self.theme
        font_title = (t["font_family"], t["font_size"] + 2, "bold")
        font_main = (t["font_family"], t["font_size"])
        font_bold = (t["font_family"], t["font_size"], "bold")
        font_mono = ("Consolas", t["font_size"])

        card = tk.LabelFrame(
            self.binary_diff_frame,
            text=" 📁 Результати бінарного порівняння ",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_bold,
            padx=16,
            pady=16,
            relief="groove"
        )
        card.place(relx=0.5, rely=0.5, anchor="center")

        info = res.binary_info or {}
        b_a = info.get("size_a", 0)
        b_b = info.get("size_b", 0)
        md5_a = info.get("md5_a", "—")
        md5_b = info.get("md5_b", "—")
        sha_a = info.get("sha256_a", "—")
        sha_b = info.get("sha256_b", "—")
        diff_offset = info.get("differ_offset")

        # Лівий файл
        tk.Label(card, text="📄 Лівий файл:", font=font_bold, bg=t["toolbar_bg"], fg=t["toolbar_fg"]).grid(row=0, column=0, sticky="w", pady=(0, 2))
        tk.Label(card, text=f"{res.left_path}", font=font_main, bg=t["toolbar_bg"], fg=t["toolbar_fg"]).grid(row=0, column=1, sticky="w", pady=(0, 2))
        tk.Label(card, text=f"Розмір: {b_a:,} байт | MD5: {md5_a} | SHA-256: {sha_a[:16]}...", font=font_mono, bg=t["toolbar_bg"], fg=t["toolbar_fg"]).grid(row=1, column=1, sticky="w", pady=(0, 10))

        # Правий файл
        tk.Label(card, text="📄 Правий файл:", font=font_bold, bg=t["toolbar_bg"], fg=t["toolbar_fg"]).grid(row=2, column=0, sticky="w", pady=(0, 2))
        tk.Label(card, text=f"{res.right_path}", font=font_main, bg=t["toolbar_bg"], fg=t["toolbar_fg"]).grid(row=2, column=1, sticky="w", pady=(0, 2))
        tk.Label(card, text=f"Розмір: {b_b:,} байт | MD5: {md5_b} | SHA-256: {sha_b[:16]}...", font=font_mono, bg=t["toolbar_bg"], fg=t["toolbar_fg"]).grid(row=3, column=1, sticky="w", pady=(0, 14))

        # Вердикт
        if res.are_identical:
            verdict_text = "🟢 Вміст обох бінарних файлів повністю ідентичний (100% збіг хешів)!"
            verdict_color = "#28a745"
            self.lbl_status_badge.configure(text="🟢 Файли ідентичні", fg="#28a745")
        else:
            diff_msg = f"перший розбіжний байт на зміщенні 0x{diff_offset:X} ({diff_offset:,})" if diff_offset is not None else "різний розмір"
            verdict_text = f"🔴 Файли відрізняються ({diff_msg})."
            verdict_color = "#dc3545"
            self.lbl_status_badge.configure(text="🔴 Файли відрізняються", fg="#dc3545")

        tk.Label(
            card,
            text=verdict_text,
            font=font_title,
            bg=t["toolbar_bg"],
            fg=verdict_color
        ).grid(row=4, column=0, columnspan=2, pady=10)

        self.btn_prev.configure(state="disabled")
        self.btn_next.configure(state="disabled")
        self.status_bar.configure(text=f"Бінарне порівняння: {res.left_path.name} та {res.right_path.name}")

    def _render_text_diff(self, res: DiffResult):
        """Наповнює текстові колонки відформатованими рядками diff."""
        self.binary_diff_frame.grid_remove()
        self.text_diff_frame.grid(row=0, column=0, sticky="nsew")

        # Очищуємо поля
        for w in (self.txt_left, self.txt_right, self.txt_left_num, self.txt_right_num):
            w.configure(state="normal")
            w.delete("1.0", tk.END)

        self.diff_block_indices = res.diff_block_indices
        self.total_diff_rows = len(res.lines)

        if res.are_identical:
            self.lbl_status_badge.configure(text="🟢 Файли повністю ідентичні", fg="#28a745")
            self.btn_prev.configure(state="disabled")
            self.btn_next.configure(state="disabled")
        else:
            cnt = res.diff_blocks_count
            self.lbl_status_badge.configure(text=f"🔴 Відмінностей: {cnt} {'блок' if cnt == 1 else 'блоків'}", fg="#dc3545")
            self.btn_prev.configure(state="normal")
            self.btn_next.configure(state="normal")

        # Пакетна побудова рядків
        for idx, pair in enumerate(res.lines):
            # 1. Ліва колонка
            l_num_str = f"{pair.left_num:>4}\n" if pair.left_num is not None else "    \n"
            l_text_str = pair.left_text if pair.left_type != "empty" else "░" * 40
            l_text_str += "\n"

            # Номер рядка зліва
            self.txt_left_num.insert(tk.END, l_num_str, (pair.left_type,))

            # Текст рядка зліва
            start_idx = self.txt_left.index("end-1c")
            self.txt_left.insert(tk.END, l_text_str, (pair.left_type,))

            # Внутрішньорядкові відмінності (intra-line highlights)
            if pair.left_highlights:
                line_no = idx + 1
                for s_col, e_col in pair.left_highlights:
                    self.txt_left.tag_add("intra_del", f"{line_no}.{s_col}", f"{line_no}.{e_col}")

            # 2. Права колонка
            r_num_str = f"{pair.right_num:>4}\n" if pair.right_num is not None else "    \n"
            r_text_str = pair.right_text if pair.right_type != "empty" else "░" * 40
            r_text_str += "\n"

            # Номер рядка справа
            self.txt_right_num.insert(tk.END, r_num_str, (pair.right_type,))

            # Текст рядка справа
            self.txt_right.insert(tk.END, r_text_str, (pair.right_type,))

            # Внутрішньорядкові відмінності справа
            if pair.right_highlights:
                line_no = idx + 1
                for s_col, e_col in pair.right_highlights:
                    self.txt_right.tag_add("intra_add", f"{line_no}.{s_col}", f"{line_no}.{e_col}")

        # Вимикаємо редагування
        for w in (self.txt_left, self.txt_right, self.txt_left_num, self.txt_right_num):
            w.configure(state="disabled")

        # Переходимо на початок
        self._on_sync_vscroll("moveto", "0.0")

        diff_str = f"Знайдено {res.diff_blocks_count} блоків відмінностей." if not res.are_identical else "Відмінностей не виявлено."
        self.status_bar.configure(text=f"Всього рядків: {self.total_diff_rows:,} | {diff_str}  (F7 — наступна зміна, Shift+F7 — попередня)")

    # =========================================================================
    # Навігація між блоками відмінностей (F7 / Shift+F7)
    # =========================================================================
    def _navigate_diff(self, direction: int):
        if not self.diff_block_indices or self.total_diff_rows == 0:
            return

        total_blocks = len(self.diff_block_indices)
        self.current_diff_idx = (self.current_diff_idx + direction) % total_blocks

        target_row = self.diff_block_indices[self.current_diff_idx]
        fraction = max(0.0, min(1.0, (target_row - 2) / float(self.total_diff_rows)))

        self._on_sync_vscroll("moveto", str(fraction))

        block_num = self.current_diff_idx + 1
        line_num = target_row + 1
        self.status_bar.configure(
            text=f"📌 Відмінність {block_num} з {total_blocks} (Рядок {line_num}) | Всього рядків: {self.total_diff_rows:,}"
        )

    # =========================================================================
    # Зміна файлу через кнопку огляду
    # =========================================================================
    def _browse_file(self, side: str):
        init_dir = str((self.left_path if side == "left" else self.right_path).parent)
        selected = filedialog.askopenfilename(
            parent=self,
            title=f"Оберіть {'лівий' if side == 'left' else 'правий'} файл для порівняння",
            initialdir=init_dir
        )
        if selected:
            new_p = Path(selected)
            if side == "left":
                self.left_path = new_p
            else:
                self.right_path = new_p
            self.title(f"🔍 Порівняння вмісту: {self.left_path.name} ◀ ══ ▶ {self.right_path.name}")
            self._start_compare()

