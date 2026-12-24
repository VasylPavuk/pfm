"""
Діалог розширеного порівняння папок лівої та правої панелей з інтегрованою синхронізацією.
Двопанельний інтерфейс (Ліва та Права панелі з синхронізованим скролінгом):
- Відносний шлях до файлу
- Розмір та дата
- Окремі колонки статусів з відмітками (однакові, різні розміри, різні дати [новіший/старший], різний контент)
Параметри порівняння:
- Вкладені папки (рекурсивно)
- Дата/час модифікації
- Контент файлів (побайтово)
- Сповіщення, якщо папки однакові
Інтегрована синхронізація (FolderSyncDialog):
- Двостороння синхронізація
- Зліва направо (дзеркало/оновлення)
- Справа наліво
- Збереження часових міток файлів (shutil.copy2)
Розташування виключно за допомогою методу grid.
"""
import os
import sys
import gc
import shutil
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from typing import Dict, Any, List, Tuple, Optional
from core.models import FileItem
from core import ui_dispatch
from services.fs_service import FileSystemService, release_unused_memory
from ui.dialogs.window_utils import center_window

def _files_content_equal(path1: Path, path2: Path) -> bool:
    """Порівнює бінарний вміст двох файлів блоками по 64 КБ."""
    try:
        if path1.stat().st_size != path2.stat().st_size:
            return False
        with open(path1, "rb") as f1, open(path2, "rb") as f2:
            while True:
                b1 = f1.read(65536)
                b2 = f2.read(65536)
                if b1 != b2:
                    return False
                if not b1:
                    return True
    except Exception:
        return False

