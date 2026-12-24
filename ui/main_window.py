"""
Головне вікно файлового менеджера:
- Рядок 0: Панель інструментів у стилі MS Office (OfficeToolbar).
- Рядок 1: Двопанельний спліттер tk.PanedWindow з лівою та правою панелями (розтягується на всю висоту/ширину).
- Рядок 2: Нижня панель функціональних клавіш F1–F12 (FunctionBar).
Всі елементи розташовуються виключно за допомогою методу grid.
"""
import os
import sys
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from typing import Dict, Any, List

from config import ConfigManager
from core.models import FileItem
from core import ui_dispatch
from services.fs_service import FileSystemService
from services.task_runner import TaskRunner
from ui.themes import ThemeManager
from ui.office_toolbar import OfficeToolbar
from ui.file_panel import FilePanel
from ui.function_bar import FunctionBar
from ui.dialogs.viewer import FileViewerDialog
from ui.dialogs.editor import FileEditorDialog
from ui.dialogs.search_dialog import SearchDialog
from ui.dialogs.mask_dialog import MaskSelectDialog
from ui.dialogs.input_dialog import InputDialog
from ui.dialogs.progress_dialog import ProgressDialog
from ui.dialogs.folder_stats_dialog import FolderStatsDialog
from ui.dialogs.copy_move_dialog import CopyMoveDialog
from ui.dialogs.conflict_dialog import ConflictDialog
from ui.dialogs.tools_dialog import ToolsDialog
from ui.dialogs.folder_compare_dialog import FolderCompareDialog
from ui.dialogs.disk_analyzer_dialog import DiskAnalyzerDialog
from ui.dialogs.checksum_dialog import ChecksumDialog
from ui.dialogs.duplicates_dialog import DuplicatesDialog
from ui.dialogs.batch_rename_dialog import BatchRenameDialog
from ui.dialogs.file_diff_dialog import FileDiffDialog
from ui.dialogs.delete_dialog import DeleteConfirmDialog

