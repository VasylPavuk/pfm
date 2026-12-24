"""
Вкладка 2: Інтегрований термінал/консоль з перехопленням stdout/stderr,
кнопкою історії команд, кнопкою переривання та полем вводу.
Розташування виключно за допомогою методу grid.
"""
import os
import re
import sys
import subprocess
import threading
import queue
import tkinter as tk
from tkinter import ttk
from pathlib import Path
from typing import Dict, Any, Callable, Optional, List

MONO_FONT = ("Consolas", 10)
MONO_FONT_BOLD = ("Consolas", 10, "bold")

class IncrementalMultiDecoder:
    """Декодер для потокового читання байтів частинами без блокування на неповних символах."""
    def __init__(self):
        self.buffer = b""

    def decode(self, chunk: bytes) -> str:
        self.buffer += chunk
        # 1. Спробуємо декодувати як UTF-8
        try:
            text = self.buffer.decode("utf-8")
            self.buffer = b""
            return text
        except UnicodeDecodeError as e:
            # Якщо незавершений мультибайтний символ у кінці буфера (до 4 байт)
            if e.end == len(self.buffer) and len(self.buffer) - e.start < 4:
                valid_part = self.buffer[:e.start].decode("utf-8", errors="replace")
                self.buffer = self.buffer[e.start:]
                return valid_part

        # 2. Якщо не UTF-8, пробуємо консольні Windows-кодування CP866 та CP1251
        raw = self.buffer
        self.buffer = b""
        for enc in ("cp866", "cp1251"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("latin-1", errors="replace")

    def flush(self) -> str:
        if not self.buffer:
            return ""
        raw = self.buffer
        self.buffer = b""
        for enc in ("utf-8", "cp866", "cp1251"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("latin-1", errors="replace")

class TerminalPanel(tk.Frame):
    """Компонент інтегрованої консолі для кожної файлової панелі."""

    def __init__(
        self,
        parent,
        current_path: Path,
        theme: Dict[str, Any],
        history: List[str],
        on_history_update: Callable[[str], None],
        on_dir_change: Optional[Callable[[Path], None]] = None,
        shell: str = "cmd",
        on_focus: Optional[Callable[[], None]] = None,
        on_command_finished: Optional[Callable[[], None]] = None
    ):
        super().__init__(parent, bg=theme["panel_bg"])
        self.current_path = current_path
        self.theme = theme
        self.history = history
        self.on_history_update = on_history_update
        self.on_dir_change = on_dir_change
        self.shell = (shell or "cmd").strip()
        self.on_focus = on_focus
        self.on_command_finished = on_command_finished

        self.history_index = -1
        self.active_process: Optional[subprocess.Popen] = None
        self.active_shell_type: str = ""
        self.output_queue = queue.Queue()
        self._cursor_col: Optional[int] = None

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_ui()
        self._check_queue()

    def set_current_path(self, new_path: Path):
        """Оновлення робочої директорії з файлової панелі."""
        self.current_path = new_path
        self._update_prompt()

    def _update_prompt(self):
        if self.active_process and self.active_process.poll() is None:
            tag = self.active_shell_type.upper() if self.active_shell_type else "▶"
            self.lbl_prompt.configure(text=f"[{tag}]> ")
            return
        folder_display = str(self.current_path)
        if len(folder_display) > 35:
            folder_display = "..." + folder_display[-32:]
        prefix = "PS " if ("powershell" in self.shell.lower() or "pwsh" in self.shell.lower()) else ""
        self.lbl_prompt.configure(text=f"{prefix}{folder_display}> ")

    def _build_ui(self):
        t = self.theme

        # Рядок 0: Текстове вікно виводу
        text_frame = tk.Frame(self, bg=t["terminal_bg"])
        text_frame.grid(row=0, column=0, sticky="nsew", padx=2, pady=2)
        text_frame.grid_rowconfigure(0, weight=1)
        text_frame.grid_columnconfigure(0, weight=1)

        self.text_out = tk.Text(
            text_frame,
            bg=t["terminal_bg"],
            fg=t["terminal_fg"],
            insertbackground=t["terminal_fg"],
            font=MONO_FONT,
            wrap="char",
            borderwidth=0
        )
        self.text_out.grid(row=0, column=0, sticky="nsew")

        scroll_y = tk.Scrollbar(text_frame, orient="vertical", command=self.text_out.yview)
        scroll_y.grid(row=0, column=1, sticky="ns")
        self.text_out.configure(yscrollcommand=scroll_y.set)

        # Теги для кольорового підсвічування виводу (строго моноширинний Consolas)
        self.text_out.tag_configure("prompt", font=MONO_FONT_BOLD, foreground=t["terminal_prompt"])
        self.text_out.tag_configure("command", font=MONO_FONT_BOLD, foreground=t["terminal_fg"])
        self.text_out.tag_configure("stdout", font=MONO_FONT, foreground=t["terminal_fg"])
        self.text_out.tag_configure("stderr", font=MONO_FONT, foreground=t["terminal_error"])
        self.text_out.tag_configure("info", font=MONO_FONT, foreground="#888888")

        # Привітальне повідомлення
        shell_label = "PowerShell" if ("powershell" in self.shell.lower() or "pwsh" in self.shell.lower()) else self.shell.upper()
        self._append_text(f"=== Інтегрована Консоль ({shell_label}) ===\n", "info")
        self._append_text("Команди виконуються у робочій директорії поточної панелі.\n\n", "info")
        self.text_out.configure(state="disabled")

        # Рядок 1: Панель вводу команд (однострочне поле + кнопка історії + кнопка запуску + зупинити)
        input_bar = tk.Frame(self, bg=t["toolbar_bg"], padx=4, pady=4)
        input_bar.grid(row=1, column=0, sticky="ew")
        input_bar.grid_columnconfigure(1, weight=1)

        # Запрошення шляху
        self.lbl_prompt = tk.Label(
            input_bar,
            text="",
            bg=t["toolbar_bg"],
            fg=t["terminal_prompt"],
            font=MONO_FONT_BOLD
        )
        self.lbl_prompt.grid(row=0, column=0, sticky="w", padx=(2, 4))
        self._update_prompt()

        # Поле вводу
        self.entry_cmd = tk.Entry(
            input_bar,
            bg=t["panel_bg"],
            fg=t["panel_fg"],
            insertbackground=t["panel_fg"],
            font=MONO_FONT
        )
        self.entry_cmd.grid(row=0, column=1, sticky="ew", padx=(0, 4))
        self.entry_cmd.bind("<Return>", lambda e: self.execute_command())
        self.entry_cmd.bind("<Up>", self._on_history_up)
        self.entry_cmd.bind("<Down>", self._on_history_down)
        self.entry_cmd.bind("<FocusIn>", lambda e: self._on_input_focus())
        self.entry_cmd.bind("<Button-1>", lambda e: self._on_input_focus())

        # Кнопка випадаючого списку історії (▼)
        self.btn_history = tk.Button(
            input_bar,
            text="▼ Історія",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"] - 1),
            command=self._show_history_menu,
            relief="groove",
            padx=6
        )
        self.btn_history.grid(row=0, column=2, padx=2)

        # Кнопка запуску (↵)
        self.btn_run = tk.Button(
            input_bar,
            text="↵ Виконати",
            bg=t["toolbar_btn_bg"],
            fg=t["toolbar_fg"],
            font=(t["font_family"], t["font_size"] - 1, "bold"),
            command=self.execute_command,
            relief="groove",
            padx=6
        )
        self.btn_run.grid(row=0, column=3, padx=2)

        # Кнопка зупинки (⏹)
        self.btn_stop = tk.Button(
            input_bar,
            text="⏹ Зупинити",
            bg=t["toolbar_btn_bg"],
            fg=t["terminal_error"],
            font=(t["font_family"], t["font_size"] - 1),
            command=self.kill_active_process,
            state="disabled",
            relief="groove",
            padx=6
        )
        self.btn_stop.grid(row=0, column=4, padx=2)

    def _show_history_menu(self):
        """Відкриває спливаюче меню зі списком попередніх команд."""
        menu = tk.Menu(self, tearoff=0, bg=self.theme["panel_bg"], fg=self.theme["panel_fg"])
        recent = list(reversed(self.history[-15:]))
        if not recent:
            menu.add_command(label="(Історія порожня)", state="disabled")
        else:
            for cmd in recent:
                menu.add_command(label=cmd, command=lambda c=cmd: self._select_history_item(c))

        # Позиціонування під кнопкою історії
        x = self.btn_history.winfo_rootx()
        y = self.btn_history.winfo_rooty() - (len(recent) * 22) - 10
        if y < 10:
            y = self.btn_history.winfo_rooty() + self.btn_history.winfo_height()
        menu.post(x, y)

    def _on_input_focus(self):
        """Сповіщення батьківської панелі про отримання фокусу терміналом."""
        if self.on_focus:
            self.on_focus()

    def _select_history_item(self, cmd: str):
        """Вставляє вибрану команду в поле вводу."""
        self.entry_cmd.delete(0, tk.END)
        self.entry_cmd.insert(0, cmd)
        self.entry_cmd.focus_set()

    def _on_history_up(self, event):
        if not self.history:
            return "break"
        if self.history_index == -1:
            self.history_index = len(self.history) - 1
        elif self.history_index > 0:
            self.history_index -= 1
        self._set_entry_text(self.history[self.history_index])
        return "break"

    def _on_history_down(self, event):
        if not self.history or self.history_index == -1:
            return "break"
        if self.history_index < len(self.history) - 1:
            self.history_index += 1
            self._set_entry_text(self.history[self.history_index])
        else:
            self.history_index = -1
            self._set_entry_text("")
        return "break"

    def _set_entry_text(self, text: str):
        self.entry_cmd.delete(0, tk.END)
        self.entry_cmd.insert(0, text)
        self.entry_cmd.icursor(tk.END)

    def execute_command(self):
        """Запуск команди або надсилання вводу в активний процес."""
        raw_cmd = self.entry_cmd.get()

        # Якщо процес уже активний — надсилаємо ввід у його stdin
        if self.active_process and self.active_process.poll() is None:
            self.entry_cmd.delete(0, tk.END)
            cmd_text = raw_cmd

            # Якщо користувач ввів cls/clear під час роботи процесу
            if cmd_text.strip().lower() in ("cls", "clear"):
                self.text_out.configure(state="normal")
                self.text_out.delete("1.0", tk.END)
                self.text_out.configure(state="disabled")
                self._cursor_col = None
                return

            # Для python або інших процесів, які не відлунюють ввід у stdout
            if self.active_shell_type in ("python", "script", "other"):
                self._append_text(f"{cmd_text}\n", "command")

            if cmd_text.strip():
                self.history_index = -1
                self.on_history_update(cmd_text)

            try:
                if self.active_process.stdin and not self.active_process.stdin.closed:
                    try:
                        data = (cmd_text + "\r\n").encode("utf-8")
                    except UnicodeEncodeError:
                        data = (cmd_text + "\r\n").encode("cp1251", errors="replace")
                    self.active_process.stdin.write(data)
                    self.active_process.stdin.flush()
            except Exception as e:
                self._append_text(f"Помилка вводу: {e}\n", "stderr")
            return

        cmd = raw_cmd.strip()
        if not cmd:
            return

        self.entry_cmd.delete(0, tk.END)
        self.history_index = -1
        self.on_history_update(cmd)

        # Виводимо в консоль із відповідним префіксом
        prefix = "PS " if ("powershell" in self.shell.lower() or "pwsh" in self.shell.lower()) else ""
        self._append_text(f"{prefix}{self.current_path}> ", "prompt")
        self._append_text(f"{cmd}\n", "command")

        # Перевірка внутрішньої команди "cls" або "clear"
        if cmd.lower() in ("cls", "clear"):
            self.text_out.configure(state="normal")
            self.text_out.delete("1.0", tk.END)
            self.text_out.configure(state="disabled")
            self._cursor_col = None
            return

        # Перевірка зміни диску (наприклад "d:" або "c:")
        if len(cmd) == 2 and cmd[1] == ":" and cmd[0].isalpha():
            drive_path = Path(f"{cmd.upper()}\\")
            if drive_path.exists():
                self.set_current_path(drive_path)
                if self.on_dir_change:
                    self.on_dir_change(drive_path)
                return
            else:
                self._append_text(f"Диск не знайдено: {cmd.upper()}\n", "stderr")
                return

        # Перевірка внутрішньої команди "cd"
        cmd_lower = cmd.lower()
        if cmd_lower.startswith("cd ") or cmd_lower == "cd.." or cmd_lower.startswith("cd /d "):
            if cmd_lower.startswith("cd /d "):
                target_str = cmd[6:].strip()
            elif cmd_lower.startswith("cd "):
                target_str = cmd[3:].strip()
            else:
                target_str = ".."
            target_str = target_str.strip('\'"')
            try:
                new_p = (self.current_path / target_str).resolve()
                if new_p.exists() and new_p.is_dir():
                    self.set_current_path(new_p)
                    if self.on_dir_change:
                        self.on_dir_change(new_p)
                    return
                else:
                    self._append_text(f"Шлях не знайдено: {target_str}\n", "stderr")
                    return
            except Exception as e:
                self._append_text(f"Помилка зміни папки: {e}\n", "stderr")
                return

        # Визначаємо тип команди (cmd, python, powershell, загальна)
        cmd_parts = cmd.split()
        first_token = cmd_parts[0].lower() if cmd_parts else ""
        if first_token in ("python", "python.exe", "py", "py.exe", "python3") and len(cmd_parts) == 1:
            self.active_shell_type = "python"
        elif first_token in ("cmd", "cmd.exe") and len(cmd_parts) == 1:
            self.active_shell_type = "cmd"
        elif first_token in ("powershell", "powershell.exe", "pwsh", "pwsh.exe") and len(cmd_parts) == 1:
            self.active_shell_type = "powershell"
        else:
            self.active_shell_type = "script"

        # Запуск зовнішнього процесу у фоновому потоці
        self.btn_run.configure(text="↵ Надіслати", state="normal")
        self.btn_stop.configure(state="normal")
        self._update_prompt()

        def run_thread():
            def stream_reader(pipe, tag):
                decoder = IncrementalMultiDecoder()
                fd = pipe.fileno()
                try:
                    while True:
                        try:
                            chunk = os.read(fd, 1024)
                        except OSError:
                            break
                        if not chunk:
                            break
                        decoded = decoder.decode(chunk)
                        if decoded:
                            self.output_queue.put((tag, decoded))
                except Exception:
                    pass
                finally:
                    rest = decoder.flush()
                    if rest:
                        self.output_queue.put((tag, rest))
                    try:
                        pipe.close()
                    except Exception:
                        pass

            try:
                sh_lower = self.shell.lower()
                env = os.environ.copy()
                env["PYTHONUNBUFFERED"] = "1"
                env["PYTHONIOENCODING"] = "utf-8"
                env["PYTHONUTF8"] = "1"

                if self.active_shell_type == "python":
                    args = [sys.executable, "-i", "-u"]
                elif self.active_shell_type == "cmd":
                    args = ["cmd.exe"]
                elif self.active_shell_type == "powershell":
                    args = ["powershell.exe", "-NoProfile", "-Command", "-"]
                elif "powershell" in sh_lower or "pwsh" in sh_lower:
                    args = [self.shell, "-NoProfile", "-Command", cmd]
                elif "cmd" in sh_lower:
                    args = ["cmd.exe", "/c", cmd]
                elif any(s in sh_lower for s in ("bash", "sh", "zsh")):
                    args = [self.shell, "-c", cmd]
                else:
                    args = [self.shell, "/c", cmd] if sys.platform == "win32" else [self.shell, "-c", cmd]

                self.active_process = subprocess.Popen(
                    args,
                    shell=False,
                    cwd=str(self.current_path),
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=env,
                    creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
                )

                t_out = threading.Thread(target=stream_reader, args=(self.active_process.stdout, "stdout"), daemon=True)
                t_err = threading.Thread(target=stream_reader, args=(self.active_process.stderr, "stderr"), daemon=True)
                t_out.start()
                t_err.start()

                t_out.join()
                t_err.join()
                self.active_process.wait()
            except Exception as e:
                self.output_queue.put(("stderr", f"Помилка виконання: {e}\n"))
            finally:
                try:
                    if self.active_process and self.active_process.stdin and not self.active_process.stdin.closed:
                        self.active_process.stdin.close()
                except Exception:
                    pass
                self.active_process = None
                self.active_shell_type = ""
                self.output_queue.put(("done", ""))

        t = threading.Thread(target=run_thread, daemon=True)
        t.start()

    def kill_active_process(self):
        """Зупиняє активний процес і його дочірні процеси."""
        if self.active_process:
            try:
                pid = self.active_process.pid
                try:
                    if self.active_process.stdin and not self.active_process.stdin.closed:
                        self.active_process.stdin.close()
                except Exception:
                    pass
                if sys.platform == "win32":
                    subprocess.run(
                        f"taskkill /F /T /PID {pid}",
                        shell=True,
                        capture_output=True,
                        creationflags=subprocess.CREATE_NO_WINDOW
                    )
                else:
                    self.active_process.kill()
                self._append_text("\n[Процес перервано користувачем]\n", "stderr")
            except Exception:
                pass

    def _check_queue(self):
        """Періодично перевіряє чергу виводу процесу."""
        try:
            while True:
                msg_type, text = self.output_queue.get_nowait()
                if msg_type == "done":
                    self._cursor_col = None
                    self.btn_run.configure(text="↵ Виконати", state="normal")
                    self.btn_stop.configure(state="disabled")
                    self._update_prompt()
                    if self.on_command_finished:
                        self.on_command_finished()
                else:
                    self._append_text(text, msg_type)
        except queue.Empty:
            pass

        try:
            self.after(50, self._check_queue)
        except tk.TclError:
            pass

    def _append_text(self, text: str, tag: str):
        if not text:
            return
        # Нормалізуємо стандартні Windows-переноси рядків \r\n -> \n
        text = text.replace("\r\n", "\n")

        self.text_out.configure(state="normal")
        if self._cursor_col is None and "\r" not in text:
            self.text_out.insert(tk.END, text, tag)
        else:
            parts = re.split(r"(\r|\n)", text)
            for part in parts:
                if not part:
                    continue
                if part == "\r":
                    self._cursor_col = 0
                elif part == "\n":
                    self.text_out.insert("end-1c", "\n", tag)
                    self._cursor_col = None
                else:
                    if self._cursor_col is None:
                        self.text_out.insert("end-1c", part, tag)
                    else:
                        line_str, col_str = self.text_out.index("end-1c").split(".")
                        line_len = int(col_str)
                        col = self._cursor_col
                        seg_len = len(part)
                        if col < line_len:
                            del_end = min(col + seg_len, line_len)
                            self.text_out.delete(f"{line_str}.{col}", f"{line_str}.{del_end}")
                        self.text_out.insert(f"{line_str}.{col}", part, tag)
                        new_col = col + seg_len
                        self._cursor_col = None if new_col >= line_len else new_col

        self.text_out.see(tk.END)
        self.text_out.configure(state="disabled")

    def update_theme(self, theme: Dict[str, Any]):
        """Оновлює кольори під нову тему (зберігаючи моноширинний шрифт)."""
        self.theme = theme
        self.configure(bg=theme["panel_bg"])
        self.text_out.configure(
            font=MONO_FONT,
            bg=theme["terminal_bg"],
            fg=theme["terminal_fg"],
            insertbackground=theme["terminal_fg"]
        )
        self.text_out.tag_configure("prompt", font=MONO_FONT_BOLD, foreground=theme["terminal_prompt"])
        self.text_out.tag_configure("command", font=MONO_FONT_BOLD, foreground=theme["terminal_fg"])
        self.text_out.tag_configure("stdout", font=MONO_FONT, foreground=theme["terminal_fg"])
        self.text_out.tag_configure("stderr", font=MONO_FONT, foreground=theme["terminal_error"])
        self.text_out.tag_configure("info", font=MONO_FONT, foreground="#888888")
        self.lbl_prompt.configure(font=MONO_FONT_BOLD, bg=theme["toolbar_bg"], fg=theme["terminal_prompt"])
        self.entry_cmd.configure(font=MONO_FONT, bg=theme["panel_bg"], fg=theme["panel_fg"], insertbackground=theme["panel_fg"])
        self.btn_history.configure(bg=theme["toolbar_btn_bg"], fg=theme["toolbar_fg"])
        self.btn_run.configure(bg=theme["toolbar_btn_bg"], fg=theme["toolbar_fg"])
        self.btn_stop.configure(bg=theme["toolbar_btn_bg"], fg=theme["terminal_error"])
