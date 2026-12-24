"""
Діалогове вікно пакетного перейменування файлів за допомогою регулярних виразів (RegEx).
Процес складається з 2 чітких кроків:
1. Оцінка процесу:
   - Перевірка, що кілька файлів не перейменуються в один (колізії).
   - Перевірка, що перейменування не призведе до вже існуючого файлу.
   - Валідація обмежень файлової системи Windows.
2. Виконання:
   - Якщо конфліктів немає — перейменування стає доступним (і виконується).
   - Якщо є конфлікти — таблиця Treeview відображає детальний список конфліктів.
Розташування елементів виключно за допомогою методу grid.
"""
import os
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from typing import Dict, Any, List, Optional, Callable, Tuple

from services.batch_rename_service import (
    BatchRenameService,
    RenamePlan,
    RenameConflict
)
from ui.dialogs.window_utils import center_window


class BatchRenameDialog(tk.Toplevel):
    """Модальний діалог перейменування за регулярними виразами."""

    def __init__(
        self,
        parent,
        target_paths: List[Path],
        theme: Dict[str, Any],
        on_completed_callback: Optional[Callable[[], None]] = None
    ):
        super().__init__(parent)
        self.parent = parent
        self.theme = theme
        self.on_completed_callback = on_completed_callback

        self.target_paths = [p for p in target_paths if p.exists()]
        self.current_plans: List[RenamePlan] = []
        self.current_conflicts: List[RenameConflict] = []
        self.last_transactions: List[Tuple[Path, Path]] = []
        self._eval_after_id = None
        self.is_closed = False

        self.title("🏷️ Пакетне перейменування (RegEx)")
        self.minsize(740, 480)
        self.configure(bg=theme["bg"])
        self.resizable(True, True)

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Escape>", lambda e: self._on_close())
        self.bind("<Return>", lambda e: self._on_return_pressed())

        self.grid_rowconfigure(3, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_ui()
        center_window(self, parent, width=920, height=580, make_transient=True)

        self.entry_regex.focus_set()
        self._evaluate()

    def _build_ui(self):
        t = self.theme
        font_main = (t["font_family"], t["font_size"])
        font_bold = (t["font_family"], t["font_size"], "bold")
        font_small = (t["font_family"], t["font_size"] - 1)
        font_mono = ("Consolas", t["font_size"])

        # =====================================================================
        # Рядок 0: Шапка діалогу (Header Card)
        # =====================================================================
        header_frame = tk.Frame(self, bg=t["header_bg"], padx=14, pady=10)
        header_frame.grid(row=0, column=0, sticky="ew")
        header_frame.grid_columnconfigure(1, weight=1)

        lbl_icon = tk.Label(
            header_frame,
            text="🏷️",
            bg=t["header_bg"],
            font=(t["font_family"], t["font_size"] + 8)
        )
        lbl_icon.grid(row=0, column=0, rowspan=2, padx=(0, 10))

        lbl_title = tk.Label(
            header_frame,
            text="Групове перейменування за регулярними виразами (RegEx)",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=(t["font_family"], t["font_size"] + 2, "bold"),
            anchor="w"
        )
        lbl_title.grid(row=0, column=1, sticky="w")

        lbl_sub = tk.Label(
            header_frame,
            text=f"Виділено об'єктів для обробки: {len(self.target_paths)} шт.",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=font_small,
            anchor="w"
        )
        lbl_sub.grid(row=1, column=1, sticky="w")

        # =====================================================================
        # Рядок 1: Параметри RegEx (Пошук та Заміна)
        # =====================================================================
        params_box = tk.LabelFrame(
            self,
            text=" ⚙️ Шаблони регулярних виразів ",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_bold,
            padx=12,
            pady=10
        )
        params_box.grid(row=1, column=0, sticky="ew", padx=10, pady=(8, 4))
        params_box.grid_columnconfigure(1, weight=1)

        # 1. Пошук (RegEx)
        tk.Label(
            params_box,
            text="🔍 Пошук (шаблон RegEx):",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_main,
            anchor="w"
        ).grid(row=0, column=0, sticky="w", padx=(0, 8), pady=3)

        self.entry_regex = tk.Entry(
            params_box,
            font=font_mono,
            bg=t["bg"],
            fg=t["fg"],
            insertbackground=t["fg"],
            relief="solid",
            borderwidth=1
        )
        self.entry_regex.grid(row=0, column=1, sticky="ew", ipady=3, pady=3)
        self.entry_regex.bind("<KeyRelease>", self._on_input_changed)

        # 2. Заміна на
        tk.Label(
            params_box,
            text="✏️ Заміна на (replacement):",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_main,
            anchor="w"
        ).grid(row=1, column=0, sticky="w", padx=(0, 8), pady=3)

        self.entry_replace = tk.Entry(
            params_box,
            font=font_mono,
            bg=t["bg"],
            fg=t["fg"],
            insertbackground=t["fg"],
            relief="solid",
            borderwidth=1
        )
        self.entry_replace.grid(row=1, column=1, sticky="ew", ipady=3, pady=3)
        self.entry_replace.bind("<KeyRelease>", self._on_input_changed)

        # 3. Опції та підказка
        options_row = tk.Frame(params_box, bg=t["toolbar_bg"])
        options_row.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        options_row.grid_columnconfigure(1, weight=1)

        self.var_case_sensitive = tk.BooleanVar(value=False)
        self.chk_case = tk.Checkbutton(
            options_row,
            text="Чутливий до регістру (Case sensitive)",
            variable=self.var_case_sensitive,
            command=self._evaluate,
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            selectcolor=t["bg"],
            activebackground=t["toolbar_bg"],
            activeforeground=t["toolbar_fg"],
            font=font_small
        )
        self.chk_case.grid(row=0, column=0, sticky="w")

        lbl_hint = tk.Label(
            options_row,
            text="Підказка: використовуйте (групи) у пошуку та \\1, \\2 тощо у шаблоні заміни",
            bg=t["toolbar_bg"],
            fg=t.get("fg_dim", "#666666"),
            font=font_small,
            anchor="e"
        )
        lbl_hint.grid(row=0, column=1, sticky="e")

        # =====================================================================
        # Рядок 2: Картка оцінки процесу (Assessment Badge)
        # =====================================================================
        self.status_frame = tk.Frame(self, bg=t["panel_bg"], padx=12, pady=6, relief="groove", borderwidth=1)
        self.status_frame.grid(row=2, column=0, sticky="ew", padx=10, pady=(2, 4))
        self.status_frame.grid_columnconfigure(0, weight=1)

        self.lbl_assessment = tk.Label(
            self.status_frame,
            text="⏳ Введіть регулярний вираз для оцінки перейменування...",
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            font=font_bold,
            anchor="w"
        )
        self.lbl_assessment.grid(row=0, column=0, sticky="w")

        # =====================================================================
        # Рядок 3: Таблиця результатів / конфліктів (Treeview)
        # =====================================================================
        table_frame = tk.Frame(self, bg=t["bg"])
        table_frame.grid(row=3, column=0, sticky="nsew", padx=10, pady=4)
        table_frame.grid_rowconfigure(1, weight=1)
        table_frame.grid_columnconfigure(0, weight=1)

        self.lbl_table_title = tk.Label(
            table_frame,
            text="📋 Результати перевірки:",
            bg=t["bg"],
            fg=t["fg"],
            font=font_bold,
            anchor="w"
        )
        self.lbl_table_title.grid(row=0, column=0, sticky="w", pady=(0, 4))

        tree_scroll_y = ttk.Scrollbar(table_frame, orient="vertical")
        tree_scroll_y.grid(row=1, column=1, sticky="ns")

        tree_scroll_x = ttk.Scrollbar(table_frame, orient="horizontal")
        tree_scroll_x.grid(row=2, column=0, sticky="ew")

        columns = ("orig_name", "new_name", "reason", "folder")
        self.tree = ttk.Treeview(
            table_frame,
            columns=columns,
            show="headings",
            selectmode="browse",
            yscrollcommand=tree_scroll_y.set,
            xscrollcommand=tree_scroll_x.set
        )
        tree_scroll_y.config(command=self.tree.yview)
        tree_scroll_x.config(command=self.tree.xview)
        self.tree.grid(row=1, column=0, sticky="nsew")

        self.tree.heading("orig_name", text="Оригінальне ім'я")
        self.tree.heading("new_name", text="Цільове ім'я")
        self.tree.heading("reason", text="Статус / Причина конфлікту")
        self.tree.heading("folder", text="Папка")

        self.tree.column("orig_name", width=250, minwidth=150)
        self.tree.column("new_name", width=250, minwidth=150)
        self.tree.column("reason", width=260, minwidth=180)
        self.tree.column("folder", width=140, minwidth=100)

        # Теги стилів для рядків
        self.tree.tag_configure("conflict", foreground="#dc2626")
        self.tree.tag_configure("ready", foreground="#16a34a")

        # =====================================================================
        # Рядок 4: Панель кнопок дій
        # =====================================================================
        btn_bar = tk.Frame(self, bg=t["toolbar_bg"], padx=14, pady=10)
        btn_bar.grid(row=4, column=0, sticky="ew")
        btn_bar.grid_columnconfigure(1, weight=1)

        self.btn_undo = tk.Button(
            btn_bar,
            text="↩️ Відкат (Undo)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=font_main,
            command=self._on_undo,
            state="disabled",
            relief="groove",
            padx=12,
            pady=4,
            cursor="hand2"
        )
        self.btn_undo.grid(row=0, column=0, sticky="w")

        right_btns = tk.Frame(btn_bar, bg=t["toolbar_bg"])
        right_btns.grid(row=0, column=2, sticky="e")

        self.btn_apply = tk.Button(
            right_btns,
            text="✓ Перейменувати (↵)",
            bg=t["select_bg"],
            fg=t["select_fg"],
            font=font_bold,
            command=self._on_execute,
            state="disabled",
            relief="raised",
            padx=16,
            pady=4,
            cursor="hand2"
        )
        self.btn_apply.grid(row=0, column=0, padx=6)

        self.btn_cancel = tk.Button(
            right_btns,
            text="Скасувати (Esc)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=font_main,
            command=self._on_close,
            relief="groove",
            padx=14,
            pady=4,
            cursor="hand2"
        )
        self.btn_cancel.grid(row=0, column=1)

    def _on_input_changed(self, event=None):
        """Debounce розрахунку оцінки при зміні параметрів вводу."""
        if self._eval_after_id:
            try:
                self.after_cancel(self._eval_after_id)
            except Exception:
                pass
        self._eval_after_id = self.after(120, self._evaluate)

    def _evaluate(self):
        """Крок 1: Оцінка процесу (виявлення колізій, наявних файлів та валідація)."""
        if self.is_closed or not self.winfo_exists():
            return

        t = self.theme
        pattern = self.entry_regex.get().strip()
        replacement = self.entry_replace.get()
        case_sensitive = self.var_case_sensitive.get()

        # Очищуємо таблицю
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)

        if not pattern:
            self.lbl_assessment.configure(
                text="ℹ️ Введіть регулярний вираз для пошуку та шаблон заміни...",
                fg=t["panel_fg"]
            )
            self.lbl_table_title.configure(text="📋 Результати перевірки:")
            self.btn_apply.configure(state="disabled")
            self.current_plans = []
            self.current_conflicts = []
            return

        plans, conflicts = BatchRenameService.evaluate(
            paths=self.target_paths,
            search_regex=pattern,
            replace_template=replacement,
            case_sensitive=case_sensitive
        )
        self.current_plans = plans
        self.current_conflicts = conflicts

        # Якщо є конфлікти
        if conflicts:
            cnt = len(conflicts)
            self.lbl_assessment.configure(
                text=f"⚠️ Виявлено {cnt} конфлікт(ів)! Перейменування заблоковано до їх усунення.",
                fg="#dc2626"
            )
            self.lbl_table_title.configure(text=f"⚠️ Список виявлених конфліктів ({cnt}):")
            self.btn_apply.configure(state="disabled")

            for c in conflicts:
                self.tree.insert(
                    "",
                    "end",
                    values=(
                        c.original_name or "(regex)",
                        c.new_name or "-",
                        c.reason,
                        str(c.original_path.parent) if c.original_path else "-"
                    ),
                    tags=("conflict",)
                )
            return

        # Якщо конфліктів немає, але жоден файл не підійшов
        if not plans:
            self.lbl_assessment.configure(
                text="ℹ️ Жоден файл не відповідає вказаному регулярному виразу або імена залишаються без змін.",
                fg=t["panel_fg"]
            )
            self.lbl_table_title.configure(text="📋 Результати перевірки:")
            self.btn_apply.configure(state="disabled")
            return

        # Конфліктів немає, є файли до перейменування!
        cnt = len(plans)
        self.lbl_assessment.configure(
            text=f"✅ Конфліктів не знайдено: {cnt} файлів успішно підготовлено до перейменування.",
            fg="#16a34a"
        )
        self.lbl_table_title.configure(text=f"📋 Попередній перегляд (готові до перейменування: {cnt}):")
        self.btn_apply.configure(state="normal")

        for p in plans:
            self.tree.insert(
                "",
                "end",
                values=(
                    p.original_name,
                    p.new_name,
                    "✅ Готово до перейменування",
                    str(p.original_path.parent)
                ),
                tags=("ready",)
            )

    def _on_return_pressed(self):
        if self.btn_apply["state"] == "normal":
            self._on_execute()

    def _on_execute(self):
        """Крок 2: Виконання перейменування після успішної оцінки."""
        if not self.current_plans or self.current_conflicts:
            return

        plans_to_run = list(self.current_plans)
        success_count, errors, transactions = BatchRenameService.execute_rename(plans_to_run)

        if transactions:
            self.last_transactions = transactions
            self.btn_undo.configure(state="normal")

            # Оновлюємо внутрішні шляхи target_paths на нові
            renamed_map = {orig: new_p for orig, new_p in transactions}
            new_targets = []
            for p in self.target_paths:
                new_targets.append(renamed_map.get(p, p))
            self.target_paths = new_targets

            if self.on_completed_callback:
                try:
                    self.on_completed_callback()
                except Exception:
                    pass

        if errors:
            err_msg = "\n".join(errors[:5])
            if len(errors) > 5:
                err_msg += f"\n... та ще {len(errors) - 5} помилок"
            messagebox.showwarning(
                "Перейменування завершено з помилками",
                f"Успішно: {success_count}\nПомилок: {len(errors)}\n\n{err_msg}",
                parent=self
            )
        else:
            messagebox.showinfo(
                "Успіх",
                f"Успішно перейменовано {success_count} файлів!",
                parent=self
            )

        self._evaluate()

    def _on_undo(self):
        """Відкат операцій останнього перейменування (Undo)."""
        if not self.last_transactions:
            return

        success, errors = BatchRenameService.rollback(self.last_transactions)

        # Оновлюємо target_paths назад
        rollback_map = {new_p: orig for orig, new_p in self.last_transactions}
        new_targets = []
        for p in self.target_paths:
            new_targets.append(rollback_map.get(p, p))
        self.target_paths = new_targets

        self.last_transactions.clear()
        self.btn_undo.configure(state="disabled")

        if self.on_completed_callback:
            try:
                self.on_completed_callback()
            except Exception:
                pass

        if errors:
            messagebox.showwarning(
                "Відкат завершено з помилками",
                f"Відновлено: {success}\nПомилок: {len(errors)}",
                parent=self
            )
        else:
            messagebox.showinfo(
                "Відкат успішний",
                f"Успішно відновлено {success} файлів.",
                parent=self
            )

        self._evaluate()

    def _on_close(self):
        self.is_closed = True
        if self._eval_after_id:
            try:
                self.after_cancel(self._eval_after_id)
            except Exception:
                pass
        self.destroy()
