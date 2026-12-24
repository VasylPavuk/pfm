import sys
import tempfile
from pathlib import Path
import tkinter as tk
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui.themes import THEMES
from core import ui_dispatch
from ui.dialogs.disk_analyzer_dialog import DiskAnalyzerDialog, make_percent_bar, format_display_path

def test_disk_analyzer():
    root = tk.Tk()
    root.withdraw()
    ui_dispatch.install(root)

    # 1. Тест текстового прогрес-бару та форматування шляху
    bar = make_percent_bar(50.0)
    assert "50.0%" in bar
    assert "█" in bar
    assert "░" in bar
    print("✓ make_percent_bar works correctly:", bar)

    short_p = format_display_path("C:\\short\\path")
    assert short_p == "C:\\short\\path"
    long_p = format_display_path("C:\\" + "a" * 120 + "\\nested\\file.txt", max_len=40)
    assert "..." in long_p and len(long_p) <= 40
    print("✓ format_display_path works correctly:", long_p)

    with tempfile.TemporaryDirectory() as tmp_dir:
        base_dir = Path(tmp_dir)

        # Створимо тестову структуру папок та файлів:
        # base_dir
        #  ├── big_video.mp4 (5 MB)
        #  ├── archive.zip (2 MB)
        #  ├── doc.pdf (1 MB)
        #  └── subfolder
        #       ├── script.py (500 KB)
        #       └── nested
        #            └── data.log (1.5 MB)

        (base_dir / "big_video.mp4").write_bytes(b"0" * (5 * 1024 * 1024))
        (base_dir / "archive.zip").write_bytes(b"0" * (2 * 1024 * 1024))
        (base_dir / "doc.pdf").write_bytes(b"0" * (1 * 1024 * 1024))

        sub = base_dir / "subfolder"
        sub.mkdir()
        (sub / "script.py").write_bytes(b"0" * (500 * 1024))

        nested = sub / "nested"
        nested.mkdir()
        (nested / "data.log").write_bytes(b"0" * (1500 * 1024))

        mock_go_to = MagicMock()
        dlg = DiskAnalyzerDialog(root, base_dir, THEMES["modern_dark"], on_go_to_file=mock_go_to)

        # Чекаємо завершення фонового сканування
        import time
        for _ in range(50):
            root.update()
            if not dlg.is_scanning and dlg.root_node is not None:
                break
            time.sleep(0.05)

        assert not dlg.is_scanning, "Scanning did not finish in time"
        assert dlg.root_node is not None, "Root node was not created"
        print("✓ Scan finished successfully, total bytes:", dlg.total_size)

        # Загальний розмір має бути ~10 MB
        expected_bytes = (5*1024*1024) + (2*1024*1024) + (1*1024*1024) + (500*1024) + (1500*1024)
        assert dlg.total_size == expected_bytes, f"Expected {expected_bytes}, got {dlg.total_size}"
        assert dlg.total_files == 5, f"Expected 5 files, got {dlg.total_files}"
        assert dlg.total_dirs == 2, f"Expected 2 dirs, got {dlg.total_dirs}"
        assert str(base_dir) in dlg.lbl_current_path.cget("text")
        assert "Файлів: 5" in dlg.lbl_live_stats.cget("text")
        assert "Папок: 2" in dlg.lbl_live_stats.cget("text")
        print("✓ Live path and stats labels verified:", dlg.lbl_current_path.cget("text"), dlg.lbl_live_stats.cget("text"))

        # 2. Перевірка Вкладки 1 (Дерево папок)
        tree_children = dlg.tree_view.get_children()
        assert len(tree_children) >= 1, "Root node not inserted into tree_view"
        root_iid = tree_children[0]
        root_vals = dlg.tree_view.item(root_iid, "values")
        print("✓ Tree root values:", root_vals)

        # 3. Перевірка Вкладки 2 (ТОП файлів)
        top_children = dlg.top_tree.get_children()
        assert len(top_children) == 5, f"Expected 5 top files, got {len(top_children)}"
        # Перший файл має бути big_video.mp4
        first_file_vals = dlg.top_tree.item(top_children[0], "values")
        assert "big_video.mp4" in first_file_vals[1]
        assert str(first_file_vals[0]) == "1"  # ранг 1
        print("✓ Top file #1 is correctly big_video.mp4:", first_file_vals)

        # 4. Перевірка Вкладки 3 (Розподіл розширень)
        ext_children = dlg.ext_tree.get_children()
        assert len(ext_children) == 5, f"Expected 5 extensions, got {len(ext_children)}"
        # Знайдемо .mp4 та перевіримо категорію
        mp4_row = None
        for iid in ext_children:
            vals = dlg.ext_tree.item(iid, "values")
            if vals[0] == ".mp4":
                mp4_row = vals
                break
        assert mp4_row is not None
        assert mp4_row[1] == "Відео", f"Expected category 'Відео', got {mp4_row[1]}"
        print("✓ Extension analytics correctly categorized .mp4 as 'Відео'")

        # 5. Тест вибору елемента та переходу
        dlg.notebook.select(dlg.tab_top)
        dlg.top_tree.selection_set(top_children[0])
        target = dlg._get_selected_target()
        assert target is not None
        assert target.name == "big_video.mp4"
        print("✓ Selection resolution works:", target)

        dlg.destroy()

    root.destroy()
    print("ALL DISK ANALYZER TESTS PASSED!")

if __name__ == "__main__":
    test_disk_analyzer()
