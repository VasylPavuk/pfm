"""
Діалогове вікно обчислення та перевірки контрольних сум (ChecksumDialog).
- Обчислення CRC32, MD5, SHA-1, SHA-256, SHA-512 в один прохід.
- Живе відображення поточного файлу, швидкості (MB/s) та прогресу.
- Таблиця результатів з можливістю сортування та копіювання хешів.
- Миттєва інтерактивна звірка хешу з буфера обміну або ручного вводу (🟢 Збігається / 🔴 Не збігається).
- Збереження у стандартні файли контрольних сум (.sfv, .md5, .sha1, .sha256).
- Перевірка цілісності файлів за існуючим контрольним файлом.
Розташування виключно за допомогою методу grid.
"""
import os
import sys
import gc
import time
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path
from typing import Dict, Any, List, Optional, Callable, Set, Tuple

from services.checksum_service import ChecksumService, AVAILABLE_ALGORITHMS
from services.fs_service import FileSystemService, is_link_or_junction, format_display_path, release_unused_memory
from ui.dialogs.window_utils import center_window
from core import ui_dispatch


class ChecksumDialog(tk.Toplevel):
    """Вікно обчислення та перевірки контрольних сум і хешів."""

    def __init__(
        self,
        parent,
        target_files: List[Path],
        theme: Dict[str, Any],
        initial_dir: Optional[Path] = None
    ):
        super().__init__(parent)
        self.parent = parent
        self.target_files = [p for p in target_files if p.exists()]
        self.theme = theme
        self.initial_dir = initial_dir or (self.target_files[0].parent if self.target_files else Path.home())

        self.title("🛡️ Контрольні суми та хеші (CRC32, MD5, SHA-256)")
        self.configure(bg=theme["bg"])
        self.resizable(True, True)

        self.is_running = False
        self.is_closed = False
        self.cancel_event = threading.Event()
        self.calculated_results: List[Dict[str, Any]] = []
        self._results_by_idx: Dict[int, Dict[str, Any]] = {}

        # Повноекранний режим по F11
        self.is_fullscreen = False
        self.bind("<F11>", self._toggle_fullscreen)
        self.bind("<Escape>", lambda e: self._on_close())
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_ui()
        center_window(self, parent, width=980, height=660, make_transient=True)

        # Якщо передано один файл списку хешів (.sha256, .md5, .sfv), перемикаємо на вкладку перевірки
        if len(self.target_files) == 1 and self.target_files[0].is_file():
            single_ext = self.target_files[0].suffix.lower()
            if single_ext in (".sha256", ".md5", ".sfv", ".sha1", ".crc"):
                self.notebook.select(self.tab_verify)
                self.entry_check_file.delete(0, tk.END)
                self.entry_check_file.insert(0, str(self.target_files[0]))
                self.entry_work_dir.delete(0, tk.END)
                self.entry_work_dir.insert(0, str(self.target_files[0].parent))

    def _toggle_fullscreen(self, event=None):
        try:
            if self.state() == "zoomed":
                self.state("normal")
                self.is_fullscreen = False
            else:
                self.state("zoomed")
                self.is_fullscreen = True
        except Exception:
            self.is_fullscreen = not getattr(self, "is_fullscreen", False)
            self.state("zoomed" if self.is_fullscreen else "normal")

    def _build_ui(self):
        t = self.theme
        font_main = (t["font_family"], t["font_size"])
        font_bold = (t["font_family"], t["font_size"], "bold")
        font_mono = ("Consolas", t["font_size"])

        # Головний блок вкладок Notebook
        nb_frame = tk.Frame(self, bg=t["bg"], padx=8, pady=6)
        nb_frame.grid(row=0, column=0, sticky="nsew")
        nb_frame.grid_rowconfigure(0, weight=1)
        nb_frame.grid_columnconfigure(0, weight=1)

        self.notebook = ttk.Notebook(nb_frame)
        self.notebook.grid(row=0, column=0, sticky="nsew")

        # Вкладка 1: Обчислення хешів
        self.tab_calc = tk.Frame(self.notebook, bg=t["bg"], padx=8, pady=6)
        self.tab_calc.grid_rowconfigure(2, weight=1)
        self.tab_calc.grid_columnconfigure(0, weight=1)
        self.notebook.add(self.tab_calc, text="  ⚡ Обчислення хешів  ")
        self._build_calc_tab()

        # Вкладка 2: Перевірка контрольного файлу
        self.tab_verify = tk.Frame(self.notebook, bg=t["bg"], padx=8, pady=6)
        self.tab_verify.grid_rowconfigure(2, weight=1)
        self.tab_verify.grid_columnconfigure(0, weight=1)
        self.notebook.add(self.tab_verify, text="  🔍 Перевірка цілісності файлів  ")
        self._build_verify_tab()

    # =========================================================================
    # Вкладка 1: Обчислення хешів
    # =========================================================================
    def _build_calc_tab(self):
        t = self.theme
        font_main = (t["font_family"], t["font_size"])
        font_bold = (t["font_family"], t["font_size"], "bold")
        font_mono = ("Consolas", t["font_size"])

        # 1. Параметри обчислення
        opts_frame = tk.LabelFrame(
            self.tab_calc,
            text=" ⚙️ Параметри обчислення ",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_bold,
            padx=10,
            pady=6,
            relief="groove"
        )
        opts_frame.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        opts_frame.grid_columnconfigure(6, weight=1)

        tk.Label(
            opts_frame,
            text="Алгоритми:",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_bold
        ).grid(row=0, column=0, padx=(0, 6), sticky="w")

        self.alg_vars: Dict[str, tk.BooleanVar] = {}
        col_idx = 1
        for alg in ["CRC32", "MD5", "SHA-1", "SHA-256", "SHA-512"]:
            default_val = alg in ("CRC32", "MD5", "SHA-256")
            var = tk.BooleanVar(value=default_val)
            self.alg_vars[alg] = var
            cb = tk.Checkbutton(
                opts_frame,
                text=alg,
                variable=var,
                bg=t["toolbar_bg"],
                fg=t["toolbar_fg"],
                selectcolor=t["panel_bg"],
                activebackground=t["toolbar_bg"],
                activeforeground=t["toolbar_fg"],
                font=font_main
            )
            cb.grid(row=0, column=col_idx, padx=4, sticky="w")
            col_idx += 1

        self.var_recursive = tk.BooleanVar(value=True)
        cb_rec = tk.Checkbutton(
            opts_frame,
            text="Рекурсивно для підпапок",
            variable=self.var_recursive,
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            selectcolor=t["panel_bg"],
            activebackground=t["toolbar_bg"],
            activeforeground=t["toolbar_fg"],
            font=font_main
        )
        cb_rec.grid(row=0, column=col_idx, padx=12, sticky="w")

        # Кнопки запуску/зупинки
        btn_box = tk.Frame(opts_frame, bg=t["toolbar_bg"])
        btn_box.grid(row=0, column=7, sticky="e")

        self.btn_start = tk.Button(
            btn_box,
            text="▶️ Обчислити",
            bg=t.get("select_bg", "#00AAAA"),
            fg=t.get("select_fg", "#000000"),
            font=font_bold,
            relief="raised",
            padx=10,
            cursor="hand2",
            command=self._start_calculate
        )
        self.btn_start.grid(row=0, column=0, padx=3)

        self.btn_stop = tk.Button(
            btn_box,
            text="⏹ Зупинити",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=font_main,
            relief="raised",
            padx=8,
            state="disabled",
            cursor="hand2",
            command=self._stop_operation
        )
        self.btn_stop.grid(row=0, column=1, padx=3)

        # 2. Рядок прогресу та статусу
        status_box = tk.Frame(self.tab_calc, bg=t["bg"])
        status_box.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        status_box.grid_columnconfigure(0, weight=1)
        status_box.grid_columnconfigure(1, weight=1)

        self.lbl_status = tk.Label(
            status_box,
            text=f"Готово. Вибрано об'єктів для обробки: {len(self.target_files)}",
            bg=t["bg"],
            fg=t["fg"],
            font=font_main,
            anchor="w"
        )
        self.lbl_status.grid(row=0, column=0, sticky="w")

        self.lbl_stats = tk.Label(
            status_box,
            text="",
            bg=t["bg"],
            fg=t.get("marked_fg", "#FFFF00") if t.get("name") != "Clean Light" else t["fg"],
            font=font_main,
            anchor="e"
        )
        self.lbl_stats.grid(row=0, column=1, sticky="e")

        # Панель відображення поточної папки/файлу
        path_box = tk.Frame(status_box, bg=t["panel_bg"], relief="sunken", bd=1)
        path_box.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(3, 3))
        path_box.grid_columnconfigure(1, weight=1)

        tk.Label(
            path_box,
            text="📄 Файл:",
            bg=t["panel_bg"],
            fg=t.get("active_panel_border", t.get("fkey_fg", "#00FFFF")),
            font=font_bold
        ).grid(row=0, column=0, padx=(6, 4), pady=2, sticky="w")

        self.lbl_current_path = tk.Label(
            path_box,
            text="—",
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            font=font_main,
            anchor="w"
        )
        self.lbl_current_path.grid(row=0, column=1, padx=(0, 6), pady=2, sticky="ew")

        # Прогрес-бар поточного файлу та загальний
        prog_grid = tk.Frame(status_box, bg=t["bg"])
        prog_grid.grid(row=2, column=0, columnspan=2, sticky="ew")
        prog_grid.grid_columnconfigure(1, weight=1)

        tk.Label(prog_grid, text="Файл:", bg=t["bg"], fg=t["fg"], font=(t["font_family"], t["font_size"] - 2)).grid(row=0, column=0, sticky="w", padx=(0, 4))
        self.prog_file = ttk.Progressbar(prog_grid, mode="determinate")
        self.prog_file.grid(row=0, column=1, sticky="ew", pady=1)

        tk.Label(prog_grid, text="Всього:", bg=t["bg"], fg=t["fg"], font=(t["font_family"], t["font_size"] - 2)).grid(row=1, column=0, sticky="w", padx=(0, 4))
        self.prog_total = ttk.Progressbar(prog_grid, mode="determinate")
        self.prog_total.grid(row=1, column=1, sticky="ew", pady=1)

        # 3. Таблиця результатів
        tree_frame = tk.Frame(self.tab_calc, bg=t["panel_bg"])
        tree_frame.grid(row=2, column=0, sticky="nsew")
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)

        self.all_columns = ["idx", "name", "size", "CRC32", "MD5", "SHA-1", "SHA-256", "SHA-512"]
        self.tree_calc = ttk.Treeview(
            tree_frame,
            columns=self.all_columns,
            show="headings",
            selectmode="extended"
        )
        self.tree_calc.grid(row=0, column=0, sticky="nsew")

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree_calc.yview)
        vsb.grid(row=0, column=1, sticky="ns")
        hsb = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree_calc.xview)
        hsb.grid(row=1, column=0, sticky="ew")
        self.tree_calc.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree_calc.heading("idx", text="#")
        self.tree_calc.heading("name", text="Ім'я файлу")
        self.tree_calc.heading("size", text="Розмір")
        self.tree_calc.heading("CRC32", text="CRC32")
        self.tree_calc.heading("MD5", text="MD5")
        self.tree_calc.heading("SHA-1", text="SHA-1")
        self.tree_calc.heading("SHA-256", text="SHA-256")
        self.tree_calc.heading("SHA-512", text="SHA-512")

        self.tree_calc.column("idx", width=45, anchor="center")
        self.tree_calc.column("name", width=240, anchor="w")
        self.tree_calc.column("size", width=85, anchor="e")
        self.tree_calc.column("CRC32", width=95, anchor="center")
        self.tree_calc.column("MD5", width=240, anchor="w")
        self.tree_calc.column("SHA-1", width=280, anchor="w")
        self.tree_calc.column("SHA-256", width=340, anchor="w")
        self.tree_calc.column("SHA-512", width=420, anchor="w")

        self.tree_calc.bind("<<TreeviewSelect>>", self._on_tree_select)

        # 4. Блок швидкої інтерактивної звірки (Verify input)
        verify_box = tk.Frame(self.tab_calc, bg=t["toolbar_bg"], padx=8, pady=5, relief="groove", bd=1)
        verify_box.grid(row=3, column=0, sticky="ew", pady=(6, 6))
        verify_box.grid_columnconfigure(1, weight=1)

        tk.Label(
            verify_box,
            text="🔎 Звірити з еталонним хешем:",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_bold
        ).grid(row=0, column=0, padx=(0, 6), sticky="w")

        self.entry_compare_hash = tk.Entry(
            verify_box,
            font=font_mono,
            bg=t["panel_bg"],
            fg=t["panel_fg"]
        )
        self.entry_compare_hash.grid(row=0, column=1, sticky="ew", padx=(0, 6))
        self.entry_compare_hash.bind("<KeyRelease>", lambda e: self._check_verify_match())

        btn_paste = tk.Button(
            verify_box,
            text="📋 Вставити",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            activebackground=t["toolbar_btn_active"],
            font=(t["font_family"], t["font_size"] - 1),
            relief="raised",
            padx=6,
            command=self._paste_and_verify
        )
        btn_paste.grid(row=0, column=2, padx=(0, 6))

        self.lbl_verify_badge = tk.Label(
            verify_box,
            text="⚪ Введіть або вставте хеш для порівняння",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_bold,
            padx=8
        )
        self.lbl_verify_badge.grid(row=0, column=3, sticky="e")

        # 5. Нижня панель дій
        bottom_bar = tk.Frame(self.tab_calc, bg=t["bg"])
        bottom_bar.grid(row=4, column=0, sticky="ew")
        bottom_bar.grid_columnconfigure(1, weight=1)

        save_box = tk.Frame(bottom_bar, bg=t["bg"])
        save_box.grid(row=0, column=0, sticky="w")

        btn_save_sha256 = tk.Button(
            save_box,
            text="💾 Зберегти .sha256",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            activebackground=t["toolbar_btn_active"],
            font=font_main,
            relief="raised",
            padx=6,
            command=lambda: self._save_checksum_file("SHA-256")
        )
        btn_save_sha256.grid(row=0, column=0, padx=2)

        btn_save_md5 = tk.Button(
            save_box,
            text="💾 Зберегти .md5",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            activebackground=t["toolbar_btn_active"],
            font=font_main,
            relief="raised",
            padx=6,
            command=lambda: self._save_checksum_file("MD5")
        )
        btn_save_md5.grid(row=0, column=1, padx=2)

        btn_save_sfv = tk.Button(
            save_box,
            text="💾 Зберегти .sfv",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            activebackground=t["toolbar_btn_active"],
            font=font_main,
            relief="raised",
            padx=6,
            command=lambda: self._save_checksum_file("CRC32")
        )
        btn_save_sfv.grid(row=0, column=2, padx=2)

        btn_copy = tk.Button(
            save_box,
            text="📋 Копіювати хеш",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            activebackground=t["toolbar_btn_active"],
            font=font_main,
            relief="raised",
            padx=6,
            command=self._copy_selected_hash
        )
        btn_copy.grid(row=0, column=3, padx=6)

        btn_close = tk.Button(
            bottom_bar,
            text="❌ Закрити (Esc)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            activebackground=t.get("toolbar_btn_active", t["toolbar_btn_bg"]),
            font=font_main,
            relief="raised",
            padx=10,
            command=self._on_close
        )
        btn_close.grid(row=0, column=2, sticky="e")

    # =========================================================================
    # Вкладка 2: Перевірка файлу контрольних сум
    # =========================================================================
    def _build_verify_tab(self):
        t = self.theme
        font_main = (t["font_family"], t["font_size"])
        font_bold = (t["font_family"], t["font_size"], "bold")
        font_mono = ("Consolas", t["font_size"])

        # 1. Вибір файлу та каталогу
        v_top = tk.LabelFrame(
            self.tab_verify,
            text=" 📂 Вибір файлу перевірки ",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_bold,
            padx=10,
            pady=6,
            relief="groove"
        )
        v_top.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        v_top.grid_columnconfigure(1, weight=1)

        tk.Label(v_top, text="Файл контрольних сум:", bg=t["toolbar_bg"], fg=t["toolbar_fg"], font=font_main).grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.entry_check_file = tk.Entry(v_top, font=font_main, bg=t["panel_bg"], fg=t["panel_fg"])
        self.entry_check_file.grid(row=0, column=1, sticky="ew", padx=(0, 6))

        btn_browse_chk = tk.Button(
            v_top,
            text="📂 Огляд...",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=font_main,
            relief="raised",
            padx=6,
            command=self._browse_checksum_file
        )
        btn_browse_chk.grid(row=0, column=2, padx=(0, 6))

        tk.Label(v_top, text="Базовий каталог файлів:", bg=t["toolbar_bg"], fg=t["toolbar_fg"], font=font_main).grid(row=1, column=0, sticky="w", padx=(0, 6), pady=(4, 0))
        self.entry_work_dir = tk.Entry(v_top, font=font_main, bg=t["panel_bg"], fg=t["panel_fg"])
        self.entry_work_dir.grid(row=1, column=1, sticky="ew", padx=(0, 6), pady=(4, 0))
        self.entry_work_dir.insert(0, str(self.initial_dir))

        btn_browse_dir = tk.Button(
            v_top,
            text="📁 Каталог...",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=font_main,
            relief="raised",
            padx=6,
            command=self._browse_work_dir
        )
        btn_browse_dir.grid(row=1, column=2, padx=(0, 6), pady=(4, 0))

        self.btn_run_verify = tk.Button(
            v_top,
            text="▶️ Перевірити цілісність",
            bg=t.get("select_bg", "#00AAAA"),
            fg=t.get("select_fg", "#000000"),
            font=font_bold,
            relief="raised",
            padx=10,
            cursor="hand2",
            command=self._start_verify_file
        )
        self.btn_run_verify.grid(row=0, column=3, rowspan=2, padx=(8, 0), sticky="nsew")

        # 2. Рядок прогресу перевірки
        v_status = tk.Frame(self.tab_verify, bg=t["bg"])
        v_status.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        v_status.grid_columnconfigure(0, weight=1)

        self.lbl_v_status = tk.Label(
            v_status,
            text="Оберіть файл контрольних сум (.sfv, .md5, .sha256) та натисніть «Перевірити».",
            bg=t["bg"],
            fg=t["fg"],
            font=font_main,
            anchor="w"
        )
        self.lbl_v_status.grid(row=0, column=0, sticky="w")

        self.prog_verify = ttk.Progressbar(v_status, mode="determinate")
        self.prog_verify.grid(row=1, column=0, sticky="ew", pady=(2, 2))

        # 3. Таблиця результатів перевірки
        v_tree_frame = tk.Frame(self.tab_verify, bg=t["panel_bg"])
        v_tree_frame.grid(row=2, column=0, sticky="nsew")
        v_tree_frame.grid_rowconfigure(0, weight=1)
        v_tree_frame.grid_columnconfigure(0, weight=1)

        self.tree_verify = ttk.Treeview(
            v_tree_frame,
            columns=["status", "file", "alg", "expected", "actual"],
            show="headings",
            selectmode="browse"
        )
        self.tree_verify.grid(row=0, column=0, sticky="nsew")

        vsb_v = ttk.Scrollbar(v_tree_frame, orient="vertical", command=self.tree_verify.yview)
        vsb_v.grid(row=0, column=1, sticky="ns")
        hsb_v = ttk.Scrollbar(v_tree_frame, orient="horizontal", command=self.tree_verify.xview)
        hsb_v.grid(row=1, column=0, sticky="ew")
        self.tree_verify.configure(yscrollcommand=vsb_v.set, xscrollcommand=hsb_v.set)

        self.tree_verify.heading("status", text="Статус")
        self.tree_verify.heading("file", text="Ім'я файлу")
        self.tree_verify.heading("alg", text="Алгоритм")
        self.tree_verify.heading("expected", text="Очікуваний хеш")
        self.tree_verify.heading("actual", text="Фактичний хеш")

        self.tree_verify.column("status", width=140, anchor="center")
        self.tree_verify.column("file", width=250, anchor="w")
        self.tree_verify.column("alg", width=80, anchor="center")
        self.tree_verify.column("expected", width=260, anchor="w")
        self.tree_verify.column("actual", width=260, anchor="w")

        # Теги для кольорів статусів
        self.tree_verify.tag_configure("ok", foreground="#28a745")
        self.tree_verify.tag_configure("fail", foreground="#dc3545")
        self.tree_verify.tag_configure("missing", foreground="#fd7e14")

        # 4. Підсумкова плашка
        v_bottom = tk.Frame(self.tab_verify, bg=t["bg"])
        v_bottom.grid(row=3, column=0, sticky="ew", pady=(6, 0))
        v_bottom.grid_columnconfigure(0, weight=1)

        self.lbl_v_summary = tk.Label(
            v_bottom,
            text="",
            bg=t["bg"],
            fg=t["fg"],
            font=font_bold,
            anchor="w"
        )
        self.lbl_v_summary.grid(row=0, column=0, sticky="w")

        btn_close_v = tk.Button(
            v_bottom,
            text="❌ Закрити (Esc)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            activebackground=t.get("toolbar_btn_active", t["toolbar_btn_bg"]),
            font=font_main,
            relief="raised",
            padx=10,
            command=self._on_close
        )
        btn_close_v.grid(row=0, column=1, sticky="e")

    # =========================================================================
    # Логіка обчислення хешів
    # =========================================================================
    def _collect_files(self) -> List[Path]:
        """Збирає всі цільові файли з урахуванням рекурсії."""
        files = []
        is_rec = self.var_recursive.get()

        for item in self.target_files:
            if not item.exists():
                continue
            if item.is_file():
                files.append(item)
            elif item.is_dir():
                if is_rec:
                    for root, dirs, fnames in os.walk(item):
                        if self.cancel_event.is_set():
                            break
                        for fn in fnames:
                            p = Path(root) / fn
                            if not is_link_or_junction(str(p)):
                                files.append(p)
                else:
                    for p in item.iterdir():
                        if p.is_file() and not is_link_or_junction(str(p)):
                            files.append(p)
        return files

    def _start_calculate(self):
        if self.is_running:
            return

        chosen_algs = [alg for alg, var in self.alg_vars.items() if var.get()]
        if not chosen_algs:
            messagebox.showwarning("Увага", "Оберіть хоча б один алгоритм хешування!", parent=self)
            return

        # Налаштовуємо видимість колонок у таблиці
        visible_cols = ["idx", "name", "size"] + chosen_algs
        self.tree_calc["displaycolumns"] = visible_cols

        # Очищуємо результати
        children = self.tree_calc.get_children()
        if children:
            self.tree_calc.delete(*children)
        self.calculated_results.clear()
        self._results_by_idx.clear()

        self.is_running = True
        self.cancel_event.clear()
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.lbl_status.configure(text="Збирання списку файлів...")

        threading.Thread(
            target=self._worker_calculate,
            args=(chosen_algs,),
            daemon=True
        ).start()

    def _stop_operation(self):
        if self.is_running:
            self.cancel_event.set()
            self.lbl_status.configure(text="Зупинка операції...")

    def _worker_calculate(self, chosen_algs: List[str]):
        files_to_process = self._collect_files()
        total_files = len(files_to_process)
        total_bytes = 0
        for f in files_to_process:
            try:
                if f.is_file():
                    total_bytes += f.stat().st_size
            except Exception:
                pass

        if total_files == 0:
            ui_dispatch.post(lambda: self._on_calc_completed(0, 0, "Файлів для обробки не знайдено."))
            return

        processed_bytes = 0
        start_time = time.time()
        last_ui_update = 0.0

        for idx, file_path in enumerate(files_to_process, start=1):
            if self.cancel_event.is_set():
                break

            try:
                f_size = file_path.stat().st_size
            except Exception:
                f_size = 0
            f_disp = format_display_path(str(file_path))

            def on_chunk_progress(bytes_in_file, total_in_file):
                nonlocal processed_bytes, last_ui_update
                now = time.time()
                if now - last_ui_update > 0.08:
                    last_ui_update = now
                    cur_processed = processed_bytes + bytes_in_file
                    elapsed = now - start_time
                    speed_mb = (cur_processed / elapsed / (1024 * 1024)) if elapsed > 0.2 else 0.0
                    f_pct = (bytes_in_file / total_in_file * 100) if total_in_file > 0 else 100
                    tot_pct = (cur_processed / total_bytes * 100) if total_bytes > 0 else 100

                    status_msg = (
                        f"Файл: {idx}/{total_files} | "
                        f"Швидкість: {speed_mb:.1f} MB/s | "
                        f"{FileSystemService.format_size(cur_processed)} / {FileSystemService.format_size(total_bytes)}"
                    )
                    ui_dispatch.post(lambda p=f_disp, s=status_msg, fp=f_pct, tp=tot_pct: self._update_calc_ui(p, s, fp, tp))

            # Однопрохідне обчислення
            hashes = ChecksumService.calculate_file_checksums(
                file_path,
                chosen_algs,
                progress_callback=on_chunk_progress,
                cancel_check=lambda: self.cancel_event.is_set()
            )

            if self.cancel_event.is_set():
                break

            processed_bytes += f_size
            record = {
                "idx": idx,
                "name": file_path.name,
                "path": file_path,
                "size_bytes": f_size,
                "size_str": FileSystemService.format_size(f_size),
                "hashes": hashes
            }
            self.calculated_results.append(record)
            self._results_by_idx[record["idx"]] = record

            # Додаємо запис у таблицю Treeview
            ui_dispatch.post(lambda r=record: self._insert_calc_row(r))

        elapsed_total = time.time() - start_time
        ui_dispatch.post(lambda: self._on_calc_completed(len(self.calculated_results), elapsed_total))

    def _update_calc_ui(self, path_str: str, stats_str: str, file_pct: float, total_pct: float):
        self.lbl_current_path.configure(text=path_str)
        self.lbl_stats.configure(text=stats_str)
        self.prog_file["value"] = file_pct
        self.prog_total["value"] = total_pct

    def _insert_calc_row(self, record: Dict[str, Any]):
        row_vals = [
            str(record["idx"]),
            record["name"],
            record["size_str"],
            record["hashes"].get("CRC32", "—"),
            record["hashes"].get("MD5", "—"),
            record["hashes"].get("SHA-1", "—"),
            record["hashes"].get("SHA-256", "—"),
            record["hashes"].get("SHA-512", "—")
        ]
        self.tree_calc.insert("", "end", iid=str(record["idx"]), values=row_vals, tags=(str(record["path"]),))

    def _on_calc_completed(self, count: int, elapsed: float, msg: Optional[str] = None):
        self.is_running = False
        self.btn_start.configure(state="normal")
        self.btn_stop.configure(state="disabled")
        self.prog_file["value"] = 100
        self.prog_total["value"] = 100

        if msg:
            self.lbl_status.configure(text=msg)
            return

        prefix = "⏹ Зупинено користувачем" if self.cancel_event.is_set() else "✅ Обчислення завершено"
        self.lbl_status.configure(
            text=f"{prefix}: оброблено {count} файлів за {elapsed:.1f} сек."
        )
        self._check_verify_match()

    # =========================================================================
    # Інтерактивна швидка звірка хешу
    # =========================================================================
    def _paste_and_verify(self):
        try:
            clipboard_text = self.clipboard_get().strip()
            self.entry_compare_hash.delete(0, tk.END)
            self.entry_compare_hash.insert(0, clipboard_text)
            self._check_verify_match()
        except Exception:
            pass

    def _check_verify_match(self):
        target_hash = self.entry_compare_hash.get().strip().lower()
        if not target_hash:
            self.lbl_verify_badge.configure(
                text="⚪ Введіть або вставте хеш для порівняння",
                fg=self.theme["toolbar_fg"]
            )
            return

        # Перевіряємо серед виділених рядків або серед усіх результатів
        selected_items = self.tree_calc.selection()
        records_to_check = []
        if selected_items:
            for item_id in selected_items:
                try:
                    idx_val = int(item_id) if item_id.isdigit() else int(self.tree_calc.item(item_id, "values")[0])
                    rec = self._results_by_idx.get(idx_val)
                except (ValueError, IndexError):
                    rec = None
                if rec:
                    records_to_check.append(rec)
        else:
            records_to_check = self.calculated_results

        # Шукаємо збіг
        matched_alg = None
        matched_file = None

        for rec in records_to_check:
            for alg, h_val in rec["hashes"].items():
                if h_val.lower() == target_hash:
                    matched_alg = alg
                    matched_file = rec["name"]
                    break
            if matched_alg:
                break

        if matched_alg:
            self.lbl_verify_badge.configure(
                text=f"🟢 ЗБІГАЄТЬСЯ ({matched_alg}) у «{matched_file}»!",
                fg="#28a745"
            )
        else:
            self.lbl_verify_badge.configure(
                text="🔴 ХЕШ НЕ ЗБІГАЄТЬСЯ з жодним файлом",
                fg="#dc3545"
            )

    def _on_tree_select(self, event=None):
        self._check_verify_match()

    # =========================================================================
    # Збереження та копіювання
    # =========================================================================
    def _save_checksum_file(self, algorithm: str):
        if not self.calculated_results:
            messagebox.showwarning("Увага", "Немає обчислених результатів для збереження!", parent=self)
            return

        # Перевіряємо чи обчислено вказаний алгоритм
        has_alg = any(algorithm in r["hashes"] for r in self.calculated_results)
        if not has_alg:
            messagebox.showwarning("Увага", f"Алгоритм {algorithm} не був обраний при обчисленні!", parent=self)
            return

        ext_map = {"CRC32": ".sfv", "MD5": ".md5", "SHA-1": ".sha1", "SHA-256": ".sha256", "SHA-512": ".sha512"}
        def_ext = ext_map.get(algorithm, ".txt")
        def_name = f"checksums{def_ext}"

        file_path = filedialog.asksaveasfilename(
            parent=self,
            title=f"Зберегти файл контрольних сум {algorithm}",
            initialdir=str(self.initial_dir),
            initialfile=def_name,
            filetypes=[(f"Файли {algorithm} (*{def_ext})", f"*{def_ext}"), ("Усі файли (*.*)", "*.*")]
        )
        if not file_path:
            return

        out_path = Path(file_path)
        content = ChecksumService.generate_checksum_file_content(
            self.calculated_results,
            algorithm,
            relative_to_dir=out_path.parent
        )

        try:
            out_path.write_text(content, encoding="utf-8")
            messagebox.showinfo("Успіх", f"Файл контрольних сум успішно збережено:\n{out_path.name}", parent=self)
        except Exception as e:
            messagebox.showerror("Помилка запису", f"Не вдалося зберегти файл:\n{e}", parent=self)

    def _copy_selected_hash(self):
        selected_items = self.tree_calc.selection()
        if not selected_items:
            messagebox.showinfo("Підказка", "Виділіть рядок у таблиці для копіювання хешу.", parent=self)
            return

        item_id = selected_items[0]
        vals = self.tree_calc.item(item_id, "values")
        # Шукаємо SHA-256, потім MD5, потім CRC32
        hash_to_copy = vals[6] if len(vals) > 6 and vals[6] != "—" else (
            vals[4] if len(vals) > 4 and vals[4] != "—" else (
                vals[3] if len(vals) > 3 and vals[3] != "—" else ""
            )
        )
        if hash_to_copy:
            self.clipboard_clear()
            self.clipboard_append(hash_to_copy)
            messagebox.showinfo("Скопійовано", f"Хеш успішно скопійовано у буфер обміну:\n{hash_to_copy}", parent=self)

    # =========================================================================
    # Вкладка 2: Перевірка файлу контрольних сум
    # =========================================================================
    def _browse_checksum_file(self):
        f = filedialog.askopenfilename(
            parent=self,
            title="Оберіть файл контрольних сум",
            initialdir=str(self.initial_dir),
            filetypes=[
                ("Файли контрольних сум (*.sfv, *.md5, *.sha256, *.sha1)", "*.sfv;*.md5;*.sha256;*.sha1;*.crc;*.txt"),
                ("Усі файли (*.*)", "*.*")
            ]
        )
        if f:
            self.entry_check_file.delete(0, tk.END)
            self.entry_check_file.insert(0, f)
            p = Path(f)
            self.entry_work_dir.delete(0, tk.END)
            self.entry_work_dir.insert(0, str(p.parent))

    def _browse_work_dir(self):
        d = filedialog.askdirectory(
            parent=self,
            title="Оберіть базовий каталог з файлами",
            initialdir=self.entry_work_dir.get().strip() or str(self.initial_dir)
        )
        if d:
            self.entry_work_dir.delete(0, tk.END)
            self.entry_work_dir.insert(0, d)

    def _start_verify_file(self):
        chk_file_str = self.entry_check_file.get().strip()
        work_dir_str = self.entry_work_dir.get().strip()

        if not chk_file_str or not Path(chk_file_str).exists():
            messagebox.showerror("Помилка", "Вкажіть існуючий файл контрольних сум!", parent=self)
            return

        if not work_dir_str or not Path(work_dir_str).exists():
            messagebox.showerror("Помилка", "Вкажіть існуючий каталог файлів!", parent=self)
            return

        chk_path = Path(chk_file_str)
        work_path = Path(work_dir_str)

        items_to_verify = ChecksumService.parse_checksum_file(chk_path)
        if not items_to_verify:
            messagebox.showwarning("Увага", "Не вдалося розпізнати записи хешів у файлі!", parent=self)
            return

        children = self.tree_verify.get_children()
        if children:
            self.tree_verify.delete(*children)

        self.btn_run_verify.configure(state="disabled")
        self.lbl_v_status.configure(text=f"Перевірка {len(items_to_verify)} файлів...")
        self.prog_verify["value"] = 0

        threading.Thread(
            target=self._worker_verify,
            args=(items_to_verify, work_path),
            daemon=True
        ).start()

    def _worker_verify(self, items: List[Dict[str, Any]], work_path: Path):
        total = len(items)
        ok_cnt = 0
        fail_cnt = 0
        missing_cnt = 0

        for idx, item in enumerate(items, start=1):
            fname = item["filename"]
            expected_h = item["expected_hash"]
            alg = item["algorithm"]

            target_file = work_path / fname
            if not target_file.exists():
                # Спробуємо знайти за чистим ім'ям
                target_file = work_path / Path(fname).name

            if not target_file.exists():
                missing_cnt += 1
                row = ("⚠️ Не знайдено", fname, alg, expected_h, "—")
                tag = "missing"
            else:
                try:
                    hashes = ChecksumService.calculate_file_checksums(target_file, [alg])
                except Exception:
                    hashes = {}
                actual_h = hashes.get(alg, "")
                if not actual_h:
                    fail_cnt += 1
                    row = ("⚠️ Помилка читання", fname, alg, expected_h, "—")
                    tag = "missing"
                elif actual_h.lower() == expected_h.lower():
                    ok_cnt += 1
                    row = ("✅ Збігається", fname, alg, expected_h, actual_h)
                    tag = "ok"
                else:
                    fail_cnt += 1
                    row = ("❌ Невідповідність", fname, alg, expected_h, actual_h)
                    tag = "fail"

            pct = (idx / total * 100)
            ui_dispatch.post(lambda r=row, t=tag, p=pct, i=idx: self._insert_verify_row(r, t, p, i, total))

        summary = f"Всього: {total} | ✅ Збігається: {ok_cnt} | ❌ Помилок: {fail_cnt} | ⚠️ Не знайдено: {missing_cnt}"
        ui_dispatch.post(lambda s=summary: self._on_verify_completed(s))

    def _insert_verify_row(self, row_vals: Tuple, tag: str, pct: float, idx: int, total: int):
        self.tree_verify.insert("", "end", values=row_vals, tags=(tag,))
        self.prog_verify["value"] = pct
        self.lbl_v_status.configure(text=f"Перевірено {idx} з {total} файлів...")

    def _on_verify_completed(self, summary_text: str):
        self.btn_run_verify.configure(state="normal")
        self.lbl_v_status.configure(text="Перевірку цілісності завершено.")
        self.lbl_v_summary.configure(text=summary_text)

    def _cleanup_memory(self):
        """Ізольоване очищення ресурсів діалогу контрольних сум та повернення RAM системі."""
        self.cancel_event.set()
        self.calculated_results.clear()
        self._results_by_idx.clear()
        try:
            for tree in (self.tree_calc, self.tree_verify):
                if hasattr(self, "tree_calc") and tree.winfo_exists():
                    children = tree.get_children()
                    if children:
                        tree.delete(*children)
        except Exception:
            pass

        # Безпечно повертаємо невикористовувану купу системі без фрізів
        release_unused_memory()

    def _on_close(self):
        self.is_closed = True
        self._stop_operation()
        self._cleanup_memory()
        self.destroy()
