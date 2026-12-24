"""
Аналізатор використання дискового простору (Disk Space Analyzer).
- Ієрархічне дерево розмірів папок з візуальними індикаторами відсотків.
- ТОП-50 найбільших файлів для швидкого звільнення місця.
- Статистика розподілу за типами розширень файлів.
- Безпечне видалення в Кошик та перехід до знайдених файлів у панелі PFM.
Розташування виключно за допомогою методу grid.
"""
import os
import sys
import gc
import time
import heapq
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from typing import Dict, Any, List, Optional, Callable, Tuple
from collections import defaultdict

from services.fs_service import FileSystemService, is_link_or_junction, format_display_path, release_unused_memory
from services.disk_analyzer_service import (
    DiskAnalyzerService,
    DirNode,
    _clear_dir_tree,
    DiskAnalyzerProgress,
    DiskAnalyzerResult,
    EXTENSION_CATEGORIES
)
from ui.dialogs.viewer import FileViewerDialog
from ui.dialogs.window_utils import center_window
from core.constants import get_file_icon
from core import ui_dispatch

def make_percent_bar(pct: float, length: int = 10) -> str:
    """Формує текстовий графічний індикатор заповнення, напр. [██████░░░░] 60.0%"""
    filled = int(round((pct / 100.0) * length))
    filled = max(0, min(length, filled))
    bar = "█" * filled + "░" * (length - filled)
    return f"[{bar}] {pct:.1f}%"


