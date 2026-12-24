import sys
import tempfile
from pathlib import Path
import tkinter as tk
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui.themes import THEMES
from ui.dialogs.search_dialog import SearchDialog

def test_regex_search():
    root = tk.Tk()
    root.withdraw()

    with tempfile.TemporaryDirectory() as tmp_dir:
        dir_path = Path(tmp_dir)

        # Створимо декілька тестових файлів
        file1 = dir_path / "test1.txt"
        file1.write_text("apple 123 banana 456\ncherry 789 orange\n", encoding="utf-8")

        file2 = dir_path / "test2.log"
        file2.write_text("No numbers here, just text.\nAnother line without digits.\n", encoding="utf-8")

        file3 = dir_path / "test3.py"
        file3.write_text("def foo_10():\n    return 20 + 30 + 40\n", encoding="utf-8")

        dlg = SearchDialog(root, dir_path, THEMES["modern_dark"])

        # 1. Тест звичайного пошуку підрядка
        matches_plain = dlg._count_file_matches(file1, "banana", case_sensitive=False, use_regex=False)
        assert matches_plain == 1, f"Expected 1, got {matches_plain}"
        print("[OK] Plain text count works: 1 match")

        # 2. Тест RegEx пошуку цифр r'\d+'
        import re
        pat = re.compile(r"\d+")
        matches_regex_f1 = dlg._count_file_matches(file1, r"\d+", case_sensitive=False, use_regex=True, pattern=pat)
        # file1 має '123', '456', '789' -> 3 збіги
        assert matches_regex_f1 == 3, f"Expected 3 regex matches in file1, got {matches_regex_f1}"
        print("[OK] RegEx count works for file1: 3 matches ('123', '456', '789')")

        matches_regex_f2 = dlg._count_file_matches(file2, r"\d+", case_sensitive=False, use_regex=True, pattern=pat)
        assert matches_regex_f2 == 0, f"Expected 0 regex matches in file2, got {matches_regex_f2}"
        print("[OK] RegEx count works for file2: 0 matches")

        matches_regex_f3 = dlg._count_file_matches(file3, r"\d+", case_sensitive=False, use_regex=True, pattern=pat)
        # file3 має '10', '20', '30', '40' -> 4 збіги
        assert matches_regex_f3 == 4, f"Expected 4 regex matches in file3, got {matches_regex_f3}"
        print("[OK] RegEx count works for file3: 4 matches ('10', '20', '30', '40')")

        # 3. Тест валідації синтаксису регулярного виразу
        from tkinter import messagebox
        messagebox.showerror = MagicMock()

        dlg.entry_mask.delete(0, tk.END)
        dlg.entry_mask.insert(0, "*.*")
        dlg.entry_text.delete(0, tk.END)
        dlg.entry_text.insert(0, "[invalid regex(")
        dlg.var_regex.set(True)

        dlg._start_search()
        messagebox.showerror.assert_called_once()
        print("[OK] Invalid RegEx syntax correctly triggers error dialog without crash")

        dlg.destroy()

    root.destroy()
    print("ALL REGEX SEARCH TESTS PASSED!")

if __name__ == "__main__":
    test_regex_search()
