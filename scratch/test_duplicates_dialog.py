import sys
import tempfile
import tkinter as tk
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from services.duplicate_finder_service import DuplicateFinderService
from ui.themes import ThemeManager
from ui.dialogs.duplicates_dialog import DuplicatesDialog
from ui.dialogs.tools_dialog import ToolsDialog
from core import ui_dispatch

def test_duplicates_dialog():
    root = tk.Tk()
    root.withdraw()
    ui_dispatch.install(root)

    theme_mgr = ThemeManager("classic_blue")
    theme = theme_mgr.current

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)

        dir_1 = tmp_path / "panel1"
        dir_2 = tmp_path / "panel2"
        dir_1.mkdir()
        dir_2.mkdir()

        # Файли однакового вмісту (дублікати)
        dup_bytes = b"DUPLICATE DATA 12345" * 100
        f1 = dir_1 / "file1.dat"
        f2 = dir_2 / "file1_copy.dat"
        f1.write_bytes(dup_bytes)
        f2.write_bytes(dup_bytes)

        # 1. Створення діалогу
        dlg = DuplicatesDialog(root, dir_1, dir_2, theme)
        root.update()

        assert dlg.winfo_exists()
        print("✓ DuplicatesDialog initialized successfully")

        # Налаштовуємо каталоги пошуку в Entry
        dlg.entry_dirs.delete(0, tk.END)
        dlg.entry_dirs.insert(0, f"{dir_1}; {dir_2}")

        # Виконуємо пошук синхронно (викликаємо _worker_search напряму)
        dlg.is_running = True
        dlg._worker_search(
            search_dirs=[dir_1, dir_2],
            mask="*.*",
            min_bytes=1,
            match_criteria="content",
            inc_sub=True,
            skip_hid=True
        )

        # Прокачуємо чергу ui_dispatch
        while not ui_dispatch._queue.empty():
            ui_dispatch._queue.get_nowait()()
        root.update()

        assert len(dlg.groups) == 1
        grp = dlg.groups[0]
        assert len(grp.files) == 2
        print(f"✓ Search completed: found {len(dlg.groups)} group with {len(grp.files)} files")

        # Перевірка наповнення Treeview
        children = dlg.tree.get_children()
        # Повинен бути рядок групи + 2 рядки файлів = 3
        assert len(children) == 3
        print(f"✓ Treeview populated with {len(children)} rows (1 group + 2 files)")

        # 2. Тест розумного автовибору (Auto-Mark)
        # keep_oldest: найстаріший залишається unmarked (False), новіший стає marked (True)
        dlg._auto_mark("keep_oldest")
        root.update()
        marked_files = dlg._get_marked_files()
        assert len(marked_files) == 1
        print("✓ Auto-mark 'keep_oldest' marked exactly 1 duplicate copy")

        # keep_newest
        dlg._auto_mark("keep_newest")
        root.update()
        assert len(dlg._get_marked_files()) == 1
        print("✓ Auto-mark 'keep_newest' succeeded")

        # invert marks
        dlg._invert_marks()
        root.update()
        assert len(dlg._get_marked_files()) == 1

        # clear marks
        dlg._clear_marks()
        root.update()
        assert len(dlg._get_marked_files()) == 0
        print("✓ Clear marks succeeded (0 marked)")

        # 3. Ручне маркування через toggle_mark
        f_iid = "file_1_0"
        dlg._toggle_mark_for_iid(f_iid)
        root.update()
        assert len(dlg._get_marked_files()) == 1
        print("✓ Toggle mark manually succeeded")

        dlg.destroy()

        # 4. Тест запуску з ToolsDialog
        mock_mw = MagicMock()
        tools_dlg = ToolsDialog(root, mock_mw, theme)
        root.update()

        tools_dlg._trigger_hotkey("5")
        mock_mw.action_duplicates.assert_called_once()
        print("✓ ToolsDialog tile [5] successfully triggers action_duplicates")

    root.destroy()
    print("ALL DUPLICATES DIALOG TESTS PASSED!")

if __name__ == "__main__":
    test_duplicates_dialog()
