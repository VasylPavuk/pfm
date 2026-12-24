"""
Управління конфігурацією та збереженням сесії користувача у config.json.
"""
import json
import os
import atexit
import threading
from pathlib import Path
from typing import Dict, Any, List, Optional

CONFIG_FILE = Path(__file__).parent / "config.json"

DEFAULT_CONFIG: Dict[str, Any] = {
    "theme": "classic_blue",  # "classic_blue", "modern_dark", "clean_light"
    "shell": "cmd",  # "cmd" або "powershell" (також "pwsh" або шлях до exe)
    "editor": r"C:\Program Files\Notepad++\notepad++.exe",  # шлях до зовнішнього текстового редактора
    "left_path": str(Path.home()),
    "right_path": str(Path.home()),
    "window_geometry": "1150x800",
    "drive_poll_interval_ms": 1500,  # частота фонової перевірки дисків/флешок (у мс)
    "scan_poll_interval_ms": 1000,  # інтервал опитування прогресу сканування через after (у мс)
    "bookmarks": [
        {"name": "Домівка (Home)", "path": str(Path.home())},
        {"name": "Робочий стіл", "path": str(Path.home() / "Desktop")},
        {"name": "Завантаження", "path": str(Path.home() / "Downloads")},
        {"name": "Документи", "path": str(Path.home() / "Documents")},
    ],
    "command_history": [
        "dir",
        "python --version",
        "git status"
    ]
}

class ConfigManager:
    """
    Менеджер конфігурації та збереження налаштувань.
    Усі зміни (навігація папками, історія команд, геометрія вікна, закладки)
    зберігаються виключно в оперативній пам'яті під час роботи програми
    і скидаються на диск (config.json) лише при виході з програми.
    """
    def __init__(self, filepath: Path = CONFIG_FILE):
        self.filepath = filepath
        self._lock = threading.Lock()
        self._dirty = False
        self.data: Dict[str, Any] = self._load()
        atexit.register(self.flush)

    def _load(self) -> Dict[str, Any]:
        if self.filepath.exists():
            try:
                with open(self.filepath, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    cfg = DEFAULT_CONFIG.copy()
                    cfg.update(loaded)
                    return cfg
            except Exception:
                pass
        return DEFAULT_CONFIG.copy()

    def _save_locked(self):
        """Внутрішній атомарний запис на диск під замком."""
        try:
            self.filepath.parent.mkdir(parents=True, exist_ok=True)
            temp_path = self.filepath.with_suffix(".tmp")
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=4, ensure_ascii=False)
            if temp_path.exists():
                temp_path.replace(self.filepath)
            self._dirty = False
        except Exception:
            try:
                self.filepath.parent.mkdir(parents=True, exist_ok=True)
                with open(self.filepath, "w", encoding="utf-8") as f:
                    json.dump(self.data, f, indent=4, ensure_ascii=False)
                self._dirty = False
            except Exception as ex:
                print(f"Помилка збереження конфігурації: {ex}")

    def save(self):
        """Запис конфігурації на диск (викликається при виході з програми)."""
        with self._lock:
            self._save_locked()

    def flush(self):
        """Скидання змін на диск, якщо конфігурація була змінена."""
        with self._lock:
            if self._dirty:
                self._save_locked()

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self.data.get(key, default)

    def set(self, key: str, value: Any, auto_save: bool = False):
        """Оновлює значення в пам'яті без запису на диск (запис лише при виході)."""
        with self._lock:
            self.data[key] = value
            self._dirty = True

    def add_command(self, cmd: str):
        """Додає команду в історію в пам'яті без повторів."""
        cmd = cmd.strip()
        if not cmd:
            return
        with self._lock:
            history: List[str] = self.data.get("command_history", [])
            if cmd in history:
                history.remove(cmd)
            history.append(cmd)
            if len(history) > 50:
                history = history[-50:]
            self.data["command_history"] = history
            self._dirty = True

    def add_bookmark(self, name: str, path: str):
        """Додає закладку в пам'яті (запис лише при виході)."""
        with self._lock:
            bookmarks = self.data.get("bookmarks", [])
            bookmarks.append({"name": name, "path": path})
            self.data["bookmarks"] = bookmarks
            self._dirty = True