class MainWindow:
    """Головне вікно додатку."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Python File Manager")

        self._setup_window_icon()

        ui_dispatch.install(self.root)

        self.config_mgr = ConfigManager()
        saved_geom = self.config_mgr.get("window_geometry", "1150x700")
        self.root.geometry(saved_geom)
        self.root.minsize(1000, 800)

        # Теми
        saved_theme = self.config_mgr.get("theme", "classic_blue")
        self.theme_mgr = ThemeManager(saved_theme)
        self.style = ttk.Style(self.root)
        self.theme_mgr.apply_ttk_styles(self.style)

        # Стан швидкого перегляду (QuickView Ctrl+Q)
        self.quick_view_panel: Optional[FilePanel] = None

        # Сітка головного вікна (3 основні рядки)
        self.root.grid_rowconfigure(0, weight=0)  # Рядок 0: Toolbar
        self.root.grid_rowconfigure(1, weight=1)  # Рядок 1: Дві панелі (розтягується)
        self.root.grid_rowconfigure(2, weight=0)  # Рядок 2: F1-F12 панель
        self.root.grid_columnconfigure(0, weight=1)

        self._build_components()
        self._bind_hotkeys()

        self.root.protocol("WM_DELETE_WINDOW", self.on_quit)

        # Завжди центруємо панелі порівну (50/50) при старті програми
        self.root.after(50, self._center_sash)
        self.root.after(200, self._center_sash)
        self.root.after(500, self._center_sash)

    def _setup_window_icon(self):
        """Встановлення фірмової іконки вікна PFM."""
        base_dir = Path(__file__).parent.parent
        ico_path = base_dir / "assets" / "pfm.ico"
        if not ico_path.exists():
            ico_path = base_dir / "pfm.ico"
        if ico_path.exists():
            try:
                self.root.iconbitmap(str(ico_path))
            except Exception:
                pass

        png_path = base_dir / "assets" / "pfm.png"
        if png_path.exists():
            try:
                self._icon_img = tk.PhotoImage(file=str(png_path))
                self.root.iconphoto(True, self._icon_img)
            except Exception:
                pass

    def _build_components(self):
        t = self.theme_mgr.current
        self.root.configure(bg=t["bg"])

        # Словник дій для тулбару та F1-F12
        actions = {
            "refresh": self.action_refresh,
            "mkdir": self.action_mkdir,
            "copy": self.action_copy,
            "move": self.action_move,
            "delete": self.action_delete,
            "view": self.action_view,
            "edit": self.action_edit,
            "folder_stats": self.action_quick_view,
            "quick_view": self.action_quick_view,
            "search": self.action_search,
            "mask_select": lambda: self.action_mask_select(True),
            "mask_deselect": lambda: self.action_mask_select(False),
            "select_all": self.action_select_all,
            "deselect_all": self.action_deselect_all,
            "invert_selection": self.action_invert_selection,
            "bookmarks": self.action_bookmarks,
            "equalize": self.action_equalize,
            "swap_panels": self.action_swap_panels,
            "switch_panel": self.action_switch_panel,
            "drive_left": lambda: self._drive_menu(self.left_panel),
            "drive_right": lambda: self._drive_menu(self.right_panel),
            "go_up": lambda: self.active_panel.go_up(),
            "center_sash": self._center_sash,
            "toggle_terminal": self.action_toggle_terminal,
            # F1-F12
            "F1": self.action_help,
            "F2": self.action_refresh,
            "F3": self.action_view,
            "F4": self.action_edit,
            "create_file": self.action_create_file,
            "edit_internal": self.action_edit_internal,
            "F5": self.action_copy,
            "F6": self.action_move,
            "F7": self.action_mkdir,
            "F8": self.action_delete,
            "F9": self.action_search,
            "F10": self.on_quit,
            "F11": self.action_toggle_terminal,
            "F12": self.action_tools,
            "tools": self.action_tools,
            "compare_folders": self.action_compare_folders,
            "compare_files": self.action_compare_files,
            "disk_analyzer": self.action_disk_analyzer,
            "properties": self.action_properties,
            "batch_rename": self.action_batch_rename,
            "checksums": self.action_checksums,
            "duplicates": self.action_duplicates,
        }

        # Побудова системного меню програми
        self._build_menu()

        # Рядок 0: Стрічкова панель інструментів з вкладками (ttk.Notebook)
        self.toolbar = OfficeToolbar(
            self.root,
            theme=t,
            actions=actions,
            theme_changer=self.change_theme,
            theme_mgr=self.theme_mgr
        )
        self.toolbar.grid(row=0, column=0, sticky="ew")

        # Рядок 1: Спліттер tk.PanedWindow з лівою та правою панелями
        self.paned_window = tk.PanedWindow(
            self.root,
            orient=tk.HORIZONTAL,
            sashrelief=tk.RAISED,
            sashwidth=6,
            bg=t["bg"]
        )
        self.paned_window.grid(row=1, column=0, sticky="nsew", padx=2, pady=2)
        self.paned_window.bind("<Double-Button-1>", lambda e: self._center_sash())

        # Створення лівої та правої панелей (з безпечним фолбеком у C:\ якщо папка не існує)
        raw_left = self.config_mgr.get("left_path")
        raw_right = self.config_mgr.get("right_path")
        left_path = FilePanel.resolve_initial_path(Path(raw_left) if isinstance(raw_left, str) and raw_left.strip() else None)
        right_path = FilePanel.resolve_initial_path(Path(raw_right) if isinstance(raw_right, str) and raw_right.strip() else None)

        self.left_panel = FilePanel(
            self.paned_window,
            panel_id="left",
            initial_path=left_path,
            theme=t,
            config_mgr=self.config_mgr,
            on_focus_callback=self._set_active_panel,
            on_equalize_request=lambda p: self.action_equalize(),
            on_selection_callback=self._on_panel_selection_change,
            on_command_finished=self._refresh_all_panels
        )
        self.right_panel = FilePanel(
            self.paned_window,
            panel_id="right",
            initial_path=right_path,
            theme=t,
            config_mgr=self.config_mgr,
            on_focus_callback=self._set_active_panel,
            on_equalize_request=lambda p: self.action_equalize(),
            on_selection_callback=self._on_panel_selection_change,
            on_command_finished=self._refresh_all_panels
        )

        self.paned_window.add(self.left_panel, stretch="always")
        self.paned_window.add(self.right_panel, stretch="always")

        # Активна панель за замовчуванням
        self.active_panel = self.left_panel
        self.left_panel.set_active(True)
        self.right_panel.set_active(False)

        # Рядок 2: Нижня панель функціональних клавіш F1–F12
        self.fbar = FunctionBar(self.root, theme=t, actions=actions)
        self.fbar.grid(row=2, column=0, sticky="ew")

    def _set_active_panel(self, panel: FilePanel):
        if self.active_panel != panel:
            self.active_panel.set_active(False)
            self.active_panel = panel
            self.active_panel.set_active(True)

    def get_inactive_panel(self) -> FilePanel:
        return self.right_panel if self.active_panel == self.left_panel else self.left_panel

    def _center_sash(self):
        """Центрування роздільника точно навпіл (50/50) при подвійному кліку."""
        try:
            self.root.update_idletasks()
            w = self.paned_window.winfo_width()
            if w > 50:
                self.paned_window.sash_place(0, w // 2, 0)
            else:
                self.root.after(50, self._center_sash)
        except Exception:
            pass


    def _is_editable_widget(self, widget) -> bool:
        """Перевіряє, чи активний віджет є полем вводу тексту."""
        return isinstance(widget, (tk.Entry, ttk.Entry, tk.Text, ttk.Combobox))

    def _should_ignore_event(self, event, allow_in_editor: bool = False) -> bool:
        """
        Перевіряє, чи слід ігнорувати подію клавіатури в MainWindow:
        - Події з дочірніх діалогових вікон (Toplevel) ніколи не повинні перехоплюватися головним вікном.
        - Події з текстових полів вводу (Entry, Text тощо) не повинні викликати гарячі клавіші файлових панелей.
        """
        if not event or not getattr(event, "widget", None):
            return False
        try:
            if event.widget.winfo_toplevel() != self.root:
                return True
        except Exception:
            pass
        if not allow_in_editor and self._is_editable_widget(event.widget):
            return True
        return False

    def _safe_action(self, action_fn, event=None, allow_in_editor: bool = False):
        """Безпечний виклик дії гарячої клавіші з перевіркою фокусу вікна та віджета."""
        if event and self._should_ignore_event(event, allow_in_editor=allow_in_editor):
            return None
        action_fn()
        return "break"

    def _bind_hotkeys(self):
        # Скасовуємо стандартний обхід віджетів Tkinter, щоб Tab завжди перемикав панелі менеджера
        self.root.unbind_class("all", "<<NextWindow>>")
        self.root.unbind_class("all", "<<PrevWindow>>")

        # Навігація між панелями (Tab / Shift+Tab)
        self.root.bind_all("<Tab>", lambda e: self.action_switch_panel(e, reverse=False))
        self.root.bind_all("<Shift-Tab>", lambda e: self.action_switch_panel(e, reverse=True))
        self.root.bind_all("<ISO_Left_Tab>", lambda e: self.action_switch_panel(e, reverse=True))
        self.root.bind_all("<Control-Right>", lambda e: self._safe_action(self.action_equalize, e))
        self.root.bind_all("<Control-Left>", lambda e: self._safe_action(self.action_equalize, e))

        # Закладки Ctrl+D: підтримка будь-якої розкладки (EN/UA/RU) та Windows keycode 68 ('D')
        self.root.bind_all("<Control-d>", lambda e: self._safe_action(self.action_bookmarks, e))
        self.root.bind_all("<Control-D>", lambda e: self._safe_action(self.action_bookmarks, e))
        self.root.bind_all("<Control-Cyrillic_ve>", lambda e: self._safe_action(self.action_bookmarks, e))
        self.root.bind_all("<Control-Cyrillic_VE>", lambda e: self._safe_action(self.action_bookmarks, e))

        # Порівняння вмісту файлів Ctrl+Alt+D: підтримка будь-якої розкладки (EN/UA/RU)
        self.root.bind_all("<Control-Alt-d>", lambda e: self._safe_action(self.action_compare_files, e))
        self.root.bind_all("<Control-Alt-D>", lambda e: self._safe_action(self.action_compare_files, e))
        self.root.bind_all("<Control-Alt-Cyrillic_ve>", lambda e: self._safe_action(self.action_compare_files, e))
        self.root.bind_all("<Control-Alt-Cyrillic_VE>", lambda e: self._safe_action(self.action_compare_files, e))

        # Швидкий перегляд Ctrl+Q: підтримка будь-якої розкладки (EN/UA/RU) та Windows keycode 81 ('Q')
        self.root.bind_all("<Control-q>", lambda e: self._safe_action(self.action_quick_view, e))
        self.root.bind_all("<Control-Q>", lambda e: self._safe_action(self.action_quick_view, e))
        self.root.bind_all("<Control-Cyrillic_shorti>", lambda e: self._safe_action(self.action_quick_view, e))
        self.root.bind_all("<Control-Cyrillic_SHORTI>", lambda e: self._safe_action(self.action_quick_view, e))

        # Обмін панелями Ctrl+U: підтримка будь-якої розкладки (EN/UA/RU) та Windows keycode 85 ('U')
        self.root.bind_all("<Control-u>", lambda e: self.action_swap_panels(e))
        self.root.bind_all("<Control-U>", lambda e: self.action_swap_panels(e))
        self.root.bind_all("<Control-Cyrillic_ghe>", lambda e: self.action_swap_panels(e))
        self.root.bind_all("<Control-Cyrillic_GHE>", lambda e: self.action_swap_panels(e))

        # Групове перейменування Ctrl+M: підтримка будь-якої розкладки (EN/UA/RU)
        self.root.bind_all("<Control-m>", lambda e: self._safe_action(self.action_batch_rename, e))
        self.root.bind_all("<Control-M>", lambda e: self._safe_action(self.action_batch_rename, e))
        self.root.bind_all("<Control-Cyrillic_softsign>", lambda e: self._safe_action(self.action_batch_rename, e))
        self.root.bind_all("<Control-Cyrillic_SOFTSIGN>", lambda e: self._safe_action(self.action_batch_rename, e))
        self.root.bind_all("<Control-Cyrillic_em>", lambda e: self._safe_action(self.action_batch_rename, e))
        self.root.bind_all("<Control-Cyrillic_EM>", lambda e: self._safe_action(self.action_batch_rename, e))

        self.root.bind_all("<Control-KeyPress>", self._on_control_key_press)

        # Функціональні клавіші F1-F12
        for i in range(1, 13):
            self.root.bind_all(f"<F{i}>", lambda e, idx=i: self._handle_f_key(idx, e))

        # Видалення
        self.root.bind_all("<Delete>", self._on_delete_key)
        self.root.bind_all("<Shift-Delete>", lambda e: self._on_delete_key(e, is_permanent=True))

        # Alt комбінації
        self.root.bind_all("<Alt-F7>", lambda e: self._safe_action(self.action_search, e))
        self.root.bind_all("<Alt-F1>", lambda e: self._safe_action(lambda: self._drive_menu(self.left_panel), e))
        self.root.bind_all("<Alt-F2>", lambda e: self._safe_action(lambda: self._drive_menu(self.right_panel), e))
        self.root.bind_all("<Alt-F4>", self._on_alt_f4)
        self.root.bind_all("<Alt-KeyPress-F4>", self._on_alt_f4)

        # Shift комбінації
        self.root.bind_all("<Shift-F4>", self._on_shift_f4)
        self.root.bind_all("<Shift-KeyPress-F4>", self._on_shift_f4)

        # Маска виділення (+ та -)
        self.root.bind_all("<plus>", lambda e: self._on_mask_key(e, True))
        self.root.bind_all("<KP_Add>", lambda e: self._on_mask_key(e, True))
        self.root.bind_all("<Shift-equal>", lambda e: self._on_mask_key(e, True))
        self.root.bind_all("<minus>", lambda e: self._on_mask_key(e, False))
        self.root.bind_all("<KP_Subtract>", lambda e: self._on_mask_key(e, False))
        self.root.bind_all("<asterisk>", self._on_asterisk_key)
        self.root.bind_all("<KP_Multiply>", self._on_asterisk_key)

        # Виділити все Ctrl+A
        self.root.bind_all("<Control-a>", self._on_ctrl_a)
        self.root.bind_all("<Control-A>", self._on_ctrl_a)

        # Сортування Ctrl+F3..F6
        self.root.bind_all("<Control-F3>", lambda e: self._safe_action(lambda: self.action_sort("name"), e))
        self.root.bind_all("<Control-F4>", lambda e: self._safe_action(lambda: self.action_sort("ext"), e))
        self.root.bind_all("<Control-F5>", lambda e: self._safe_action(lambda: self.action_sort("date"), e))
        self.root.bind_all("<Control-F6>", lambda e: self._safe_action(lambda: self.action_sort("size"), e))

        # Швидкий пошук Alt + літера
        self.root.bind_all("<Alt-KeyPress>", self._on_alt_key_press)

        # Оновлення списку дисків при поверненні фокусу у вікно програми
        self.root.bind("<FocusIn>", self._on_window_focus)

    def _on_window_focus(self, event=None):
        """Оновлює стан дисків обох панелей при отриманні фокусу вікном."""
        if event and event.widget == self.root:
            self.left_panel._update_drives()
            self.right_panel._update_drives()

    def _on_control_key_press(self, event):
        """Обробник Ctrl+клавіша для підтримки гарячих клавіш на будь-якій мові."""
        if self._should_ignore_event(event):
            return None
        # keycode 68 відповідає фізичній клавіші 'D' у Windows
        if event.keycode == 68 or event.keysym.lower() in ("d", "cyrillic_ve"):
            is_alt = bool(getattr(event, "state", 0) & 0x20000 or getattr(event, "state", 0) & 0x8 or getattr(event, "state", 0) & 0x80)
            if is_alt:
                self.action_compare_files()
            else:
                self.action_bookmarks()
            return "break"
        # keycode 81 відповідає фізичній клавіші 'Q' у Windows (українська 'й')
        if event.keycode == 81 or event.keysym.lower() in ("q", "cyrillic_shorti"):
            self.action_quick_view()
            return "break"
        # keycode 85 відповідає фізичній клавіші 'U' у Windows (українська 'г')
        if event.keycode == 85 or event.keysym.lower() in ("u", "cyrillic_ghe"):
            self.action_swap_panels(event)
            return "break"
        # keycode 77 відповідає фізичній клавіші 'M' у Windows (українська 'ь' / 'м')
        if event.keycode == 77 or event.keysym.lower() in ("m", "cyrillic_softsign", "cyrillic_em"):
            self.action_batch_rename()
            return "break"

    def _on_delete_key(self, event, is_permanent: bool = False):
        if self._should_ignore_event(event):
            return None
        is_shift = is_permanent or bool(getattr(event, "state", 0) & 1)
        self.action_delete(is_permanent=is_shift)
        return "break"

    def _on_mask_key(self, event, is_select: bool):
        if self._should_ignore_event(event):
            return None
        self.action_mask_select(is_select)
        return "break"

    def _on_asterisk_key(self, event):
        if self._should_ignore_event(event):
            return None
        self.active_panel.invert_selection()
        return "break"

    def _on_ctrl_a(self, event):
        if self._should_ignore_event(event):
            return None
        self.action_select_all()
        return "break"

    def action_select_all(self):
        """Виділити всі файли в активній панелі (Ctrl+A)."""
        self.active_panel.select_all()

    def action_deselect_all(self):
        """Зняти виділення з усіх файлів."""
        self.active_panel.deselect_all()

    def action_invert_selection(self):
        """Інвертувати виділення файлів у поточній панелі."""
        self.active_panel.invert_selection()

    def _show_about(self):
        """Діалогове вікно 'Про програму'."""
        py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        exe_path = sys.executable
        script_path = str(Path(sys.argv[0]).resolve()) if (sys.argv and sys.argv[0] and sys.argv[0] != "-c") else ""

        msg = (
            "Python File Manager (PFM)\n\n"
            "Версія: 1.0\n"
            f"Версія Python: {py_ver}\n"
            f"Шлях до виконуваного файлу: {exe_path}\n"
        )
        if script_path and script_path.lower() != exe_path.lower():
            msg += f"Шлях до програми: {script_path}\n"

        msg += (
            "\nДвопанельний ортодоксальний файловий менеджер на чистому Python (Tkinter/ttk).\n\n"
            "• Вкладки панелей: Файли та Консоль (CMD / PowerShell)\n"
            "• Стрічкова панель інструментів (Ribbon) з вкладками\n"
            "• Автономні панелі з підтримкою UTF-8 / CP866 / CP1251\n"
            "• Автоматичне вирівнювання 50/50 на будь-яких моніторах"
        )

        messagebox.showinfo(
            "Про програму",
            msg,
            parent=self.root
        )

    def _build_menu(self):
        """Побудова головного меню програми."""
        menubar = tk.Menu(self.root)

        # 1. Меню "Файл"
        m_file = tk.Menu(menubar, tearoff=0)
        m_file.add_command(label="🔄 Оновити", accelerator="F2", command=self.action_refresh)
        m_file.add_command(label="👁️ Перегляд вмісту", accelerator="F3", command=self.action_view)
        m_file.add_command(label="✏️ Редагувати (зовнішній)", accelerator="F4", command=self.action_edit)
        m_file.add_command(label="📝 Створити новий файл", accelerator="Shift+F4", command=self.action_create_file)
        m_file.add_command(label="📝 Вбудований редактор", accelerator="Alt+F4", command=self.action_edit_internal)
        m_file.add_command(label="📋 Копіювати...", accelerator="F5", command=self.action_copy)
        m_file.add_command(label="✂️ Перемістити...", accelerator="F6", command=self.action_move)
        m_file.add_command(label="📁 Створити папку...", accelerator="F7", command=self.action_mkdir)
        m_file.add_command(label="🗑️ Видалити...", accelerator="F8", command=self.action_delete)
        m_file.add_separator()
        m_file.add_command(label="🧰 Утиліти...", accelerator="F12", command=self.action_tools)
        m_file.add_command(label="⚖️ Порівняти папки...", command=self.action_compare_folders)
        m_file.add_command(label="📄 Порівняти файли за вмістом...", accelerator="Ctrl+Alt+D", command=self.action_compare_files)
        m_file.add_command(label="📊 Аналізатор диску...", command=self.action_disk_analyzer)
        m_file.add_command(label="🏷️ Групове перейменування...", accelerator="Ctrl+M", command=self.action_batch_rename)
        m_file.add_command(label="🛡️ Контрольні суми...", command=self.action_checksums)
        m_file.add_command(label="🔎 Пошук дублікатів...", command=self.action_duplicates)
        m_file.add_command(label="ℹ️ Властивості", command=self.action_properties)
        m_file.add_separator()
        m_file.add_command(label="🚪 Вихід", accelerator="F10", command=self.on_quit)
        menubar.add_cascade(label="Файл", menu=m_file)

        # 2. Меню "Виділення"
        m_select = tk.Menu(menubar, tearoff=0)
        m_select.add_command(label="☑️ Виділити все", accelerator="Ctrl+A", command=self.action_select_all)
        m_select.add_command(label="Зняти все виділення", command=self.action_deselect_all)
        m_select.add_command(label="🔄 Інвертувати виділення", command=self.action_invert_selection)
        m_select.add_separator()
        m_select.add_command(label="➕ Виділити за маскою...", accelerator="+", command=lambda: self.action_mask_select(True))
        m_select.add_command(label="➖ Зняти виділення за маскою...", accelerator="-", command=lambda: self.action_mask_select(False))
        menubar.add_cascade(label="Виділення", menu=m_select)

        # 3. Меню "Команди"
        m_commands = tk.Menu(menubar, tearoff=0)
        m_commands.add_command(label="🔍 Пошук файлів...", accelerator="Alt+F7", command=self.action_search)
        m_commands.add_command(label="👁️ Швидкий перегляд...", accelerator="Ctrl+Q", command=self.action_quick_view)
        m_commands.add_command(label="🏷️ Групове перейменування...", accelerator="Ctrl+M", command=self.action_batch_rename)
        m_commands.add_command(label="🛡️ Контрольні суми...", command=self.action_checksums)
        m_commands.add_command(label="🔎 Пошук дублікатів...", command=self.action_duplicates)
        m_commands.add_command(label="💻 Консоль / Термінал", accelerator="F11", command=self.action_toggle_terminal)
        menubar.add_cascade(label="Команди", menu=m_commands)

        # 4. Меню "Навігація"
        m_nav = tk.Menu(menubar, tearoff=0)
        m_nav.add_command(label="⭐ Закладки каталогів...", accelerator="Ctrl+D", command=self.action_bookmarks)
        m_nav.add_command(label="🔄 Поміняти панелі місцями", accelerator="Ctrl+U", command=self.action_swap_panels)
        m_nav.add_command(label="⚖️ Зрівняти шляхи панелей", accelerator="=", command=self.action_equalize)
        m_nav.add_command(label="🔁 Перемкнути активну панель", accelerator="Tab", command=self.action_switch_panel)
        m_nav.add_separator()
        m_nav.add_command(label="💽 Диск лівої панелі...", accelerator="Alt+F1", command=lambda: self._drive_menu(self.left_panel))
        m_nav.add_command(label="💽 Диск правої панелі...", accelerator="Alt+F2", command=lambda: self._drive_menu(self.right_panel))
        m_nav.add_separator()
        m_nav.add_command(label="⬆️ Перейти на рівень вгору", accelerator="Backspace", command=lambda: self.active_panel.go_up())
        m_nav.add_command(label="↔️ Розділити панелі порівну (50/50)", command=self._center_sash)
        menubar.add_cascade(label="Навігація", menu=m_nav)

        # 5. Меню "Вигляд"
        m_view = tk.Menu(menubar, tearoff=0)
        m_sort = tk.Menu(m_view, tearoff=0)
        m_sort.add_command(label="🔤 За ім'ям", accelerator="Ctrl+F3", command=lambda: self.action_sort("name"))
        m_sort.add_command(label="🏷️ За типом", accelerator="Ctrl+F4", command=lambda: self.action_sort("ext"))
        m_sort.add_command(label="📅 За датою", accelerator="Ctrl+F5", command=lambda: self.action_sort("date"))
        m_sort.add_command(label="📦 За розміром", accelerator="Ctrl+F6", command=lambda: self.action_sort("size"))
        m_view.add_cascade(label="↕️ Сортування", menu=m_sort)
        m_view.add_separator()
        self.m_theme = tk.Menu(m_view, tearoff=0)
        self._populate_theme_menu()
        m_view.add_cascade(label="Тема оформлення", menu=self.m_theme)
        m_view.add_separator()
        m_view.add_command(label="↔️ Розділити панелі порівну (50/50)", command=self._center_sash)
        menubar.add_cascade(label="Вигляд", menu=m_view)

        # 6. Меню "Довідка"
        m_help = tk.Menu(menubar, tearoff=0)
        m_help.add_command(label="❓ Гарячі клавіші...", accelerator="F1", command=self.action_help)
        m_help.add_separator()
        m_help.add_command(label="ℹ️ Про програму...", command=self._show_about)
        menubar.add_cascade(label="Довідка", menu=m_help)

        self.root.config(menu=menubar)

    def action_sort(self, col: str):
        """Сортування активної панелі."""
        self.active_panel.sort_by(col)

    def _handle_f_key(self, idx: int, event=None):
        """Диспетчеризація функціональних клавіш F1-F12."""
        if event and self._should_ignore_event(event, allow_in_editor=True):
            return None
        if idx == 4 and event and (getattr(event, "state", 0) & 1):
            return self._on_shift_f4(event)
        if idx == 8:
            is_shift = bool(getattr(event, "state", 0) & 1) if event else False
            self.action_delete(is_permanent=is_shift)
            return "break"
        f_map = {
            1: self.action_help,
            2: self.action_refresh,
            3: self.action_view,
            4: self.action_edit,
            5: self.action_copy,
            6: self.action_move,
            7: self.action_mkdir,
            8: self.action_delete,
            9: self.action_search,
            10: self.on_quit,
            11: self.action_toggle_terminal,
            12: self.action_tools,
        }
        fn = f_map.get(idx)
        if fn:
            fn()
            return "break"

    def _on_alt_key_press(self, event):
        """Обробник швидкого переходу Alt + перша літера."""
        if self._should_ignore_event(event):
            return None
        char = event.char
        if char and char.isalnum():
            self.active_panel.handle_quick_search_char(char)
            return "break"

    def _drive_menu(self, panel: FilePanel):
        """Випадаюче меню швидкого вибору диска."""
        drives = FileSystemService.get_available_drives()
        menu = tk.Menu(self.root, tearoff=0, bg=self.theme_mgr.current["panel_bg"], fg=self.theme_mgr.current["panel_fg"])
        for d in drives:
            menu.add_command(label=f"Диск [{d}]", command=lambda drive=d: panel.navigate_to(Path(drive + "\\")))
        x = panel.winfo_rootx() + 20
        y = panel.winfo_rooty() + 30
        menu.post(x, y)

    # --- Дії файлового менеджера ---

    def action_switch_panel(self, event=None, reverse: bool = False):
        """Перемикання фокусу між панелями (Tab / Shift+Tab)."""
        if event and event.widget:
            toplevel = event.widget.winfo_toplevel()
            if toplevel != self.root:
                # Всередині діалогових вікон використовуємо стандартну навігацію
                target_w = event.widget.tk_focusPrev() if reverse else event.widget.tk_focusNext()
                if target_w:
                    target_w.focus_set()
                return "break"

        # Якщо QuickView активний (Total Commander behavior)
        if self.quick_view_panel:
            focused = self.root.focus_get()
            if self.quick_view_panel.is_quick_view_focused(focused):
                # Повертаємо фокус у список активної панелі
                self.active_panel.focus_current_widget()
            else:
                # Переводимо фокус у QuickView для скролінгу клавіатурою
                self.quick_view_panel.focus_quick_view()
            return "break"

        new_active = self.get_inactive_panel()
        self._set_active_panel(new_active)
        new_active.focus_current_widget()
        return "break"

    def action_refresh(self):
        """F2: Оновлення поточної або обох панелей."""
        self.active_panel.refresh()

    def _refresh_all_panels(self):
        """Оновлення обох файлових панелей (наприклад, після завершення консольної команди)."""
        self.left_panel.refresh()
        self.right_panel.refresh()

    def action_equalize(self):
        """Синхронізація шляху [=]."""
        inactive = self.get_inactive_panel()
        inactive.navigate_to(self.active_panel.current_path)

    def action_swap_panels(self, event=None):
        """Ctrl+U: Швидкий обмін місцями (шляхами та станом) між лівою та правою панелями без повторного читання диска."""
        if event and self._should_ignore_event(event):
            return None

        # Захоплюємо стан обох панелей із пам'яті
        left_state = self.left_panel.get_panel_state()
        right_state = self.right_panel.get_panel_state()

        # Застосовуємо стан без повторного читання диска та зайвих перемальовувань
        self.left_panel.apply_panel_state(right_state)
        self.right_panel.apply_panel_state(left_state)

        # Зберігаємо фокус на поточній активній панелі
        self.active_panel.focus_current_widget()
        return "break"

    def action_view(self):
        """F3: Перегляд файлу або розрахунок розміру виділеної папки."""
        item = self.active_panel.get_selected_item()
        if not item or item.is_up_dir:
            return

        if item.is_dir:
            # Для папки: розраховуємо та записуємо загальний розмір у колонку "Розмір"
            self.active_panel.calculate_selected_folder_size()
        else:
            # Для файлу: відкриваємо переглядач вмісту
            FileViewerDialog(self.root, item.path, self.theme_mgr.current)

    def _open_file_in_editor(self, file_path: Path):
        """Відкриває файл у зовнішньому редакторі з конфігурації або у вбудованому як запасний варіант."""
        editor_path = (self.config_mgr.get("editor") or "").strip()
        if editor_path:
            try:
                subprocess.Popen([editor_path, str(file_path)], cwd=str(file_path.parent))
                return
            except Exception as e:
                messagebox.showwarning(
                    "Зовнішній редактор",
                    f"Не вдалося відкрити файл у зовнішньому редакторі:\n{editor_path}\n\nПомилка: {e}\n\nВідкриваємо у вбудованому редакторі.",
                    parent=self.root
                )

        FileEditorDialog(
            self.root,
            file_path,
            self.theme_mgr.current,
            on_saved=lambda: self.active_panel.refresh()
        )

    def _on_alt_f4(self, event=None):
        """Alt+F4: Запуск вбудованого текстового редактора."""
        if event and self._should_ignore_event(event):
            return None
        self.action_edit_internal()
        return "break"

    def _on_shift_f4(self, event=None):
        """Shift+F4: Створення нового текстового файлу та відкриття в редакторі."""
        if event and self._should_ignore_event(event):
            return None
        self.action_create_file()
        return "break"

    def action_edit(self):
        """F4: Редагування файлу у зовнішньому редакторі (або вбудованому, якщо не вказано)."""
        item = self.active_panel.get_selected_item()
        if not item or item.is_up_dir or item.is_dir:
            return

        self._open_file_in_editor(item.path)

    def action_edit_internal(self):
        """Alt+F4: Вбудований редактор файлів PFM."""
        item = self.active_panel.get_selected_item()
        if item and not item.is_up_dir and not item.is_dir:
            FileEditorDialog(
                self.root,
                item.path,
                self.theme_mgr.current,
                on_saved=lambda: self.active_panel.refresh()
            )

    def action_create_file(self):
        """Shift+F4: Створення нового текстового файлу та відкриття в редакторі."""
        def do_create(name: str):
            name = name.strip()
            if not name:
                return

            new_file = self.active_panel.current_path / name
            try:
                new_file.parent.mkdir(parents=True, exist_ok=True)
                if new_file.exists():
                    if new_file.is_dir():
                        messagebox.showwarning(
                            "Помилка",
                            f"Каталог з назвою '{name}' вже існує!",
                            parent=self.root
                        )
                        return
                    if not messagebox.askyesno(
                        "Файл вже існує",
                        f"Файл '{name}' вже існує.\nВідкрити його для редагування?",
                        parent=self.root
                    ):
                        return
                else:
                    new_file.touch()

                self.active_panel.refresh()
                self.active_panel._select_item_by_name(new_file.name)
                self._open_file_in_editor(new_file)
            except Exception as e:
                messagebox.showerror("Помилка створення файлу", str(e), parent=self.root)

        InputDialog(
            self.root,
            title="Shift+F4: Створити файл",
            prompt="Введіть назву нового файлу:",
            initial_value="новий.txt",
            theme=self.theme_mgr.current,
            on_confirm=do_create
        )

    def action_mkdir(self):
        """F7: Створення нового каталогу."""
        def create_dir(name: str):
            new_folder = self.active_panel.current_path / name
            try:
                new_folder.mkdir(parents=True, exist_ok=True)
                self.active_panel.refresh()
                self.active_panel._select_item_by_name(name)
            except Exception as e:
                messagebox.showerror("Помилка створення", str(e), parent=self.root)

        InputDialog(
            self.root,
            title="F7: Створити папку",
            prompt="Введіть назву нового каталогу:",
            initial_value="Нова папка",
            theme=self.theme_mgr.current,
            on_confirm=create_dir
        )

    def action_copy(self):
        """F5: Копіювання з активної панелі в неактивну (з діалогом підтвердження)."""
        items = self.active_panel.get_items_for_operation()
        if not items:
            return
        dest = self.get_inactive_panel().current_path

        def do_copy(dest_folder: Path, conflict_mode: str):
            cancel_ev = threading.Event()
            prog_dlg = ProgressDialog(self.root, "Копіювання файлів", cancel_ev, self.theme_mgr.current)

            def on_prog(text, fraction, file_fraction=None, file_message=None):
                prog_dlg.update_progress(text, fraction, file_fraction, file_message)

            def on_done(success, err):
                try:
                    prog_dlg.grab_release()
                except Exception:
                    pass
                prog_dlg.destroy()
                self.left_panel.refresh()
                self.right_panel.refresh()
                if not success and err and not cancel_ev.is_set() and "скасовано" not in err.lower() and "перервано" not in err.lower():
                    messagebox.showerror("Помилка копіювання", err, parent=self.root)

            def ask_conflict(src: Path, target: Path) -> str:
                res = ["skip"]
                ev = threading.Event()
                def _show():
                    dlg = ConflictDialog(self.root, src, target, self.theme_mgr.current)
                    self.root.wait_window(dlg)
                    res[0] = getattr(dlg, "result", "skip")
                    ev.set()
                ui_dispatch.post(_show)
                ev.wait()
                return res[0]

            TaskRunner.copy_items(items, dest_folder, conflict_mode, ask_conflict, on_prog, on_done, cancel_ev)

        CopyMoveDialog(
            parent=self.root,
            is_move=False,
            items=items,
            default_dest=dest,
            theme=self.theme_mgr.current,
            on_confirm=do_copy
        )

    def action_move(self):
        """F6: Переміщення / Перейменування (з діалогом підтвердження)."""
        items = self.active_panel.get_items_for_operation()
        if not items:
            return

        # Якщо один елемент і обидві панелі в одному каталозі — це перейменування
        if len(items) == 1 and self.left_panel.current_path == self.right_panel.current_path:
            old_item = items[0]
            def do_rename(new_name: str):
                try:
                    old_item.rename(old_item.parent / new_name)
                    self.active_panel.refresh()
                except Exception as e:
                    messagebox.showerror("Помилка", str(e), parent=self.root)

            InputDialog(
                self.root,
                title="F6: Перейменувати",
                prompt="Нове ім'я файлу/папки:",
                initial_value=old_item.name,
                theme=self.theme_mgr.current,
                on_confirm=do_rename
            )
            return

        dest = self.get_inactive_panel().current_path

        def do_move(dest_folder: Path, conflict_mode: str):
            cancel_ev = threading.Event()
            prog_dlg = ProgressDialog(self.root, "Переміщення файлів", cancel_ev, self.theme_mgr.current)

            def on_prog(text, fraction, file_fraction=None, file_message=None):
                prog_dlg.update_progress(text, fraction, file_fraction, file_message)

            def on_done(success, err):
                try:
                    prog_dlg.grab_release()
                except Exception:
                    pass
                prog_dlg.destroy()
                self.left_panel.marked_paths.clear()
                self.right_panel.marked_paths.clear()
                self.left_panel.refresh()
                self.right_panel.refresh()
                if not success and err and not cancel_ev.is_set() and "скасовано" not in err.lower() and "перервано" not in err.lower():
                    messagebox.showerror("Помилка переміщення", err, parent=self.root)

            def ask_conflict(src: Path, target: Path) -> str:
                res = ["skip"]
                ev = threading.Event()
                def _show():
                    dlg = ConflictDialog(self.root, src, target, self.theme_mgr.current)
                    self.root.wait_window(dlg)
                    res[0] = getattr(dlg, "result", "skip")
                    ev.set()
                ui_dispatch.post(_show)
                ev.wait()
                return res[0]

            TaskRunner.move_items(items, dest_folder, conflict_mode, ask_conflict, on_prog, on_done, cancel_ev)

        CopyMoveDialog(
            parent=self.root,
            is_move=True,
            items=items,
            default_dest=dest,
            theme=self.theme_mgr.current,
            on_confirm=do_move
        )

    def action_delete(self, is_permanent: bool = False):
        """F8: Видалення файлів (у Кошик або безповоротно)."""
        items = self.active_panel.get_items_for_operation()
        if not items:
            return

        def do_delete(to_recycle: bool):
            if to_recycle and sys.platform == "win32":
                err = FileSystemService.send_to_recycle_bin(items)
                self.active_panel.marked_paths.clear()
                self.left_panel.refresh()
                self.right_panel.refresh()
                if err:
                    messagebox.showerror("Помилка видалення в Кошик", err, parent=self.root)
                return

            # Безповоротне видалення
            cancel_ev = threading.Event()
            prog_dlg = ProgressDialog(self.root, "Видалення файлів", cancel_ev, self.theme_mgr.current)

            def on_prog(text, fraction, file_fraction=None, file_message=None):
                prog_dlg.update_progress(text, fraction, file_fraction, file_message)

            def on_done(success, err):
                try:
                    prog_dlg.grab_release()
                except Exception:
                    pass
                prog_dlg.destroy()
                self.active_panel.marked_paths.clear()
                self.left_panel.refresh()
                self.right_panel.refresh()
                if not success and err and not cancel_ev.is_set() and "скасовано" not in err.lower() and "перервано" not in err.lower():
                    messagebox.showerror("Помилка видалення", err, parent=self.root)

            TaskRunner.delete_items(items, on_prog, on_done, cancel_ev)

        DeleteConfirmDialog(
            parent=self.root,
            items=items,
            theme=self.theme_mgr.current,
            is_permanent_default=is_permanent,
            on_confirm=do_delete
        )

    def action_search(self):
        """Alt+F7 / F9: Пошук файлів та вмісту."""
        def go_to_file(found_path: Path):
            self.active_panel.navigate_to(found_path.parent)
            self.active_panel._select_item_by_name(found_path.name)

        poll_interval = self.config_mgr.get("scan_poll_interval_ms", 1000)
        SearchDialog(
            self.root,
            self.active_panel.current_path,
            self.theme_mgr.current,
            on_go_to_file=go_to_file,
            poll_interval_ms=poll_interval
        )

    def action_mask_select(self, is_select: bool = True):
        """Виділення за маскою (+ / -)."""
        def apply_mask(mask: str, include_dirs: bool = True):
            self.active_panel.mark_by_mask(mask, is_select, include_dirs)

        MaskSelectDialog(self.root, is_select, self.theme_mgr.current, on_confirm=apply_mask)

    def action_bookmarks(self):
        """Ctrl+D: Меню швидких закладок."""
        menu = tk.Menu(self.root, tearoff=0, bg=self.theme_mgr.current["panel_bg"], fg=self.theme_mgr.current["panel_fg"])
        bookmarks: List[Dict[str, str]] = self.config_mgr.get("bookmarks", [])

        for bm in bookmarks:
            p = Path(bm["path"])
            menu.add_command(
                label=f"📂 {bm['name']} ({p})",
                command=lambda path=p: self.active_panel.navigate_to(path)
            )

        menu.add_separator()
        menu.add_command(
            label="⭐ Додати поточну папку до закладок...",
            command=self._add_current_to_bookmarks
        )

        # Зберігаємо активне посилання на меню
        self._bookmarks_menu = menu

        # Розрахунок координат під заголовком активної панелі
        x = self.active_panel.winfo_rootx() + 30
        y = self.active_panel.winfo_rooty() + 50
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()
        return "break"

    def _add_current_to_bookmarks(self):
        cur = self.active_panel.current_path
        def confirm_add(name: str):
            self.config_mgr.add_bookmark(name, str(cur))
            messagebox.showinfo("Закладки", f"Папку '{name}' додано до закладок!", parent=self.root)

        InputDialog(
            self.root,
            title="Додати закладку",
            prompt="Введіть назву для закладки:",
            initial_value=cur.name or str(cur),
            theme=self.theme_mgr.current,
            on_confirm=confirm_add
        )

    def action_toggle_terminal(self):
        """F11: Перемикання на вкладку консолі."""
        current_tab = self.active_panel.notebook.index("current")
        new_tab = 1 if current_tab == 0 else 0
        self.active_panel.notebook.select(new_tab)
        if new_tab == 1:
            self.active_panel.terminal.entry_cmd.focus_set()
        else:
            self.active_panel.tree.focus_set()

    def _on_panel_selection_change(self, panel: FilePanel):
        """Оновлення вмісту QuickView у пасивній панелі при зміні виділеного елемента."""
        if panel == self.active_panel and self.quick_view_panel:
            item = panel.get_selected_item()
            self.quick_view_panel.update_quick_view(item, panel.current_path)

    def action_quick_view(self):
        """Ctrl+Q: Перемикання швидкого перегляду QuickView у пасивній панелі."""
        if self.quick_view_panel:
            self._close_quick_view()
        else:
            passive = self.get_inactive_panel()
            self.quick_view_panel = passive
            passive.show_quick_view(
                on_close=self._close_quick_view,
                on_tab_out=self._on_quick_view_tab_out
            )
            item = self.active_panel.get_selected_item()
            passive.update_quick_view(item, self.active_panel.current_path)
        return "break"

    def _close_quick_view(self):
        """Закриває режим швидкого перегляду та повертає звичайний стан пасивної панелі."""
        if self.quick_view_panel:
            p = self.quick_view_panel
            self.quick_view_panel = None
            p.hide_quick_view()
        self.active_panel.focus_current_widget()

    def _on_quick_view_tab_out(self):
        """Повернення фокусу з QuickView у список файлів активної панелі при натисканні Tab."""
        self.active_panel.focus_current_widget()

    def action_folder_stats(self):
        """Ctrl+Q: Швидкий перегляд QuickView (аліас)."""
        return self.action_quick_view()

    def action_tools(self):
        """F12: Меню додаткових утиліт із кнопками-плитками."""
        ToolsDialog(self.root, self, self.theme_mgr.current)

    def action_compare_folders(self):
        """Розширене порівняння каталогів лівої та правої панелей."""
        FolderCompareDialog(self.root, self.left_panel, self.right_panel, self.theme_mgr.current)

    def action_compare_files(self):
        """Порівняння двох файлів за вмістом у стилі Git Diff (по одному з кожної панелі)."""
        left_item = self.left_panel.get_selected_item()
        right_item = self.right_panel.get_selected_item()

        # Якщо в одній з панелей нічого не виділено курсором, але є відмічені файли
        if not left_item and self.left_panel.marked_paths:
            p = next(iter(self.left_panel.marked_paths))
            left_item = self.left_panel._items_by_path.get(p)
        if not right_item and self.right_panel.marked_paths:
            p = next(iter(self.right_panel.marked_paths))
            right_item = self.right_panel._items_by_path.get(p)

        if not left_item or not right_item:
            messagebox.showwarning(
                "Порівняння файлів",
                "Будь ласка, оберіть по одному файлу в лівій та правій панелях для їх порівняння за вмістом!",
                parent=self.root
            )
            return

        if left_item.is_dir or right_item.is_dir:
            if messagebox.askyesno(
                "Порівняння елементів",
                "Один з обраних елементів є папкою.\nБажаєте відкрити інструмент порівняння каталогів?",
                parent=self.root
            ):
                self.action_compare_folders()
            return

        FileDiffDialog(self.root, left_item.path, right_item.path, self.theme_mgr.current)

    def action_disk_analyzer(self):
        """Аналізатор використання дискового простору."""
        def go_to_file(path: Path):
            target_dir = path.parent if path.is_file() else path
            self.active_panel.navigate_to(target_dir)
            if path.is_file():
                self.active_panel._select_item_by_name(path.name)

        poll_interval = self.config_mgr.get("scan_poll_interval_ms", 1000)
        DiskAnalyzerDialog(
            self.root,
            self.active_panel.current_path,
            self.theme_mgr.current,
            on_go_to_file=go_to_file,
            poll_interval_ms=poll_interval
        )

    def action_properties(self):
        """Властивості файлу/каталогу."""
        item = self.active_panel.get_selected_item()
        if not item or item.is_up_dir:
            return
        msg = (
            f"Ім'я: {item.name}\n"
            f"Шлях: {item.path}\n"
            f"Тип: {'Каталог' if item.is_dir else 'Файл (' + item.extension + ')'}\n"
            f"Розмір: {item.formatted_size} ({item.size:,} байт)\n"
            f"Змінено: {item.formatted_date}"
        )
        messagebox.showinfo("Властивості", msg, parent=self.root)

    def action_batch_rename(self):
        """Утиліта: Групове перейменування файлів (Ctrl+M)."""
        items = self.active_panel.get_items_for_operation()
        if not items:
            # Якщо нічого не виділено, беремо всі файли з поточної папки
            try:
                cur_dir = Path(self.active_panel.current_path)
                items = [p for p in cur_dir.iterdir() if p.is_file()]
            except Exception:
                items = []

        if not items:
            messagebox.showinfo(
                "Групове перейменування",
                "Немає файлів для перейменування в поточному каталозі.",
                parent=self.root
            )
            return

        def _on_done():
            self.left_panel.refresh()
            self.right_panel.refresh()

        BatchRenameDialog(
            self.root,
            items,
            self.theme_mgr.current,
            on_completed_callback=_on_done
        )

    def action_checksums(self):
        """Утиліта: Обчислення та перевірка контрольних сум (хешів)."""
        items = self.active_panel.get_items_for_operation()
        target_paths = items if items else [Path(self.active_panel.current_path)]
        ChecksumDialog(
            self.root,
            target_paths,
            self.theme_mgr.current,
            initial_dir=Path(self.active_panel.current_path)
        )

    def action_duplicates(self):
        """Утиліта: Пошук файлів-дублікатів."""
        def go_to_file(path: Path):
            target_dir = path.parent if path.is_file() else path
            self.active_panel.navigate_to(target_dir)
            if path.is_file():
                self.active_panel._select_item_by_name(path.name)

        DuplicatesDialog(
            self.root,
            active_path=self.active_panel.current_path,
            other_path=self.get_inactive_panel().current_path,
            theme=self.theme_mgr.current,
            on_navigate_to_file=go_to_file
        )

    def action_help(self):
        """F1: Довідка про гарячі клавіші."""
        help_text = (
            "=== КЛАСИЧНІ ГАРЯЧІ КЛАВІШІ ===\n\n"
            "Tab           - Перемикання активної панелі (ліва / права)\n"
            "Enter         - Відкрити папку / запустити файл\n"
            "Shift+Enter   - Відкрити папку у Windows Explorer\n"
            "Backspace     - На папку вище [..]\n"
            "Home / End    - На перший / останній файл у списку\n"
            "Insert/Space  - Маркування файлів (жовтим кольором)\n"
            "+ / -         - Виділити / зняти виділення за маскою (*.py, *.log)\n"
            "*             - Інвертувати виділення\n"
            "Alt + буква   - Швидкий пошук у панелі (перехід до файлу)\n"
            "Alt + F7      - Розширений пошук файлів та вмісту\n"
            "Ctrl + D      - Меню закладок улюблених папок\n"
            "Ctrl + Q      - Швидкий перегляд файлу / папки у пасивній панелі\n"
            "Ctrl + U      - Поміняти ліву та праву панелі місцями\n"
            "Ctrl + →/←    - Зрівняти шлях між панелями [=]\n"
            "Alt + F1/F2   - Меню вибору диска лівої/правої панелі\n\n"
            "F1  - Ця довідка\n"
            "F2  - Оновити вміст каталогу\n"
            "F3  - Розумний перегляд файлу (Text / Hex)\n"
            "F4  - Редагувати (зовнішній / вбудований)\n"
            "Shift+F4 - Створити новий файл і відкрити в редакторі\n"
            "Alt+F4 - Вбудований редактор тексту\n"
            "F5  - Копіювання файлів у сусідню панель\n"
            "F6  - Переміщення / Перейменування\n"
            "F7  - Створити нову папку\n"
            "F8  - Видалити виділені файли\n"
            "F9  - Пошук файлів\n"
            "F10 - Вихід із програми\n"
            "F11 - Перемкнути вкладку Консоль / Файли\n"
            "F12 - Утиліти (вікно додаткових функцій, порівняння папок)"
        )
        messagebox.showinfo("F1: Довідка", help_text, parent=self.root)

    def _populate_theme_menu(self):
        """Динамічно заповнює підменю вибору тем зі списку themes/."""
        self.m_theme.delete(0, tk.END)
        for key, name in self.theme_mgr.get_theme_display_names():
            is_active = (key == self.theme_mgr.current_key)
            prefix = "✓ " if is_active else "   "
            self.m_theme.add_command(
                label=f"{prefix}{name}",
                command=lambda k=key: self.change_theme(k)
            )
        self.m_theme.add_separator()
        self.m_theme.add_command(label="🔄 Оновити список тем", command=self._reload_themes_from_menu)
        self.m_theme.add_command(label="📁 Відкрити папку тем...", command=self._open_themes_folder)

    def _reload_themes_from_menu(self):
        """Оновлює список тем з диска та синхронізує меню і Combobox."""
        self.theme_mgr.reload_themes()
        self._populate_theme_menu()
        if hasattr(self, "toolbar") and hasattr(self.toolbar, "_populate_theme_combobox"):
            self.toolbar._populate_theme_combobox()

    def _open_themes_folder(self):
        """Відкриває каталог themes/ у системному Провіднику Windows."""
        from ui.themes import THEMES_DIR
        try:
            THEMES_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(str(THEMES_DIR))
        except Exception as e:
            messagebox.showerror("Помилка", f"Не вдалося відкрити папку тем:\n{e}", parent=self.root)

    def change_theme(self, theme_key: str):
        """Зміна теми оформлення програми."""
        self.theme_mgr.set_theme(theme_key)
        self.config_mgr.set("theme", theme_key)
        t = self.theme_mgr.current

        self.theme_mgr.apply_ttk_styles(self.style)
        self.root.configure(bg=t["bg"])
        self.paned_window.configure(bg=t["bg"])

        self.toolbar.update_theme(t)
        self.left_panel.update_theme(t)
        self.right_panel.update_theme(t)
        self.fbar.update_theme(t)

        if hasattr(self, "m_theme"):
            self._populate_theme_menu()

    def on_quit(self):
        """Збереження налаштувань, геометрії вікна та вихід (F10)."""
        try:
            self._close_quick_view()
        except Exception:
            pass
        try:
            if hasattr(self, "left_panel") and hasattr(self.left_panel, "current_path"):
                self.config_mgr.set("left_path", str(self.left_panel.current_path))
            if hasattr(self, "right_panel") and hasattr(self.right_panel, "current_path"):
                self.config_mgr.set("right_path", str(self.right_panel.current_path))
            self.config_mgr.set("window_geometry", self.root.geometry())
            self.config_mgr.save()
        except Exception:
            pass
        self.root.destroy()