class DiskAnalyzerDialog(tk.Toplevel):
    """Вікно аналізатора зайнятого дискового простору."""

    def __init__(
        self,
        parent,
        start_path: Path,
        theme: Dict[str, Any],
        on_go_to_file: Optional[Callable[[Path], None]] = None,
        poll_interval_ms: Optional[int] = None
    ):
        super().__init__(parent)
        self.parent = parent
        self.current_path = start_path if start_path.exists() else Path.home()
        self.theme = theme
        self.on_go_to_file = on_go_to_file

        if poll_interval_ms is None:
            try:
                from config import ConfigManager
                poll_interval_ms = ConfigManager().get("scan_poll_interval_ms", 1000)
            except Exception:
                poll_interval_ms = 1000
        self.poll_interval_ms = max(50, int(poll_interval_ms))

        self.title("📊 Аналізатор дискового простору")
        self.minsize(880, 560)
        self.configure(bg=theme["bg"])
        self.resizable(True, True)

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # Стан сканування та життєвого циклу
        self.is_scanning = False
        self.is_closed = False
        self.cancel_event = threading.Event()

        # Дані сканування
        self.root_node: Optional[DirNode] = None
        self.node_cache: Dict[str, Any] = {}
        self.top_files: List[Dict[str, Any]] = []
        self.ext_stats: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"size": 0, "count": 0})
        self.total_size = 0
        self.total_files = 0
        self.total_dirs = 0

        # Атомарні лічильники прогресу для опитування з боку GUI (pull-модель через after)
        self.live_files_cnt = 0
        self.live_dirs_cnt = 0
        self.live_bytes = 0
        self.live_current_path = ""
        self._poll_after_id: Optional[str] = None

        self._build_ui()
        center_window(self, parent, width=1020, height=660, make_transient=False)

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Escape>", lambda e: self._on_close())
        self.bind("<F5>", lambda e: self._start_scan())
        self.bind("<F11>", lambda e: self._toggle_maximize())

        # Автоматичний запуск початкового сканування
        self._start_scan()
        self.focus_set()

    def _toggle_maximize(self):
        try:
            if self.state() == "zoomed":
                self.state("normal")
            else:
                self.state("zoomed")
        except Exception:
            pass

    def _build_ui(self):
        t = self.theme
        font_main = (t["font_family"], t["font_size"])
        font_bold = (t["font_family"], t["font_size"], "bold")
        font_title = (t["font_family"], t["font_size"] + 2, "bold")

        # ---------------- 1. Верхня панель: вибір цілі та керування ----------------
        top_frame = tk.Frame(self, bg=t["toolbar_bg"], padx=10, pady=8)
        top_frame.grid(row=0, column=0, sticky="ew")
        top_frame.grid_columnconfigure(1, weight=1)

        lbl_path_title = tk.Label(top_frame, text="Цільовий каталог:", bg=t["toolbar_bg"], fg=t["toolbar_fg"], font=font_bold)
        lbl_path_title.grid(row=0, column=0, sticky="w", padx=(0, 6))

        self.entry_path = tk.Entry(top_frame, font=font_main, bg=t["panel_bg"], fg=t["panel_fg"])
        self.entry_path.grid(row=0, column=1, sticky="ew", padx=(0, 8))
        self.entry_path.insert(0, str(self.current_path))
        self.entry_path.bind("<Return>", lambda e: self._start_scan())

        self.btn_scan = tk.Button(
            top_frame,
            text="🔍 Сканувати",
            bg=t.get("select_bg", "#00AAAA"),
            fg=t.get("select_fg", "#000000"),
            font=font_bold,
            relief="raised",
            padx=10,
            cursor="hand2",
            command=self._start_scan
        )
        self.btn_scan.grid(row=0, column=2, padx=4)

        self.btn_stop = tk.Button(
            top_frame,
            text="⏹ Зупинити",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=font_main,
            relief="raised",
            padx=8,
            state="disabled",
            cursor="hand2",
            command=self._stop_scan
        )
        self.btn_stop.grid(row=0, column=3, padx=4)

        # Рядок дисків
        drives_box = tk.Frame(top_frame, bg=t["toolbar_bg"])
        drives_box.grid(row=1, column=0, columnspan=4, sticky="w", pady=(6, 0))

        tk.Label(drives_box, text="Швидкий вибір диска:", bg=t["toolbar_bg"], fg=t["toolbar_fg"], font=(t["font_family"], t["font_size"] - 1)).grid(row=0, column=0, sticky="w", padx=(0, 6))
        for idx, drive in enumerate(FileSystemService.get_available_drives(), start=1):
            btn_drv = tk.Button(
                drives_box,
                text=f"[{drive}]",
                bg=t["toolbar_btn_bg"],
                fg=t["toolbar_fg"],
                font=(t["font_family"], t["font_size"] - 1, "bold"),
                relief="groove",
                padx=4,
                pady=1,
                cursor="hand2",
                command=lambda d=drive: self._set_path(Path(d + "\\"))
            )
            btn_drv.grid(row=0, column=idx, padx=2)

        # ---------------- 2. Рядок прогресу та стану ----------------
        status_frame = tk.Frame(self, bg=t["bg"], padx=10, pady=4)
        status_frame.grid(row=1, column=0, sticky="ew")
        status_frame.grid_columnconfigure(0, weight=1)
        status_frame.grid_columnconfigure(1, weight=1)

        self.lbl_status = tk.Label(
            status_frame,
            text="Готово до сканування.",
            bg=t["bg"],
            fg=t["fg"],
            font=font_main,
            anchor="w"
        )
        self.lbl_status.grid(row=0, column=0, sticky="w")

        self.lbl_live_stats = tk.Label(
            status_frame,
            text="",
            bg=t["bg"],
            fg=t.get("marked_fg", "#FFFF00") if t.get("name") != "Classic Windows" else t["fg"],
            font=font_main,
            anchor="e"
        )
        self.lbl_live_stats.grid(row=0, column=1, sticky="e")

        path_box = tk.Frame(status_frame, bg=t["panel_bg"], relief="sunken", bd=1)
        path_box.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 2))
        path_box.grid_columnconfigure(1, weight=1)

        self.lbl_scan_prefix = tk.Label(
            path_box,
            text="📁 Сканується:",
            bg=t["panel_bg"],
            fg=t.get("active_panel_border", t.get("fkey_fg", "#00FFFF")),
            font=font_bold
        )
        self.lbl_scan_prefix.grid(row=0, column=0, padx=(6, 4), pady=3, sticky="w")

        self.lbl_current_path = tk.Label(
            path_box,
            text="Очікування запуску сканування...",
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            font=font_main,
            anchor="w"
        )
        self.lbl_current_path.grid(row=0, column=1, padx=(0, 6), pady=3, sticky="ew")

        # ---------------- 3. Вкладки відображення (ttk.Notebook) ----------------
        nb_frame = tk.Frame(self, bg=t["bg"], padx=8, pady=2)
        nb_frame.grid(row=2, column=0, sticky="nsew")
        nb_frame.grid_rowconfigure(0, weight=1)
        nb_frame.grid_columnconfigure(0, weight=1)

        self.notebook = ttk.Notebook(nb_frame)
        self.notebook.grid(row=0, column=0, sticky="nsew")

        # Вкладка 1: Дерево папок (Tree View)
        self.tab_tree = tk.Frame(self.notebook, bg=t["panel_bg"])
        self.tab_tree.grid_rowconfigure(0, weight=1)
        self.tab_tree.grid_columnconfigure(0, weight=1)
        self.notebook.add(self.tab_tree, text="  📂 Дерево каталогів  ")
        self._build_tree_tab()

        # Вкладка 2: ТОП-50 найбільших файлів
        self.tab_top = tk.Frame(self.notebook, bg=t["panel_bg"])
        self.tab_top.grid_rowconfigure(0, weight=1)
        self.tab_top.grid_columnconfigure(0, weight=1)
        self.notebook.add(self.tab_top, text="  🏆 ТОП-50 файлів  ")
        self._build_top_tab()

        # Вкладка 3: Розподіл за розширеннями
        self.tab_ext = tk.Frame(self.notebook, bg=t["panel_bg"])
        self.tab_ext.grid_rowconfigure(0, weight=1)
        self.tab_ext.grid_columnconfigure(0, weight=1)
        self.notebook.add(self.tab_ext, text="  📊 Розподіл за типами  ")
        self._build_ext_tab()

        # ---------------- 4. Нижня панель дій ----------------
        bottom_frame = tk.Frame(self, bg=t["toolbar_bg"], padx=10, pady=8)
        bottom_frame.grid(row=3, column=0, sticky="ew")
        bottom_frame.grid_columnconfigure(0, weight=1)

        self.lbl_summary = tk.Label(
            bottom_frame,
            text="",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_bold,
            anchor="w"
        )
        self.lbl_summary.grid(row=0, column=0, sticky="w")

        btn_box = tk.Frame(bottom_frame, bg=t["toolbar_bg"])
        btn_box.grid(row=0, column=1, sticky="e")

        btn_go = tk.Button(
            btn_box,
            text="↵ Перейти в панелі",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=font_main,
            relief="raised",
            padx=10,
            cursor="hand2",
            command=self._go_to_selected
        )
        btn_go.grid(row=0, column=0, padx=4)

        btn_view = tk.Button(
            btn_box,
            text="👁️ Переглянути (F3)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=font_main,
            relief="raised",
            padx=10,
            cursor="hand2",
            command=self._view_selected
        )
        btn_view.grid(row=0, column=1, padx=4)

        btn_del = tk.Button(
            btn_box,
            text="🗑️ У Кошик (Del)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=font_main,
            relief="raised",
            padx=10,
            cursor="hand2",
            command=self._delete_selected
        )
        btn_del.grid(row=0, column=2, padx=4)

        btn_close = tk.Button(
            btn_box,
            text="❌ Закрити (Esc)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=font_main,
            relief="raised",
            padx=10,
            cursor="hand2",
            command=self._on_close
        )
        btn_close.grid(row=0, column=3, padx=4)

    # ---------------- Вкладка 1: Дерево папок ----------------
    def _build_tree_tab(self):
        cols = ("size", "percent", "files", "subdirs")
        self.tree_view = ttk.Treeview(self.tab_tree, columns=cols, selectmode="browse")
        self.tree_view.heading("#0", text="Каталог / Елемент", anchor="w")
        self.tree_view.heading("size", text="Обсяг", anchor="e")
        self.tree_view.heading("percent", text="Частка %", anchor="w")
        self.tree_view.heading("files", text="Файлів", anchor="center")
        self.tree_view.heading("subdirs", text="Підпапок", anchor="center")

        self.tree_view.column("#0", width=380, minwidth=200, stretch=True)
        self.tree_view.column("size", width=110, anchor="e", stretch=False)
        self.tree_view.column("percent", width=160, anchor="w", stretch=False)
        self.tree_view.column("files", width=80, anchor="center", stretch=False)
        self.tree_view.column("subdirs", width=80, anchor="center", stretch=False)

        self.tree_view.grid(row=0, column=0, sticky="nsew")

        vsb = ttk.Scrollbar(self.tab_tree, orient="vertical", command=self.tree_view.yview)
        vsb.grid(row=0, column=1, sticky="ns")
        hsb = ttk.Scrollbar(self.tab_tree, orient="horizontal", command=self.tree_view.xview)
        hsb.grid(row=1, column=0, sticky="ew")
        self.tree_view.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree_view.bind("<Double-1>", lambda e: self._go_to_selected())
        self.tree_view.bind("<<TreeviewOpen>>", self._on_tree_node_open)

    # ---------------- Вкладка 2: ТОП файлів ----------------
    def _build_top_tab(self):
        cols = ("rank", "name", "size", "percent", "folder")
        self.top_tree = ttk.Treeview(self.tab_top, columns=cols, show="headings", selectmode="browse")
        self.top_tree.heading("rank", text="#", anchor="center")
        self.top_tree.heading("name", text="Ім'я файлу", anchor="w")
        self.top_tree.heading("size", text="Розмір", anchor="e")
        self.top_tree.heading("percent", text="Частка %", anchor="w")
        self.top_tree.heading("folder", text="Шлях до файлу", anchor="w")

        self.top_tree.column("rank", width=45, anchor="center", stretch=False)
        self.top_tree.column("name", width=240, anchor="w", stretch=False)
        self.top_tree.column("size", width=110, anchor="e", stretch=False)
        self.top_tree.column("percent", width=150, anchor="w", stretch=False)
        self.top_tree.column("folder", width=420, anchor="w", stretch=True)

        self.top_tree.grid(row=0, column=0, sticky="nsew")

        vsb = ttk.Scrollbar(self.tab_top, orient="vertical", command=self.top_tree.yview)
        vsb.grid(row=0, column=1, sticky="ns")
        hsb = ttk.Scrollbar(self.tab_top, orient="horizontal", command=self.top_tree.xview)
        hsb.grid(row=1, column=0, sticky="ew")
        self.top_tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.top_tree.bind("<Double-1>", lambda e: self._go_to_selected())

    # ---------------- Вкладка 3: Розподіл за типами ----------------
    def _build_ext_tab(self):
        cols = ("ext", "category", "size", "percent", "count")
        self.ext_tree = ttk.Treeview(self.tab_ext, columns=cols, show="headings", selectmode="browse")
        self.ext_tree.heading("ext", text="Розширення", anchor="w")
        self.ext_tree.heading("category", text="Категорія", anchor="w")
        self.ext_tree.heading("size", text="Загальний обсяг", anchor="e")
        self.ext_tree.heading("percent", text="Частка %", anchor="w")
        self.ext_tree.heading("count", text="Кількість файлів", anchor="center")

        self.ext_tree.column("ext", width=140, anchor="w", stretch=False)
        self.ext_tree.column("category", width=180, anchor="w", stretch=False)
        self.ext_tree.column("size", width=130, anchor="e", stretch=False)
        self.ext_tree.column("percent", width=170, anchor="w", stretch=False)
        self.ext_tree.column("count", width=120, anchor="center", stretch=False)

        self.ext_tree.grid(row=0, column=0, sticky="nsew")

        vsb = ttk.Scrollbar(self.tab_ext, orient="vertical", command=self.ext_tree.yview)
        vsb.grid(row=0, column=1, sticky="ns")
        self.ext_tree.configure(yscrollcommand=vsb.set)

    # ---------------- Логіка сканування ----------------
    def _set_path(self, path: Path):
        self.entry_path.delete(0, tk.END)
        self.entry_path.insert(0, str(path))
        self._start_scan()

    def _start_scan(self):
        if self.is_scanning:
            return

        target_str = self.entry_path.get().strip()
        target_path = Path(target_str)
        if not target_path.exists():
            messagebox.showerror("Помилка", f"Каталог не існує:\n{target_str}", parent=self)
            return

        self.current_path = target_path
        self.is_scanning = True
        self.cancel_event.clear()

        self.btn_scan.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.lbl_status.configure(text=f"⏳ Сканування: {target_path.name or str(target_path)}")
        self.lbl_live_stats.configure(text="Файлів: 0 | Папок: 0 | Обсяг: 0 B")
        self.lbl_scan_prefix.configure(text="📁 Сканується:")
        self.lbl_current_path.configure(text=format_display_path(str(target_path)))

        self.live_files_cnt = 0
        self.live_dirs_cnt = 0
        self.live_bytes = 0
        self.live_current_path = str(target_path)

        # Очищення дерев та попередніх структур даних для вивільнення RAM
        for tree in (self.tree_view, self.top_tree, self.ext_tree):
            children = tree.get_children()
            if children:
                tree.delete(*children)

        if self.root_node:
            _clear_dir_tree(self.root_node)
            self.root_node = None

        self.node_cache.clear()
        self.top_files.clear()
        self.ext_stats.clear()
        gc.collect()

        if self._poll_after_id:
            try:
                self.after_cancel(self._poll_after_id)
            except Exception:
                pass
            self._poll_after_id = None

        # Запускаємо опитування прогресу з боку GUI через after (Pull-модель)
        self._poll_after_id = self.after(self.poll_interval_ms, self._poll_scan_progress)

        threading.Thread(target=self._scan_worker, args=(target_path,), daemon=True).start()

    def _stop_scan(self):
        if self.is_scanning:
            self.cancel_event.set()
            if self._poll_after_id:
                try:
                    self.after_cancel(self._poll_after_id)
                except Exception:
                    pass
                self._poll_after_id = None
            self.lbl_status.configure(text="Зупинка сканування...")

    def _poll_scan_progress(self):
        """Опитування стану сканування з боку GUI через after (Pull-модель)."""
        self._poll_after_id = None
        if not self.is_scanning or self.is_closed:
            return
        try:
            if self.winfo_exists():
                if self.live_current_path:
                    self.lbl_current_path.configure(text=format_display_path(self.live_current_path))
                sz_str = FileSystemService.format_size(self.live_bytes)
                self.lbl_live_stats.configure(
                    text=f"Файлів: {self.live_files_cnt:,} | Папок: {self.live_dirs_cnt:,} | Обсяг: {sz_str}"
                )
                self._poll_after_id = self.after(self.poll_interval_ms, self._poll_scan_progress)
        except Exception:
            pass

    def _scan_worker(self, target_path: Path):
        def on_progress(p: DiskAnalyzerProgress):
            self.live_current_path = p.current_path
            self.live_files_cnt = p.files_count
            self.live_dirs_cnt = p.dirs_count
            self.live_bytes = p.total_bytes

        result = DiskAnalyzerService.analyze(
            target_path=target_path,
            cancel_event=self.cancel_event,
            on_progress=on_progress
        )

        if not result or self.cancel_event.is_set() or self.is_closed:
            if result:
                _clear_dir_tree(result.root_node)
            return

        ui_dispatch.post(lambda: self._on_scan_completed(
            result.root_node,
            result.top_files,
            result.ext_stats,
            result.total_size,
            result.files_count,
            result.dirs_count
        ))

    def _on_scan_completed(
        self,
        root_node: DirNode,
        top_files: List[Tuple[int, str, Path]],
        ext_stats: Dict[str, Dict[str, Any]],
        total_size: int,
        files_cnt: int,
        dirs_cnt: int
    ):
        if self.is_closed:
            _clear_dir_tree(root_node)
            return

        self.is_scanning = False
        if self._poll_after_id:
            try:
                self.after_cancel(self._poll_after_id)
            except Exception:
                pass
            self._poll_after_id = None
        self.btn_scan.configure(state="normal")
        self.btn_stop.configure(state="disabled")

        self.root_node = root_node
        self.total_size = total_size
        self.total_files = files_cnt
        self.total_dirs = dirs_cnt

        status_prefix = "⏹ Зупинено користувачем" if self.cancel_event.is_set() else "✅ Сканування завершено"
        sz_formatted = FileSystemService.format_size(total_size)
        self.lbl_status.configure(text=f"{status_prefix}.")
        self.lbl_live_stats.configure(
            text=f"Файлів: {files_cnt:,} | Папок: {dirs_cnt:,} | Обсяг: {sz_formatted}"
        )
        self.lbl_scan_prefix.configure(text="📁 Каталог:")
        self.lbl_current_path.configure(text=format_display_path(str(self.current_path)))
        self.lbl_summary.configure(
            text=f"Всього зайнято: {sz_formatted} | Файлів: {files_cnt:,} | Підпапок: {dirs_cnt:,}"
        )

        # Заповнення Вкладки 1: Дерево папок
        self._populate_tree_root()

        # Заповнення Вкладки 2: ТОП-50 файлів
        for idx, (f_size, f_name, f_path) in enumerate(top_files, start=1):
            pct = (f_size / total_size * 100.0) if total_size > 0 else 0.0
            icon = get_file_icon(False, f_path.suffix)
            self.top_tree.insert(
                "",
                "end",
                values=(
                    idx,
                    f"{icon} {f_name}",
                    FileSystemService.format_size(f_size),
                    make_percent_bar(pct),
                    str(f_path.parent)
                ),
                tags=(str(f_path),)
            )

        # Заповнення Вкладки 3: Розподіл розширень
        sorted_exts = sorted(ext_stats.items(), key=lambda x: x[1]["size"], reverse=True)
        for ext, data in sorted_exts:
            pct = (data["size"] / total_size * 100.0) if total_size > 0 else 0.0
            cat = EXTENSION_CATEGORIES.get(ext, "Інше")
            self.ext_tree.insert(
                "",
                "end",
                values=(
                    ext,
                    cat,
                    FileSystemService.format_size(data["size"]),
                    make_percent_bar(pct),
                    f"{data['count']:,}"
                )
            )

    # ---------------- Заповнення TreeView папок ----------------
    def _populate_tree_root(self):
        if not self.root_node:
            return

        r = self.root_node
        pct_str = make_percent_bar(100.0)
        root_id = self.tree_view.insert(
            "",
            "end",
            text=f"📁 {r.name}",
            values=(
                FileSystemService.format_size(r.size),
                pct_str,
                f"{r.files_count:,}",
                f"{len(r.subdirs):,}"
            ),
            open=True
        )
        self.node_cache[root_id] = r
        self._populate_subnodes(root_id, r)

    def _populate_subnodes(self, parent_id: str, node: DirNode):
        # Сортуємо підпапки за обсягом від найбільшої до найменшої
        sorted_subdirs = sorted(node.subdirs.values(), key=lambda x: x.size, reverse=True)
        base_size = self.root_node.size if self.root_node and self.root_node.size > 0 else 1

        for sub in sorted_subdirs:
            pct = (sub.size / base_size * 100.0)
            node_id = self.tree_view.insert(
                parent_id,
                "end",
                text=f"📁 {sub.name}",
                values=(
                    FileSystemService.format_size(sub.size),
                    make_percent_bar(pct),
                    f"{sub.files_count:,}",
                    f"{len(sub.subdirs):,}"
                )
            )
            self.node_cache[node_id] = sub
            # Якщо є підпапки — додаємо тимчасовий маркер для лінивого завантаження
            if sub.subdirs:
                dummy_id = self.tree_view.insert(node_id, "end", text="завантаження...")
                self.node_cache[dummy_id] = None

    def _on_tree_node_open(self, event):
        item_id = self.tree_view.focus()
        node = self.node_cache.get(item_id)
        if not node:
            return

        # Перевіряємо чи є тимчасовий маркер
        children = self.tree_view.get_children(item_id)
        if len(children) == 1 and self.tree_view.item(children[0], "text") == "завантаження...":
            self.tree_view.delete(children[0])
            self._populate_subnodes(item_id, node)

    # ---------------- Дії з виділеним елементом ----------------
    def _get_selected_target(self) -> Optional[Path]:
        current_tab_idx = self.notebook.index(self.notebook.select())

        if current_tab_idx == 0:  # Дерево папок
            sel = self.tree_view.selection()
            if sel:
                node = self.node_cache.get(sel[0])
                if node:
                    return node.path
        elif current_tab_idx == 1:  # ТОП-50 файлів
            sel = self.top_tree.selection()
            if sel:
                tags = self.top_tree.item(sel[0], "tags")
                if tags:
                    return Path(tags[0])
        return None

    def _go_to_selected(self):
        target = self._get_selected_target()
        if target and target.exists():
            if self.on_go_to_file:
                self.on_go_to_file(target)
            self._on_close()

    def _view_selected(self):
        target = self._get_selected_target()
        if target and target.exists() and target.is_file():
            FileViewerDialog(self, target, self.theme)

    def _delete_selected(self):
        target = self._get_selected_target()
        if not target or not target.exists():
            return

        item_type = "папку" if target.is_dir() else "файл"
        if not messagebox.askyesno(
            "Видалення в Кошик",
            f"Перемістити {item_type} до Кошика Windows?\n\n{target}",
            parent=self
        ):
            return

        err = FileSystemService.send_to_recycle_bin([target])
        if err:
            messagebox.showerror("Помилка видалення", err, parent=self)
        else:
            messagebox.showinfo("Видалено", f"Елемент успішно переміщено до Кошика:\n{target.name}", parent=self)
            self._start_scan()

    def _cleanup_memory(self):
        """Звільняє великі структури даних та повертає пам'ять операційній системі."""
        if self._poll_after_id:
            try:
                self.after_cancel(self._poll_after_id)
            except Exception:
                pass
            self._poll_after_id = None

        self.node_cache.clear()
        if self.root_node:
            _clear_dir_tree(self.root_node)
            self.root_node = None

        self.top_files.clear()
        self.ext_stats.clear()

        try:
            for tree in (self.tree_view, self.top_tree, self.ext_tree):
                if tree.winfo_exists():
                    children = tree.get_children()
                    if children:
                        tree.delete(*children)
        except Exception:
            pass

        # Безпечно повертаємо невикористовувану купу системі без фрізів
        release_unused_memory()

    def _on_close(self):
        self.is_closed = True
        self._stop_scan()
        self._cleanup_memory()
        self.destroy()
