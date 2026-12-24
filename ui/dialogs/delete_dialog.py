"""
Діалогове модальне вікно підтвердження видалення файлів та каталогів (F8 / Delete / Shift+Delete).
Підтримує переміщення у Кошик Windows або безповоротне видалення з диска.
Розташування елементів виключно за допомогою методу grid.
"""
import sys
import tkinter as tk
from tkinter import ttk
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List, Optional, Callable

from services.fs_service import FileSystemService
from ui.dialogs.window_utils import center_window


class DeleteConfirmDialog(tk.Toplevel):
    """
    Повноцінне модальне діалогове вікно підтвердження видалення файлів і папок.
    Надає детальний огляд вибраних елементів, вибір між Кошиком та безповоротним видаленням,
    а також підтримку клавіатурних комбінацій (Enter, Esc, Shift+Delete).
    """

    def __init__(
        self,
        parent: tk.Misc,
        items: List[Path],
        theme: Dict[str, Any],
        is_permanent_default: bool = False,
        on_confirm: Optional[Callable[[bool], None]] = None
    ):
        super().__init__(parent)
        self.parent = parent
        self.items = items
        self.theme = theme
        self.on_confirm = on_confirm

        self.confirmed = False
        self.to_recycle = False

        is_windows = (sys.platform == "win32")
        self.is_windows = is_windows

        # За замовчуванням: у Windows - Кошик, якщо не було натиснуто Shift; інакше - безповоротно
        if not is_windows:
            initial_mode = "permanent"
        elif is_permanent_default:
            initial_mode = "permanent"
        else:
            initial_mode = "recycle"

        self.var_mode = tk.StringVar(value=initial_mode)

        self._item_count = len(items)
        self._is_multi = self._item_count > 1

        title_badge = "Shift+F8" if is_permanent_default else "F8"
        self.title(f"{title_badge}: Підтвердження видалення")
        w_width = 600
        w_height = 460 if self._is_multi else 370
        self.minsize(540, 340)
        self.configure(bg=theme["bg"])

        # Модальність
        self.transient(parent)
        self.grab_set()

        # Grid структура
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_ui()

        # Центрування
        center_window(self, parent, width=w_width, height=w_height)

        # Гарячі клавіші
        self.bind("<Return>", lambda e: self._on_confirm())
        self.bind("<KP_Enter>", lambda e: self._on_confirm())
        self.bind("<Escape>", lambda e: self._on_cancel())
        self.bind("<Shift-Delete>", lambda e: self._set_permanent_mode())
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

        # Фокус на кнопку підтвердження для швидкого виконання по Enter
        self.btn_confirm.focus_set()

    def _build_ui(self):
        t = self.theme
        font_family = t.get("font_family", "Segoe UI")
        font_size = t.get("font_size", 10)

        # --- Рядок 0: Шапка діалогу (Header Frame) ---
        header_frame = tk.Frame(self, bg=t["header_bg"], padx=14, pady=10)
        header_frame.grid(row=0, column=0, sticky="ew")
        header_frame.grid_columnconfigure(1, weight=1)

        self.lbl_icon = tk.Label(
            header_frame,
            text="🗑️",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=(font_family, font_size + 10)
        )
        self.lbl_icon.grid(row=0, column=0, rowspan=2, padx=(0, 12))

        header_title = f"Видалити {self._item_count} елемент(ів)?" if self._is_multi else "Видалити об'єкт?"
        self.lbl_title = tk.Label(
            header_frame,
            text=header_title,
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=(font_family, font_size + 3, "bold"),
            anchor="w"
        )
        self.lbl_title.grid(row=0, column=1, sticky="w")

        subtitle = (
            f"Виділено для видалення об'єктів: {self._item_count}"
            if self._is_multi else
            f"«{self.items[0].name}»"
        )
        self.lbl_subtitle = tk.Label(
            header_frame,
            text=subtitle,
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=(font_family, font_size - 1),
            anchor="w"
        )
        self.lbl_subtitle.grid(row=1, column=1, sticky="w")

        # --- Рядок 1: Тіло діалогу (Інформація про елементи + режим) ---
        body_frame = tk.Frame(self, bg=t["panel_bg"], padx=14, pady=12, relief="groove", borderwidth=1)
        body_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=(8, 4))
        body_frame.grid_columnconfigure(0, weight=1)

        cur_row = 0

        # Блок деталей про елементи
        if not self._is_multi and self.items:
            # Одиночний об'єкт
            cur_row = self._build_single_item_view(body_frame, cur_row, font_family, font_size)
        else:
            # Множина об'єктів
            cur_row = self._build_multi_item_view(body_frame, cur_row, font_family, font_size)

        # Розділювач
        sep = tk.Frame(body_frame, bg=t.get("inactive_panel_border", "#444444"), height=1)
        sep.grid(row=cur_row, column=0, sticky="ew", pady=(10, 8))
        cur_row += 1

        # Блок вибору режиму видалення
        cur_row = self._build_mode_selector(body_frame, cur_row, font_family, font_size)

        # --- Рядок 2: Нижня панель кнопок ---
        btn_bar = tk.Frame(self, bg=t["toolbar_bg"], padx=14, pady=10)
        btn_bar.grid(row=2, column=0, sticky="ew")
        btn_bar.grid_columnconfigure(0, weight=1)

        # Підказка для гарячих клавіш зліва
        lbl_hint = tk.Label(
            btn_bar,
            text="Підказка: Shift+Delete — безповоротне видалення",
            bg=t["toolbar_bg"],
            fg=t.get("ftext_fg", "#888888"),
            font=(font_family, font_size - 2)
        )
        lbl_hint.grid(row=0, column=0, sticky="w")

        btn_container = tk.Frame(btn_bar, bg=t["toolbar_bg"])
        btn_container.grid(row=0, column=1, sticky="e")

        self.btn_confirm = tk.Button(
            btn_container,
            text=" 🗑️ Видалити (Enter) ",
            bg=t["select_bg"],
            fg=t["select_fg"],
            activebackground=t.get("active_panel_border", "#007acc"),
            activeforeground="#ffffff",
            font=(font_family, font_size, "bold"),
            command=self._on_confirm,
            relief="raised",
            padx=14,
            pady=4,
            cursor="hand2"
        )
        self.btn_confirm.grid(row=0, column=0, padx=6)

        self.btn_cancel = tk.Button(
            btn_container,
            text=" Скасувати (Esc) ",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            activebackground=t.get("toolbar_btn_active", "#3e3e4d"),
            activeforeground=t["toolbar_fg"],
            font=(font_family, font_size),
            command=self._on_cancel,
            relief="groove",
            padx=12,
            pady=4,
            cursor="hand2"
        )
        self.btn_cancel.grid(row=0, column=1)

        # Оновлюємо стан тексту та підказок відповідно до вибраного режиму
        self._update_mode_ui()

    def _build_single_item_view(self, parent: tk.Frame, start_row: int, font_family: str, font_size: int) -> int:
        t = self.theme
        item = self.items[0]

        is_dir = False
        size_str = "—"
        date_str = "—"
        try:
            is_dir = item.is_dir()
            st = item.stat()
            if not is_dir:
                size_str = f"{FileSystemService.format_size(st.st_size)} ({st.st_size:,} байт)"
            else:
                size_str = "Папка з файлами"
            date_str = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            pass

        info_card = tk.Frame(parent, bg=t["bg"], padx=10, pady=8, relief="solid", borderwidth=1)
        info_card.grid(row=start_row, column=0, sticky="ew")
        info_card.grid_columnconfigure(1, weight=1)

        icon_char = "📁" if is_dir else "📄"
        lbl_type_icon = tk.Label(
            info_card,
            text=icon_char,
            bg=t["bg"],
            fg=t["fg"],
            font=(font_family, font_size + 4)
        )
        lbl_type_icon.grid(row=0, column=0, rowspan=3, padx=(0, 10), sticky="n")

        # Назва
        lbl_name = tk.Label(
            info_card,
            text=item.name,
            bg=t["bg"],
            fg=t["fg"],
            font=(font_family, font_size + 1, "bold"),
            anchor="w"
        )
        lbl_name.grid(row=0, column=1, sticky="w")

        # Повний шлях
        lbl_path = tk.Label(
            info_card,
            text=str(item),
            bg=t["bg"],
            fg=t.get("ftext_fg", "#888888"),
            font=(font_family, font_size - 1),
            anchor="w",
            wraplength=520,
            justify="left"
        )
        lbl_path.grid(row=1, column=1, sticky="w", pady=(2, 4))

        # Розмір та дата
        type_desc = "Папка" if is_dir else f"Файл {item.suffix.lower() or ''}"
        meta_text = f"Тип: {type_desc}   •   Розмір: {size_str}   •   Змінено: {date_str}"
        lbl_meta = tk.Label(
            info_card,
            text=meta_text,
            bg=t["bg"],
            fg=t["fg"],
            font=(font_family, font_size - 1),
            anchor="w"
        )
        lbl_meta.grid(row=2, column=1, sticky="w")

        return start_row + 1

    def _build_multi_item_view(self, parent: tk.Frame, start_row: int, font_family: str, font_size: int) -> int:
        t = self.theme
        parent.grid_rowconfigure(start_row + 1, weight=1)

        # Розраховуємо кількість файлів, папок та сумарний розмір
        file_count = 0
        dir_count = 0
        total_size = 0
        for p in self.items:
            try:
                if p.is_dir():
                    dir_count += 1
                else:
                    file_count += 1
                    total_size += p.stat().st_size
            except Exception:
                pass

        summary_parts = []
        if file_count > 0:
            summary_parts.append(f"📄 Файлів: {file_count}")
        if dir_count > 0:
            summary_parts.append(f"📁 Папок: {dir_count}")
        if total_size > 0:
            summary_parts.append(f"📦 Розмір файлів: {FileSystemService.format_size(total_size)}")

        summary_text = "   •   ".join(summary_parts) if summary_parts else f"Всього об'єктів: {len(self.items)}"

        lbl_summary = tk.Label(
            parent,
            text=summary_text,
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            font=(font_family, font_size, "bold"),
            anchor="w"
        )
        lbl_summary.grid(row=start_row, column=0, sticky="w", pady=(0, 6))

        # Список для попереднього перегляду виділених файлів
        list_container = tk.Frame(parent, bg=t["panel_bg"])
        list_container.grid(row=start_row + 1, column=0, sticky="nsew")
        list_container.grid_rowconfigure(0, weight=1)
        list_container.grid_columnconfigure(0, weight=1)

        self.items_listbox = tk.Listbox(
            list_container,
            bg=t["bg"],
            fg=t["fg"],
            selectbackground=t["select_bg"],
            selectforeground=t["select_fg"],
            font=(font_family, font_size - 1),
            relief="solid",
            borderwidth=1,
            height=6,
            exportselection=False
        )
        self.items_listbox.grid(row=0, column=0, sticky="nsew")

        scrollbar = ttk.Scrollbar(list_container, orient="vertical", command=self.items_listbox.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.items_listbox.configure(yscrollcommand=scrollbar.set)

        # Заповнюємо список елементами
        for p in self.items:
            try:
                if p.is_dir():
                    entry_text = f"📁 {p.name}/ ({p})"
                else:
                    sz_str = FileSystemService.format_size(p.stat().st_size)
                    entry_text = f"📄 {p.name} [{sz_str}] ({p.parent})"
            except Exception:
                entry_text = f"• {p.name} ({p})"
            self.items_listbox.insert(tk.END, entry_text)

        return start_row + 2

    def _build_mode_selector(self, parent: tk.Frame, start_row: int, font_family: str, font_size: int) -> int:
        t = self.theme

        lbl_choice = tk.Label(
            parent,
            text="⚙️ Оберіть спосіб видалення:",
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            font=(font_family, font_size, "bold"),
            anchor="w"
        )
        lbl_choice.grid(row=start_row, column=0, sticky="w", pady=(0, 4))

        mode_box = tk.Frame(parent, bg=t["panel_bg"])
        mode_box.grid(row=start_row + 1, column=0, sticky="ew")
        mode_box.grid_columnconfigure(0, weight=1)

        # 1. Кошик Windows
        if self.is_windows:
            self.radio_recycle = tk.Radiobutton(
                mode_box,
                text="🗑️ Перемістити у Кошик Windows (безпечне видалення, можливість відновити)",
                value="recycle",
                variable=self.var_mode,
                bg=t["panel_bg"],
                fg=t["panel_fg"],
                activebackground=t["panel_bg"],
                activeforeground=t["panel_fg"],
                selectcolor=t["bg"],
                font=(font_family, font_size),
                anchor="w",
                command=self._update_mode_ui
            )
            self.radio_recycle.grid(row=0, column=0, sticky="w", pady=2)

        # 2. Безповоротне видалення
        self.radio_permanent = tk.Radiobutton(
            mode_box,
            text="⚠️ Видалити БЕЗПОВОРОТНО з диска (без можливості відновлення)",
            value="permanent",
            variable=self.var_mode,
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            activebackground=t["panel_bg"],
            activeforeground=t["panel_fg"],
            selectcolor=t["bg"],
            font=(font_family, font_size),
            anchor="w",
            command=self._update_mode_ui
        )
        row_perm = 1 if self.is_windows else 0
        self.radio_permanent.grid(row=row_perm, column=0, sticky="w", pady=2)

        # Рядок динамічного статусу/попередження
        self.lbl_warning_note = tk.Label(
            parent,
            text="",
            bg=t["panel_bg"],
            fg="#e06c75",
            font=(font_family, font_size - 1, "bold"),
            anchor="w"
        )
        self.lbl_warning_note.grid(row=start_row + 2, column=0, sticky="w", pady=(4, 0))

        return start_row + 3

    def _set_permanent_mode(self):
        """Швидке перемикання в режим безповоротного видалення по Shift+Delete."""
        self.var_mode.set("permanent")
        self._update_mode_ui()

    def _update_mode_ui(self):
        """Оновлює стиль та тексти під час зміни радіокнопки."""
        t = self.theme
        mode = self.var_mode.get()

        if mode == "recycle":
            self.lbl_icon.config(text="🗑️")
            self.lbl_warning_note.config(
                text="ℹ️ Файли будуть переміщені у Кошик Windows і зможуть бути відновлені.",
                fg=t.get("terminal_prompt", "#98c379")
            )
            self.btn_confirm.config(
                text=" 🗑️ В Кошик (Enter) ",
                bg=t["select_bg"],
                fg=t["select_fg"]
            )
        else:
            self.lbl_icon.config(text="⚠️")
            self.lbl_warning_note.config(
                text="⚠️ УВАГА: Файли буде безповоротно видалено з накопичувача!",
                fg=t.get("terminal_error", "#e06c75")
            )
            self.btn_confirm.config(
                text=" ⚠️ Знищити назавжди (Enter) ",
                bg="#b22222",
                fg="#ffffff"
            )

    def _on_confirm(self):
        """Підтвердження видалення."""
        self.confirmed = True
        self.to_recycle = (self.var_mode.get() == "recycle" and self.is_windows)
        self._close()
        if self.on_confirm:
            self.on_confirm(self.to_recycle)

    def _on_cancel(self):
        """Скасування видалення."""
        self.confirmed = False
        self._close()

    def _close(self):
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()

