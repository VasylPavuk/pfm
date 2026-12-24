"""
Система тем оформлення з динамічним завантаженням JSON-файлів з папки themes/.
Усі теми зберігаються виключно у файлах themes/*.json без дублювання в коді.
"""
import os
import json
import tkinter as tk
from tkinter import ttk
from pathlib import Path
from typing import Dict, Any, List, Tuple, Optional

# Шлях до каталогу з темами оформлення
THEMES_DIR = Path(__file__).resolve().parent.parent / "themes"

# Базовий шаблон ключів на випадок пропущених полів у кастомному JSON
DEFAULT_THEME_FALLBACK: Dict[str, Any] = {
    "name": "Default",
    "bg": "#1E1E24",
    "fg": "#E0E0E0",
    "panel_bg": "#18181C",
    "panel_fg": "#E0E0E0",
    "header_bg": "#2A2A32",
    "header_fg": "#FFFFFF",
    "select_bg": "#094771",
    "select_fg": "#FFFFFF",
    "marked_fg": "#FFD700",
    "active_panel_border": "#007ACC",
    "inactive_panel_border": "#33333D",
    "toolbar_bg": "#25252D",
    "toolbar_fg": "#E0E0E0",
    "toolbar_btn_bg": "#33333F",
    "toolbar_btn_active": "#3E3E4D",
    "duplicate_group_bg": "#2A2A32",
    "duplicate_group_fg": "#FFFFFF",
    "fbar_bg": "#18181C",
    "fkey_bg": "#2A2A35",
    "fkey_fg": "#61AFEF",
    "ftext_bg": "#2D3139",
    "ftext_fg": "#ABB2BF",
    "terminal_bg": "#141416",
    "terminal_fg": "#ABB2BF",
    "terminal_prompt": "#98C379",
    "terminal_error": "#E06C75",
    "font_family": "Segoe UI",
    "font_size": 10,
}


def load_themes_from_disk(themes_dir: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    """
    Завантажує всі теми безпосередньо з JSON-файлів у вказаній папці.
    """
    target_dir = themes_dir or THEMES_DIR
    target_dir.mkdir(parents=True, exist_ok=True)

    loaded: Dict[str, Dict[str, Any]] = {}
    json_files = sorted(target_dir.glob("*.json"), key=lambda p: p.name.lower())

    for json_file in json_files:
        key = json_file.stem
        try:
            with open(json_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                theme = dict(DEFAULT_THEME_FALLBACK)
                theme.update(data)
                if "name" not in data or not data["name"]:
                    theme["name"] = key.replace("_", " ").title()
                loaded[key] = theme
        except Exception as e:
            print(f"Помилка завантаження теми {json_file}: {e}")

    # Захисний fallback якщо в каталозі немає жодного файлу тем
    if not loaded:
        loaded["default"] = dict(DEFAULT_THEME_FALLBACK)

    return loaded


# Глобальний словник завантажених тем (для сумісності зі сторонніми імпортами)
THEMES: Dict[str, Dict[str, Any]] = load_themes_from_disk()


class ThemeManager:
    """Керує завантаженням, перемиканням та застосуванням тем оформлення."""

    def __init__(self, current_theme_key: str = "classic_blue", themes_dir: Optional[Path] = None):
        self.themes_dir = themes_dir or THEMES_DIR
        self.reload_themes()
        self.current_key = current_theme_key if current_theme_key in THEMES else next(iter(THEMES.keys()), "default")
        self.listeners = []

    def reload_themes(self) -> Dict[str, Dict[str, Any]]:
        """Перечитує всі теми з каталогу themes/."""
        loaded = load_themes_from_disk(self.themes_dir)
        THEMES.clear()
        THEMES.update(loaded)
        if hasattr(self, "current_key") and self.current_key not in THEMES:
            self.current_key = next(iter(THEMES.keys()), "default")
        return THEMES

    def get_available_themes(self) -> Dict[str, Dict[str, Any]]:
        """Повертає словник усіх доступних тем."""
        return THEMES

    def get_theme_display_names(self) -> List[Tuple[str, str]]:
        """Повертає список кортежів (key, display_name) для відображення в Combobox та меню."""
        return [(k, THEMES[k].get("name", k)) for k in THEMES.keys()]

    @property
    def current(self) -> Dict[str, Any]:
        """Повертає параметри поточної теми."""
        if self.current_key in THEMES:
            return THEMES[self.current_key]
        if THEMES:
            return next(iter(THEMES.values()))
        return DEFAULT_THEME_FALLBACK

    def add_listener(self, callback):
        self.listeners.append(callback)

    def set_theme(self, theme_key: str):
        """Встановлює активну тему та сповіщає підписників."""
        if theme_key in THEMES:
            self.current_key = theme_key
            for callback in self.listeners:
                try:
                    callback(self.current)
                except Exception as e:
                    print(f"Помилка оновлення теми: {e}")

    def apply_ttk_styles(self, style: ttk.Style):
        """Налаштовує ttk.Style під активну тему."""
        t = self.current
        font_main = (t["font_family"], t["font_size"])
        font_bold = (t["font_family"], t["font_size"], "bold")

        # Treeview
        style.theme_use("clam")
        style.configure(
            "Treeview",
            background=t["panel_bg"],
            foreground=t["panel_fg"],
            fieldbackground=t["panel_bg"],
            font=font_main,
            rowheight=24,
            borderwidth=0
        )
        style.map(
            "Treeview",
            background=[("selected", t["select_bg"])],
            foreground=[("selected", t["select_fg"])]
        )

        style.configure(
            "Treeview.Heading",
            background=t["header_bg"],
            foreground=t["header_fg"],
            font=font_bold,
            relief="flat",
            padding=(6, 4)
        )
        style.map(
            "Treeview.Heading",
            background=[("active", t["select_bg"])]
        )

        # Notebook
        style.configure(
            "TNotebook",
            background=t["bg"],
            borderwidth=0
        )
        style.configure(
            "TNotebook.Tab",
            background=t["toolbar_btn_bg"],
            foreground=t["toolbar_fg"],
            font=font_bold,
            padding=(10, 4)
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", t["header_bg"]), ("active", t["toolbar_btn_active"])],
            foreground=[("selected", t["header_fg"])]
        )

        # Combobox
        style.configure(
            "TCombobox",
            background=t["toolbar_btn_bg"],
            foreground=t["panel_fg"],
            fieldbackground=t["panel_bg"],
            selectbackground=t["select_bg"],
            selectforeground=t["select_fg"],
            arrowcolor=t["toolbar_fg"]
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", t["panel_bg"])],
            selectbackground=[("readonly", t["select_bg"])],
            selectforeground=[("readonly", t["select_fg"])],
            foreground=[("readonly", t["panel_fg"])],
            background=[("readonly", t["toolbar_btn_bg"])]
        )

        # PanedWindow
        style.configure("TPanedwindow", background=t["bg"])
