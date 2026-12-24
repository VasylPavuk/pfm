import sys
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui.themes import THEMES
from ui.office_toolbar import OfficeToolbar

def test_office_toolbar():
    root = tk.Tk()
    root.withdraw()

    actions_called = []
    actions = {
        "F3": lambda: actions_called.append("F3"),
        "F4": lambda: actions_called.append("F4"),
        "F5": lambda: actions_called.append("F5"),
        "F6": lambda: actions_called.append("F6"),
        "F7": lambda: actions_called.append("F7"),
        "F8": lambda: actions_called.append("F8"),
        "mask_select": lambda: actions_called.append("mask_select"),
        "mask_deselect": lambda: actions_called.append("mask_deselect"),
        "select_all": lambda: actions_called.append("select_all"),
        "invert_selection": lambda: actions_called.append("invert_selection"),
        "search": lambda: actions_called.append("search"),
        "folder_stats": lambda: actions_called.append("folder_stats"),
        "compare_folders": lambda: actions_called.append("compare_folders"),
        "disk_analyzer": lambda: actions_called.append("disk_analyzer"),
        "properties": lambda: actions_called.append("properties"),
        "tools": lambda: actions_called.append("tools"),
        "batch_rename": lambda: actions_called.append("batch_rename"),
        "checksums": lambda: actions_called.append("checksums"),
        "duplicates": lambda: actions_called.append("duplicates"),
        "bookmarks": lambda: actions_called.append("bookmarks"),
        "swap_panels": lambda: actions_called.append("swap_panels"),
        "equalize": lambda: actions_called.append("equalize"),
        "switch_panel": lambda: actions_called.append("switch_panel"),
        "go_up": lambda: actions_called.append("go_up"),
        "drive_left": lambda: actions_called.append("drive_left"),
        "drive_right": lambda: actions_called.append("drive_right"),
        "center_sash": lambda: actions_called.append("center_sash"),
        "toggle_terminal": lambda: actions_called.append("toggle_terminal"),
    }

    theme_changed = []
    toolbar = OfficeToolbar(
        root,
        theme=THEMES["modern_dark"],
        actions=actions,
        theme_changer=lambda name: theme_changed.append(name)
    )

    # Перевіримо наявність вкладок у ttk.Notebook
    tabs = toolbar.notebook.tabs()
    assert len(tabs) == 4, f"Expected 4 tabs, got {len(tabs)}"

    tab_names = [toolbar.notebook.tab(tab_id, "text").strip() for tab_id in tabs]
    print("Found tabs:", tab_names)
    assert "📁 Основне" in tab_names
    assert "🧰 Утиліти" in tab_names
    assert "🧭 Навігація" in tab_names
    assert "🎨 Вигляд" in tab_names

    # Перевірка Combobox тем
    assert hasattr(toolbar, "combo_theme"), "toolbar has no combo_theme"
    combo_vals = list(toolbar.combo_theme["values"])
    print("Found Combobox themes:", combo_vals)
    assert len(combo_vals) >= 3, f"Expected at least 3 themes, got {len(combo_vals)}"
    assert any("Classic Blue" in v for v in combo_vals)
    assert any("Modern Dark" in v for v in combo_vals)

    # Тест вибору теми через Combobox
    toolbar.combo_theme.current(0)
    toolbar._on_theme_combobox_selected()
    assert len(theme_changed) == 1, "Theme changer was not called on combobox selection"
    print("✓ Combobox theme selection called theme_changer with:", theme_changed[-1])

    # Оновлення теми зі збереженням вкладки
    toolbar.notebook.select(tabs[3])  # Вибираємо 'Вигляд'
    toolbar.update_theme(THEMES["classic_blue"])
    tabs_after = toolbar.notebook.tabs()
    assert len(tabs_after) == 4
    # Перевірка що активна вкладка залишилася 'Вигляд'
    curr_tab = toolbar.notebook.index(toolbar.notebook.select())
    assert curr_tab == 3, f"Expected tab index 3 (Вигляд) to be preserved, got {curr_tab}"
    print("✓ Active tab preserved after theme update:", curr_tab)

    root.destroy()
    print("ALL OFFICE TOOLBAR TESTS PASSED!")

if __name__ == "__main__":
    test_office_toolbar()
