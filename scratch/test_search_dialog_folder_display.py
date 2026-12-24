"""
Тест відображення поточної папки у діалозі пошуку SearchDialog.
"""
import sys
import tempfile
import time
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui.themes import ThemeManager
from ui.dialogs.search_dialog import SearchDialog, format_display_path
from core import ui_dispatch

def test_search_dialog_folder_display():
    root = tk.Tk()
    root.withdraw()
    theme = ThemeManager("classic_blue").current

    # 1. Тест форматування шляху format_display_path
    short_p = "C:\\Projects\\app"
    assert format_display_path(short_p, max_len=50) == short_p
    long_p = "C:\\" + "a" * 60 + "\\b" * 60 + "\\folder"
    formatted = format_display_path(long_p, max_len=50)
    assert len(formatted) <= 50
    assert "..." in formatted
    print("[OK] format_display_path works correctly")

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        sub1 = tmp_path / "sub1" / "nested"
        sub2 = tmp_path / "sub2"
        sub1.mkdir(parents=True, exist_ok=True)
        sub2.mkdir(parents=True, exist_ok=True)

        (sub1 / "target_file.txt").write_text("hello test", encoding="utf-8")
        (sub2 / "other_file.txt").write_text("another file", encoding="utf-8")

        dlg = SearchDialog(root, tmp_path, theme)

        # 2. Початковий стан: папка відображається у lbl_current_folder
        assert dlg.lbl_current_folder.cget("text") == format_display_path(str(tmp_path))
        print("[OK] Initial folder display matches start path")

        # 3. Зміна поля введення оновлює відображення
        new_path = str(sub1)
        dlg.entry_dir.delete(0, tk.END)
        dlg.entry_dir.insert(0, new_path)
        dlg._on_dir_entry_changed()
        assert dlg.lbl_current_folder.cget("text") == format_display_path(new_path)
        print("[OK] Changing entry_dir updates folder display")

        # 4. Запуск пошуку
        dlg.entry_dir.delete(0, tk.END)
        dlg.entry_dir.insert(0, str(tmp_path))
        dlg.entry_mask.delete(0, tk.END)
        dlg.entry_mask.insert(0, "*.txt")
        dlg._start_search()

        # Чекаємо завершення пошуку в фоновому потоці
        timeout = 5.0
        start_t = time.time()
        while dlg.is_searching and (time.time() - start_t < timeout):
            while not ui_dispatch._queue.empty():
                ui_dispatch._queue.get_nowait()()
            root.update()
            time.sleep(0.02)

        while not ui_dispatch._queue.empty():
            ui_dispatch._queue.get_nowait()()
        root.update()
        assert not dlg.is_searching, "Search must be completed"
        assert len(dlg.found_items) == 2, f"Expected 2 files found, got {len(dlg.found_items)}"
        assert "Пошук завершено" in dlg.lbl_current_folder.cget("text")
        assert "Всього знайдено: 2 файлів" in dlg.lbl_bottom_stats.cget("text")
        print("[OK] Search execution and completion updates folder and stats correctly")

        dlg.destroy()

    root.destroy()
    print("ALL SEARCH DIALOG FOLDER DISPLAY TESTS PASSED!")

if __name__ == "__main__":
    test_search_dialog_folder_display()