class FolderSyncDialog(tk.Toplevel):
    """Модальне вікно налаштування та виконання синхронізації папок."""

    def __init__(self, parent, compare_dialog: "FolderCompareDialog"):
        super().__init__(parent)
        self.compare_dialog = compare_dialog
        self.theme = compare_dialog.theme
        self.left_path = compare_dialog.left_path
        self.right_path = compare_dialog.right_path

        self.title("Синхронізація папок")
        self.resizable(False, False)
        self.configure(bg=self.theme["bg"])
        self.transient(parent)
        self.grab_set()

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.var_direction = tk.StringVar(value="both")  # "both", "l2r", "r2l"
        self.var_preserve_time = tk.BooleanVar(value=True)

        self._build_ui()
        center_window(self, parent, width=650, height=460)
        self._update_preview()

        self.bind("<Escape>", lambda e: self.destroy())
        self.focus_set()

    def _build_ui(self):
        t = self.theme
        font_main = (t["font_family"], t["font_size"])
        font_bold = (t["font_family"], t["font_size"], "bold")
        font_title = (t["font_family"], t["font_size"] + 2, "bold")

        # 1. Заголовок
        header_frame = tk.Frame(self, bg=t["header_bg"], padx=12, pady=8)
        header_frame.grid(row=0, column=0, sticky="ew")
        header_frame.grid_columnconfigure(1, weight=1)

        lbl_title = tk.Label(
            header_frame,
            text="⚡ Синхронізація каталогів",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=font_title
        )
        lbl_title.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 4))

        tk.Label(header_frame, text="⬅️ Ліва:", bg=t["header_bg"], fg=t["header_fg"], font=font_bold).grid(row=1, column=0, sticky="w")
        tk.Label(header_frame, text=str(self.left_path), bg=t["header_bg"], fg=t["header_fg"], font=font_main, anchor="w").grid(row=1, column=1, sticky="w", padx=6)

        tk.Label(header_frame, text="➡️ Права:", bg=t["header_bg"], fg=t["header_fg"], font=font_bold).grid(row=2, column=0, sticky="w")
        tk.Label(header_frame, text=str(self.right_path), bg=t["header_bg"], fg=t["header_fg"], font=font_main, anchor="w").grid(row=2, column=1, sticky="w", padx=6)

        # 2. Напрямок синхронізації
        body_frame = tk.Frame(self, bg=t["bg"], padx=14, pady=10)
        body_frame.grid(row=1, column=0, sticky="nsew")
        body_frame.grid_columnconfigure(0, weight=1)

        grp_dir = tk.LabelFrame(
            body_frame,
            text=" Напрямок синхронізації ",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_bold,
            padx=10,
            pady=8,
            relief="groove"
        )
        grp_dir.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        grp_dir.grid_columnconfigure(0, weight=1)

        r_opts = {
            "bg": t["toolbar_bg"],
            "fg": t["toolbar_fg"],
            "selectcolor": t["panel_bg"],
            "activebackground": t["toolbar_bg"],
            "activeforeground": t["toolbar_fg"],
            "font": font_main,
            "cursor": "hand2",
            "command": self._update_preview
        }

        rb1 = tk.Radiobutton(
            grp_dir,
            text="🔄 Двостороння синхронізація (копіювати новіші та відсутні файли в обидва боки)",
            variable=self.var_direction,
            value="both",
            **r_opts
        )
        rb1.grid(row=0, column=0, sticky="w", pady=2)

        rb2 = tk.Radiobutton(
            grp_dir,
            text="➡️ Зліва направо (Оновити праву папку: скопіювати новіші та відсутні зліва)",
            variable=self.var_direction,
            value="l2r",
            **r_opts
        )
        rb2.grid(row=1, column=0, sticky="w", pady=2)

        rb3 = tk.Radiobutton(
            grp_dir,
            text="⬅️ Справа наліво (Оновити ліву папку: скопіювати новіші та відсутні справа)",
            variable=self.var_direction,
            value="r2l",
            **r_opts
        )
        rb3.grid(row=2, column=0, sticky="w", pady=2)

        # 3. Попередній перегляд дій
        grp_prev = tk.LabelFrame(
            body_frame,
            text=" Попередній перегляд операцій ",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_bold,
            padx=10,
            pady=8,
            relief="groove"
        )
        grp_prev.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        grp_prev.grid_columnconfigure(0, weight=1)

        self.lbl_prev_l2r = tk.Label(grp_prev, text="", bg=t["toolbar_bg"], fg=t["toolbar_fg"], font=font_main, anchor="w")
        self.lbl_prev_l2r.grid(row=0, column=0, sticky="w", pady=1)

        self.lbl_prev_r2l = tk.Label(grp_prev, text="", bg=t["toolbar_bg"], fg=t["toolbar_fg"], font=font_main, anchor="w")
        self.lbl_prev_r2l.grid(row=1, column=0, sticky="w", pady=1)

        self.lbl_prev_total = tk.Label(grp_prev, text="", bg=t["toolbar_bg"], fg=t["toolbar_fg"], font=font_bold, anchor="w")
        self.lbl_prev_total.grid(row=2, column=0, sticky="w", pady=(4, 1))

        # Опції
        cb_time = tk.Checkbutton(
            body_frame,
            text="🕒 Зберігати дату модифікації файлів при копіюванні",
            variable=self.var_preserve_time,
            bg=t["bg"],
            fg=t["fg"],
            selectcolor=t["panel_bg"],
            activebackground=t["bg"],
            activeforeground=t["fg"],
            font=font_main,
            cursor="hand2"
        )
        cb_time.grid(row=2, column=0, sticky="w")

        # 4. Нижня панель кнопок
        bottom_frame = tk.Frame(self, bg=t["toolbar_bg"], padx=12, pady=8)
        bottom_frame.grid(row=2, column=0, sticky="ew")
        bottom_frame.grid_columnconfigure(0, weight=1)

        self.btn_run = tk.Button(
            bottom_frame,
            text="▶️ Виконати синхронізацію",
            bg=t.get("select_bg", "#00AAAA"),
            fg=t.get("select_fg", "#000000"),
            activebackground=t.get("toolbar_btn_active", "#00AAAA"),
            font=font_bold,
            relief="raised",
            padx=12,
            pady=4,
            cursor="hand2",
            command=self._execute_sync
        )
        self.btn_run.grid(row=0, column=1, padx=4)

        btn_cancel = tk.Button(
            bottom_frame,
            text="❌ Скасувати",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            activebackground=t.get("toolbar_btn_active", t["toolbar_btn_bg"]),
            font=font_main,
            relief="raised",
            padx=12,
            pady=4,
            cursor="hand2",
            command=self.destroy
        )
        btn_cancel.grid(row=0, column=2, padx=4)

    def _get_sync_tasks(self) -> Tuple[List[Tuple[Path, Path]], List[Tuple[Path, Path]]]:
        """Розрахунок переліку операцій (зліва направо, справа наліво)."""
        tasks_l2r: List[Tuple[Path, Path]] = []
        tasks_r2l: List[Tuple[Path, Path]] = []
        mode = self.var_direction.get()

        for entry in self.compare_dialog.all_entries:
            st = entry["status"]
            l_item = entry["left_item"]
            r_item = entry["right_item"]

            if mode in ("both", "l2r"):
                if st == "left_only" and l_item:
                    try:
                        rel = l_item.path.relative_to(self.left_path)
                    except Exception:
                        rel = Path(l_item.name)
                    tasks_l2r.append((l_item.path, self.right_path / rel))
                elif st == "different" and l_item and r_item:
                    should_copy = False
                    if l_item.modified > r_item.modified:
                        should_copy = True
                    elif mode == "l2r":
                        if l_item.modified >= r_item.modified or l_item.is_dir != r_item.is_dir:
                            should_copy = True
                    if should_copy:
                        try:
                            rel = l_item.path.relative_to(self.left_path)
                        except Exception:
                            rel = Path(l_item.name)
                        tasks_l2r.append((l_item.path, self.right_path / rel))

            if mode in ("both", "r2l"):
                if st == "right_only" and r_item:
                    try:
                        rel = r_item.path.relative_to(self.right_path)
                    except Exception:
                        rel = Path(r_item.name)
                    tasks_r2l.append((r_item.path, self.left_path / rel))
                elif st == "different" and l_item and r_item:
                    should_copy = False
                    if r_item.modified > l_item.modified:
                        should_copy = True
                    elif mode == "r2l":
                        if r_item.modified >= l_item.modified or l_item.is_dir != r_item.is_dir:
                            should_copy = True
                    if should_copy:
                        try:
                            rel = r_item.path.relative_to(self.right_path)
                        except Exception:
                            rel = Path(r_item.name)
                        tasks_r2l.append((r_item.path, self.left_path / rel))

        return tasks_l2r, tasks_r2l

    def _update_preview(self):
        tasks_l2r, tasks_r2l = self._get_sync_tasks()
        cnt_l2r = len(tasks_l2r)
        cnt_r2l = len(tasks_r2l)
        total = cnt_l2r + cnt_r2l

        self.lbl_prev_l2r.configure(text=f"• ➡️ Зліва направо: буде скопійовано {cnt_l2r} елемент(ів)")
        self.lbl_prev_r2l.configure(text=f"• ⬅️ Справа наліво: буде скопійовано {cnt_r2l} елемент(ів)")
        self.lbl_prev_total.configure(text=f"Всього для копіювання: {total} елемент(ів)")

        if total == 0:
            self.btn_run.configure(state="disabled")
        else:
            self.btn_run.configure(state="normal")

    def _execute_sync(self):
        tasks_l2r, tasks_r2l = self._get_sync_tasks()
        all_tasks = tasks_l2r + tasks_r2l
        if not all_tasks:
            messagebox.showinfo("Синхронізація", "Немає файлів для копіювання.", parent=self)
            return

        self.btn_run.configure(state="disabled")
        self.lbl_prev_total.configure(text="Синхронізація триває...")
        preserve_time = self.var_preserve_time.get()
        is_recursive = getattr(self.compare_dialog, "var_recursive", None) and self.compare_dialog.var_recursive.get()

        def worker():
            copied = 0
            errors = []

            for src, dst in all_tasks:
                try:
                    # Запобігаємо колізіям типів (якщо на місці файлу вже існує папка, або навпаки)
                    if dst.exists():
                        if src.is_file() and dst.is_dir():
                            shutil.rmtree(dst)
                        elif src.is_dir() and not dst.is_dir():
                            dst.unlink()

                    if src.is_dir():
                        if is_recursive:
                            dst.mkdir(parents=True, exist_ok=True)
                            if preserve_time:
                                try:
                                    shutil.copystat(src, dst)
                                except Exception:
                                    pass
                        else:
                            # Якщо порівняння виконувалось не рекурсивно, папка копіюється з усім її вкладеним вмістом
                            shutil.copytree(
                                src,
                                dst,
                                dirs_exist_ok=True,
                                copy_function=shutil.copy2 if preserve_time else shutil.copy
                            )
                    else:
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        if preserve_time:
                            shutil.copy2(src, dst)
                        else:
                            shutil.copy(src, dst)
                    copied += 1
                except Exception as e:
                    errors.append(f"{src.name}: {e}")

            def on_finish():
                if errors:
                    err_msg = "\n".join(errors[:5])
                    if len(errors) > 5:
                        err_msg += f"\n... та ще {len(errors) - 5} помилок"
                    messagebox.showwarning(
                        "Синхронізація завершена з помилками",
                        f"Успішно скопійовано: {copied} з {len(all_tasks)}\n\nПомилки:\n{err_msg}",
                        parent=self
                    )
                else:
                    messagebox.showinfo(
                        "Синхронізація",
                        f"✅ Синхронізацію успішно завершено!\n\nСкопійовано / оновлено: {copied} елемент(ів).",
                        parent=self
                    )

                try:
                    self.destroy()
                except Exception:
                    pass

                # Автоматично перепорівнюємо папки та оновлюємо головні панелі PFM
                self.compare_dialog._run_comparison()
                try:
                    self.compare_dialog.left_panel.refresh()
                    self.compare_dialog.right_panel.refresh()
                except Exception:
                    pass

            ui_dispatch.post(on_finish)

        worker_thread = threading.Thread(target=worker, daemon=True)
        self._worker_thread = worker_thread
        worker_thread.start()
        return worker_thread


