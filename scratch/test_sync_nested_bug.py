import tempfile
import time
import sys
import os
sys.path.insert(0, os.path.abspath("."))
from pathlib import Path
from unittest.mock import MagicMock, patch
import tkinter as tk
from tkinter import messagebox

from ui.dialogs.folder_compare_dialog import FolderCompareDialog, FolderSyncDialog
from core import ui_dispatch

@patch("tkinter.messagebox.showinfo")
@patch("tkinter.messagebox.showwarning")
def test_sync_nested_and_collision(mock_warn, mock_info):
    root = tk.Tk()
    root.withdraw()

    def flush_events(d):
        for _ in range(5):
            if getattr(d, "_worker_thread", None) and d._worker_thread.is_alive():
                d._worker_thread.join()
            while not ui_dispatch._queue.empty():
                try:
                    fn = ui_dispatch._queue.get_nowait()
                    fn()
                except Exception:
                    pass
            if (not getattr(d, "_worker_thread", None) or not d._worker_thread.is_alive()) and ui_dispatch._queue.empty():
                break

    with tempfile.TemporaryDirectory() as dir_l, tempfile.TemporaryDirectory() as dir_r:
        path_l = Path(dir_l)
        path_r = Path(dir_r)

        # 1. Вкладена структура (перевірка нерекурсивного копіювання папки)
        sub = path_l / "sub"
        nested = sub / "nested"
        nested.mkdir(parents=True)
        (nested / "file1.txt").write_text("content 1", encoding="utf-8")
        (sub / "file2.txt").write_text("content 2", encoding="utf-8")

        # 2. Колізія типів: у left - файл collision_dir, у right - папка collision_dir з файлом всередині
        (path_l / "collision_dir").write_text("I am a file", encoding="utf-8")
        collision_r = path_r / "collision_dir"
        collision_r.mkdir()
        (collision_r / "dummy.txt").write_text("dummy", encoding="utf-8")

        mock_left_panel = MagicMock()
        mock_left_panel.current_path = path_l
        mock_left_panel.marked_paths = set()

        mock_right_panel = MagicMock()
        mock_right_panel.current_path = path_r
        mock_right_panel.marked_paths = set()

        compare_dialog = FolderCompareDialog(root, mock_left_panel, mock_right_panel, {
            "bg": "#ffffff", "fg": "#000000", "font_family": "Segoe UI", "font_size": 10,
            "toolbar_bg": "#ffffff", "toolbar_fg": "#000000", "header_bg": "#ffffff", "header_fg": "#000000",
            "panel_bg": "#ffffff", "panel_fg": "#000000", "select_bg": "#00aaaa", "select_fg": "#000000",
            "toolbar_btn_bg": "#ffffff", "toolbar_btn_active": "#eeeeee"
        })
        flush_events(compare_dialog)

        sync_dialog = FolderSyncDialog(compare_dialog, compare_dialog)
        sync_dialog.var_direction.set("l2r")
        st = sync_dialog._execute_sync()
        if st:
            st.join()
        flush_events(compare_dialog)

        # Перевірка вкладених шляхів
        assert (path_r / "sub" / "nested" / "file1.txt").exists(), "nested/file1.txt must exist on right"
        assert (path_r / "sub" / "file2.txt").exists(), "file2.txt must exist on right"
        assert (path_r / "sub" / "nested" / "file1.txt").read_text(encoding="utf-8") == "content 1"

        # Перевірка колізії типу: тепер right/collision_dir повинен бути файлом, а не папкою!
        assert (path_r / "collision_dir").is_file(), "collision_dir on right must be replaced with file"
        assert (path_r / "collision_dir").read_text(encoding="utf-8") == "I am a file"

        print("✓ All nested sync and type collision tests passed!")

    root.destroy()

if __name__ == "__main__":
    test_sync_nested_and_collision()
