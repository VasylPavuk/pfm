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
from ui.dialogs.folder_compare_dialog import FolderCompareDialog

def test_compare_parameters():
    root = tk.Tk()
    root.withdraw()

    from core import ui_dispatch

    def wait_compare(d):
        if getattr(d, "_worker_thread", None) and d._worker_thread.is_alive():
            d._worker_thread.join()
        while not ui_dispatch._queue.empty():
            try:
                fn = ui_dispatch._queue.get_nowait()
                fn()
            except Exception:
                pass
        t = d._run_comparison()
        if t:
            t.join()
        while not ui_dispatch._queue.empty():
            try:
                fn = ui_dispatch._queue.get_nowait()
                fn()
            except Exception:
                pass

    with tempfile.TemporaryDirectory() as dir_l, tempfile.TemporaryDirectory() as dir_r:
        path_l = Path(dir_l)
        path_r = Path(dir_r)

        # Створимо підпапку з файлами
        sub_l = path_l / "subfolder"
        sub_r = path_r / "subfolder"
        sub_l.mkdir()
        sub_r.mkdir()

        (sub_l / "nested.txt").write_text("nested content", encoding="utf-8")
        (sub_r / "nested.txt").write_text("nested content", encoding="utf-8")

        # Файли однакового розміру, але з різним контентом
        (path_l / "content_test.txt").write_text("AAAA", encoding="utf-8")
        (path_r / "content_test.txt").write_text("BBBB", encoding="utf-8")

        # Файли з однаковим вмістом, але різним часом
        (path_l / "time_test.txt").write_text("hello", encoding="utf-8")
        (path_r / "time_test.txt").write_text("hello", encoding="utf-8")
        import os
        now = time.time()
        os.utime(path_l / "time_test.txt", (now, now))
        os.utime(path_r / "time_test.txt", (now - 1000, now - 1000))

        mock_left_panel = MagicMock()
        mock_left_panel.current_path = path_l
        mock_left_panel.marked_paths = set()

        mock_right_panel = MagicMock()
        mock_right_panel.current_path = path_r
        mock_right_panel.marked_paths = set()

        dialog = FolderCompareDialog(root, mock_left_panel, mock_right_panel, THEMES["modern_dark"])

        # 1. За замовчуванням (не рекурсивно, без перевірки контенту, з перевіркою часу)
        dialog.var_recursive.set(False)
        dialog.var_compare_content.set(False)
        dialog.var_compare_time.set(True)
        dialog.var_notify_identical.set(False)
        wait_compare(dialog)

        statuses = {e["key"]: e["status"] for e in dialog.all_entries}
        print("Default statuses:", statuses)
        # content_test.txt має однаковий розмір -> equal (бо compare_content вимкнено)
        assert statuses["content_test.txt"] == "equal"
        # time_test.txt має різний час -> different
        assert statuses["time_test.txt"] == "different"
        # subfolder присутня як папка
        assert "subfolder" in statuses
        assert "subfolder/nested.txt" not in statuses

        # 2. Увімкнення перевірки контенту (compare_content = True)
        dialog.var_compare_content.set(True)
        wait_compare(dialog)
        statuses = {e["key"]: e["status"] for e in dialog.all_entries}
        # content_test.txt тепер different через різний вміст
        assert statuses["content_test.txt"] == "different"
        print("✓ Compare content works: detected different content with same size")

        # 3. Вимкнення перевірки часу (compare_time = False)
        dialog.var_compare_time.set(False)
        wait_compare(dialog)
        statuses = {e["key"]: e["status"] for e in dialog.all_entries}
        # time_test.txt тепер equal, бо час ігнорується, а розмір та контент однакові
        assert statuses["time_test.txt"] == "equal"
        print("✓ Ignore time works: time difference ignored")

        # 4. Увімкнення рекурсивного порівняння (recursive = True)
        dialog.var_recursive.set(True)
        wait_compare(dialog)
        statuses = {e["key"]: e["status"] for e in dialog.all_entries}
        assert "subfolder/nested.txt" in statuses
        assert statuses["subfolder/nested.txt"] == "equal"
        print("✓ Recursive comparison works: nested files discovered and matched")

        # 5. Тест сповіщення якщо папки однакові
        messagebox.showinfo.reset_mock()
        dialog.var_notify_identical.set(True)
        # Зробимо все однакове
        (path_r / "content_test.txt").write_text("AAAA", encoding="utf-8")
        dialog.var_compare_time.set(False)
        wait_compare(dialog)
        diffs = [e for e in dialog.all_entries if e["status"] != "equal"]
        assert len(diffs) == 0, f"Expected 0 diffs, got {diffs}"
        messagebox.showinfo.assert_called_once()
        print("✓ Notify when identical works: messagebox displayed")

        dialog.destroy()

    root.destroy()
    print("ALL PARAMETER TESTS PASSED!")

if __name__ == "__main__":
    test_compare_parameters()
