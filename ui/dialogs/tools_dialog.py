"""
F12: Вікно додаткових функцій та утиліт із кнопками-плитками (Card/Tile interface).
Дозволяє запускати утиліти (порівняння папок, властивості тощо) або переглядати заплановані модулі.
Розташування виключно за допомогою методу grid.
"""
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Dict, Any, Callable, List
from ui.dialogs.window_utils import center_window
from ui.dialogs.folder_compare_dialog import FolderCompareDialog

class ToolsDialog(tk.Toplevel):
    """Діалогове вікно вибору утиліт із картками-плитками."""

    def __init__(self, parent, main_window, theme: Dict[str, Any]):
        super().__init__(parent)
        self.parent = parent
        self.main_window = main_window
        self.theme = theme

        self.title("F12: Утиліти та додаткові функції")
        self.resizable(False, False)
        self.configure(bg=theme["bg"])

        self.transient(parent)
        self.grab_set()

        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.tile_actions: Dict[str, Callable] = {}

        self._build_ui()
        center_window(self, parent, width=760, height=490)

        # Гарячі клавіші для швидкого вибору плитки
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda e: self.destroy())
        for i in range(1, 7):
            self.bind(str(i), lambda e, idx=str(i): self._trigger_hotkey(idx))

        self.focus_set()

    def _trigger_hotkey(self, idx: str):
        cmd = self.tile_actions.get(idx)
        if cmd:
            cmd()

    def _build_ui(self):
        t = self.theme
        font_main = (t["font_family"], t["font_size"])
        font_bold = (t["font_family"], t["font_size"], "bold")
        font_title = (t["font_family"], t["font_size"] + 3, "bold")

        # ---------------- 1. Заголовок вікна ----------------
        header_frame = tk.Frame(self, bg=t["header_bg"], padx=14, pady=10)
        header_frame.grid(row=0, column=0, sticky="ew")
        header_frame.grid_columnconfigure(0, weight=1)

        lbl_title = tk.Label(
            header_frame,
            text="🧰 Додаткові функції та утиліти (F12)",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=font_title,
            anchor="w"
        )
        lbl_title.grid(row=0, column=0, sticky="w")

        lbl_sub = tk.Label(
            header_frame,
            text="Оберіть потрібну утиліту або натисніть відповідну цифрову клавішу [1-6]:",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=(t["font_family"], t["font_size"] - 1),
            anchor="w"
        )
        lbl_sub.grid(row=1, column=0, sticky="w", pady=(2, 0))

        # ---------------- 2. Контейнер для кнопок-плиток (2 стовпчики x 3 рядки) ----------------
        tiles_container = tk.Frame(self, bg=t["bg"], padx=12, pady=10)
        tiles_container.grid(row=1, column=0, sticky="nsew")

        tiles_container.grid_columnconfigure(0, weight=1)
        tiles_container.grid_columnconfigure(1, weight=1)
        tiles_container.grid_rowconfigure(0, weight=1)
        tiles_container.grid_rowconfigure(1, weight=1)
        tiles_container.grid_rowconfigure(2, weight=1)

        # Перелік плиток
        tiles_data = [
            {
                "num": "1",
                "icon": "⚖️",
                "title": "Порівняння та Diff файлів",
                "desc": "Порівняння каталогів або паралельний аналіз вмісту файлів (Git Diff) з двосторонньою синхронізацією.",
                "badge": "🟢 Доступно",
                "badge_color": "#28a745",
                "action": self._action_compare_folders,
                "row": 0,
                "col": 0,
            },
            {
                "num": "2",
                "icon": "📊",
                "title": "Аналізатор диску",
                "desc": "Аналіз використання дискового простору, розмірів каталогів та діаграма розподілу великих файлів.",
                "badge": "🟢 Доступно",
                "badge_color": "#28a745",
                "action": self._action_disk_analyzer,
                "row": 0,
                "col": 1,
            },
            {
                "num": "3",
                "icon": "🏷️",
                "title": "Групове перейменування",
                "desc": "Пакетне перейменування файлів за шаблонами ([N], [E], [C]), пошуком і заміною (Regex) та зміною регістру.",
                "badge": "🟢 Доступно",
                "badge_color": "#28a745",
                "action": self._action_batch_rename,
                "row": 1,
                "col": 0,
            },
            {
                "num": "4",
                "icon": "🛡️",
                "title": "Контрольні суми (Хеші)",
                "desc": "Обчислення та звірка контрольних сум CRC32, MD5, SHA-1, SHA-256 для контролю цілісності файлів.",
                "badge": "🟢 Доступно",
                "badge_color": "#28a745",
                "action": self._action_checksums,
                "row": 1,
                "col": 1,
            },
            {
                "num": "5",
                "icon": "🔍",
                "title": "Пошук дублікатів",
                "desc": "Швидкий пошук ідентичних файлів за байтовим вмістом і хешами для оптимізації дискового простору.",
                "badge": "🟢 Доступно",
                "badge_color": "#28a745",
                "action": self._action_duplicates,
                "row": 2,
                "col": 0,
            },
            {
                "num": "6",
                "icon": "ℹ️",
                "title": "Властивості елемента",
                "desc": "Детальна інформація про поточний виділений елемент (розмір, точні дати, права та шлях).",
                "badge": "🟢 Доступно",
                "badge_color": "#28a745",
                "action": self._action_properties,
                "row": 2,
                "col": 1,
            },
        ]

        for item in tiles_data:
            self._create_tile(tiles_container, item)
            self.tile_actions[item["num"]] = item["action"]

        # ---------------- 3. Нижня панель ----------------
        bottom_frame = tk.Frame(self, bg=t["toolbar_bg"], padx=12, pady=8)
        bottom_frame.grid(row=2, column=0, sticky="ew")
        bottom_frame.grid_columnconfigure(0, weight=1)

        lbl_hint = tk.Label(
            bottom_frame,
            text="💡 Натисніть на плитку мишкою або клавішу [1]..[6] на клавіатурі",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"] - 1),
            anchor="w"
        )
        lbl_hint.grid(row=0, column=0, sticky="w")

        btn_close = tk.Button(
            bottom_frame,
            text="❌ Закрити (Esc)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            activebackground=t.get("toolbar_btn_active", t["toolbar_btn_bg"]),
            font=font_main,
            relief="raised",
            padx=12,
            pady=3,
            cursor="hand2",
            command=self.destroy
        )
        btn_close.grid(row=0, column=1, sticky="e")

    def _create_tile(self, parent: tk.Widget, data: Dict[str, Any]):
        t = self.theme
        default_bg = t["panel_bg"]
        default_fg = t["panel_fg"]
        hover_bg = t.get("select_bg", "#00AAAA")
        hover_fg = t.get("select_fg", "#000000")

        # Картка-плитка
        card = tk.Frame(
            parent,
            bg=default_bg,
            relief="ridge",
            borderwidth=2,
            padx=10,
            pady=8,
            cursor="hand2"
        )
        card.grid(row=data["row"], column=data["col"], sticky="nsew", padx=6, pady=6)
        card.grid_columnconfigure(1, weight=1)

        # Верхній рядок картки: Іконка + Номер + Заголовок + Бейдж
        top_row = tk.Frame(card, bg=default_bg)
        top_row.grid(row=0, column=0, columnspan=2, sticky="ew")
        top_row.grid_columnconfigure(1, weight=1)

        lbl_num = tk.Label(
            top_row,
            text=f"[{data['num']}]",
            bg=t.get("fkey_bg", "#000000"),
            fg=t.get("fkey_fg", "#00FFFF"),
            font=(t["font_family"], t["font_size"] - 1, "bold"),
            padx=4,
            pady=1,
            relief="groove"
        )
        lbl_num.grid(row=0, column=0, sticky="w", padx=(0, 6))

        lbl_title = tk.Label(
            top_row,
            text=f"{data['icon']} {data['title']}",
            bg=default_bg,
            fg=default_fg,
            font=(t["font_family"], t["font_size"] + 1, "bold"),
            anchor="w"
        )
        lbl_title.grid(row=0, column=1, sticky="w")

        lbl_badge = tk.Label(
            top_row,
            text=data["badge"],
            bg=default_bg,
            fg=data["badge_color"],
            font=(t["font_family"], t["font_size"] - 1, "bold"),
            anchor="e"
        )
        lbl_badge.grid(row=0, column=2, sticky="e")

        # Опис функції
        lbl_desc = tk.Label(
            card,
            text=data["desc"],
            bg=default_bg,
            fg=default_fg,
            font=(t["font_family"], t["font_size"] - 1),
            justify="left",
            wraplength=320,
            anchor="nw"
        )
        lbl_desc.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(6, 0))

        # Ефект наведення миші (Hover)
        interactive_widgets = [card, top_row, lbl_title, lbl_desc, lbl_badge]

        def on_enter(event):
            card.configure(bg=hover_bg)
            top_row.configure(bg=hover_bg)
            lbl_title.configure(bg=hover_bg, fg=hover_fg)
            lbl_desc.configure(bg=hover_bg, fg=hover_fg)
            lbl_badge.configure(bg=hover_bg)

        def on_leave(event):
            card.configure(bg=default_bg)
            top_row.configure(bg=default_bg)
            lbl_title.configure(bg=default_bg, fg=default_fg)
            lbl_desc.configure(bg=default_bg, fg=default_fg)
            lbl_badge.configure(bg=default_bg)

        for w in interactive_widgets:
            w.bind("<Enter>", on_enter)
            w.bind("<Leave>", on_leave)
            w.bind("<Button-1>", lambda e, act=data["action"]: act())

    def _action_compare_folders(self):
        """Запуск порівняння папок або паралельного Diff виділених файлів."""
        self.destroy()
        try:
            left_item = self.main_window.left_panel.get_selected_item()
            right_item = self.main_window.right_panel.get_selected_item()
            if left_item and right_item and not left_item.is_dir and not right_item.is_dir:
                self.main_window.action_compare_files()
                return
        except Exception:
            pass
        self.main_window.action_compare_folders()

    def _action_disk_analyzer(self):
        """Запуск аналізатора використання дискового простору."""
        self.destroy()
        self.main_window.action_disk_analyzer()

    def _action_batch_rename(self):
        """Запуск утиліти групового перейменування."""
        self.destroy()
        self.main_window.action_batch_rename()

    def _action_checksums(self):
        """Запуск утиліти обчислення та перевірки контрольних сум."""
        self.destroy()
        self.main_window.action_checksums()

    def _action_duplicates(self):
        """Запуск утиліти пошуку дублікатів."""
        self.destroy()
        self.main_window.action_duplicates()

    def _action_properties(self):
        """Показ властивостей активного елемента."""
        self.destroy()
        self.main_window.action_properties()

    def _show_coming_soon(self, title: str):
        """Інформаційне повідомлення для запланованих функцій."""
        msg = (
            f"Утиліта '{title}' знаходиться на етапі проектування.\n\n"
            f"Вона буде реалізована в наступному оновленні PFM з повним набором "
            f"можливостей та налаштувань."
        )
        messagebox.showinfo(title, msg, parent=self)
