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
from ui.dialogs.folder_compare_dialog import FolderCompareDialog, FolderSyncDialog

def test_sync():
    root = tk.Tk()
    root.withdraw()

    with tempfile.TemporaryDirectory() as dir_l, tempfile.TemporaryDirectory() as dir_r:
        path_l = Path(dir_l)
        path_r = Path(dir_r)

        # 1. Тільки зліва
        (path_l / "left_only.txt").write_text("from left", encoding="utf-8")
        # 2. Тільки справа
        (path_r / "right_only.txt").write_text("from right", encoding="utf-8")
        # 3. Новіший зліва
        (path_l / "update_me.txt").write_text("new content", encoding="utf-8")
        (path_r / "update_me.txt").write_text("old content", encoding="utf-8")
        import os
        now = time.time()
        os.utime(path_l / "update_me.txt", (now, now))
        os.utime(path_r / "update_me.txt", (now - 500, now - 500))

        mock_left_panel = MagicMock()
        mock_left_panel.current_path = path_l
        mock_left_panel.marked_paths = set()

        mock_right_panel = MagicMock()
        mock_right_panel.current_path = path_r
        mock_right_panel.marked_paths = set()

        from core import ui_dispatch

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

        compare_dialog = FolderCompareDialog(root, mock_left_panel, mock_right_panel, THEMES["modern_dark"])
        flush_events(compare_dialog)

        # Перевірка що відмінності знайдені
        diff_count = sum(1 for e in compare_dialog.all_entries if e["status"] != "equal")
        assert diff_count == 3, f"Expected 3 diffs, got {diff_count}"

        # Відкриваємо вікно синхронізації
        sync_dialog = FolderSyncDialog(compare_dialog, compare_dialog)

        # 1. Перевірка розрахунку завдань для "both"
        sync_dialog.var_direction.set("both")
        tasks_l2r, tasks_r2l = sync_dialog._get_sync_tasks()
        assert len(tasks_l2r) == 2  # left_only.txt + update_me.txt
        assert len(tasks_r2l) == 1  # right_only.txt
        print("✓ Both direction task calculation verified: 2 L->R, 1 R->L")

        # 2. Перевірка для "l2r"
        sync_dialog.var_direction.set("l2r")
        tasks_l2r, tasks_r2l = sync_dialog._get_sync_tasks()
        assert len(tasks_l2r) == 2
        assert len(tasks_r2l) == 0
        print("✓ L2R task calculation verified: 2 L->R, 0 R->L")

        # 3. Виконуємо синхронізацію "both"
        sync_dialog.var_direction.set("both")
        st = sync_dialog._execute_sync()
        if st:
            st.join()
        flush_events(compare_dialog)

        # Перевіряємо що файли дійсно з'явилися на протилежних сторонах
        assert (path_r / "left_only.txt").exists()
        assert (path_r / "left_only.txt").read_text(encoding="utf-8") == "from left"
        assert (path_l / "right_only.txt").exists()
        assert (path_l / "right_only.txt").read_text(encoding="utf-8") == "from right"
        assert (path_r / "update_me.txt").read_text(encoding="utf-8") == "new content"
        print("✓ File copy and overwrite verified on disk")

        # Перевіряємо автоматичне оновлення після синхронізації
        diff_count_after = sum(1 for e in compare_dialog.all_entries if e["status"] != "equal")
        assert diff_count_after == 0, f"Expected 0 diffs after sync, got {diff_count_after}"
        print("✓ Re-comparison after sync confirms 0 differences")

        # Перевіряємо що головні панелі PFM також отримали команду refresh()
        mock_left_panel.refresh.assert_called()
        mock_right_panel.refresh.assert_called()
        print("✓ FilePanel refresh called for both panels")

        compare_dialog.destroy()

    root.destroy()
    print("ALL INTEGRATED SYNC TESTS PASSED!")

if __name__ == "__main__":
    test_sync()
