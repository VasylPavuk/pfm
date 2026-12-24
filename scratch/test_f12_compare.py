import sys
import tempfile
import time
from pathlib import Path
import tkinter as tk
from tkinter import messagebox
from unittest.mock import MagicMock

messagebox.showinfo = MagicMock()
messagebox.showwarning = MagicMock()
messagebox.showerror = MagicMock()

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui.themes import THEMES
from ui.dialogs.tools_dialog import ToolsDialog
from ui.dialogs.folder_compare_dialog import FolderCompareDialog
from ui.function_bar import FunctionBar, F_KEYS

def test_f12_button_label():
    root = tk.Tk()
    root.withdraw()

    # Перевірка підпису кнопки F12 у F_KEYS
    f12_tuple = [k for k in F_KEYS if k[0] == "12"][0]
    assert f12_tuple[1] == "Утиліти", f"Expected 'Утиліти', got {f12_tuple[1]}"
    print("✓ F_KEYS has F12 labeled as 'Утиліти'")

    actions = {"F12": MagicMock()}
    fbar = FunctionBar(root, THEMES["classic_blue"], actions)
    assert fbar is not None
    print("✓ FunctionBar initialized successfully")
    root.destroy()

def test_folder_compare():
    root = tk.Tk()
    root.withdraw()

    with tempfile.TemporaryDirectory() as dir_l, tempfile.TemporaryDirectory() as dir_r:
        path_l = Path(dir_l)
        path_r = Path(dir_r)

        # 1. Файл тільки зліва
        (path_l / "left_only.txt").write_text("hello from left", encoding="utf-8")

        # 2. Файл тільки справа
        (path_r / "right_only.txt").write_text("hello from right", encoding="utf-8")

        # 3. Файл ідентичний в обох
        (path_l / "same.txt").write_text("identical content", encoding="utf-8")
        (path_r / "same.txt").write_text("identical content", encoding="utf-8")
        # Синхронізуємо час для ідентичності
        t_now = time.time()
        import os
        os.utime(path_l / "same.txt", (t_now, t_now))
        os.utime(path_r / "same.txt", (t_now, t_now))

        # 4. Файл з різним вмістом/розміром
        (path_l / "diff.txt").write_text("short", encoding="utf-8")
        (path_r / "diff.txt").write_text("much longer content here", encoding="utf-8")

        mock_left_panel = MagicMock()
        mock_left_panel.current_path = path_l
        mock_left_panel.marked_paths = set()

        mock_right_panel = MagicMock()
        mock_right_panel.current_path = path_r
        mock_right_panel.marked_paths = set()

        from core import ui_dispatch

        def flush_events(d):
            if getattr(d, "_worker_thread", None) and d._worker_thread.is_alive():
                d._worker_thread.join()
            while not ui_dispatch._queue.empty():
                try:
                    fn = ui_dispatch._queue.get_nowait()
                    fn()
                except Exception:
                    pass

        dialog = FolderCompareDialog(root, mock_left_panel, mock_right_panel, THEMES["modern_dark"])
        flush_events(dialog)
        
        # Перевірка результатів порівняння
        statuses = {e["key"]: e["status"] for e in dialog.all_entries}
        print("Comparison statuses:", statuses)

        assert statuses["left_only.txt"] == "left_only"
        assert statuses["right_only.txt"] == "right_only"
        assert statuses["same.txt"] == "equal"
        assert statuses["diff.txt"] == "different"

        # Перевірка позначення відмінностей у панелях
        dialog._mark_differences_in_panels()
        
        # У лівій мають бути позначені left_only.txt та diff.txt
        marked_l_names = {p.name for p in mock_left_panel.marked_paths}
        assert marked_l_names == {"left_only.txt", "diff.txt"}, f"Got {marked_l_names}"

        # У правій мають бути позначені right_only.txt та diff.txt
        marked_r_names = {p.name for p in mock_right_panel.marked_paths}
        assert marked_r_names == {"right_only.txt", "diff.txt"}, f"Got {marked_r_names}"

        print("✓ Folder comparison logic and panel marking verified successfully!")
        dialog.destroy()

    root.destroy()

def test_tools_dialog():
    root = tk.Tk()
    root.withdraw()

    mock_main_window = MagicMock()
    tools_win = ToolsDialog(root, mock_main_window, THEMES["classic_blue"])

    assert "1" in tools_win.tile_actions
    assert "6" in tools_win.tile_actions

    # Симулюємо вибір плитки 1 (Порівняння папок)
    tools_win._trigger_hotkey("1")
    mock_main_window.action_compare_folders.assert_called_once()
    print("✓ ToolsDialog tile [1] calls action_compare_folders")

    root.destroy()

if __name__ == "__main__":
    test_f12_button_label()
    test_folder_compare()
    test_tools_dialog()
    print("ALL TESTS PASSED!")
