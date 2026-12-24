"""
Діалог запиту параметрів перед початком копіювання або переміщення файлів (F5 / F6).
Розташування елементів виключно за допомогою методу grid.
"""
import threading
import tkinter as tk
from tkinter import ttk, filedialog
from pathlib import Path
from typing import Dict, Any, List, Callable, Optional

from services.fs_service import FileSystemService, evaluate_copy_scope_and_conflicts
from ui.dialogs.window_utils import center_window
from core import ui_dispatch

CONFLICT_OPTIONS = [
    ("ask", "❓ Запитувати підтвердження для кожного файлу"),
    ("overwrite_all", "⚠️ Перезаписувати всі існуючі файли"),
    ("overwrite_older", "🕒 Перезаписувати тільки старіші файли (Оновити)"),
    ("overwrite_smaller", "📏 Перезаписувати тільки менші за розміром файли"),
    ("overwrite_different", "≠ Перезаписувати якщо відрізняється розмір або дата"),
    ("rename_new", "📝 Автоперейменування (зберегти обидва файли)"),
    ("skip_all", "⏭️ Пропускати всі існуючі файли")
]

class CopyMoveDialog(tk.Toplevel):
    """
    Модальний діалог підтвердження операції F5 (Копіювання) / F6 (Переміщення).
    З'являється строго по центру головного вікна та має сучасний привабливий дизайн.
    """

    def __init__(
        self,
        parent,
        is_move: bool,
        items: List[Path],
        default_dest: Path,
        theme: Dict[str, Any],
        on_confirm: Callable[[Path, str], None]
    ):
        super().__init__(parent)
        self.parent = parent
        self.is_move = is_move
        self.items = items
        self.theme = theme
        self.on_confirm = on_confirm

        self._cancel_eval = threading.Event()
        self._eval_after_id = None
        self._is_closed = False
        self._eval_thread: Optional[threading.Thread] = None

        op_name = "Переміщення" if is_move else "Копіювання"
        hotkey = "F6" if is_move else "F5"
        self.title(f"{hotkey}: {op_name} файлів")
        self.minsize(580, 370)
        self.configure(bg=theme["bg"])

        # Модальність
        self.transient(parent)
        self.grab_set()

        # Grid структура діалогу
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_ui(default_dest)

        # Центрування по середині головного вікна
        center_window(self, parent, width=640, height=390)

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Escape>", lambda e: self._on_close())
        self.bind("<Return>", lambda e: self._apply())
        self.entry_dest.focus_set()

        # Запускаємо оцінку скоупу та колізій
        self._start_scope_evaluation()

    def _build_ui(self, default_dest: Path):
        t = self.theme
        op_title = "Перемістити" if self.is_move else "Скопіювати"
        icon = "📦" if self.is_move else "📋"
        badge = "F6" if self.is_move else "F5"

        # --- Рядок 0: Шапка діалогу (Header Card) ---
        header_frame = tk.Frame(self, bg=t["header_bg"], padx=14, pady=10)
        header_frame.grid(row=0, column=0, sticky="ew")
        header_frame.grid_columnconfigure(1, weight=1)

        lbl_icon = tk.Label(
            header_frame,
            text=icon,
            bg=t["header_bg"],
            font=(t["font_family"], t["font_size"] + 8)
        )
        lbl_icon.grid(row=0, column=0, rowspan=2, padx=(0, 10))

        lbl_title = tk.Label(
            header_frame,
            text=f"[{badge}] {op_title} елементів",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=(t["font_family"], t["font_size"] + 2, "bold"),
            anchor="w"
        )
        lbl_title.grid(row=0, column=1, sticky="w")

        # Підсумок елементів
        if len(self.items) == 1:
            item = self.items[0]
            try:
                if item.is_dir():
                    summary = f"Папка «{item.name}»"
                else:
                    sz = FileSystemService.format_size(item.stat().st_size)
                    summary = f"Файл «{item.name}» ({sz})"
            except Exception:
                summary = f"«{item.name}»"
        else:
            summary = f"Виділено елементів: {len(self.items)} шт."

        lbl_sub = tk.Label(
            header_frame,
            text=summary,
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=(t["font_family"], t["font_size"] - 1),
            anchor="w"
        )
        lbl_sub.grid(row=1, column=1, sticky="w")

        # --- Рядок 1: Тіло діалогу (Вміст та параметри) ---
        body_frame = tk.Frame(self, bg=t["panel_bg"], padx=16, pady=12, relief="groove", borderwidth=1)
        body_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=8)
        body_frame.grid_columnconfigure(0, weight=1)

        # 1. Поле введення цільового каталогу
        lbl_dest = tk.Label(
            body_frame,
            text="📁 Цільовий каталог призначення:",
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            font=(t["font_family"], t["font_size"], "bold"),
            anchor="w"
        )
        lbl_dest.grid(row=0, column=0, sticky="w", pady=(0, 4))

        input_box = tk.Frame(body_frame, bg=t["panel_bg"])
        input_box.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        input_box.grid_columnconfigure(0, weight=1)

        self.entry_dest = tk.Entry(
            input_box,
            font=(t["font_family"], t["font_size"] + 1),
            bg=t["bg"],
            fg=t["fg"],
            insertbackground=t["fg"],
            relief="solid",
            borderwidth=1
        )
        self.entry_dest.grid(row=0, column=0, sticky="ew", ipady=3)
        self.entry_dest.insert(0, str(default_dest))
        self.entry_dest.select_range(0, tk.END)

        btn_browse = tk.Button(
            input_box,
            text=" 📁 Огляд... ",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"] - 1),
            command=self._on_browse,
            relief="groove",
            padx=8,
            pady=2
        )
        btn_browse.grid(row=0, column=1, padx=(6, 0))
        self.entry_dest.bind("<KeyRelease>", self._on_dest_changed)

        # 2. Оцінка скоупу та колізій (швидка аналітика)
        font_main = (t["font_family"], t["font_size"])
        self.scope_frame = tk.Frame(body_frame, bg=t["bg"], padx=10, pady=8, relief="solid", borderwidth=1)
        self.scope_frame.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        self.scope_frame.grid_columnconfigure(0, weight=1)

        self.lbl_scope_stats = tk.Label(
            self.scope_frame,
            text="⏳ Оцінка скоупу операції...",
            bg=t["bg"],
            fg=t["fg"],
            font=font_main,
            anchor="w"
        )
        self.lbl_scope_stats.grid(row=0, column=0, sticky="w")

        self.lbl_scope_conflicts = tk.Label(
            self.scope_frame,
            text="⏳ Аналіз існуючих файлів у цілі...",
            bg=t["bg"],
            fg=t["fg"],
            font=font_main,
            anchor="w"
        )
        self.lbl_scope_conflicts.grid(row=1, column=0, sticky="w", pady=(3, 0))

        # 3. Опції колізій
        lbl_conflict = tk.Label(
            body_frame,
            text="⚡ При збігу імен існуючих файлів:",
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            font=(t["font_family"], t["font_size"]),
            anchor="w"
        )
        lbl_conflict.grid(row=3, column=0, sticky="w", pady=(0, 4))

        self.var_conflict = tk.StringVar()
        self.combo_conflict = ttk.Combobox(
            body_frame,
            textvariable=self.var_conflict,
            state="readonly",
            values=[opt[1] for opt in CONFLICT_OPTIONS],
            font=(t["font_family"], t["font_size"])
        )
        self.combo_conflict.current(0)
        self.combo_conflict.grid(row=4, column=0, sticky="ew")

        # --- Рядок 2: Нижня панель дій (Buttons Bar) ---
        btn_bar = tk.Frame(self, bg=t["toolbar_bg"], padx=14, pady=10)
        btn_bar.grid(row=2, column=0, sticky="ew")
        btn_bar.grid_columnconfigure(0, weight=1)

        btn_container = tk.Frame(btn_bar, bg=t["toolbar_bg"])
        btn_container.grid(row=0, column=1, sticky="e")

        btn_apply = tk.Button(
            btn_container,
            text=f"✓ {op_title} (↵)",
            bg=t["select_bg"],
            fg=t["select_fg"],
            font=(t["font_family"], t["font_size"], "bold"),
            command=self._apply,
            relief="raised",
            padx=16,
            pady=4,
            cursor="hand2"
        )
        btn_apply.grid(row=0, column=0, padx=6)

        btn_cancel = tk.Button(
            btn_container,
            text="Скасувати (Esc)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"]),
            command=self._on_close,
            relief="groove",
            padx=14,
            pady=4,
            cursor="hand2"
        )
        btn_cancel.grid(row=0, column=1)

    def _on_dest_changed(self, event=None):
        if self._eval_after_id:
            try:
                self.after_cancel(self._eval_after_id)
            except Exception:
                pass
        self._eval_after_id = self.after(250, self._start_scope_evaluation)

    def _start_scope_evaluation(self):
        if self._is_closed:
            return

        self._cancel_eval.set()
        self._cancel_eval = threading.Event()
        cancel_ev = self._cancel_eval

        raw_dest = self.entry_dest.get().strip()
        if not raw_dest:
            self.lbl_scope_stats.configure(text="📊 Вкажіть цільовий каталог для аналізу")
            self.lbl_scope_conflicts.configure(text="", fg=self.theme["fg"])
            return

        dest_path = Path(raw_dest)
        self.lbl_scope_stats.configure(text="⏳ Розрахунок скоупу операції...")
        self.lbl_scope_conflicts.configure(text="⏳ Перевірка наявності файлів у цілі...", fg=self.theme["fg"])

        def worker():
            res = evaluate_copy_scope_and_conflicts(self.items, dest_path, cancel_check=cancel_ev.is_set)
            if cancel_ev.is_set() or self._is_closed:
                return

            def update():
                if self._is_closed or cancel_ev.is_set():
                    return
                self._update_scope_ui(res)

            ui_dispatch.post(update)

        t = threading.Thread(target=worker, daemon=True)
        self._eval_thread = t
        t.start()

    def _update_scope_ui(self, res: Optional[Dict[str, Any]]):
        if not res or self._is_closed or not self.winfo_exists():
            return

        total_f = res["total_files"]
        total_d = res["total_dirs"]
        total_b = res["total_bytes"]
        sz_str = FileSystemService.format_size(total_b)

        if total_d > 0:
            scope_text = f"📊 Скоуп операції: {total_f} файлів, {total_d} папок ({sz_str})"
        else:
            scope_text = f"📊 Скоуп операції: {total_f} файлів ({sz_str})"

        self.lbl_scope_stats.configure(text=scope_text)

        if not res["dest_exists"]:
            self.lbl_scope_conflicts.configure(
                text="📁 Каталог ще не існує (буде створено автоматично)",
                fg=self.theme["fg"]
            )
        else:
            cnt = res["conflict_files"]
            sz = FileSystemService.format_size(res["conflict_bytes"])
            if cnt == 0:
                self.lbl_scope_conflicts.configure(
                    text="✅ Конфліктів немає: усі файли нові для цільового каталогу",
                    fg="#28a745"
                )
            else:
                details = []
                older = res.get("conflict_older", 0)
                smaller = res.get("conflict_smaller", 0)
                different = res.get("conflict_different", 0)
                if older > 0:
                    details.append(f"{older} старіших")
                if smaller > 0:
                    details.append(f"{smaller} менших")
                if different > 0 and len(details) == 0:
                    details.append(f"{different} відмінних")

                detail_str = f" (з них {', '.join(details)})" if details else ""
                self.lbl_scope_conflicts.configure(
                    text=f"⚠️ Виявлено {cnt} існуючих файлів ({sz}){detail_str}, які можуть бути перезаписані або пропущені",
                    fg="#d97706"
                )

    def _on_browse(self):
        chosen = filedialog.askdirectory(
            parent=self,
            title="Виберіть цільову папку",
            initialdir=self.entry_dest.get()
        )
        if chosen:
            self.entry_dest.delete(0, tk.END)
            self.entry_dest.insert(0, chosen)
            self.entry_dest.focus_set()
            self._start_scope_evaluation()

    def _on_close(self):
        self._is_closed = True
        self._cancel_eval.set()
        if self._eval_after_id:
            try:
                self.after_cancel(self._eval_after_id)
            except Exception:
                pass
        self.destroy()

    def _apply(self):
        raw_dest = self.entry_dest.get().strip()
        if not raw_dest:
            return
        dest_path = Path(raw_dest)

        conflict_idx = self.combo_conflict.current()
        if 0 <= conflict_idx < len(CONFLICT_OPTIONS):
            mode = CONFLICT_OPTIONS[conflict_idx][0]
        else:
            mode = "ask"

        self._on_close()
        self.on_confirm(dest_path, mode)
