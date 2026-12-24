"""
Alt+F7: Діалог пошуку файлів та вмісту у файлах.
Підтримка регулярних виразів (RegEx) через модуль re для пошуку тексту та підрахунку кількості співпадінь.
Розташування елементів виключно за допомогою методу grid.
"""
import os
import sys
import gc
import re
import time
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path
from typing import Dict, Any, Callable, Optional
from core.models import FileItem
from core import ui_dispatch
from services.fs_service import format_display_path, release_unused_memory
from services.search_service import SearchService, SearchResult, SearchProgress
from ui.dialogs.viewer import FileViewerDialog
from ui.dialogs.window_utils import center_window


class SearchDialog(tk.Toplevel):
    """Діалогове вікно розширеного пошуку файлів та тексту."""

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
        self.start_path = start_path
        self.theme = theme
        self.on_go_to_file = on_go_to_file

        if poll_interval_ms is None:
            try:
                from config import ConfigManager
                poll_interval_ms = ConfigManager().get("scan_poll_interval_ms", 1000)
            except Exception:
                poll_interval_ms = 1000
        self.poll_interval_ms = max(50, int(poll_interval_ms))
        self.title("Alt+F7: Пошук файлів та вмісту")
        self.minsize(720, 520)
        self.configure(bg=theme["bg"])
        self.resizable(True, True)

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.is_searching = False
        self.is_closed = False
        self.stop_search_event = threading.Event()
        self.found_items = []
        self.live_root = ""
        self.live_file_count = 0
        self.live_scanned_dirs = 0
        self._poll_after_id: Optional[str] = None
        self._focus_after_id: Optional[str] = None

        self._build_ui()
        center_window(self, parent, width=900, height=620, make_transient=True)

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Escape>", lambda e: self._on_close())
        self.bind("<F3>", lambda e: self._view_selected())
        self.bind("<F11>", lambda e: self._toggle_maximize())
        self.bind("<Return>", self._on_return_key)

        # Фокус на поле введення маски файлів з виділенням тексту
        self.entry_mask.focus_set()
        self.entry_mask.selection_range(0, tk.END)
        self._focus_after_id = self.after(50, self._focus_entry_mask)

    def _focus_entry_mask(self):
        self._focus_after_id = None
        try:
            if not self.is_closed and self.winfo_exists() and hasattr(self, "entry_mask"):
                self.entry_mask.focus_set()
                self.entry_mask.selection_range(0, tk.END)
        except Exception:
            pass

    def _on_tree_return(self, event=None):
        """Обробка Enter на списку знайдених файлів."""
        if self.tree.selection():
            self._go_to_selected()
            return "break"
        self._start_search()
        return "break"

    def _on_return_key(self, event=None):
        """Обробка клавіші Enter для запуску пошуку або активації віджетів."""
        if event and event.widget:
            # Якщо Enter натиснуто на списку знайдених результатів
            if event.widget == self.tree:
                return self._on_tree_return(event)

            # Якщо Enter натиснуто на одній з кнопок дій (наприклад, Зупинити або Закрити)
            if isinstance(event.widget, tk.Button):
                event.widget.invoke()
                return "break"

        # В усіх інших випадках (поля введення, чекбокси, вікно) — запускаємо пошук
        self._start_search()
        return "break"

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

        # Рядок 0: Параметри пошуку
        params_frame = tk.LabelFrame(
            self,
            text=" Параметри пошуку ",
            bg=t["bg"],
            fg=t["fg"],
            font=(t["font_family"], t["font_size"], "bold"),
            padx=10,
            pady=8
        )
        params_frame.grid(row=0, column=0, sticky="ew", padx=8, pady=6)
        params_frame.grid_columnconfigure(1, weight=1)

        # Маска файлу
        lbl_mask = tk.Label(params_frame, text="Маска файлів:", bg=t["bg"], fg=t["fg"], font=(t["font_family"], t["font_size"]))
        lbl_mask.grid(row=0, column=0, sticky="w", pady=2)
        self.entry_mask = tk.Entry(params_frame, font=(t["font_family"], t["font_size"]))
        self.entry_mask.grid(row=0, column=1, sticky="ew", padx=5, pady=2)
        self.entry_mask.insert(0, "*.*")
        self.entry_mask.bind("<Return>", self._on_return_key)

        # Початковий каталог
        lbl_dir = tk.Label(params_frame, text="Шукати в папці:", bg=t["bg"], fg=t["fg"], font=(t["font_family"], t["font_size"]))
        lbl_dir.grid(row=1, column=0, sticky="w", pady=2)

        dir_box = tk.Frame(params_frame, bg=t["bg"])
        dir_box.grid(row=1, column=1, sticky="ew", padx=5, pady=2)
        dir_box.grid_columnconfigure(0, weight=1)

        self.entry_dir = tk.Entry(dir_box, font=(t["font_family"], t["font_size"]))
        self.entry_dir.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.entry_dir.insert(0, str(self.start_path))
        self.entry_dir.bind("<KeyRelease>", self._on_dir_entry_changed)
        self.entry_dir.bind("<Return>", self._on_return_key)

        btn_browse = tk.Button(
            dir_box,
            text="📁 Огляд...",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"] - 1),
            command=self._browse_dir,
            padx=6,
            cursor="hand2"
        )
        btn_browse.grid(row=0, column=1)

        # Текст у файлі
        lbl_text = tk.Label(params_frame, text="Містить текст:", bg=t["bg"], fg=t["fg"], font=(t["font_family"], t["font_size"]))
        lbl_text.grid(row=2, column=0, sticky="w", pady=2)
        self.entry_text = tk.Entry(params_frame, font=(t["font_family"], t["font_size"]))
        self.entry_text.grid(row=2, column=1, sticky="ew", padx=5, pady=2)
        self.entry_text.bind("<Return>", self._on_return_key)

        # Опції чекбоксів
        options_frame = tk.Frame(params_frame, bg=t["bg"])
        options_frame.grid(row=3, column=1, sticky="w", pady=4)

        self.var_subdirs = tk.BooleanVar(value=True)
        chk_subdirs = tk.Checkbutton(
            options_frame,
            text="Включаючи підпапки",
            variable=self.var_subdirs,
            bg=t["bg"],
            fg=t["fg"],
            selectcolor=t["panel_bg"],
            activebackground=t["bg"],
            activeforeground=t["fg"],
            cursor="hand2"
        )
        chk_subdirs.grid(row=0, column=0, sticky="w", padx=(0, 15))

        self.var_case = tk.BooleanVar(value=False)
        chk_case = tk.Checkbutton(
            options_frame,
            text="Враховувати регістр",
            variable=self.var_case,
            bg=t["bg"],
            fg=t["fg"],
            selectcolor=t["panel_bg"],
            activebackground=t["bg"],
            activeforeground=t["fg"],
            cursor="hand2"
        )
        chk_case.grid(row=0, column=1, sticky="w", padx=(0, 15))

        self.var_regex = tk.BooleanVar(value=False)
        chk_regex = tk.Checkbutton(
            options_frame,
            text="Регулярні вирази (RegEx)",
            variable=self.var_regex,
            bg=t["bg"],
            fg=t["fg"],
            selectcolor=t["panel_bg"],
            activebackground=t["bg"],
            activeforeground=t["fg"],
            cursor="hand2"
        )
        chk_regex.grid(row=0, column=2, sticky="w")

        # Рядок 1: Кнопки управління пошуком та відображення поточної папки
        ctrl_frame = tk.Frame(self, bg=t["bg"], padx=8)
        ctrl_frame.grid(row=1, column=0, sticky="ew", pady=(0, 4))
        ctrl_frame.grid_columnconfigure(2, weight=1)

        self.btn_search = tk.Button(
            ctrl_frame,
            text="🔍 Почати пошук",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"], "bold"),
            command=self._start_search,
            padx=12,
            cursor="hand2",
            default="active"
        )
        self.btn_search.grid(row=0, column=0, padx=4)

        self.btn_stop = tk.Button(
            ctrl_frame,
            text="⏹ Зупинити",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"]),
            command=self._stop_search,
            state="disabled",
            padx=10,
            cursor="hand2"
        )
        self.btn_stop.grid(row=0, column=1, padx=4)

        self.lbl_status = tk.Label(
            ctrl_frame,
            text="Готово до пошуку",
            bg=t["bg"],
            fg=t["fg"],
            font=(t["font_family"], t["font_size"] - 1),
            anchor="w"
        )
        self.lbl_status.grid(row=0, column=2, sticky="ew", padx=10)

        # Панель відображення поточної папки сканування
        path_box = tk.Frame(ctrl_frame, bg=t["panel_bg"], relief="sunken", bd=1)
        path_box.grid(row=1, column=0, columnspan=3, sticky="ew", padx=4, pady=(5, 2))
        path_box.grid_columnconfigure(1, weight=1)

        self.lbl_folder_prefix = tk.Label(
            path_box,
            text="📁 Поточна папка:",
            bg=t["panel_bg"],
            fg=t.get("active_panel_border", t.get("fkey_fg", "#00FFFF")),
            font=(t["font_family"], t["font_size"] - 1, "bold")
        )
        self.lbl_folder_prefix.grid(row=0, column=0, padx=(6, 4), pady=3, sticky="w")

        self.lbl_current_folder = tk.Label(
            path_box,
            text=format_display_path(str(self.start_path)),
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            font=(t["font_family"], t["font_size"] - 1),
            anchor="w"
        )
        self.lbl_current_folder.grid(row=0, column=1, padx=(0, 6), pady=3, sticky="ew")

        # Рядок 2: Список результатів (Treeview)
        res_frame = tk.Frame(self, bg=t["panel_bg"])
        res_frame.grid(row=2, column=0, sticky="nsew", padx=8, pady=4)
        res_frame.grid_rowconfigure(0, weight=1)
        res_frame.grid_columnconfigure(0, weight=1)

        columns = ("name", "folder", "size", "matches")
        self.tree = ttk.Treeview(res_frame, columns=columns, show="headings", selectmode="browse")
        self.tree.heading("name", text="Ім'я файлу")
        self.tree.heading("folder", text="Каталог")
        self.tree.heading("size", text="Розмір")
        self.tree.heading("matches", text="Збігів")

        self.tree.column("name", width=220, anchor="w", stretch=True)
        self.tree.column("folder", width=420, anchor="w", stretch=True)
        self.tree.column("size", width=85, anchor="e", stretch=False)
        self.tree.column("matches", width=75, anchor="center", stretch=False)

        self.tree.grid(row=0, column=0, sticky="nsew")

        scroll_y = tk.Scrollbar(res_frame, orient="vertical", command=self.tree.yview)
        scroll_y.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll_y.set)

        self.tree.bind("<Double-1>", lambda e: self._go_to_selected())
        self.tree.bind("<Return>", self._on_tree_return)

        # Рядок 3: Нижня панель дій
        bottom_frame = tk.Frame(self, bg=t["header_bg"], padx=8, pady=6)
        bottom_frame.grid(row=3, column=0, sticky="ew")
        bottom_frame.grid_columnconfigure(0, weight=1)

        self.lbl_bottom_stats = tk.Label(
            bottom_frame,
            text="Знайдено: 0 файлів",
            bg=t["header_bg"],
            fg=t.get("header_fg", t["fg"]),
            font=(t["font_family"], t["font_size"] - 1, "bold"),
            anchor="w"
        )
        self.lbl_bottom_stats.grid(row=0, column=0, sticky="w", padx=6)

        btn_box = tk.Frame(bottom_frame, bg=t["header_bg"])
        btn_box.grid(row=0, column=1, sticky="e")

        btn_view = tk.Button(
            btn_box,
            text="F3 Переглянути",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            command=self._view_selected,
            padx=8,
            cursor="hand2"
        )
        btn_view.grid(row=0, column=0, padx=4)

        btn_go = tk.Button(
            btn_box,
            text="↵ Перейти до файлу",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            command=self._go_to_selected,
            padx=8,
            cursor="hand2"
        )
        btn_go.grid(row=0, column=1, padx=4)

        btn_close = tk.Button(
            btn_box,
            text="Esc Закрити",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            command=self._on_close,
            padx=8,
            cursor="hand2"
        )
        btn_close.grid(row=0, column=2, padx=4)

    def _browse_dir(self):
        chosen = filedialog.askdirectory(
            initialdir=self.entry_dir.get().strip() or str(self.start_path),
            parent=self,
            title="Виберіть папку для пошуку"
        )
        if chosen:
            self.entry_dir.delete(0, tk.END)
            self.entry_dir.insert(0, chosen)
            self.lbl_current_folder.configure(text=format_display_path(chosen))

    def _on_dir_entry_changed(self, event=None):
        raw = self.entry_dir.get().strip()
        self.lbl_current_folder.configure(text=format_display_path(raw or "—"))

    def _start_search(self):
        if self.is_searching:
            return

        mask = self.entry_mask.get().strip() or "*.*"
        folder_str = self.entry_dir.get().strip()
        search_text = self.entry_text.get()
        recursive = self.var_subdirs.get()
        case_sensitive = self.var_case.get()
        use_regex = self.var_regex.get()

        search_root = Path(folder_str)
        if not search_root.exists() or not search_root.is_dir():
            messagebox.showerror("Помилка", f"Каталог не існує:\n{folder_str}", parent=self)
            return

        # Компіляція регулярного виразу при увімкненій опції
        regex_pattern = None
        if search_text and use_regex:
            flags = 0 if case_sensitive else re.IGNORECASE
            try:
                regex_pattern = re.compile(search_text, flags)
            except re.error as e:
                messagebox.showerror(
                    "Помилка RegEx",
                    f"Синтаксична помилка у регулярному виразі:\n{e}",
                    parent=self
                )
                return

        # Очищення дерева
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)
        self.found_items.clear()

        self.is_searching = True
        self.stop_search_event.clear()
        self.btn_search.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.lbl_status.configure(text="🔍 Пошук розпочато...")
        self.lbl_current_folder.configure(text=format_display_path(str(search_root)))
        self.lbl_bottom_stats.configure(text="Знайдено: 0 файлів")

        if self._poll_after_id:
            try:
                self.after_cancel(self._poll_after_id)
            except Exception:
                pass
            self._poll_after_id = None

        self.live_root = str(search_root)
        self.live_file_count = 0
        self.live_scanned_dirs = 0

        # Опитування прогресу з боку GUI через after (Pull-модель)
        self._poll_after_id = self.after(self.poll_interval_ms, self._poll_search_progress)

        def on_item_found(res: SearchResult, fc: int):
            if self.is_closed:
                return
            self.live_file_count = fc
            matches_display = str(res.matches_count) if search_text else "-"
            item_data = (res.filename, res.dir_path, res.formatted_size, matches_display, res.path)
            self.found_items.append(res.path)
            ui_dispatch.post(lambda d=item_data, count=fc: self._add_result_row(d, count))

        def on_progress(p: SearchProgress):
            self.live_root = p.current_folder
            self.live_file_count = p.found_count
            self.live_scanned_dirs = p.scanned_dirs

        def on_finished(fc: int, tm: int, has_txt: bool, dirs: int):
            if not self.is_closed:
                ui_dispatch.post(lambda: self._search_finished(fc, tm, has_txt, dirs))

        def worker():
            SearchService.search(
                search_root=search_root,
                mask=mask,
                search_text=search_text,
                recursive=recursive,
                case_sensitive=case_sensitive,
                use_regex=use_regex,
                stop_event=self.stop_search_event,
                on_item_found=on_item_found,
                on_progress=on_progress,
                on_finished=on_finished
            )

        t = threading.Thread(target=worker, daemon=True)
        t.start()

    def _poll_search_progress(self):
        """Опитування стану пошуку з боку GUI через after (Pull-модель)."""
        self._poll_after_id = None
        if not self.is_searching or self.is_closed:
            return
        try:
            if self.winfo_exists():
                if self.live_root:
                    self.lbl_current_folder.configure(text=format_display_path(self.live_root))
                self.lbl_status.configure(
                    text=f"🔍 Пошук... Знайдено: {self.live_file_count} (папок: {self.live_scanned_dirs})"
                )
                self.lbl_bottom_stats.configure(text=f"Знайдено: {self.live_file_count} файлів")
                self._poll_after_id = self.after(self.poll_interval_ms, self._poll_search_progress)
        except Exception:
            pass

    def _count_file_matches(
        self,
        path: Path,
        text: str,
        case_sensitive: bool,
        use_regex: bool,
        pattern: Optional[re.Pattern] = None
    ) -> int:
        """Делегування підрахунку збігів до сервісу SearchService."""
        return SearchService.count_file_matches(
            path=path,
            text=text,
            case_sensitive=case_sensitive,
            use_regex=use_regex,
            pattern=pattern
        )

    def _update_progress(self, current_folder: str, file_count: int, scanned_dirs: int):
        if not self.is_searching:
            return
        self.lbl_current_folder.configure(text=format_display_path(current_folder))
        self.lbl_status.configure(text=f"🔍 Пошук... Знайдено: {file_count} (папок: {scanned_dirs})")
        self.lbl_bottom_stats.configure(text=f"Знайдено: {file_count} файлів")

    def _add_result_row(self, item_data, file_count: int):
        filename, folder, formatted_size, matches_display, file_path = item_data
        item_id = self.tree.insert("", "end", values=(filename, folder, formatted_size, matches_display))
        self.tree.set(item_id, "folder", folder)
        self.lbl_bottom_stats.configure(text=f"Знайдено: {file_count} файлів")

    def _search_finished(self, total_files: int, total_matches: int, has_text_search: bool, total_dirs: int):
        self.is_searching = False
        if self._poll_after_id:
            try:
                self.after_cancel(self._poll_after_id)
            except Exception:
                pass
            self._poll_after_id = None

        self.btn_search.configure(state="normal")
        self.btn_stop.configure(state="disabled")

        if has_text_search:
            status_text = f"Знайдено файлів: {total_files} | Всього збігів: {total_matches}"
        else:
            status_text = f"Знайдено файлів: {total_files}"

        if self.stop_search_event.is_set():
            self.lbl_status.configure(text=f"⏹ Зупинено. {status_text}")
            self.lbl_current_folder.configure(text=f"Пошук зупинено користувачем (перевірено {total_dirs} папок)")
        else:
            self.lbl_status.configure(text=f"✅ Завершено. {status_text}")
            self.lbl_current_folder.configure(text=f"Пошук завершено (перевірено {total_dirs} папок)")

        self.lbl_bottom_stats.configure(text=f"Всього знайдено: {total_files} файлів")

    def _stop_search(self):
        if self._poll_after_id:
            try:
                self.after_cancel(self._poll_after_id)
            except Exception:
                pass
            self._poll_after_id = None
        if self.is_searching:
            self.stop_search_event.set()

    def _get_selected_path(self) -> Optional[Path]:
        selected = self.tree.selection()
        if not selected:
            return None
        values = self.tree.item(selected[0], "values")
        if values:
            filename = values[0]
            folder = values[1]
            return Path(folder) / filename
        return None

    def _view_selected(self):
        path = self._get_selected_path()
        if path and path.exists() and path.is_file():
            FileViewerDialog(self, path, self.theme)

    def _go_to_selected(self):
        path = self._get_selected_path()
        if path and path.exists():
            if self.on_go_to_file:
                self.on_go_to_file(path)
            self._on_close()

    def _cleanup_memory(self):
        """Ізольоване очищення ресурсів діалогу пошуку та повернення RAM операційній системі."""
        if self._focus_after_id:
            try:
                self.after_cancel(self._focus_after_id)
            except Exception:
                pass
            self._focus_after_id = None

        if self._poll_after_id:
            try:
                self.after_cancel(self._poll_after_id)
            except Exception:
                pass
            self._poll_after_id = None

        self.stop_search_event.set()
        self.found_items.clear()
        try:
            if hasattr(self, "tree") and self.tree.winfo_exists():
                children = self.tree.get_children()
                if children:
                    self.tree.delete(*children)
        except Exception:
            pass

        # Безпечно повертаємо невикористовувану купу системі без фрізів
        release_unused_memory()

    def destroy(self):
        self._cleanup_memory()
        super().destroy()

    def _on_close(self):
        self.is_closed = True
        self._stop_search()
        self.destroy()
