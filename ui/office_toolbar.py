"""
Рядок 0: Панель інструментів у стилі Ribbon з вкладками (ttk.Notebook).
Розбиття інструментів за тематичними вкладками: Основне, Утиліти, Навігація, Вигляд.
Розташування виключно за допомогою методу grid.
"""
import os
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Dict, Any, Callable, List, Optional

class OfficeToolbar(tk.Frame):
    """Верхня стрічкова панель інструментів (Ribbon) з вкладками ttk.Notebook."""

    def __init__(
        self,
        parent,
        theme: Dict[str, Any],
        actions: Dict[str, Callable],
        theme_changer: Callable[[str], None],
        theme_mgr: Optional[Any] = None
    ):
        super().__init__(parent, bg=theme["bg"])
        self.theme = theme
        self.actions = actions
        self.theme_changer = theme_changer
        self.theme_mgr = theme_mgr
        self.theme_keys_list: List[str] = []
        self._tabs: List[tk.Widget] = []
        self._groups: List[tk.LabelFrame] = []
        self._buttons: List[tk.Button] = []
        self._separators: List[tk.Frame] = []
        self._labels: List[tk.Label] = []
        self._boxes: List[tk.Frame] = []

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_ui()

    def _build_ui(self):
        t = self.theme
        self._tabs.clear()
        self._groups.clear()
        self._buttons.clear()
        self._separators.clear()
        self._labels.clear()
        self._boxes.clear()

        self.notebook = ttk.Notebook(self)
        self.notebook.grid(row=0, column=0, sticky="nsew")

        # ------------------ Вкладка 1: Основне (Файлові дії) ------------------
        tab_main = tk.Frame(self.notebook, bg=t["toolbar_bg"], padx=4, pady=3)
        tab_main.grid_rowconfigure(0, weight=1)
        self._tabs.append(tab_main)

        col = 0
        # Група: Операції з файлами
        grp_files = self._create_group(tab_main, "Операції з файлами", col)
        self._create_btn(grp_files, "📄 Перегляд", "F3", self.actions.get("F3"), 0, 0)
        self._create_btn(grp_files, "✏️ Правка", "F4", self.actions.get("F4"), 0, 1)
        self._create_btn(grp_files, "📝 Новий файл", "Shift+F4", self.actions.get("create_file"), 0, 2)
        self._create_btn(grp_files, "📋 Копіювати", "F5", self.actions.get("F5"), 0, 3)
        self._create_btn(grp_files, "✂️ Перенести", "F6", self.actions.get("F6"), 0, 4)
        self._create_btn(grp_files, "📁 Нова папка", "F7", self.actions.get("F7"), 0, 5)
        self._create_btn(grp_files, "🗑️ Видалити", "F8", self.actions.get("F8"), 0, 6)
        col += 1

        self._create_separator(tab_main, col)
        col += 1

        # Група: Виділення файлів
        grp_select = self._create_group(tab_main, "Виділення файлів", col)
        self._create_btn(grp_select, "➕ За маскою", "+", self.actions.get("mask_select"), 0, 0)
        self._create_btn(grp_select, "➖ Зняти маску", "-", self.actions.get("mask_deselect"), 0, 1)
        self._create_btn(grp_select, "☑️ Виділити все", "Ctrl+A", self.actions.get("select_all"), 0, 2)
        self._create_btn(grp_select, "🔄 Інвертувати", "*", self.actions.get("invert_selection"), 0, 3)
        col += 1

        self._create_separator(tab_main, col)
        col += 1

        # Група: Швидкий пошук
        grp_search = self._create_group(tab_main, "Швидкий пошук", col)
        self._create_btn(grp_search, "🔍 Пошук файлів", "Alt+F7", self.actions.get("search"), 0, 0)
        self._create_btn(grp_search, "👁️ Швидкий перегляд", "Ctrl+Q", self.actions.get("folder_stats"), 0, 1)
        col += 1

        tab_main.grid_columnconfigure(col, weight=1)
        self.notebook.add(tab_main, text="  📁 Основне  ")

        # ------------------ Вкладка 2: Утиліти (Окрема вкладка) ------------------
        tab_utils = tk.Frame(self.notebook, bg=t["toolbar_bg"], padx=4, pady=3)
        tab_utils.grid_rowconfigure(0, weight=1)
        self._tabs.append(tab_utils)

        col = 0
        # Група: Аналіз та порівняння
        grp_analysis = self._create_group(tab_utils, "Аналіз та порівняння", col)
        self._create_btn(grp_analysis, "⚖️ Порівняти каталоги", None, self.actions.get("compare_folders"), 0, 0)
        self._create_btn(grp_analysis, "📄 Порівняти файли", "Ctrl+Alt+D", self.actions.get("compare_files"), 0, 1)
        self._create_btn(grp_analysis, "📈 Аналізатор диску", None, self.actions.get("disk_analyzer"), 0, 2)
        self._create_btn(grp_analysis, "👁️ Швидкий перегляд", "Ctrl+Q", self.actions.get("folder_stats"), 0, 3)
        self._create_btn(grp_analysis, "🔍 Пошук файлів", "Alt+F7", self.actions.get("search"), 0, 4)
        col += 1

        self._create_separator(tab_utils, col)
        col += 1

        # Група: Властивості та меню
        grp_info = self._create_group(tab_utils, "Властивості та меню", col)
        self._create_btn(grp_info, "ℹ️ Властивості", None, self.actions.get("properties"), 0, 0)
        self._create_btn(grp_info, "🧰 Меню утиліт", "F12", self.actions.get("tools"), 0, 1)
        col += 1

        self._create_separator(tab_utils, col)
        col += 1

        # Група: Додаткові модулі
        grp_extra = self._create_group(tab_utils, "Додаткові модулі", col)
        self._create_btn(grp_extra, "🏷️ Перейменування", "Ctrl+M", self.actions.get("batch_rename"), 0, 0)
        self._create_btn(grp_extra, "🛡️ Контрольні суми", None, self.actions.get("checksums"), 0, 1)
        self._create_btn(grp_extra, "🔎 Пошук дублікатів", None, self.actions.get("duplicates"), 0, 2)
        col += 1

        tab_utils.grid_columnconfigure(col, weight=1)
        self.notebook.add(tab_utils, text="  🧰 Утиліти  ")

        # ------------------ Вкладка 3: Навігація ------------------
        tab_nav = tk.Frame(self.notebook, bg=t["toolbar_bg"], padx=4, pady=3)
        tab_nav.grid_rowconfigure(0, weight=1)
        self._tabs.append(tab_nav)

        col = 0
        # Група: Панелі та шляхи
        grp_nav = self._create_group(tab_nav, "Панелі та шляхи", col)
        self._create_btn(grp_nav, "⭐ Закладки", "Ctrl+D", self.actions.get("bookmarks"), 0, 0)
        self._create_btn(grp_nav, "🔄 Обмін", "Ctrl+U", self.actions.get("swap_panels"), 0, 1)
        self._create_btn(grp_nav, "⚖️ Зрівняти", "=", self.actions.get("equalize"), 0, 2)
        self._create_btn(grp_nav, "🔁 Змінити", "Tab", self.actions.get("switch_panel"), 0, 3)
        self._create_btn(grp_nav, "⬆️ Вгору", "Backspace", self.actions.get("go_up"), 0, 4)
        col += 1

        self._create_separator(tab_nav, col)
        col += 1

        # Група: Диски
        grp_drives = self._create_group(tab_nav, "Вибір дисків", col)
        self._create_btn(grp_drives, "💽 Диск зліва", "Alt+F1", self.actions.get("drive_left"), 0, 0)
        self._create_btn(grp_drives, "💽 Диск справа", "Alt+F2", self.actions.get("drive_right"), 0, 1)
        col += 1

        tab_nav.grid_columnconfigure(col, weight=1)
        self.notebook.add(tab_nav, text="  🧭 Навігація  ")

        # ------------------ Вкладка 4: Вигляд ------------------
        tab_view = tk.Frame(self.notebook, bg=t["toolbar_bg"], padx=4, pady=3)
        tab_view.grid_rowconfigure(0, weight=1)
        self._tabs.append(tab_view)

        col = 0
        # Група: Тема оформлення (вибір через Combobox)
        grp_theme = self._create_group(tab_view, "Тема оформлення", col)

        box_theme = tk.Frame(grp_theme, bg=t["toolbar_bg"])
        box_theme.grid(row=0, column=0, padx=4, pady=2, sticky="nsew")
        self._boxes.append(box_theme)

        lbl_theme = tk.Label(
            box_theme,
            text="🎨 Оберіть тему зі списку:",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"] - 2, "bold"),
            anchor="w"
        )
        lbl_theme.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 2))
        self._labels.append(lbl_theme)

        self.combo_theme = ttk.Combobox(
            box_theme,
            state="readonly",
            width=28,
            font=(t["font_family"], t["font_size"] - 1)
        )
        self.combo_theme.grid(row=1, column=0, sticky="ew", padx=(0, 4))
        self.combo_theme.bind("<<ComboboxSelected>>", self._on_theme_combobox_selected)

        btn_reload = tk.Button(
            box_theme,
            text="🔄 Оновити",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            activebackground=t["toolbar_btn_active"],
            font=(t["font_family"], t["font_size"] - 2),
            relief="raised",
            padx=5,
            pady=1,
            cursor="hand2",
            command=self._reload_themes_action
        )
        btn_reload.grid(row=1, column=1, padx=(0, 2))
        self._buttons.append(btn_reload)

        btn_folder = tk.Button(
            box_theme,
            text="📁 Папка",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            activebackground=t["toolbar_btn_active"],
            font=(t["font_family"], t["font_size"] - 2),
            relief="raised",
            padx=5,
            pady=1,
            cursor="hand2",
            command=self._open_themes_folder_action
        )
        btn_folder.grid(row=1, column=2)
        self._buttons.append(btn_folder)

        self._populate_theme_combobox()
        col += 1

        self._create_separator(tab_view, col)
        col += 1

        # Група: Макет та вікна
        grp_layout = self._create_group(tab_view, "Макет та вікна", col)
        self._create_btn(grp_layout, "↔️ Центрувати 50/50", "2x-клік", self.actions.get("center_sash"), 0, 0)
        self._create_btn(grp_layout, "💻 Консоль", "F11", self.actions.get("toggle_terminal"), 0, 1)
        col += 1

        tab_view.grid_columnconfigure(col, weight=1)
        self.notebook.add(tab_view, text="  🎨 Вигляд  ")

    def _populate_theme_combobox(self):
        """Наповнює Combobox списком тем із папки themes/."""
        from ui.themes import THEMES
        if self.theme_mgr:
            theme_items = self.theme_mgr.get_theme_display_names()
        else:
            theme_items = [(k, THEMES[k].get("name", k)) for k in THEMES.keys()]

        self.theme_keys_list = [item[0] for item in theme_items]
        display_values = [item[1] for item in theme_items]

        self.combo_theme["values"] = display_values

        current_k = getattr(self.theme_mgr, "current_key", None)
        if not current_k:
            current_name = self.theme.get("name")
            for k in self.theme_keys_list:
                if THEMES.get(k, {}).get("name") == current_name:
                    current_k = k
                    break

        if current_k in self.theme_keys_list:
            idx = self.theme_keys_list.index(current_k)
            self.combo_theme.current(idx)
        elif self.theme_keys_list:
            self.combo_theme.current(0)

    def _on_theme_combobox_selected(self, event=None):
        """Обробник вибору теми у випадаючому списку Combobox."""
        idx = self.combo_theme.current()
        if 0 <= idx < len(self.theme_keys_list):
            selected_key = self.theme_keys_list[idx]
            if self.theme_changer:
                self.theme_changer(selected_key)

    def _reload_themes_action(self):
        """Оновлює список тем з файлової системи (папка themes/)."""
        if self.theme_mgr:
            self.theme_mgr.reload_themes()
        else:
            from ui.themes import load_themes_from_disk
            load_themes_from_disk()
        self._populate_theme_combobox()

    def _open_themes_folder_action(self):
        """Відкриває папку themes/ у Провіднику для зручного редагування/створення тем."""
        from ui.themes import THEMES_DIR
        try:
            THEMES_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(str(THEMES_DIR))
        except Exception as e:
            messagebox.showerror("Помилка", f"Не вдалося відкрити папку тем:\n{e}", parent=self)

    def _create_group(self, parent: tk.Widget, title: str, col_idx: int) -> tk.LabelFrame:
        t = self.theme
        frame = tk.LabelFrame(
            parent,
            text=f" {title} ",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"] - 2, "bold"),
            padx=4,
            pady=2,
            relief="groove"
        )
        frame.grid(row=0, column=col_idx, sticky="ns", padx=2, pady=1)
        self._groups.append(frame)
        return frame

    def _create_btn(self, parent: tk.Widget, text: str, hotkey: str, command: Callable, row: int, col: int):
        t = self.theme
        display_text = f"{text}\n[{hotkey}]" if hotkey else f"{text}\n "
        btn = tk.Button(
            parent,
            text=display_text,
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            activebackground=t["toolbar_btn_active"],
            font=(t["font_family"], t["font_size"] - 1),
            command=command,
            relief="raised",
            borderwidth=1,
            padx=6,
            pady=2,
            cursor="hand2"
        )
        btn.grid(row=row, column=col, padx=2, pady=2, sticky="nsew")
        self._buttons.append(btn)

    def _create_separator(self, parent: tk.Widget, col_idx: int):
        sep = tk.Frame(parent, bg=self.theme["inactive_panel_border"], width=1)
        sep.grid(row=0, column=col_idx, sticky="ns", padx=3, pady=6)
        self._separators.append(sep)

    def update_theme(self, theme: Dict[str, Any]):
        """Оновлення кольорів віджетів стрічки на місці без знищення та перестворення."""
        self.theme = theme
        t = theme
        self.configure(bg=t["bg"])
        for tab in self._tabs:
            tab.configure(bg=t["toolbar_bg"])
        for box in self._boxes:
            box.configure(bg=t["toolbar_bg"])
        for grp in self._groups:
            grp.configure(bg=t["toolbar_bg"], fg=t["toolbar_fg"], font=(t["font_family"], t["font_size"] - 2, "bold"))
        for btn in self._buttons:
            btn.configure(
                bg=t["toolbar_btn_bg"],
                fg=t["toolbar_fg"],
                activebackground=t["toolbar_btn_active"],
                font=(t["font_family"], t["font_size"] - 1)
            )
        for sep in self._separators:
            sep.configure(bg=t["inactive_panel_border"])
        for lbl in self._labels:
            lbl.configure(bg=t["toolbar_bg"], fg=t["toolbar_fg"])
        self._populate_theme_combobox()
