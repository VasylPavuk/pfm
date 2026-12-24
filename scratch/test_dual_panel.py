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

def test_dual_panel():
    root = tk.Tk()
    root.withdraw()

    with tempfile.TemporaryDirectory() as dir_l, tempfile.TemporaryDirectory() as dir_r:
        path_l = Path(dir_l)
        path_r = Path(dir_r)

        # 1. Тільки зліва
        (path_l / "left_only.txt").write_text("aaa", encoding="utf-8")
        # 2. Тільки справа
        (path_r / "right_only.txt").write_text("bbb", encoding="utf-8")
        # 3. Однаковий файл
        (path_l / "same.txt").write_text("content", encoding="utf-8")
        (path_r / "same.txt").write_text("content", encoding="utf-8")
        import os
        now = time.time()
        os.utime(path_l / "same.txt", (now, now))
        os.utime(path_r / "same.txt", (now, now))

        # 4. Файл з новішою датою зліва
        (path_l / "newer_left.txt").write_text("data", encoding="utf-8")
        (path_r / "newer_left.txt").write_text("data", encoding="utf-8")
        os.utime(path_l / "newer_left.txt", (now, now))
        os.utime(path_r / "newer_left.txt", (now - 500, now - 500))

        # 5. Файл з різним розміром
        (path_l / "diff_size.txt").write_text("1", encoding="utf-8")
        (path_r / "diff_size.txt").write_text("12345", encoding="utf-8")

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

        # Перевірка наявності двох дерев
        assert dialog.tree_left is not None
        assert dialog.tree_right is not None

        # Обидва дерева повинні мати однакову кількість елементів (по 5 рядків)
        children_l = dialog.tree_left.get_children()
        children_r = dialog.tree_right.get_children()
        assert len(children_l) == 5, f"Expected 5, got {len(children_l)}"
        assert len(children_r) == 5, f"Expected 5, got {len(children_r)}"
        assert children_l == children_r, "Tree children iids should be synchronized"

        # Перевіримо значення колонок для кожного рядка
        rows_by_name_l = {}
        rows_by_name_r = {}
        for iid in children_l:
            v_l = dialog.tree_left.item(iid, "values")
            v_r = dialog.tree_right.item(iid, "values")
            rows_by_name_l[v_l[0]] = v_l
            rows_by_name_r[v_r[0]] = v_r

        # 1. same.txt -> eq колонка (індекс 3) = "✓"
        for k, v in rows_by_name_l.items():
            if "same.txt" in k:
                assert v[3] == "✓", f"Expected '✓' for eq, got {v[3]}"
                assert v[4] == "-", f"Expected '-' for size diff, got {v[4]}"
                assert v[5] == "-", f"Expected '-' for date diff, got {v[5]}"
                print("✓ same.txt has '✓' in equal column")

        # 2. diff_size.txt -> sz_diff колонка (індекс 4) = "≠"
        for k, v in rows_by_name_l.items():
            if "diff_size.txt" in k:
                assert v[4] == "≠", f"Expected '≠' for size diff, got {v[4]}"
                print("✓ diff_size.txt has '≠' in size diff column")

        # 3. newer_left.txt -> dt_diff колонка (індекс 5) = "▲ Новіший" зліва, "▼ Старший" справа
        for k, v_l in rows_by_name_l.items():
            if "newer_left.txt" in k:
                assert "Новіший" in v_l[5], f"Expected 'Новіший' on left, got {v_l[5]}"
                # Знаходимо відповідний рядок на правій панелі
                v_r = None
                for kr, row_r in rows_by_name_r.items():
                    if "newer_left.txt" in kr:
                        v_r = row_r
                        break
                assert v_r is not None
                assert "Старший" in v_r[5], f"Expected 'Старший' on right, got {v_r[5]}"
                print("✓ newer_left.txt has '▲ Новіший' on left and '▼ Старший' on right")

        # 4. left_only.txt -> справа має бути "(відсутній)"
        for k, v in rows_by_name_l.items():
            if "left_only.txt" in k:
                # Відповідний рядок в tree_right для цього iid
                iid = [i for i in children_l if dialog.tree_left.item(i, "values")[0] == k][0]
                vr = dialog.tree_right.item(iid, "values")
                assert vr[0] == "(відсутній)"
                print("✓ left_only.txt has '(відсутній)' placeholder on right panel")

        dialog.destroy()

    root.destroy()
    print("ALL DUAL PANEL TESTS PASSED!")

if __name__ == "__main__":
    test_dual_panel()