class FolderCompareDialog(tk.Toplevel):
    """Двопанельне вікно розширеного порівняння каталогів (Ліва ↔ Права панель)."""

    def __init__(self, parent, left_panel, right_panel, theme: Dict[str, Any]):
        super().__init__(parent)
        self.parent = parent
        self.left_panel = left_panel
        self.right_panel = right_panel
        self.theme = theme

        self.left_path: Path = left_panel.current_path
        self.right_path: Path = right_panel.current_path

        self.title("Розширене порівняння та синхронізація папок (Ліва ↔ Права панель)")
        self.minsize(980, 560)
        self.configure(bg=theme["bg"])
        self.resizable(True, True)
        self.grab_set()

        # Сітка головного вікна
        self.grid_rowconfigure(3, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # Прапорці стану скролінгу та виділення для синхронізації
        self._scrolling = False
        self._selecting = False
        self._is_comparing = False
        self._worker_thread: Optional[threading.Thread] = None

        # Параметри порівняння (чекбокси)
        self.var_recursive = tk.BooleanVar(value=False)
        self.var_compare_time = tk.BooleanVar(value=True)
        self.var_compare_content = tk.BooleanVar(value=False)
        self.var_notify_identical = tk.BooleanVar(value=True)

        self.is_closed = False
        self.all_entries: List[Dict[str, Any]] = []
        self.current_filter = "all"  # "all", "diff", "left_only", "right_only", "different", "equal"

        self._build_ui()
        center_window(self, parent, width=1180, height=680, make_transient=False)

        # Гарячі клавіші та системні події
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Escape>", lambda e: self._on_close())
        self.bind("<F5>", lambda e: self._run_comparison())
        self.bind("<F11>", lambda e: self._toggle_maximize())

        # Виконуємо початкове порівняння
        self._run_comparison(initial=True)
        self.focus_set()

    def _build_ui(self):
        t = self.theme
        font_main = (t["font_family"], t["font_size"])
        font_bold = (t["font_family"], t["font_size"], "bold")
        font_title = (t["font_family"], t["font_size"] + 2, "bold")

        # ---------------- 1. Заголовок вікна ----------------
        header_frame = tk.Frame(self, bg=t["header_bg"], padx=12, pady=6)
        header_frame.grid(row=0, column=0, sticky="ew")
        header_frame.grid_columnconfigure(0, weight=1)

        lbl_title = tk.Label(
            header_frame,
            text="⚖️ Двопанельне порівняння та синхронізація каталогів",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=font_title
        )
        lbl_title.grid(row=0, column=0, sticky="w")

        # ---------------- 2. Панель параметрів порівняння (Checkbox-и) ----------------
        params_frame = tk.LabelFrame(
            self,
            text=" Параметри порівняння ",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_bold,
            padx=10,
            pady=4,
            relief="groove"
        )
        params_frame.grid(row=1, column=0, sticky="ew", padx=8, pady=(4, 2))
        params_frame.grid_columnconfigure(4, weight=1)

        cb_style = {
            "bg": t["toolbar_bg"],
            "fg": t["toolbar_fg"],
            "selectcolor": t["panel_bg"],
            "activebackground": t["toolbar_bg"],
            "activeforeground": t["toolbar_fg"],
            "font": font_main,
            "cursor": "hand2",
            "command": self._run_comparison
        }

        # Checkbox 1: Порівнювати вкладені папки
        self.cb_recursive = tk.Checkbutton(
            params_frame,
            text="📁 Вкладені папки",
            variable=self.var_recursive,
            **cb_style
        )
        self.cb_recursive.grid(row=0, column=0, sticky="w", padx=(0, 10))

        # Checkbox 2: Порівнювати дату/час
        self.cb_time = tk.Checkbutton(
            params_frame,
            text="🕒 Порівнювати дату/час",
            variable=self.var_compare_time,
            **cb_style
        )
        self.cb_time.grid(row=0, column=1, sticky="w", padx=10)

        # Checkbox 3: Порівнювати контент
        self.cb_content = tk.Checkbutton(
            params_frame,
            text="📄 Порівнювати контент",
            variable=self.var_compare_content,
            **cb_style
        )
        self.cb_content.grid(row=0, column=2, sticky="w", padx=10)

        # Checkbox 4: Показати повідомлення, якщо папки однакові
        self.cb_notify = tk.Checkbutton(
            params_frame,
            text="🔔 Повідомити, якщо однакові",
            variable=self.var_notify_identical,
            **cb_style
        )
        self.cb_notify.grid(row=0, column=3, sticky="w", padx=10)

        # Кнопка запуску порівняння
        btn_compare_now = tk.Button(
            params_frame,
            text="🔍 Порівняти",
            bg=t.get("select_bg", "#00AAAA"),
            fg=t.get("select_fg", "#000000"),
            activebackground=t.get("toolbar_btn_active", "#00AAAA"),
            font=font_bold,
            relief="raised",
            padx=10,
            pady=2,
            cursor="hand2",
            command=self._run_comparison
        )
        btn_compare_now.grid(row=0, column=5, sticky="e", padx=(10, 0))

        # ---------------- 3. Панель фільтрів і статистики ----------------
        filter_frame = tk.Frame(self, bg=t["toolbar_bg"], padx=10, pady=5)
        filter_frame.grid(row=2, column=0, sticky="ew", padx=8, pady=(2, 2))

        lbl_f_title = tk.Label(filter_frame, text="Фільтр:", bg=t["toolbar_bg"], fg=t["toolbar_fg"], font=font_bold)
        lbl_f_title.grid(row=0, column=0, padx=(0, 6), sticky="w")

        self.filter_buttons: Dict[str, tk.Button] = {}
        filters_def = [
            ("all", "Всі (0)"),
            ("diff", "⚠️ Відмінності (0)"),
            ("left_only", "⬅️ Тільки зліва (0)"),
            ("right_only", "➡️ Тільки справа (0)"),
            ("different", "🟡 Різні (0)"),
            ("equal", "✔️ Ідентичні (0)"),
        ]

        for idx, (f_key, f_label) in enumerate(filters_def, start=1):
            btn = tk.Button(
                filter_frame,
                text=f_label,
                bg=t["toolbar_btn_bg"],
                fg=t["toolbar_fg"],
                activebackground=t.get("toolbar_btn_active", t["toolbar_btn_bg"]),
                font=(t["font_family"], t["font_size"] - 1),
                relief="groove",
                padx=6,
                pady=2,
                cursor="hand2",
                command=lambda k=f_key: self._set_filter(k)
            )
            btn.grid(row=0, column=idx, padx=3)
            self.filter_buttons[f_key] = btn

        filter_frame.grid_columnconfigure(len(filters_def) + 1, weight=1)

        # ---------------- 4. Двопанельний блок порівняння (PanedWindow) ----------------
        panes_container = tk.Frame(self, bg=t["bg"], padx=8, pady=2)
        panes_container.grid(row=3, column=0, sticky="nsew")
        panes_container.grid_rowconfigure(0, weight=1)
        panes_container.grid_columnconfigure(0, weight=1)

        self.paned = tk.PanedWindow(
            panes_container,
            orient=tk.HORIZONTAL,
            sashrelief=tk.RAISED,
            sashwidth=6,
            bg=t["bg"]
        )
        self.paned.grid(row=0, column=0, sticky="nsew")

        self.columns = ("path", "size", "date", "eq", "sz_diff", "dt_diff", "cnt_diff")

        # 4.1 Ліва панель
        self.frame_left = tk.Frame(self.paned, bg=t["panel_bg"], relief="groove", borderwidth=1)
        self.frame_left.grid_rowconfigure(1, weight=1)
        self.frame_left.grid_columnconfigure(0, weight=1)

        self.lbl_left_title = tk.Label(
            self.frame_left,
            text=f"⬅️ Ліва панель: {self.left_path}",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=font_bold,
            anchor="w",
            padx=8,
            pady=3
        )
        self.lbl_left_title.grid(row=0, column=0, sticky="ew")

        self.tree_left = ttk.Treeview(
            self.frame_left,
            columns=self.columns,
            show="headings",
            selectmode="browse"
        )
        self.tree_left.grid(row=1, column=0, sticky="nsew")

        hsb_left = ttk.Scrollbar(self.frame_left, orient="horizontal", command=self.tree_left.xview)
        hsb_left.grid(row=2, column=0, sticky="ew")
        self.tree_left.configure(xscrollcommand=hsb_left.set)

        self.paned.add(self.frame_left, stretch="always")

        # 4.2 Права панель
        self.frame_right = tk.Frame(self.paned, bg=t["panel_bg"], relief="groove", borderwidth=1)
        self.frame_right.grid_rowconfigure(1, weight=1)
        self.frame_right.grid_columnconfigure(0, weight=1)

        self.lbl_right_title = tk.Label(
            self.frame_right,
            text=f"➡️ Права панель: {self.right_path}",
            bg=t["header_bg"],
            fg=t["header_fg"],
            font=font_bold,
            anchor="w",
            padx=8,
            pady=3
        )
        self.lbl_right_title.grid(row=0, column=0, sticky="ew")

        self.tree_right = ttk.Treeview(
            self.frame_right,
            columns=self.columns,
            show="headings",
            selectmode="browse"
        )
        self.tree_right.grid(row=1, column=0, sticky="nsew")

        hsb_right = ttk.Scrollbar(self.frame_right, orient="horizontal", command=self.tree_right.xview)
        hsb_right.grid(row=2, column=0, sticky="ew")
        self.tree_right.configure(xscrollcommand=hsb_right.set)

        self.paned.add(self.frame_right, stretch="always")

        # Спільний вертикальний скролбар для обох панелей
        self.vsb = ttk.Scrollbar(panes_container, orient="vertical", command=self._on_shared_vscroll)
        self.vsb.grid(row=0, column=1, sticky="ns")

        self.tree_left.configure(yscrollcommand=self._on_left_tree_scroll)
        self.tree_right.configure(yscrollcommand=self._on_right_tree_scroll)

        # Налаштування заголовків та ширини колонок в обох деревах
        col_defs = [
            ("path", "Файл / Відносний шлях", 190, True),
            ("size", "Розмір", 75, False),
            ("date", "Дата зміни", 125, False),
            ("eq", "✔️ Одн.", 52, False),
            ("sz_diff", "≠ Розм.", 55, False),
            ("dt_diff", "🕒 Дата", 70, False),
            ("cnt_diff", "📄 Конт.", 58, False),
        ]

        for tree in (self.tree_left, self.tree_right):
            for col_id, col_text, col_w, stretch in col_defs:
                tree.heading(col_id, text=col_text)
                tree.column(col_id, width=col_w, minwidth=40, stretch=stretch)

        # Кольорове оформлення рядків
        is_dark = t.get("panel_bg", "#ffffff").lower() in ("#18181c", "#1e1e24", "#000084", "#000080")
        c_left_only = "#5cdb95" if is_dark else "#0d7c38"
        c_right_only = "#66d9ef" if is_dark else "#0b66c3"
        c_diff = "#ffd700" if is_dark else "#b86200"
        c_equal = t.get("panel_fg", "#ffffff")
        c_missing = "#7f8c8d" if is_dark else "#95a5a6"

        for tree in (self.tree_left, self.tree_right):
            tree.tag_configure("left_only", foreground=c_left_only)
            tree.tag_configure("right_only", foreground=c_right_only)
            tree.tag_configure("different", foreground=c_diff)
            tree.tag_configure("equal", foreground=c_equal)
            tree.tag_configure("missing", foreground=c_missing)

        # Синхронізація виділення та скролінгу колесом миші
        self.tree_left.bind("<<TreeviewSelect>>", self._on_select_left)
        self.tree_right.bind("<<TreeviewSelect>>", self._on_select_right)
        self.tree_left.bind("<MouseWheel>", self._on_mousewheel)
        self.tree_right.bind("<MouseWheel>", self._on_mousewheel)

        # ---------------- 5. Нижня панель дій та статус ----------------
        bottom_frame = tk.Frame(self, bg=t["toolbar_bg"], padx=10, pady=8)
        bottom_frame.grid(row=4, column=0, sticky="ew")
        bottom_frame.grid_columnconfigure(0, weight=1)

        self.lbl_status = tk.Label(
            bottom_frame,
            text="Готово до аналізу...",
            bg=t["toolbar_bg"],
            fg=t["toolbar_fg"],
            font=font_main,
            anchor="w"
        )
        self.lbl_status.grid(row=0, column=0, sticky="w", padx=4)

        btns_box = tk.Frame(bottom_frame, bg=t["toolbar_bg"])
        btns_box.grid(row=0, column=1, sticky="e")

        btn_sync = tk.Button(
            btns_box,
            text="⚡ Синхронізувати...",
            bg=t.get("select_bg", "#00AAAA"),
            fg=t.get("select_fg", "#000000"),
            activebackground=t.get("toolbar_btn_active", "#00AAAA"),
            font=font_bold,
            relief="raised",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._open_sync_dialog
        )
        btn_sync.grid(row=0, column=0, padx=4)

        btn_mark = tk.Button(
            btns_box,
            text="🏷️ Позначити відмінності",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            activebackground=t.get("toolbar_btn_active", t["toolbar_btn_bg"]),
            font=font_bold,
            relief="raised",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._mark_differences_in_panels
        )
        btn_mark.grid(row=0, column=1, padx=4)

        btn_refresh = tk.Button(
            btns_box,
            text="🔄 Оновити (F5)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            activebackground=t.get("toolbar_btn_active", t["toolbar_btn_bg"]),
            font=font_main,
            relief="raised",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._run_comparison
        )
        btn_refresh.grid(row=0, column=2, padx=4)

        btn_close = tk.Button(
            btns_box,
            text="❌ Закрити (Esc)",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            activebackground=t.get("toolbar_btn_active", t["toolbar_btn_bg"]),
            font=font_main,
            relief="raised",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._on_close
        )
        btn_close.grid(row=0, column=3, padx=4)

    def _open_sync_dialog(self):
        """Відкриття вбудованого діалогу синхронізації папок."""
        if not self.all_entries:
            messagebox.showinfo("Синхронізація", "Спочатку виконайте аналіз папок.", parent=self)
            return
        FolderSyncDialog(self, self)

    def _toggle_maximize(self):
        """Розгортання на весь екран (Zoom) або відновлення звичайного розміру вікна."""
        try:
            if self.state() == "zoomed":
                self.state("normal")
            else:
                self.state("zoomed")
        except Exception:
            pass

    # ---------------- Синхронізація скролінгу та виділення ----------------
    def _on_shared_vscroll(self, *args):
        self.tree_left.yview(*args)
        self.tree_right.yview(*args)

    def _on_left_tree_scroll(self, first, last):
        self.vsb.set(first, last)
        if not self._scrolling:
            self._scrolling = True
            try:
                self.tree_right.yview_moveto(first)
            finally:
                self._scrolling = False

    def _on_right_tree_scroll(self, first, last):
        self.vsb.set(first, last)
        if not self._scrolling:
            self._scrolling = True
            try:
                self.tree_left.yview_moveto(first)
            finally:
                self._scrolling = False

    def _on_mousewheel(self, event):
        delta = int(-1 * (event.delta / 120))
        self.tree_left.yview_scroll(delta, "units")
        self.tree_right.yview_scroll(delta, "units")
        return "break"

    def _on_select_left(self, event=None):
        if self._selecting:
            return
        self._selecting = True
        try:
            sel = self.tree_left.selection()
            if sel:
                self.tree_right.selection_set(sel)
                self.tree_right.see(sel[0])
        finally:
            self._selecting = False

    def _on_select_right(self, event=None):
        if self._selecting:
            return
        self._selecting = True
        try:
            sel = self.tree_right.selection()
            if sel:
                self.tree_left.selection_set(sel)
                self.tree_left.see(sel[0])
        finally:
            self._selecting = False

    def _scan_folder(self, base_path: Path, recursive: bool) -> List[FileItem]:
        """Збирає елементи каталогу (плоский список або рекурсивно)."""
        items: List[FileItem] = []
        if not base_path.exists():
            return items

        if not recursive:
            raw_items, err = FileSystemService.list_directory(base_path)
            if not err:
                items = [it for it in raw_items if not it.is_up_dir]
        else:
            try:
                for root, dirs, files in os.walk(base_path):
                    root_path = Path(root)
                    for d in dirs:
                        d_path = root_path / d
                        try:
                            rel = d_path.relative_to(base_path)
                            st = d_path.stat()
                            items.append(FileItem(
                                name=rel.as_posix(),
                                path=d_path,
                                is_dir=True,
                                size=0,
                                modified=st.st_mtime
                            ))
                        except Exception:
                            pass
                    for f in files:
                        f_path = root_path / f
                        try:
                            rel = f_path.relative_to(base_path)
                            st = f_path.stat()
                            items.append(FileItem(
                                name=rel.as_posix(),
                                path=f_path,
                                is_dir=False,
                                size=st.st_size,
                                modified=st.st_mtime
                            ))
                        except Exception:
                            pass
            except Exception:
                pass
        return items

    def _run_comparison(self, initial: bool = False):
        """Сканування та обчислення різниці з детальними статусами по кожній колонці у фоновому потоці."""
        if getattr(self, "_is_comparing", False):
            return

        if not self.left_path.exists():
            self.lbl_status.configure(text=f"Помилка: Каталог зліва не існує: {self.left_path}")
            return
        if not self.right_path.exists():
            self.lbl_status.configure(text=f"Помилка: Каталог справа не існує: {self.right_path}")
            return

        self._is_comparing = True
        self.lbl_status.configure(text="Сканування та порівняння каталогів...")

        is_recursive = self.var_recursive.get()
        cmp_time = self.var_compare_time.get()
        cmp_content = self.var_compare_content.get()
        notify_identical = self.var_notify_identical.get()
        left_path = self.left_path
        right_path = self.right_path

        def worker():
            left_items = self._scan_folder(left_path, is_recursive)
            right_items = self._scan_folder(right_path, is_recursive)

            l_dict = {item.name.lower(): item for item in left_items}
            r_dict = {item.name.lower(): item for item in right_items}

            all_keys = sorted(set(l_dict.keys()) | set(r_dict.keys()))
            computed_entries = []

            for idx, k in enumerate(all_keys):
                if getattr(self, "is_closed", False):
                    return

                l_item = l_dict.get(k)
                r_item = r_dict.get(k)

                eq_l, eq_r = "", ""
                sz_l, sz_r = "", ""
                dt_l, dt_r = "", ""
                cnt_l, cnt_r = "", ""

                if l_item and not r_item:
                    status_code = "left_only"
                    tag_l = "left_only"
                    tag_r = "missing"

                    row_l = (
                        f"{l_item.icon} {l_item.name}",
                        l_item.formatted_size,
                        l_item.formatted_date,
                        "-",
                        "-",
                        "-",
                        "-"
                    )
                    row_r = (
                        "(відсутній)",
                        "-",
                        "-",
                        "-",
                        "-",
                        "-",
                        "-"
                    )
                elif r_item and not l_item:
                    status_code = "right_only"
                    tag_l = "missing"
                    tag_r = "right_only"

                    row_l = (
                        "(відсутній)",
                        "-",
                        "-",
                        "-",
                        "-",
                        "-",
                        "-"
                    )
                    row_r = (
                        f"{r_item.icon} {r_item.name}",
                        r_item.formatted_size,
                        r_item.formatted_date,
                        "-",
                        "-",
                        "-",
                        "-"
                    )
                else:
                    is_dir_both = l_item.is_dir and r_item.is_dir
                    is_type_diff = l_item.is_dir != r_item.is_dir

                    if is_dir_both:
                        status_code = "equal"
                        tag_l = "equal"
                        tag_r = "equal"
                        eq_l, eq_r = "✓", "✓"
                    elif is_type_diff:
                        status_code = "different"
                        tag_l = "different"
                        tag_r = "different"
                        sz_l, sz_r = "≠ Тип", "≠ Тип"
                    else:
                        size_diff = (l_item.size != r_item.size)
                        if size_diff:
                            sz_l = "≠"
                            sz_r = "≠"

                        content_diff = False
                        if cmp_content:
                            if size_diff:
                                content_diff = True
                                cnt_l, cnt_r = "≠", "≠"
                            else:
                                if not _files_content_equal(l_item.path, r_item.path):
                                    content_diff = True
                                    cnt_l, cnt_r = "≠", "≠"

                        time_diff = False
                        if cmp_time:
                            if abs(l_item.modified - r_item.modified) > 2.0:
                                time_diff = True
                                if l_item.modified > r_item.modified:
                                    dt_l = "▲ Новіший"
                                    dt_r = "▼ Старший"
                                else:
                                    dt_l = "▼ Старший"
                                    dt_r = "▲ Новіший"

                        if not size_diff and not content_diff and not time_diff:
                            status_code = "equal"
                            tag_l = "equal"
                            tag_r = "equal"
                            eq_l, eq_r = "✓", "✓"
                        else:
                            status_code = "different"
                            tag_l = "different"
                            tag_r = "different"

                    row_l = (
                        f"{l_item.icon} {l_item.name}",
                        l_item.formatted_size,
                        l_item.formatted_date,
                        eq_l or "-",
                        sz_l or "-",
                        dt_l or "-",
                        cnt_l or "-"
                    )
                    row_r = (
                        f"{r_item.icon} {r_item.name}",
                        r_item.formatted_size,
                        r_item.formatted_date,
                        eq_r or "-",
                        sz_r or "-",
                        dt_r or "-",
                        cnt_r or "-"
                    )

                computed_entries.append({
                    "iid": f"item_{idx}",
                    "key": k,
                    "status": status_code,
                    "left_item": l_item,
                    "right_item": r_item,
                    "row_l": row_l,
                    "row_r": row_r,
                    "tag_l": tag_l,
                    "tag_r": tag_r,
                })

            def on_finish():
                if getattr(self, "is_closed", False):
                    return
                self._is_comparing = False
                self.all_entries = computed_entries
                self._update_counts_and_display()

                # Повідомлення, якщо папки однакові
                cnt_diff_total = sum(1 for e in self.all_entries if e["status"] != "equal")
                if cnt_diff_total == 0 and notify_identical:
                    messagebox.showinfo(
                        "Порівняння папок",
                        "✅ Каталоги повністю ідентичні!\n\n"
                        f"Порівняно елементів: {len(self.all_entries)}\n"
                        "Жодних відмінностей за вказаними параметрами не виявлено.",
                        parent=self
                    )

            ui_dispatch.post(on_finish)

        worker_thread = threading.Thread(target=worker, daemon=True)
        self._worker_thread = worker_thread
        worker_thread.start()
        return worker_thread

    def _update_counts_and_display(self):
        """Оновлює лічильники у фільтрах та синхронно наповнює обидва дерева."""
        cnt_all = len(self.all_entries)
        cnt_left = sum(1 for e in self.all_entries if e["status"] == "left_only")
        cnt_right = sum(1 for e in self.all_entries if e["status"] == "right_only")
        cnt_diff = sum(1 for e in self.all_entries if e["status"] == "different")
        cnt_equal = sum(1 for e in self.all_entries if e["status"] == "equal")
        cnt_total_diff = cnt_left + cnt_right + cnt_diff

        self.filter_buttons["all"].configure(text=f"Всі ({cnt_all})")
        self.filter_buttons["diff"].configure(text=f"⚠️ Відмінності ({cnt_total_diff})")
        self.filter_buttons["left_only"].configure(text=f"⬅️ Тільки зліва ({cnt_left})")
        self.filter_buttons["right_only"].configure(text=f"➡️ Тільки справа ({cnt_right})")
        self.filter_buttons["different"].configure(text=f"🟡 Різні ({cnt_diff})")
        self.filter_buttons["equal"].configure(text=f"✔️ Ідентичні ({cnt_equal})")

        self._render_trees()

        self.lbl_status.configure(
            text=f"Всього елементів: {cnt_all} | Відмінностей: {cnt_total_diff} "
                 f"(тільки зліва: {cnt_left}, тільки справа: {cnt_right}, різні: {cnt_diff}) | "
                 f"Ідентичних: {cnt_equal}"
        )

    def _set_filter(self, filter_key: str):
        self.current_filter = filter_key
        t = self.theme
        for k, btn in self.filter_buttons.items():
            if k == filter_key:
                btn.configure(
                    relief="sunken",
                    bg=t.get("select_bg", "#00AAAA"),
                    fg=t.get("select_fg", "#000000")
                )
            else:
                btn.configure(
                    relief="groove",
                    bg=t["toolbar_btn_bg"],
                    fg=t["toolbar_fg"]
                )
        self._render_trees()

    def _render_trees(self):
        """Очищення та синхронна вставка однакових iid у ліве та праве дерева з блокуванням паразитного скролу."""
        self._selecting = True
        self._scrolling = True
        try:
            # 1. Швидке пакетне очищення дерев одним викликом замість поелементного циклу
            ch_l = self.tree_left.get_children()
            if ch_l:
                self.tree_left.delete(*ch_l)
            ch_r = self.tree_right.get_children()
            if ch_r:
                self.tree_right.delete(*ch_r)

            # 2. Фільтрація записів
            cur_filter = self.current_filter
            filtered = []
            for entry in self.all_entries:
                st = entry["status"]
                if cur_filter == "diff" and st == "equal":
                    continue
                elif cur_filter in ("left_only", "right_only", "different", "equal") and st != cur_filter:
                    continue
                filtered.append(entry)

            # 3. Вставка записів
            for entry in filtered:
                iid = entry["iid"]
                self.tree_left.insert("", "end", iid=iid, values=entry["row_l"], tags=(entry["tag_l"],))
                self.tree_right.insert("", "end", iid=iid, values=entry["row_r"], tags=(entry["tag_r"],))

            # 4. Скидання позиції скролу на початок списку
            self.tree_left.yview_moveto(0.0)
            self.tree_right.yview_moveto(0.0)
            self.vsb.set(0.0, 1.0)
        finally:
            self._selecting = False
            self._scrolling = False

    def _mark_differences_in_panels(self):
        """Позначає елементи, які відрізняються, у лівій та правій файлових панелях."""
        marked_left = set()
        marked_right = set()

        for entry in self.all_entries:
            st = entry["status"]
            if st in ("left_only", "different") and entry["left_item"]:
                marked_left.add(entry["left_item"].path)
            if st in ("right_only", "different") and entry["right_item"]:
                marked_right.add(entry["right_item"].path)

        self.left_panel.marked_paths = marked_left
        self.left_panel._refresh_row_tags()
        self.left_panel._update_status()

        self.right_panel.marked_paths = marked_right
        self.right_panel._refresh_row_tags()
        self.right_panel._update_status()

        msg = (
            f"Відмінності успішно позначено в панелях менеджера:\n\n"
            f"• У лівій панелі позначено: {len(marked_left)} елемент(ів)\n"
            f"• У правій панелі позначено: {len(marked_right)} елемент(ів)\n\n"
            f"Тепер ви можете скопіювати (F5), перемістити (F6) або переглянути ці файли."
        )
        self.lbl_status.configure(text=f"✅ Позначено в лівій: {len(marked_left)}, у правій: {len(marked_right)}")
        messagebox.showinfo("Позначення відмінностей", msg, parent=self)

    def _cleanup_memory(self):
        """Ізольоване очищення ресурсів діалогу порівняння папок та повернення RAM системі."""
        self.all_entries.clear()
        try:
            for tree in (self.tree_left, self.tree_right):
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
        self._cleanup_memory()
        self.destroy()
