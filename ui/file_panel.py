"""
Компонент файлової панелі:
- Верхній блок: вибір дисків (кнопки C:, D: тощо), вільне місце, рядок адреси [..], [=].
- Вкладка 1: "Файли" (Treeview, сортування, маркування Insert/Space, швидкий пошук Alt+letter, інфо-рядок).
- Вкладка 2: "Консоль" (TerminalPanel).
Розташування виключно за допомогою методу grid.
"""
import fnmatch
import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from typing import Dict, Any, List, Set, Callable, Optional, Iterable
from core.models import FileItem
from core import ui_dispatch
from services.fs_service import FileSystemService, matches_pattern_mask, calculate_folder_stats
from ui.terminal_panel import TerminalPanel
from ui.quick_view_panel import QuickViewPanel

class FilePanel(tk.Frame):
    """Окрема панель менеджера (ліва або права)."""

    @staticmethod
    def get_fallback_root() -> Path:
        """Повертає запасну кореневу папку (C:\\ у Windows або / в інших ОС)."""
        if sys.platform == "win32":
            c_root = Path("C:\\")
            if c_root.exists():
                return c_root
        return Path("/")

    @classmethod
    def resolve_initial_path(cls, initial_path: Optional[Path]) -> Path:
        """Перевіряє, чи існує початковий шлях і чи є він каталогом; інакше повертає C:\\."""
        try:
            if initial_path is not None:
                raw_str = str(initial_path).strip()
                if raw_str:
                    p = Path(raw_str)
                    if p.exists() and p.is_dir():
                        return p
        except Exception:
            pass
        return cls.get_fallback_root()

    def __init__(
        self,
        parent,
        panel_id: str,  # "left" або "right"
        initial_path: Optional[Path],
        theme: Dict[str, Any],
        config_mgr,
        on_focus_callback: Callable[["FilePanel"], None],
        on_equalize_request: Optional[Callable[["FilePanel"], None]] = None,
        on_selection_callback: Optional[Callable[["FilePanel"], None]] = None,
        on_command_finished: Optional[Callable[[], None]] = None
    ):
        super().__init__(parent, bg=theme["bg"], relief="groove", borderwidth=2)
        self.panel_id = panel_id
        self.current_path = self.resolve_initial_path(initial_path)
        self.theme = theme
        self.config_mgr = config_mgr
        self.on_focus_callback = on_focus_callback
        self.on_equalize_request = on_equalize_request
        self.on_selection_callback = on_selection_callback
        self.on_command_finished = on_command_finished

        self.is_quick_view_active = False
        self.quickview_panel: Optional[QuickViewPanel] = None
        self._on_quick_view_closed: Optional[Callable[[], None]] = None

        self.items: List[FileItem] = []
        self._items_by_path: Dict[Path, FileItem] = {}
        self._total_count: int = 0
        self._total_size: int = 0
        self.marked_paths: Set[Path] = set()
        self.is_active = False

        # Параметри сортування
        self.sort_col = "name"
        self.sort_reverse = False

        # Кнопки дисків
        self.current_drives: List[str] = []
        self.drive_buttons: List[tk.Button] = []

        # Швидкий пошук Alt+letter
        self.quick_search_buffer = ""
        self.quick_search_timer = None

        # Стан блокового виділення клавішею Shift
        self._shift_anchor_idx: Optional[int] = None
        self._shift_base_marked: Optional[Set[Path]] = None
        self._shift_mode: Optional[str] = None  # "mark" або "unmark"
        self._shift_prev_range: Optional[tuple] = None

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_ui()
        self.refresh()
        self._schedule_drive_check()

    def set_active(self, active: bool):
        """Зміна статусу активної панелі."""
        self.is_active = active
        border_col = self.theme["active_panel_border"] if active else self.theme["inactive_panel_border"]
        self.configure(highlightbackground=border_col, highlightcolor=border_col, highlightthickness=2)
        title_prefix = "► " if active else "  "
        self.lbl_panel_title.configure(text=f"{title_prefix}{'Ліва панель' if self.panel_id == 'left' else 'Права панель'}")

    def _build_ui(self):
        t = self.theme

        # Рядок 0: Панель дисків та мітка вільного місця
        self.drives_frame = tk.Frame(self, bg=t["toolbar_bg"], padx=4, pady=2)
        self.drives_frame.grid(row=0, column=0, sticky="ew")
        self.drives_frame.grid_columnconfigure(2, weight=1)
        self.drives_frame.bind("<Button-1>", lambda e: self.on_focus_callback(self))

        self.lbl_panel_title = tk.Label(
            self.drives_frame,
            text=f"{'Ліва панель' if self.panel_id == 'left' else 'Права панель'}",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"] - 1, "bold")
        )
        self.lbl_panel_title.grid(row=0, column=0, padx=(2, 6))

        # Контейнер для кнопок дисків
        self.drive_btns_frame = tk.Frame(self.drives_frame, bg=t["toolbar_bg"])
        self.drive_btns_frame.grid(row=0, column=1, sticky="w")
        self._update_drives()

        # Вільне місце на диску
        self.lbl_free_space = tk.Label(
            self.drives_frame,
            text="",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"] - 1),
            anchor="e"
        )
        self.lbl_free_space.grid(row=0, column=2, sticky="e", padx=4)

        # Рядок 1: Адресний рядок, кнопка [..] та [=]
        self.path_frame = tk.Frame(self, bg=t["header_bg"], padx=4, pady=3)
        self.path_frame.grid(row=1, column=0, sticky="ew")
        self.path_frame.grid_columnconfigure(1, weight=1)
        self.path_frame.bind("<Button-1>", lambda e: self.on_focus_callback(self))

        self.btn_up = tk.Button(
            self.path_frame,
            text="[..]",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"] - 1, "bold"),
            command=self.go_up,
            relief="groove",
            padx=5
        )
        self.btn_up.grid(row=0, column=0, padx=(0, 4))

        self.entry_path = tk.Entry(
            self.path_frame,
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            insertbackground=t["panel_fg"],
            font=(t["font_family"], t["font_size"])
        )
        self.entry_path.grid(row=0, column=1, sticky="ew")
        self.entry_path.bind("<Return>", lambda e: self._on_path_entered())
        self.entry_path.bind("<Button-1>", lambda e: self.on_focus_callback(self))

        self.btn_equal = tk.Button(
            self.path_frame,
            text="[=]",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"] - 1, "bold"),
            command=self._on_equalize,
            relief="groove",
            padx=4,
            help_text="Зрівняти шлях з іншою панеллю" if hasattr(tk, "help_text") else None
        )
        self.btn_equal.grid(row=0, column=2, padx=(4, 0))

        # Рядок 2: Вкладки (Notebook: Файли та Консоль)
        self.notebook = ttk.Notebook(self)
        self.notebook.grid(row=2, column=0, sticky="nsew")
        self.notebook.bind("<Button-1>", lambda e: self.on_focus_callback(self))
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        # Вкладка 1: Файли
        tab_files = self.tab_files = tk.Frame(self.notebook, bg=t["panel_bg"])
        self.tab_files.grid_rowconfigure(0, weight=1)
        self.tab_files.grid_columnconfigure(0, weight=1)
        self.notebook.add(self.tab_files, text=" 📁 Файли ")

        # Treeview зі скролбаром
        columns = ("name", "ext", "size", "date")
        self.tree = ttk.Treeview(self.tab_files, columns=columns, show="headings", selectmode="browse")
        self._update_headers()

        # Налаштування колонок: 'name' динамічно розширюється, інші мають фіксовану компактну ширину
        self.tree.column("name", width=220, minwidth=120, stretch=True, anchor="w")
        self.tree.column("ext", width=65, minwidth=55, stretch=False, anchor="center")
        self.tree.column("size", width=85, minwidth=70, stretch=False, anchor="e")
        self.tree.column("date", width=140, minwidth=120, stretch=False, anchor="center")

        self.tree.grid(row=0, column=0, sticky="nsew")

        scroll_y = tk.Scrollbar(self.tab_files, orient="vertical", command=self.tree.yview)
        scroll_y.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll_y.set)

        # Теги для відображення позначених файлів
        self.tree.tag_configure("marked", foreground=t["marked_fg"], font=(t["font_family"], t["font_size"], "bold"))
        self.tree.tag_configure("dir", font=(t["font_family"], t["font_size"], "bold"))

        # Події Treeview
        self.tree.bind("<Double-1>", lambda e: self.open_selected())
        self.tree.bind("<Return>", lambda e: self._on_enter(e))
        self.tree.bind("<KP_Enter>", lambda e: self._on_enter(e))
        self.tree.bind("<Shift-Return>", lambda e: self._on_shift_enter(e))
        self.tree.bind("<Shift-KP_Enter>", lambda e: self._on_shift_enter(e))
        self.bind("<Shift-Return>", lambda e: self._on_shift_enter(e))
        self.bind("<Shift-KP_Enter>", lambda e: self._on_shift_enter(e))
        self.tree.bind("<BackSpace>", lambda e: self.go_up())
        self.tree.bind("<space>", lambda e: self.toggle_mark_selected())
        self.tree.bind("<Insert>", lambda e: self.toggle_mark_and_down())
        self.tree.bind("<Home>", lambda e: self.go_home())
        self.tree.bind("<KP_Home>", lambda e: self.go_home())
        self.tree.bind("<End>", lambda e: self.go_end())
        self.tree.bind("<KP_End>", lambda e: self.go_end())
        self.tree.bind("<Button-1>", lambda e: self._on_clicked())
        self.tree.bind("<<TreeviewSelect>>", self._on_treeview_select)

        # Виділення/зняття виділення блоком через Shift + стрілки / Home / End / PgUp / PgDn / Click
        for key in ("<Shift-Up>", "<Shift-KP_Up>", "<Shift-KP_8>"):
            self.tree.bind(key, lambda e: self.shift_select_up())
        for key in ("<Shift-Down>", "<Shift-KP_Down>", "<Shift-KP_2>"):
            self.tree.bind(key, lambda e: self.shift_select_down())
        for key in ("<Shift-Home>", "<Shift-KP_Home>", "<Shift-KP_7>"):
            self.tree.bind(key, lambda e: self.shift_select_home())
        for key in ("<Shift-End>", "<Shift-KP_End>", "<Shift-KP_1>"):
            self.tree.bind(key, lambda e: self.shift_select_end())
        for key in ("<Shift-Prior>", "<Shift-KP_Prior>", "<Shift-KP_9>"):
            self.tree.bind(key, lambda e: self.shift_select_page_up())
        for key in ("<Shift-Next>", "<Shift-KP_Next>", "<Shift-KP_3>"):
            self.tree.bind(key, lambda e: self.shift_select_page_down())

        self.tree.bind("<Shift-Button-1>", lambda e: self.shift_select_click(e))

        # Скидання anchor при звичайній навігації клавішами без Shift
        for key in ("<Up>", "<KP_Up>", "<Down>", "<KP_Down>", "<Prior>", "<KP_Prior>", "<Next>", "<KP_Next>"):
            self.tree.bind(key, lambda e: self._reset_shift_anchor(), add="+")

        # Рядок швидкого пошуку Alt+letter (спливає внизу списку)
        self.search_banner = tk.Frame(self.tab_files, bg=t["header_bg"], padx=4, pady=2)
        self.search_banner.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.search_banner.grid_remove()  # спочатку схований

        self.lbl_search_banner = tk.Label(
            self.search_banner,
            text="",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=(t["font_family"], t["font_size"], "bold")
        )
        self.lbl_search_banner.grid(row=0, column=0, sticky="w")

        # Вкладка 2: Консоль
        self.terminal = TerminalPanel(
            self.notebook,
            current_path=self.current_path,
            theme=t,
            history=self.config_mgr.get("command_history", []),
            on_history_update=lambda cmd: self.config_mgr.add_command(cmd),
            on_dir_change=lambda new_p: self.navigate_to(new_p),
            shell=self.config_mgr.get("shell", "cmd"),
            on_focus=lambda: self.on_focus_callback(self),
            on_command_finished=self._on_terminal_command_finished
        )
        self.notebook.add(self.terminal, text=" 💻 Консоль ")

        # Рядок 3: Інформаційний рядок стану
        self.status_bar = tk.Label(
            self,
            text="Завантаження...",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"] - 1),
            anchor="w",
            padx=6,
            pady=3
        )
        self.status_bar.grid(row=3, column=0, sticky="ew")

    def _on_clicked(self):
        self._reset_shift_anchor()
        self.on_focus_callback(self)

    def _on_terminal_command_finished(self):
        """Оновлення файлових панелей після завершення команди в консолі."""
        if self.on_command_finished:
            self.on_command_finished()
        else:
            self.refresh()

    def _on_treeview_select(self, event=None):
        """Сповіщення про зміну виділеного рядка у списку файлів."""
        if self.on_selection_callback:
            self.on_selection_callback(self)

    def focus_current_widget(self):
        """Встановлює фокус на активний віджет панелі (дерево файлів, QuickView або поле введення консолі)."""
        try:
            current_tab = self.notebook.select()
            if self.is_quick_view_active and self.quickview_panel and current_tab == str(self.quickview_panel):
                self.quickview_panel.focus_content()
            elif self.notebook.index("current") == 1:
                self.terminal.entry_cmd.focus_set()
            else:
                self.tree.focus_set()
        except Exception:
            self.tree.focus_set()

    def _on_tab_changed(self, event=None):
        """Реакція на перемикання вкладок (Файли / Консоль / Швидкий перегляд)."""
        if self.is_quick_view_active and self.quickview_panel:
            selected_tab = self.notebook.select()
            if selected_tab != str(self.quickview_panel):
                if self._on_quick_view_closed:
                    self._on_quick_view_closed()
                else:
                    self.hide_quick_view()
        self.on_focus_callback(self)
        self.after_idle(self.focus_current_widget)

    def show_quick_view(self, on_close: Callable[[], None], on_tab_out: Callable[[], None]):
        """Активує та відображає вкладку швидкого перегляду QuickView у цій панелі."""
        self._on_quick_view_closed = on_close
        if self.quickview_panel is None:
            self.quickview_panel = QuickViewPanel(
                self.notebook,
                theme=self.theme,
                on_close=on_close,
                on_tab_out=on_tab_out
            )
        else:
            self.quickview_panel.on_close = on_close
            self.quickview_panel.on_tab_out = on_tab_out

        tabs = self.notebook.tabs()
        if str(self.quickview_panel) not in tabs:
            self.notebook.add(self.quickview_panel, text=" 👁️ Швидкий перегляд ")

        self.is_quick_view_active = True
        self.notebook.select(self.quickview_panel)

    def hide_quick_view(self):
        """Вимикає вкладку швидкого перегляду та повертає звичайний список файлів."""
        if self.is_quick_view_active and self.quickview_panel:
            self.quickview_panel.stop()
            tabs = self.notebook.tabs()
            if str(self.quickview_panel) in tabs:
                self.notebook.forget(self.quickview_panel)
            self.is_quick_view_active = False
            self.notebook.select(self.tab_files)

    def update_quick_view(self, item, current_path: Path):
        """Передає новий обраний елемент у QuickView з 1-секундним дебаунсом."""
        if self.is_quick_view_active and self.quickview_panel:
            self.quickview_panel.schedule_preview(item, current_path)

    def is_quick_view_focused(self, widget=None) -> bool:
        """Перевіряє, чи фокус зараз знаходиться всередині QuickView."""
        if not self.is_quick_view_active or not self.quickview_panel:
            return False
        if widget is None:
            widget = self.focus_get()
        if not widget:
            return False
        curr = widget
        while curr:
            if curr == self.quickview_panel:
                return True
            curr = getattr(curr, "master", None)
        return False

    def focus_quick_view(self):
        """Передає фокус у QuickView для скролінгу тексту/Hex клавіатурою."""
        if self.is_quick_view_active and self.quickview_panel:
            self.quickview_panel.focus_content()

    def _on_equalize(self):
        if self.on_equalize_request:
            self.on_equalize_request(self)

    def _on_path_entered(self):
        raw = self.entry_path.get().strip()
        p = Path(raw)
        if p.exists() and p.is_dir():
            self.navigate_to(p)
        else:
            messagebox.showerror("Помилка", f"Каталог не знайдено:\n{raw}", parent=self)
            self.entry_path.delete(0, tk.END)
            self.entry_path.insert(0, str(self.current_path))

    def navigate_to(self, folder_path: Path):
        """Перехід у вказаний каталог."""
        try:
            folder_path = folder_path.resolve()
            if not folder_path.exists() or not folder_path.is_dir():
                return
            self.current_path = folder_path
            self._reset_shift_anchor()
            self.marked_paths.clear()
            self.refresh()
            self.terminal.set_current_path(self.current_path)
            # Оновлюємо конфігурацію
            if self.panel_id == "left":
                self.config_mgr.set("left_path", str(self.current_path))
            else:
                self.config_mgr.set("right_path", str(self.current_path))
        except Exception as e:
            messagebox.showerror("Помилка навігації", str(e), parent=self)

    def get_panel_state(self) -> Dict[str, Any]:
        """Повертає знімок стану панелі в пам'яті (шлях, елементи, сортування, виділення, курсор)."""
        sel_item = self.get_selected_item()
        return {
            "current_path": self.current_path,
            "items": list(self.items),
            "sort_col": self.sort_col,
            "sort_reverse": self.sort_reverse,
            "marked_paths": set(self.marked_paths),
            "selected_name": sel_item.name if sel_item else None
        }

    def apply_panel_state(self, state: Dict[str, Any]):
        """
        Застосовує стан іншої панелі без повторного звернення до диска (zero-I/O swap).
        """
        self.current_path = state["current_path"]
        self.items = list(state["items"])
        self._recalculate_folder_totals()
        self.sort_col = state["sort_col"]
        self.sort_reverse = state["sort_reverse"]
        self.marked_paths = set(state["marked_paths"])
        self._reset_shift_anchor()

        # 1. Оновлюємо поле шляху
        self.entry_path.delete(0, tk.END)
        self.entry_path.insert(0, str(self.current_path))

        # 2. Оновлюємо кнопки дисків та вільне місце
        self._update_drives()
        free_space = FileSystemService.get_disk_free_space(str(self.current_path))
        self.lbl_free_space.configure(text=free_space)

        # 3. Оновлюємо заголовки сортування
        self._update_headers()

        # 4. Очищуємо та заповнюємо дерево рядками (пакетно в один прохід)
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)
        self._populate_tree()

        # 5. Відновлюємо теги виділених рядків та рядок стану
        self._refresh_row_tags()
        self._update_status()

        # 6. Відновлюємо вибраний елемент
        sel_name = state.get("selected_name")
        if sel_name:
            self._select_item_by_name(sel_name)

        # 7. Синхронізуємо шлях терміналу
        self.terminal.set_current_path(self.current_path)

        # 8. Оновлюємо конфігурацію в пам'яті
        if self.panel_id == "left":
            self.config_mgr.set("left_path", str(self.current_path))
        else:
            self.config_mgr.set("right_path", str(self.current_path))

    def go_up(self):
        """Перехід на рівень вище."""
        parent = self.current_path.parent
        if parent != self.current_path:
            old_name = self.current_path.name
            self.navigate_to(parent)
            self._select_item_by_name(old_name)

    def go_home(self):
        """Перехід на перший елемент у списку (Home)."""
        self._reset_shift_anchor()
        children = self.tree.get_children()
        if children:
            first_item = children[0]
            self.tree.selection_set(first_item)
            self.tree.focus(first_item)
            self.tree.see(first_item)
        return "break"

    def go_end(self):
        """Перехід на останній елемент у списку (End)."""
        self._reset_shift_anchor()
        children = self.tree.get_children()
        if children:
            last_item = children[-1]
            self.tree.selection_set(last_item)
            self.tree.focus(last_item)
            self.tree.see(last_item)
        return "break"

    def _schedule_drive_check(self):
        """Періодична перевірка підключення/відключення дисків (USB-флешок тощо)."""
        self._update_drives()
        interval = self.config_mgr.get("drive_poll_interval_ms", 1500)
        if interval > 0:
            self.after(interval, self._schedule_drive_check)

    def _update_drives(self):
        """Динамічно оновлює кнопки дисків, якщо склад логічних дисків змінився."""
        new_drives = FileSystemService.get_available_drives()
        if new_drives == self.current_drives and self.drive_buttons:
            return

        self.current_drives = new_drives
        t = self.theme

        # Видаляємо застарілі кнопки
        for btn in self.drive_buttons:
            btn.destroy()
        self.drive_buttons.clear()

        # Створюємо актуальні кнопки для кожного знайденого диска
        for idx, drive in enumerate(self.current_drives):
            btn_drive = tk.Button(
                self.drive_btns_frame,
                text=f"[{drive}]",
                bg=t["toolbar_btn_bg"],
                fg=t["toolbar_fg"],
                activebackground=t.get("toolbar_btn_active", t["toolbar_btn_bg"]),
                font=(t["font_family"], t["font_size"] - 1, "bold"),
                command=lambda d=drive: self.navigate_to(Path(d + "\\")),
                relief="groove",
                padx=4,
                pady=1,
                cursor="hand2"
            )
            btn_drive.grid(row=0, column=idx, padx=1)
            self.drive_buttons.append(btn_drive)

        # Якщо поточний переглянутий диск відключили — безпечний перехід на C:\ або Home
        cur_drive = self.current_path.drive.upper()
        if cur_drive and cur_drive not in [d.upper() for d in self.current_drives]:
            fallback = Path("C:\\") if Path("C:\\").exists() else Path.home()
            self.navigate_to(fallback)

    def refresh(self):
        """Оновлення вмісту поточної папки та перевірка дисків."""
        self._reset_shift_anchor()
        self._update_drives()
        self.entry_path.delete(0, tk.END)
        self.entry_path.insert(0, str(self.current_path))

        # Оновлення вільного місця
        free_space = FileSystemService.get_disk_free_space(str(self.current_path))
        self.lbl_free_space.configure(text=free_space)

        # Очищення дерева (пакетне)
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)

        self.items, err = FileSystemService.list_directory(self.current_path)
        if err:
            self.status_bar.configure(text=f"⚠️ {err}")
            return

        # Синхронізація marked_paths: видаляємо шляхи, яких більше немає в каталозі (видалені/переміщені)
        current_valid_paths = {item.path for item in self.items if not item.is_up_dir}
        self.marked_paths.intersection_update(current_valid_paths)

        self._sort_items()
        self._populate_tree()
        self._recalculate_folder_totals()
        self._update_status()

    def _update_headers(self):
        """Оновлення підписів колонок із стрілочкою напрямку сортування (▲ / ▼)."""
        base_titles = {
            "name": "Ім'я файлу / каталогу",
            "ext": "Тип",
            "size": "Розмір",
            "date": "Дата зміни",
        }
        for col, title in base_titles.items():
            if col == self.sort_col:
                arrow = " ▼" if self.sort_reverse else " ▲"
                self.tree.heading(col, text=f"{title}{arrow}", command=lambda c=col: self._sort_by(c))
            else:
                self.tree.heading(col, text=title, command=lambda c=col: self._sort_by(c))

    def _sort_by(self, col: str):
        if self.sort_col == col:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_col = col
            self.sort_reverse = False

        self._update_headers()
        self._sort_items()
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)
        self._populate_tree()

    def _sort_items(self):
        """Сортування елементів (.. завжди на початку, папки перед файлами)."""
        up_items = [i for i in self.items if i.is_up_dir]
        dir_items = [i for i in self.items if i.is_dir and not i.is_up_dir]
        file_items = [i for i in self.items if not i.is_dir]

        def get_key(item: FileItem):
            if self.sort_col == "name":
                return item.name.lower()
            elif self.sort_col == "ext":
                return item.extension.lower()
            elif self.sort_col == "size":
                if item.is_dir:
                    return item.calculated_size if item.calculated_size is not None else -1
                return item.size
            elif self.sort_col == "date":
                return item.modified
            return item.name.lower()

        dir_items.sort(key=get_key, reverse=self.sort_reverse)
        file_items.sort(key=get_key, reverse=self.sort_reverse)
        self.items = up_items + dir_items + file_items

    def _populate_tree(self):
        for idx, item in enumerate(self.items):
            tags = []
            if item.path in self.marked_paths:
                tags.append("marked")
            elif item.is_dir:
                tags.append("dir")

            display_name = f"{item.icon} {item.name}"
            self.tree.insert(
                "",
                "end",
                iid=str(idx),
                values=(display_name, item.extension, item.formatted_size, item.formatted_date),
                tags=tuple(tags)
            )

        # Фокус на перший елемент
        children = self.tree.get_children()
        if children:
            self.tree.selection_set(children[0])
            self.tree.focus(children[0])

    def _recalculate_folder_totals(self):
        """Індексує елементи поточної папки та кешує підсумки (O(N) один раз при завантаженні)."""
        self._items_by_path = {i.path: i for i in self.items}
        self._total_count = sum(1 for i in self.items if not i.is_up_dir)
        self._total_size = sum(i.size for i in self.items if not i.is_dir)

    def _update_status(self):
        """Оновлює рядок стану без створення тимчасових списків (O(1) для папки, O(M) для відмічених)."""
        marked_count = len(self.marked_paths)
        if marked_count > 0:
            marked_size = sum(
                self._items_by_path[p].size
                for p in self.marked_paths
                if p in self._items_by_path and not self._items_by_path[p].is_dir
            )
            status_text = (
                f"Елементів: {self._total_count} ({FileSystemService.format_size(self._total_size)})"
                f" | Виділено: {marked_count} ({FileSystemService.format_size(marked_size)})"
            )
        else:
            status_text = f"Елементів: {self._total_count} ({FileSystemService.format_size(self._total_size)})"
        self.status_bar.configure(text=status_text)

    def get_selected_item(self) -> Optional[FileItem]:
        """Повертає поточний виділений елемент курсором."""
        sel = self.tree.selection()
        if not sel:
            return None
        idx = int(sel[0])
        if 0 <= idx < len(self.items):
            return self.items[idx]
        return None

    def calculate_selected_folder_size(self):
        """Розрахунок та запис загального розміру папки (F3)."""
        sel = self.tree.selection()
        if not sel:
            return

        target_indices = []
        cur_idx = int(sel[0]) if sel[0].isdigit() else -1

        if self.marked_paths:
            for idx, it in enumerate(self.items):
                if it.is_dir and not it.is_up_dir and it.path in self.marked_paths:
                    target_indices.append(idx)

        if not target_indices and 0 <= cur_idx < len(self.items):
            it = self.items[cur_idx]
            if it.is_dir and not it.is_up_dir:
                target_indices.append(cur_idx)

        for idx in target_indices:
            self._start_folder_size_calc(idx)

    def _start_folder_size_calc(self, idx: int):
        """Асинхронний розрахунок розміру папки у фоновому потоці з оновленням рядка в Treeview."""
        if not (0 <= idx < len(self.items)):
            return
        item = self.items[idx]
        iid = str(idx)
        folder_path = item.path

        if self.tree.exists(iid):
            vals = list(self.tree.item(iid, "values"))
            vals[2] = "⏳ Рахую..."
            self.tree.item(iid, values=vals)

        def worker():
            try:
                _, _, total_bytes = calculate_folder_stats(folder_path)
            except Exception:
                total_bytes = 0

            def update_ui():
                if idx < len(self.items) and self.items[idx].path == folder_path:
                    self.items[idx].calculated_size = total_bytes
                    formatted = FileSystemService.format_size(total_bytes)
                    if self.tree.exists(iid):
                        current_vals = list(self.tree.item(iid, "values"))
                        current_vals[2] = formatted
                        self.tree.item(iid, values=current_vals)

            ui_dispatch.post(update_ui)

        threading.Thread(target=worker, daemon=True).start()

    def get_items_for_operation(self) -> List[Path]:
        """
        Повертає позначені файли (якщо є) або поточний файл під курсором.
        Виключає елемент [..] та неіснуючі шляхи.
        """
        self.marked_paths = {p for p in self.marked_paths if p.exists()}
        if self.marked_paths:
            return list(self.marked_paths)
        cur = self.get_selected_item()
        if cur and not cur.is_up_dir and cur.path.exists():
            return [cur.path]
        return []

    def get_marked_items(self) -> List[FileItem]:
        """Повертає список позначених FileItem (виключаючи [..] та неіснуючі)."""
        self.marked_paths = {p for p in self.marked_paths if p.exists()}
        if not self.marked_paths:
            return []
        return [it for it in self.items if it.path in self.marked_paths and not it.is_up_dir]

    def _on_enter(self, event=None):
        """Обробник клавіші Enter (якщо затиснуто Shift — відкриття в Explorer)."""
        if event and (getattr(event, "state", 0) & 1):
            return self._on_shift_enter(event)
        self.open_selected()
        return "break"

    def _on_shift_enter(self, event=None):
        """Обробник Shift+Enter для відкриття папки або файлу у Windows Explorer."""
        self.open_in_explorer()
        return "break"

    def open_in_explorer(self):
        """Відкриття поточної/виділеної папки (включно з '..') або файлу у Windows Explorer (Shift+Enter)."""
        item = self.get_selected_item()
        if not item:
            target = self.current_path
        elif item.is_up_dir:
            target = item.path if item.path.exists() else self.current_path.parent
        elif item.is_dir:
            target = item.path
        else:
            target = item.path

        if not target.exists():
            return

        try:
            target_str = os.path.normpath(str(target))
            parent_dir = str(target.parent) if (item and not item.is_dir and not item.is_up_dir) else str(target)
            if sys.platform == "win32":
                if item and not item.is_dir and not item.is_up_dir:
                    subprocess.Popen(f'explorer /select,"{target_str}"', cwd=parent_dir)
                else:
                    try:
                        os.startfile(target_str, cwd=parent_dir)
                    except TypeError:
                        os.startfile(target_str)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", target_str if (item and (item.is_dir or item.is_up_dir)) else os.path.dirname(target_str)], cwd=parent_dir)
            else:
                subprocess.Popen(["xdg-open", target_str if (item and (item.is_dir or item.is_up_dir)) else os.path.dirname(target_str)], cwd=parent_dir)
        except Exception as e:
            messagebox.showerror("Помилка відкриття", f"Не вдалося відкрити у Windows Explorer:\n{e}", parent=self)

    def open_selected(self):
        """Відкриття папки або запуск файлу."""
        item = self.get_selected_item()
        if not item:
            return

        if item.is_up_dir:
            self.go_up()
        elif item.is_dir:
            self.navigate_to(item.path)
        else:
            # Запуск файлу за замовчуванням в ОС з робочим каталогом самої папки файлу
            try:
                folder_str = str(item.path.parent)
                if sys.platform == "win32":
                    try:
                        os.startfile(str(item.path), cwd=folder_str)
                    except TypeError:
                        import ctypes
                        res = ctypes.windll.shell32.ShellExecuteW(None, "open", str(item.path), None, folder_str, 1)
                        if res <= 32:
                            raise OSError(f"ShellExecuteW error: {res}")
                elif sys.platform == "darwin":
                    subprocess.Popen(["open", str(item.path)], cwd=folder_str)
                else:
                    subprocess.Popen(["xdg-open", str(item.path)], cwd=folder_str)
            except Exception as e:
                messagebox.showerror("Помилка запуску", str(e), parent=self)

    def toggle_mark_selected(self):
        """Маркування/зняття маркування поточного елемента."""
        self._reset_shift_anchor()
        item = self.get_selected_item()
        if not item or item.is_up_dir:
            return
        if item.path in self.marked_paths:
            self.marked_paths.remove(item.path)
        else:
            self.marked_paths.add(item.path)
        self._refresh_row_tags()
        self._update_status()

    def toggle_mark_and_down(self):
        """Маркування елемента клавішею Insert та перехід курсору вниз."""
        self._reset_shift_anchor()
        self.toggle_mark_selected()
        sel = self.tree.selection()
        if sel:
            next_item = self.tree.next(sel[0])
            if next_item:
                self.tree.selection_set(next_item)
                self.tree.focus(next_item)
                self.tree.see(next_item)

    @staticmethod
    def _matches_mask(name: str, is_dir: bool, mask_input: str, include_dirs: bool = True) -> bool:
        """Перевіряє відповідність імені елемента масці (через централізовану функцію matches_pattern_mask)."""
        return matches_pattern_mask(name, mask_input, is_dir=is_dir, include_dirs=include_dirs)

    def mark_by_mask(self, mask: str, select: bool, include_dirs: bool = True):
        """Виділення або зняття виділення за маскою."""
        self._reset_shift_anchor()
        for item in self.items:
            if item.is_up_dir:
                continue
            if self._matches_mask(item.name, item.is_dir, mask, include_dirs):
                if select:
                    self.marked_paths.add(item.path)
                else:
                    self.marked_paths.discard(item.path)
        self._refresh_row_tags()
        self._update_status()

    def _refresh_row_tags(self, indices: Optional[Iterable[int]] = None):
        """Оновлення тегів рядків (підсвічування виділення). Якщо indices передано, оновлює тільки вказані рядки."""
        if indices is None:
            indices = range(len(self.items))
        for idx in indices:
            if 0 <= idx < len(self.items):
                item = self.items[idx]
                tags = []
                if item.path in self.marked_paths:
                    tags.append("marked")
                elif item.is_dir:
                    tags.append("dir")
                self.tree.item(str(idx), tags=tuple(tags))

    # --- Блокове виділення клавішею Shift ---
    def _reset_shift_anchor(self, event=None):
        """Скидання початкової точки (anchor) блокового виділення."""
        self._shift_anchor_idx = None
        self._shift_base_marked = None
        self._shift_mode = None
        self._shift_prev_range = None

    def get_current_index(self) -> int:
        """Повертає числовий індекс поточного виділеного рядка."""
        sel = self.tree.selection()
        if sel and sel[0].isdigit():
            return int(sel[0])
        foc = self.tree.focus()
        if foc and foc.isdigit():
            return int(foc)
        children = self.tree.get_children()
        if children and children[0].isdigit():
            return int(children[0])
        return 0 if self.items else -1

    def _determine_shift_mode(self, start_idx: int, target_idx: int) -> str:
        """
        Визначає режим виділення: 'mark' (додавання) або 'unmark' (зняття).
        Якщо початковий елемент уже виділений — знімаємо виділення.
        Якщо курсор на [..] або невиділеному елементі, але всі файли цільового діапазону вже виділені — знімаємо виділення.
        В інших випадках — виділяємо.
        """
        if 0 <= start_idx < len(self.items):
            start_item = self.items[start_idx]
            if not start_item.is_up_dir and start_item.path in self.marked_paths:
                return "unmark"

        low = min(start_idx, target_idx)
        high = max(start_idx, target_idx)
        sub = [it for it in self.items[low:high + 1] if not it.is_up_dir]
        if sub and all(it.path in self.marked_paths for it in sub):
            return "unmark"

        return "mark"

    def _apply_shift_range(self, from_idx: int, to_idx: int):
        """
        Застосовує виділення/зняття виділення для діапазону між anchor_idx та to_idx.
        Зберігає раніше виділені елементи, що лежать за межами поточного жесту.
        """
        if not self.items:
            return

        to_idx = max(0, min(len(self.items) - 1, to_idx))

        if self._shift_anchor_idx is None:
            self._shift_anchor_idx = from_idx
            self._shift_base_marked = set(self.marked_paths)
            self._shift_mode = self._determine_shift_mode(from_idx, to_idx)
            self._shift_prev_range = (from_idx, from_idx)

        new_low = min(self._shift_anchor_idx, to_idx)
        new_high = max(self._shift_anchor_idx, to_idx)

        prev_low, prev_high = getattr(self, "_shift_prev_range", (new_low, new_high))
        dirty_low = min(prev_low, new_low)
        dirty_high = max(prev_high, new_high)
        self._shift_prev_range = (new_low, new_high)

        # Базовий набір виділених шляхів до початку поточного Shift-жесту
        new_marked = set(self._shift_base_marked)

        for i in range(new_low, new_high + 1):
            if 0 <= i < len(self.items):
                it = self.items[i]
                if not it.is_up_dir:
                    if self._shift_mode == "mark":
                        new_marked.add(it.path)
                    else:
                        new_marked.discard(it.path)

        self.marked_paths = new_marked
        self._refresh_row_tags(range(dirty_low, dirty_high + 1))
        self._update_status()

        # Переміщуємо курсор на цільовий рядок
        iid = str(to_idx)
        if self.tree.exists(iid):
            self.tree.selection_set(iid)
            self.tree.focus(iid)
            self.tree.see(iid)

    def shift_select_down(self):
        """Shift+Down: виділення/зняття виділення з переходом курсору вниз."""
        if not self.items:
            return "break"
        cur_idx = self.get_current_index()
        if cur_idx < 0:
            cur_idx = 0
        new_idx = min(len(self.items) - 1, cur_idx + 1)
        self._apply_shift_range(cur_idx, new_idx)
        return "break"

    def shift_select_up(self):
        """Shift+Up: виділення/зняття виділення з переходом курсору вгору."""
        if not self.items:
            return "break"
        cur_idx = self.get_current_index()
        if cur_idx < 0:
            cur_idx = 0
        new_idx = max(0, cur_idx - 1)
        self._apply_shift_range(cur_idx, new_idx)
        return "break"

    def shift_select_home(self):
        """Shift+Home: виділення/зняття виділення від поточної позиції до початку списку."""
        if not self.items:
            return "break"
        cur_idx = self.get_current_index()
        if cur_idx < 0:
            cur_idx = 0
        new_idx = 0
        self._apply_shift_range(cur_idx, new_idx)
        return "break"

    def shift_select_end(self):
        """Shift+End: виділення/зняття виділення від поточної позиції до кінця списку."""
        if not self.items:
            return "break"
        cur_idx = self.get_current_index()
        if cur_idx < 0:
            cur_idx = 0
        new_idx = len(self.items) - 1
        self._apply_shift_range(cur_idx, new_idx)
        return "break"

    def shift_select_page_up(self):
        """Shift+PgUp: виділення/зняття виділення на сторінку вгору."""
        if not self.items:
            return "break"
        cur_idx = self.get_current_index()
        if cur_idx < 0:
            cur_idx = 0
        new_idx = max(0, cur_idx - 15)
        self._apply_shift_range(cur_idx, new_idx)
        return "break"

    def shift_select_page_down(self):
        """Shift+PgDn: виділення/зняття виділення на сторінку вниз."""
        if not self.items:
            return "break"
        cur_idx = self.get_current_index()
        if cur_idx < 0:
            cur_idx = 0
        new_idx = min(len(self.items) - 1, cur_idx + 15)
        self._apply_shift_range(cur_idx, new_idx)
        return "break"

    def shift_select_click(self, event):
        """Shift+Click: виділення діапазону кліком миші."""
        if not self.items:
            return "break"
        row_id = self.tree.identify_row(event.y)
        if not row_id or not row_id.isdigit():
            return "break"
        target_idx = int(row_id)
        cur_idx = self.get_current_index()
        if cur_idx < 0:
            cur_idx = target_idx
        self._apply_shift_range(cur_idx, target_idx)
        return "break"

    def _select_item_by_name(self, name: str):
        for idx, item in enumerate(self.items):
            if item.name.lower() == name.lower():
                self.tree.selection_set(str(idx))
                self.tree.focus(str(idx))
                self.tree.see(str(idx))
                break

    # --- Швидкий пошук Alt+letter ---
    def handle_quick_search_char(self, char: str):
        """Обробка символу для швидкого пошуку Alt+letter."""
        self.quick_search_buffer += char.lower()
        self._show_quick_search()

        # Пошук елемента
        matched = False
        for idx, item in enumerate(self.items):
            if item.is_up_dir:
                continue
            if item.name.lower().startswith(self.quick_search_buffer):
                self.tree.selection_set(str(idx))
                self.tree.focus(str(idx))
                self.tree.see(str(idx))
                matched = True
                break

        # Скидання таймера очищення буфера
        if self.quick_search_timer:
            self.after_cancel(self.quick_search_timer)
        self.quick_search_timer = self.after(2000, self._hide_quick_search)

    def _show_quick_search(self):
        self.lbl_search_banner.configure(text=f"🔍 Швидкий пошук: {self.quick_search_buffer}*")
        self.search_banner.grid()

    def _hide_quick_search(self):
        self.quick_search_buffer = ""
        self.search_banner.grid_remove()

    def select_all(self):
        """Виділити всі елементи у поточній панелі (крім переходу [..])."""
        self._reset_shift_anchor()
        for item in self.items:
            if not item.is_up_dir:
                self.marked_paths.add(item.path)
        self._refresh_row_tags()
        self._update_status()

    def deselect_all(self):
        """Зняти виділення з усіх елементів."""
        self._reset_shift_anchor()
        self.marked_paths.clear()
        self._refresh_row_tags()
        self._update_status()

    def invert_selection(self):
        """Інвертувати виділення елементів у поточній панелі."""
        self._reset_shift_anchor()
        for item in self.items:
            if not item.is_up_dir:
                if item.path in self.marked_paths:
                    self.marked_paths.remove(item.path)
                else:
                    self.marked_paths.add(item.path)
        self._refresh_row_tags()
        self._update_status()

    def sort_by(self, col: str):
        """Зміна сортування за колонкою."""
        self._sort_by(col)

    def update_theme(self, theme: Dict[str, Any]):
        """Оновлення кольорів віджетів при зміні теми без повторного сканування диска та зі збереженням курсора."""
        self.theme = theme
        self.configure(bg=theme["bg"])
        self.drives_frame.configure(bg=theme["toolbar_bg"])
        self.drive_btns_frame.configure(bg=theme["toolbar_bg"])
        self.lbl_panel_title.configure(bg=theme["toolbar_bg"], fg=theme["toolbar_fg"])
        self.lbl_free_space.configure(bg=theme["toolbar_bg"], fg=theme["toolbar_fg"])
        for btn in self.drive_buttons:
            btn.configure(bg=theme["toolbar_btn_bg"], fg=theme["toolbar_fg"])
        self.path_frame.configure(bg=theme["header_bg"])
        self.btn_up.configure(bg=theme["toolbar_btn_bg"], fg=theme["toolbar_fg"])
        self.btn_equal.configure(bg=theme["toolbar_btn_bg"], fg=theme["toolbar_fg"])
        self.entry_path.configure(bg=theme["panel_bg"], fg=theme["panel_fg"], insertbackground=theme["panel_fg"])
        self.tab_files.configure(bg=theme["panel_bg"])
        self.search_banner.configure(bg=theme["header_bg"])
        self.lbl_search_banner.configure(bg=theme["header_bg"], fg=theme["header_fg"])
        self.status_bar.configure(bg=theme["toolbar_bg"], fg=theme["toolbar_fg"])
        self.tree.tag_configure("marked", foreground=theme["marked_fg"])
        self._refresh_row_tags()
        self.terminal.update_theme(theme)
        if self.quickview_panel:
            self.quickview_panel.update_theme(theme)
        self.set_active(self.is_active)
        self._update_headers()
