"""
Діалогове вікно пошуку дублікатів файлів (DuplicatesDialog).
- Каскадний 3-фазний алгоритм (розмір -> частковий хеш -> повний SHA-256).
- Гнучкі налаштування фільтрів, масок та областей пошуку.
- Деревоподібне групування дублікатів із розрахунком марно зайнятого місця.
- Розумне автомаркування (залишити найстаріший, найновіший, першу папку).
- Безпечне видалення (у Кошик Windows або безповоротно), переміщення в карантин та експорт звіту.
Розташування виключно за допомогою методу grid.
"""
import os
import sys
import gc
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path
from typing import Dict, Any, List, Optional, Callable, Set, Tuple

from services.duplicate_finder_service import (
    DuplicateFinderService,
    DuplicateGroup,
    DuplicateFileInfo
)
from services.fs_service import FileSystemService, is_inside, format_display_path, release_unused_memory
from ui.dialogs.window_utils import center_window
from ui.dialogs.viewer import FileViewerDialog
from core import ui_dispatch


class DuplicatesDialog(tk.Toplevel):
    """Вікно пошуку, аналізу та очищення файлів-дублікатів."""

    def __init__(
        self,
        parent,
        active_path: Path,
        other_path: Optional[Path],
        theme: Dict[str, Any],
        on_navigate_to_file: Optional[Callable[[Path], None]] = None
    ):
        super().__init__(parent)
        self.parent = parent
        self.active_path = active_path
        self.other_path = other_path
        self.theme = theme
        self.on_navigate_to_file = on_navigate_to_file

        self.title("🔍 Пошук дублікатів файлів")
        self.configure(bg=theme["bg"])
        self.resizable(True, True)

        self.is_running = False
        self.is_closed = False
        self.cancel_event = threading.Event()
        self.groups: List[DuplicateGroup] = []
        self._groups_by_id: Dict[int, DuplicateGroup] = {}

        # Повноекранний режим по F11
        self.is_fullscreen = False
        self.bind("<F11>", self._toggle_fullscreen)
        self.bind("<Escape>", lambda e: self._on_close())
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_ui()
        center_window(self, parent, width=1050, height=700, make_transient=True)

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
        font_small = (t["font_family"], t["font_size"] - 1)
        font_mono = ("Consolas", t["font_size"] - 1)

        # =====================================================================
        # 1. Верхня панель: Налаштування параметрів пошуку
        # =====================================================================
        params_box = tk.LabelFrame(
            self,
            text=" ⚙️ Параметри та критерії пошуку ",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_bold,
            padx=10,
            pady=8,
            relief="groove"
        )
        params_box.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 4))
        params_box.grid_columnconfigure(1, weight=1)
        params_box.grid_columnconfigure(3, weight=1)

        # Рядок 0: Область пошуку (шляхи)
        tk.Label(
            params_box,
            text="Каталоги пошуку:",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_bold
        ).grid(row=0, column=0, sticky="w", padx=(0, 6))

        self.entry_dirs = tk.Entry(params_box, font=font_main, bg=t["panel_bg"], fg=t["panel_fg"])
        self.entry_dirs.grid(row=0, column=1, columnspan=3, sticky="ew", padx=(0, 6))

        # За замовчуванням — поточна папка (з розумною перевіркою на збіг/вкладеність із сусідньою панеллю)
        def_dirs = str(self.active_path)
        if self.other_path and self.other_path.exists():
            k_act = os.path.normcase(os.path.abspath(str(self.active_path)))
            k_oth = os.path.normcase(os.path.abspath(str(self.other_path)))
            if k_act != k_oth:
                try:
                    rel1 = os.path.relpath(k_oth, k_act)
                    rel2 = os.path.relpath(k_act, k_oth)
                    if not rel1.startswith("..") and rel1 != ".":
                        def_dirs = str(self.active_path)
                    elif not rel2.startswith("..") and rel2 != ".":
                        def_dirs = str(self.other_path)
                    else:
                        def_dirs = f"{self.active_path}; {self.other_path}"
                except ValueError:
                    def_dirs = f"{self.active_path}; {self.other_path}"
        self.entry_dirs.insert(0, def_dirs)

        btn_browse_dir = tk.Button(
            params_box,
            text="📂 Додати папку...",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=font_small,
            relief="raised",
            padx=6,
            command=self._add_folder_to_search
        )
        btn_browse_dir.grid(row=0, column=4, padx=(0, 4))

        # Рядок 1: Маска та Критерій збігу
        tk.Label(
            params_box,
            text="Маска файлів:",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_main
        ).grid(row=1, column=0, sticky="w", padx=(0, 6), pady=(6, 0))

        mask_frame = tk.Frame(params_box, bg=t["toolbar_bg"])
        mask_frame.grid(row=1, column=1, sticky="w", pady=(6, 0))

        self.entry_mask = tk.Entry(mask_frame, font=font_main, width=16, bg=t["panel_bg"], fg=t["panel_fg"])
        self.entry_mask.pack(side="left", padx=(0, 4))
        self.entry_mask.insert(0, "*.*")

        # Швидкі кнопки пресетів масок
        for p_label, p_mask in [("Всі", "*.*"), ("Фото", "*.jpg;*.png;*.webp"), ("Відео", "*.mp4;*.mkv;*.avi"), ("Музика", "*.mp3;*.flac;*.wav")]:
            tk.Button(
                mask_frame,
                text=p_label,
                bg=t["toolbar_btn_bg"],
                fg=t["toolbar_fg"],
                font=font_small,
                relief="raised",
                padx=4,
                command=lambda m=p_mask: self._set_mask(m)
            ).pack(side="left", padx=1)

        tk.Label(
            params_box,
            text="Критерій порівняння:",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_main
        ).grid(row=1, column=2, sticky="w", padx=(12, 6), pady=(6, 0))

        self.crit_var = tk.StringVar(value="content")
        crit_combo = ttk.Combobox(
            params_box,
            textvariable=self.crit_var,
            state="readonly",
            values=[
                "Вміст (розмір + повний SHA-256)",
                "Ім'я + вміст (розмір + SHA-256)",
                "Ім'я + однаковий розмір (швидко)"
            ],
            width=32
        )
        crit_combo.current(0)
        crit_combo.grid(row=1, column=3, sticky="w", pady=(6, 0))
        self.crit_combo = crit_combo

        # Рядок 2: Опції рекурсії, розміру та кнопки запуску
        opts_frame = tk.Frame(params_box, bg=t["toolbar_bg"])
        opts_frame.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(8, 0))

        self.var_subfolders = tk.BooleanVar(value=True)
        tk.Checkbutton(
            opts_frame,
            text="Підпапки (рекурсивно)",
            variable=self.var_subfolders,
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            selectcolor=t["panel_bg"],
            font=font_main
        ).pack(side="left", padx=(0, 10))

        self.var_skip_hidden = tk.BooleanVar(value=True)
        tk.Checkbutton(
            opts_frame,
            text="Пропускати приховані",
            variable=self.var_skip_hidden,
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            selectcolor=t["panel_bg"],
            font=font_main
        ).pack(side="left", padx=(0, 14))

        tk.Label(opts_frame, text="Мін. розмір:", bg=t["toolbar_bg"], fg=t["toolbar_fg"], font=font_main).pack(side="left")
        self.entry_min_size = tk.Entry(opts_frame, font=font_main, width=7, bg=t["panel_bg"], fg=t["panel_fg"])
        self.entry_min_size.pack(side="left", padx=(4, 4))
        self.entry_min_size.insert(0, "1")

        self.combo_size_unit = ttk.Combobox(opts_frame, state="readonly", values=["B", "KB", "MB"], width=5)
        self.combo_size_unit.current(1)  # KB
        self.combo_size_unit.pack(side="left", padx=(0, 12))

        # Кнопки запуску/зупинки
        start_bg = t.get("select_bg", t.get("toolbar_btn_active", "#00AAAA"))
        start_fg = t.get("select_fg", "#000000")
        self.btn_start = tk.Button(
            params_box,
            text="▶️ Знайти дублікати",
            bg=start_bg,
            fg=start_fg,
            activebackground=start_bg,
            activeforeground=start_fg,
            font=font_bold,
            relief="raised",
            padx=12,
            pady=4,
            command=self._start_search
        )
        self.btn_start.grid(row=2, column=4, sticky="e", pady=(8, 0))

        self.btn_stop = tk.Button(
            params_box,
            text="⏹️ Зупинити",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=font_main,
            relief="raised",
            state="disabled",
            padx=10,
            pady=4,
            command=self._stop_search
        )
        self.btn_stop.grid(row=2, column=5, sticky="e", padx=(4, 0), pady=(8, 0))

        # =====================================================================
        # 2. Рядок стану, прогрес-бар та зведена статистика
        # =====================================================================
        status_box = tk.Frame(self, bg=t["bg"], padx=8, pady=4)
        status_box.grid(row=1, column=0, sticky="ew")
        status_box.grid_columnconfigure(0, weight=1)

        self.lbl_status = tk.Label(
            status_box,
            text="Налаштуйте каталоги пошуку та натисніть «Знайти дублікати».",
            bg=t["bg"],
            fg=t["fg"],
            font=font_main,
            anchor="w"
        )
        self.lbl_status.grid(row=0, column=0, sticky="w")

        self.progress_bar = ttk.Progressbar(status_box, mode="determinate")
        self.progress_bar.grid(row=1, column=0, sticky="ew", pady=(2, 4))

        # Панель бейджів підсумку
        badge_box = tk.Frame(status_box, bg=t["toolbar_bg"], padx=8, pady=4, relief="ridge", borderwidth=1)
        badge_box.grid(row=2, column=0, sticky="ew")
        badge_box.grid_columnconfigure(4, weight=1)

        self.lbl_summary_groups = tk.Label(
            badge_box,
            text="Груп: 0",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_bold
        )
        self.lbl_summary_groups.grid(row=0, column=0, padx=(0, 16))

        self.lbl_summary_files = tk.Label(
            badge_box,
            text="Файлів-копій: 0",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_bold
        )
        self.lbl_summary_files.grid(row=0, column=1, padx=(0, 16))

        self.lbl_summary_wasted = tk.Label(
            badge_box,
            text="Зайво зайнято: 0 B",
            bg=t["toolbar_bg"],
            fg="#dc3545",
            font=font_bold
        )
        self.lbl_summary_wasted.grid(row=0, column=2, padx=(0, 16))

        self.lbl_summary_marked = tk.Label(
            badge_box,
            text="Позначено для очищення: 0 (0 B)",
            bg=t["toolbar_bg"],
            fg="#28a745",
            font=font_bold
        )
        self.lbl_summary_marked.grid(row=0, column=3, padx=(0, 16))

        # =====================================================================
        # 3. Головна таблиця результатів (Treeview)
        # =====================================================================
        tree_frame = tk.Frame(self, bg=t["panel_bg"])
        tree_frame.grid(row=2, column=0, sticky="nsew", padx=8, pady=4)
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)

        self.tree = ttk.Treeview(
            tree_frame,
            columns=["mark", "name", "dir", "size", "modified", "hash"],
            show="headings",
            selectmode="extended"
        )
        self.tree.grid(row=0, column=0, sticky="nsew")

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        vsb.grid(row=0, column=1, sticky="ns")
        hsb = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree.xview)
        hsb.grid(row=1, column=0, sticky="ew")
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree.heading("mark", text="[✓]", anchor="center")
        self.tree.heading("name", text="Назва файлу / Група дублікатів", anchor="w")
        self.tree.heading("dir", text="Каталог розміщення", anchor="w")
        self.tree.heading("size", text="Розмір", anchor="e")
        self.tree.heading("modified", text="Дата модифікації", anchor="w")
        self.tree.heading("hash", text="SHA-256 хеш", anchor="w")

        self.tree.column("mark", width=45, minwidth=40, anchor="center", stretch=False)
        self.tree.column("name", width=260, minwidth=180, anchor="w")
        self.tree.column("dir", width=340, minwidth=220, anchor="w")
        self.tree.column("size", width=100, minwidth=80, anchor="e")
        self.tree.column("modified", width=150, minwidth=130, anchor="w")
        self.tree.column("hash", width=140, minwidth=100, anchor="w")

        # Теги оформлення: групи дублікатів та рядки файлів
        group_bg = t.get("duplicate_group_bg")
        group_fg = t.get("duplicate_group_fg")
        if not group_bg:
            if t.get("header_bg") == t.get("select_bg"):
                group_bg = t.get("toolbar_bg", "#000050")
                group_fg = t.get("active_panel_border", "#00FFFF")
            else:
                group_bg = t.get("header_bg", "#2A2A32")
                group_fg = t.get("header_fg", "#FFFFFF")
        if not group_fg:
            group_fg = t.get("header_fg", "#FFFFFF")

        self.tree.tag_configure("group_header", background=group_bg, foreground=group_fg, font=font_bold)
        self.tree.tag_configure(
            "marked_row",
            background=t.get("duplicate_marked_bg", t.get("panel_bg", "#000084")),
            foreground=t.get("marked_fg", "#FFFF00"),
            font=font_bold
        )
        self.tree.tag_configure("unmarked_row", background=t.get("panel_bg", "#000084"), foreground=t.get("panel_fg", "#FFFFFF"))

        # Події дерева
        self.tree.bind("<space>", self._toggle_selected_mark)
        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<Double-Button-1>", self._on_tree_double_click)
        self.tree.bind("<Return>", self._on_tree_double_click)
        self.tree.bind("<F3>", self._view_selected_file)

        # Контекстне меню
        self._build_context_menu()
        self.tree.bind("<Button-3>", self._show_context_menu)

        # =====================================================================
        # 4. Нижня панель: Кнопки автовибору та дій
        # =====================================================================
        bottom_frame = tk.Frame(self, bg=t["toolbar_bg"], padx=8, pady=6)
        bottom_frame.grid(row=3, column=0, sticky="ew")
        bottom_frame.grid_columnconfigure(1, weight=1)

        # Блок автовибору ліворуч
        auto_box = tk.Frame(bottom_frame, bg=t["toolbar_bg"])
        auto_box.grid(row=0, column=0, sticky="w")

        btn_auto_menu = tk.Menubutton(
            auto_box,
            text="🔘 Розумний автовибір ▼",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            activebackground=t["toolbar_btn_active"],
            font=font_bold,
            relief="raised",
            padx=8,
            pady=3
        )
        btn_auto_menu.pack(side="left", padx=(0, 6))

        auto_menu = tk.Menu(btn_auto_menu, tearoff=0)
        auto_menu.add_command(label="📌 Залишити найстаріший у кожній групі (позначити новіші)", command=lambda: self._auto_mark("keep_oldest"))
        auto_menu.add_command(label="📌 Залишити найновіший у кожній групі (позначити старі)", command=lambda: self._auto_mark("keep_newest"))
        auto_menu.add_separator()
        auto_menu.add_command(label="📁 Залишити файли в першому каталозі (позначити інші)", command=lambda: self._auto_mark("keep_first_dir"))
        auto_menu.add_command(label="📏 Залишити файл із найкоротшим шляхом", command=lambda: self._auto_mark("keep_shortest_path"))
        auto_menu.add_separator()
        auto_menu.add_command(label="🔄 Інвертувати позначки", command=self._invert_marks)
        auto_menu.add_command(label="❌ Зняти всі позначки", command=self._clear_marks)
        btn_auto_menu.configure(menu=auto_menu)

        btn_view_f3 = tk.Button(
            auto_box,
            text="👁️ Перегляд (F3)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=font_main,
            relief="raised",
            padx=6,
            command=self._view_selected_file
        )
        btn_view_f3.pack(side="left", padx=(0, 4))

        btn_go_folder = tk.Button(
            auto_box,
            text="📂 Перейти до папки",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=font_main,
            relief="raised",
            padx=6,
            command=self._go_to_selected_folder
        )
        btn_go_folder.pack(side="left", padx=(0, 6))

        # Блок операцій праворуч
        actions_box = tk.Frame(bottom_frame, bg=t["toolbar_bg"])
        actions_box.grid(row=0, column=2, sticky="e")

        btn_recycle = tk.Button(
            actions_box,
            text="🗑️ У Кошик",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=font_bold,
            relief="raised",
            padx=8,
            command=lambda: self._delete_marked(to_recycle=True)
        )
        btn_recycle.pack(side="left", padx=(0, 4))

        btn_del_perm = tk.Button(
            actions_box,
            text="⚡ Видалити назавжди",
            bg=t["toolbar_btn_bg"],
            fg="#dc3545",
            font=font_main,
            relief="raised",
            padx=6,
            command=lambda: self._delete_marked(to_recycle=False)
        )
        btn_del_perm.pack(side="left", padx=(0, 6))

        btn_quarantine = tk.Button(
            actions_box,
            text="📦 В карантин...",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=font_main,
            relief="raised",
            padx=6,
            command=self._quarantine_marked
        )
        btn_quarantine.pack(side="left", padx=(0, 6))

        btn_export = tk.Button(
            actions_box,
            text="📄 Звіт...",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=font_main,
            relief="raised",
            padx=6,
            command=self._export_report
        )
        btn_export.pack(side="left", padx=(0, 10))

        btn_close = tk.Button(
            actions_box,
            text="❌ Закрити (Esc)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            activebackground=t.get("toolbar_btn_active", t["toolbar_btn_bg"]),
            font=font_main,
            relief="raised",
            padx=10,
            command=self._on_close
        )
        btn_close.pack(side="left")

    def _set_mask(self, mask: str):
        self.entry_mask.delete(0, tk.END)
        self.entry_mask.insert(0, mask)

    def _add_folder_to_search(self):
        d = filedialog.askdirectory(parent=self, title="Оберіть папку для додавання до пошуку")
        if d:
            cur = self.entry_dirs.get().strip()
            if cur:
                self.entry_dirs.delete(0, tk.END)
                self.entry_dirs.insert(0, f"{cur}; {d}")
            else:
                self.entry_dirs.insert(0, d)

    def _build_context_menu(self):
        self.context_menu = tk.Menu(self, tearoff=0)
        self.context_menu.add_command(label="[✓] Позначити / Зняти позначку (Пробіл)", command=self._toggle_selected_mark)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="👁️ Перегляд вмісту (F3)", command=self._view_selected_file)
        self.context_menu.add_command(label="📂 Відкрити папку з файлом у менеджері", command=self._go_to_selected_folder)
        self.context_menu.add_command(label="⚡ Запустити / Відкрити файл у системі", command=self._on_tree_double_click)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="🗑️ Перемістити позначені в Кошик", command=lambda: self._delete_marked(True))
        self.context_menu.add_command(label="📦 Перемістити позначені в папку...", command=self._quarantine_marked)

    def _show_context_menu(self, event):
        row_id = self.tree.identify_row(event.y)
        if row_id and row_id.startswith("file_"):
            if row_id not in self.tree.selection():
                self.tree.selection_set(row_id)
            self.context_menu.post(event.x_root, event.y_root)

    # =========================================================================
    # Логіка запуску та виконання пошуку дублікатів
    # =========================================================================
    def _start_search(self):
        if self.is_running:
            return

        raw_dirs = self.entry_dirs.get().split(";")
        search_dirs = [Path(d.strip()) for d in raw_dirs if d.strip() and Path(d.strip()).exists()]

        if not search_dirs:
            messagebox.showwarning("Увага", "Вкажіть хоча б один існуючий каталог для пошуку!", parent=self)
            return

        mask = self.entry_mask.get().strip() or "*.*"

        # Розрахунок мінімального розміру
        try:
            val = float(self.entry_min_size.get().strip() or "0")
            unit = self.combo_size_unit.get()
            mul = 1
            if unit == "KB":
                mul = 1024
            elif unit == "MB":
                mul = 1024 * 1024
            min_bytes = int(val * mul)
        except ValueError:
            min_bytes = 1

        crit_idx = self.crit_combo.current()
        if crit_idx == 1:
            match_criteria = "name_content"
        elif crit_idx == 2:
            match_criteria = "name_size"
        else:
            match_criteria = "content"

        inc_sub = self.var_subfolders.get()
        skip_hid = self.var_skip_hidden.get()

        # Очищуємо дерево
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)
        self.groups.clear()
        self._groups_by_id.clear()
        self._update_badges()

        self.is_running = True
        self.cancel_event.clear()
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.progress_bar["value"] = 0
        self.lbl_status.configure(text="Ініціалізація пошуку дублікатів...")

        threading.Thread(
            target=self._worker_search,
            args=(search_dirs, mask, min_bytes, match_criteria, inc_sub, skip_hid),
            daemon=True
        ).start()

    def _stop_search(self):
        if self.is_running:
            self.cancel_event.set()
            self.lbl_status.configure(text="Зупинка пошуку...")

    def _worker_search(
        self,
        search_dirs: List[Path],
        mask: str,
        min_bytes: int,
        match_criteria: str,
        inc_sub: bool,
        skip_hid: bool
    ):
        def on_prog(stage: str, msg: str, pct: float, count: int, cur_file: str):
            disp = format_display_path(cur_file) if cur_file else ""
            status_text = f"{msg} | Проскановано файлів: {count:,}"
            if disp:
                status_text += f" | {disp}"
            ui_dispatch.post(lambda p=pct, s=status_text: self._update_progress_ui(p, s))

        try:
            results = DuplicateFinderService.find_duplicates(
                search_dirs=search_dirs,
                name_mask=mask,
                min_size_bytes=min_bytes,
                match_criteria=match_criteria,
                include_subfolders=inc_sub,
                skip_hidden=skip_hid,
                progress_callback=on_prog,
                cancel_check=lambda: self.cancel_event.is_set()
            )
            ui_dispatch.post(lambda: self._on_search_completed(results))
        except Exception as e:
            err_msg = str(e)
            ui_dispatch.post(lambda: self._on_search_error(err_msg))

    def _update_progress_ui(self, pct: float, status_text: str):
        if not self.winfo_exists():
            return
        self.progress_bar["value"] = pct
        self.lbl_status.configure(text=status_text)

    def _on_search_completed(self, groups: List[DuplicateGroup]):
        if self.is_closed:
            return
        self.is_running = False
        self.btn_start.configure(state="normal")
        self.btn_stop.configure(state="disabled")
        self.groups = groups
        self._groups_by_id = {g.group_id: g for g in groups}
        self.progress_bar["value"] = 100

        self._populate_tree()
        self._update_badges()

        if groups:
            self.lbl_status.configure(
                text=f"Пошук завершено. Знайдено {len(groups)} груп дублікатів. Скористайтеся «Автовибором» для маркування копій."
            )
        else:
            self.lbl_status.configure(text="Пошук завершено. Дублікатів не виявлено.")

    def _on_search_error(self, err_msg: str):
        self.is_running = False
        self.btn_start.configure(state="normal")
        self.btn_stop.configure(state="disabled")
        self.lbl_status.configure(text=f"Помилка пошуку: {err_msg}")
        messagebox.showerror("Помилка", f"Сталася помилка при пошуку дублікатів:\n{err_msg}", parent=self)

    # =========================================================================
    # Наповнення таблиці та оновлення статусів
    # =========================================================================
    def _populate_tree(self):
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)

        for grp in self.groups:
            # Заголовок групи дублікатів
            grp_id_str = f"grp_{grp.group_id}"
            short_h = grp.hash_value[:12] + "..." if len(grp.hash_value) > 16 else grp.hash_value
            grp_title = f"📂 Група #{grp.group_id}  ({len(grp.files)} файли, розмір кожного {grp.formatted_size}, зайво: {FileSystemService.format_size(grp.wasted_size)})"

            self.tree.insert(
                "",
                "end",
                iid=grp_id_str,
                values=("", grp_title, "", grp.formatted_size, "", short_h),
                tags=("group_header",)
            )

            # Файли групи
            for idx, f in enumerate(grp.files):
                file_iid = f"file_{grp.group_id}_{idx}"
                mark_str = "[✓]" if f.is_marked else "[ ]"
                tag = "marked_row" if f.is_marked else "unmarked_row"
                dir_str = str(f.path.parent)

                self.tree.insert(
                    "",
                    "end",
                    iid=file_iid,
                    values=(mark_str, f.name, dir_str, f.formatted_size, f.formatted_date, short_h),
                    tags=(tag,)
                )

    def _update_badges(self):
        total_groups = len(self.groups)
        total_copies = sum(len(g.files) - 1 for g in self.groups if len(g.files) > 1)
        wasted_bytes = sum(g.wasted_size for g in self.groups)

        marked_count = 0
        marked_bytes = 0
        for g in self.groups:
            for f in g.files:
                if f.is_marked:
                    marked_count += 1
                    marked_bytes += f.size

        self.lbl_summary_groups.configure(text=f"Груп: {total_groups:,}")
        self.lbl_summary_files.configure(text=f"Файлів-копій: {total_copies:,}")
        self.lbl_summary_wasted.configure(text=f"Зайво зайнято: {FileSystemService.format_size(wasted_bytes)}")
        self.lbl_summary_marked.configure(
            text=f"Позначено для очищення: {marked_count:,} ({FileSystemService.format_size(marked_bytes)})"
        )

    # =========================================================================
    # Маркування та інтерактивна взаємодія
    # =========================================================================
    def _find_file_info_by_iid(self, iid: str) -> Optional[Tuple[DuplicateGroup, DuplicateFileInfo, int]]:
        if not iid.startswith("file_"):
            return None
        parts = iid.split("_")
        if len(parts) != 3:
            return None
        gid, f_idx = int(parts[1]), int(parts[2])
        grp = self._groups_by_id.get(gid)
        if grp and 0 <= f_idx < len(grp.files):
            return (grp, grp.files[f_idx], f_idx)
        return None

    def _toggle_mark_for_iid(self, iid: str):
        res = self._find_file_info_by_iid(iid)
        if not res:
            return
        grp, f_info, f_idx = res
        f_info.is_marked = not f_info.is_marked

        mark_str = "[✓]" if f_info.is_marked else "[ ]"
        vals = list(self.tree.item(iid, "values"))
        vals[0] = mark_str
        tag = "marked_row" if f_info.is_marked else "unmarked_row"
        self.tree.item(iid, values=vals, tags=(tag,))

    def _toggle_group_mark(self, gid: int):
        grp = self._groups_by_id.get(gid)
        if not grp:
            return
        all_marked = all(f.is_marked for f in grp.files)
        target = not all_marked
        for idx, f in enumerate(grp.files):
            f.is_marked = target
            file_iid = f"file_{gid}_{idx}"
            if self.tree.exists(file_iid):
                vals = list(self.tree.item(file_iid, "values"))
                vals[0] = "[✓]" if target else "[ ]"
                tag = "marked_row" if target else "unmarked_row"
                self.tree.item(file_iid, values=vals, tags=(tag,))

    def _toggle_selected_mark(self, event=None):
        selection = self.tree.selection()
        if not selection:
            return
        for iid in selection:
            if iid.startswith("grp_"):
                try:
                    gid = int(iid.split("_")[1])
                    self._toggle_group_mark(gid)
                except Exception:
                    pass
            else:
                self._toggle_mark_for_iid(iid)
        self._update_badges()
        return "break"

    def _on_tree_click(self, event):
        region = self.tree.identify("region", event.x, event.y)
        column = self.tree.identify_column(event.x)
        row_id = self.tree.identify_row(event.y)

        # Клік на колонку [✓] перемикає маркування файлу або групи
        if region == "cell" and column == "#1":
            if row_id.startswith("file_"):
                self._toggle_mark_for_iid(row_id)
                self._update_badges()
            elif row_id.startswith("grp_"):
                try:
                    gid = int(row_id.split("_")[1])
                    self._toggle_group_mark(gid)
                    self._update_badges()
                except Exception:
                    pass

    def _on_tree_double_click(self, event=None):
        selection = self.tree.selection()
        if not selection:
            return
        res = self._find_file_info_by_iid(selection[0])
        if res:
            grp, f_info, idx = res
            p = f_info.path
            if p.exists():
                try:
                    folder_str = str(p.parent)
                    try:
                        os.startfile(str(p), cwd=folder_str)
                    except TypeError:
                        os.startfile(str(p))
                except Exception as e:
                    messagebox.showerror("Помилка відкриття", str(e), parent=self)

    def _view_selected_file(self, event=None):
        selection = self.tree.selection()
        if not selection:
            return
        res = self._find_file_info_by_iid(selection[0])
        if res:
            grp, f_info, idx = res
            if f_info.path.exists():
                FileViewerDialog(self, f_info.path, self.theme)

    def _go_to_selected_folder(self):
        selection = self.tree.selection()
        if not selection:
            return
        res = self._find_file_info_by_iid(selection[0])
        if res and self.on_navigate_to_file:
            grp, f_info, idx = res
            self.on_navigate_to_file(f_info.path)
            self.destroy()

    # =========================================================================
    # Розумний автовибір (Auto-Mark)
    # =========================================================================
    def _auto_mark(self, mode: str):
        if not self.groups:
            return

        for grp in self.groups:
            if len(grp.files) < 2:
                continue

            if mode == "keep_oldest":
                # Залишаємо файл із найменшим mtime, інші позначаємо
                oldest = min(grp.files, key=lambda f: f.modified)
                for f in grp.files:
                    f.is_marked = (f != oldest)

            elif mode == "keep_newest":
                # Залишаємо найновіший файл
                newest = max(grp.files, key=lambda f: f.modified)
                for f in grp.files:
                    f.is_marked = (f != newest)

            elif mode == "keep_first_dir":
                # Залишаємо файл у першій вказаній директорії (якщо є), або просто перший
                matched_in_first = [f for f in grp.files if is_inside(f.path.parent, self.active_path)]
                keep_file = matched_in_first[0] if matched_in_first else grp.files[0]
                for f in grp.files:
                    f.is_marked = (f != keep_file)

            elif mode == "keep_shortest_path":
                # Залишаємо файл з найкоротшим шляхом
                shortest = min(grp.files, key=lambda f: len(str(f.path)))
                for f in grp.files:
                    f.is_marked = (f != shortest)

        self._populate_tree()
        self._update_badges()

    def _invert_marks(self):
        for grp in self.groups:
            for f in grp.files:
                f.is_marked = not f.is_marked
        self._populate_tree()
        self._update_badges()

    def _clear_marks(self):
        for grp in self.groups:
            for f in grp.files:
                f.is_marked = False
        self._populate_tree()
        self._update_badges()

    # =========================================================================
    # Дії над позначеними дублікатами (видалення, карантин, експорт)
    # =========================================================================
    def _get_marked_files(self) -> List[DuplicateFileInfo]:
        marked = []
        for g in self.groups:
            for f in g.files:
                if f.is_marked:
                    marked.append(f)
        return marked

    def _delete_marked(self, to_recycle: bool = True):
        if self.is_running:
            messagebox.showwarning("Увага", "Зачекайте завершення поточної операції!", parent=self)
            return

        marked = self._get_marked_files()
        if not marked:
            messagebox.showwarning("Увага", "Не позначено жодного файлу для видалення!", parent=self)
            return

        total_bytes = sum(f.size for f in marked)
        target_name = "в Кошик Windows" if to_recycle else "БЕЗПОВОРОТНО з диска"

        confirm_msg = (
            f"Ви дійсно бажаєте видалити {len(marked)} позначених файлів-дублікатів {target_name}?\n\n"
            f"Буде звільнено дискового простору: {FileSystemService.format_size(total_bytes)}"
        )
        if not messagebox.askyesno("Підтвердження видалення", confirm_msg, parent=self):
            return

        self.is_running = True
        self.btn_start.configure(state="disabled")
        self.lbl_status.configure(text=f"Видалення {len(marked)} файлів-дублікатів {target_name}...")

        paths = [f.path for f in marked]

        def worker():
            suc, errs, msgs = DuplicateFinderService.delete_duplicates(paths, to_recycle_bin=to_recycle)

            def on_finish():
                if self.is_closed or not self.winfo_exists():
                    return
                self.is_running = False
                self.btn_start.configure(state="normal")

                # Оновлюємо внутрішні списки груп
                deleted_set = {f.path for f in marked if not f.path.exists()}
                for g in self.groups:
                    g.files = [f for f in g.files if f.path not in deleted_set]

                # Прибираємо групи, де лишився менше ніж 2 файли
                self.groups = [g for g in self.groups if len(g.files) >= 2]
                self._groups_by_id = {g.group_id: g for g in self.groups}
                self._groups_by_id = {g.group_id: g for g in self.groups}

                self._populate_tree()
                self._update_badges()
                self.lbl_status.configure(text=f"Видалення завершено: видалено {suc}, помилок {errs}.")

                if errs == 0:
                    messagebox.showinfo("Успіх", f"Успішно видалено {suc} файлів-дублікатів!", parent=self)
                else:
                    err_details = "\n".join(msgs[:5])
                    messagebox.showwarning(
                        "Завершено з попередженнями",
                        f"Видалено: {suc}\nПомилок: {errs}\n\nДеталі:\n{err_details}",
                        parent=self
                    )

            ui_dispatch.post(on_finish)

        threading.Thread(target=worker, daemon=True).start()

    def _quarantine_marked(self):
        if self.is_running:
            messagebox.showwarning("Увага", "Зачекайте завершення поточної операції!", parent=self)
            return

        marked = self._get_marked_files()
        if not marked:
            messagebox.showwarning("Увага", "Не позначено жодного файлу для переміщення!", parent=self)
            return

        dest_dir = filedialog.askdirectory(parent=self, title="Оберіть папку для переміщення дублікатів (Карантин)")
        if not dest_dir:
            return

        target_path = Path(dest_dir)
        paths = [f.path for f in marked]

        self.is_running = True
        self.btn_start.configure(state="disabled")
        self.lbl_status.configure(text=f"Переміщення {len(paths)} файлів у {target_path}...")

        def worker():
            suc, errs, msgs = DuplicateFinderService.move_duplicates(paths, target_path)

            def on_finish():
                if self.is_closed or not self.winfo_exists():
                    return
                self.is_running = False
                self.btn_start.configure(state="normal")

                moved_set = {f.path for f in marked if not f.path.exists()}
                for g in self.groups:
                    g.files = [f for f in g.files if f.path not in moved_set]
                self.groups = [g for g in self.groups if len(g.files) >= 2]
                self._groups_by_id = {g.group_id: g for g in self.groups}

                self._populate_tree()
                self._update_badges()
                self.lbl_status.configure(text=f"Переміщення завершено: переміщено {suc}, помилок {errs}.")

                if errs == 0:
                    messagebox.showinfo("Успіх", f"Успішно переміщено {suc} файлів у папку {target_path}!", parent=self)
                else:
                    err_details = "\n".join(msgs[:5]) if msgs else ""
                    messagebox.showwarning(
                        "Увага",
                        f"Переміщено: {suc}, Помилок: {errs}" + (f"\n\nДеталі:\n{err_details}" if err_details else ""),
                        parent=self
                    )

            ui_dispatch.post(on_finish)

        threading.Thread(target=worker, daemon=True).start()

    def _export_report(self):
        if not self.groups:
            messagebox.showwarning("Увага", "Немає результатів для експорту!", parent=self)
            return

        out = filedialog.asksaveasfilename(
            parent=self,
            title="Зберегти звіт про дублікати",
            initialfile="duplicates_report.txt",
            filetypes=[("Текстовий файл (*.txt)", "*.txt"), ("Усі файли (*.*)", "*.*")]
        )
        if out:
            try:
                DuplicateFinderService.export_report_to_text(self.groups, Path(out))
                messagebox.showinfo("Успіх", f"Звіт збережено у файл:\n{out}", parent=self)
            except Exception as e:
                messagebox.showerror("Помилка", f"Не вдалося зберегти звіт:\n{e}", parent=self)

    def _cleanup_memory(self):
        """Ізольоване очищення ресурсів діалогу дублікатів та повернення RAM системі."""
        self.cancel_event.set()
        self.groups.clear()
        self._groups_by_id.clear()
        try:
            if hasattr(self, "tree") and self.tree.winfo_exists():
                children = self.tree.get_children()
                if children:
                    self.tree.delete(*children)
        except Exception:
            pass

        # Безпечно повертаємо невикористовувану купу системі без фрізів
        release_unused_memory()

    def _on_close(self):
        self.is_closed = True
        self._stop_search()
        self._cleanup_memory()
        self.destroy()
