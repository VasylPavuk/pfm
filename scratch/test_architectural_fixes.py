import os
import sys
import unittest
import tempfile
import shutil
import threading
from pathlib import Path
from unittest.mock import MagicMock

# Підключаємо корінь проекту
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from services.fs_service import format_display_path, matches_pattern_mask, format_size
from services.search_service import SearchService, SearchResult
from services.disk_analyzer_service import DiskAnalyzerService, DirNode, _clear_dir_tree
from ui.main_window import MainWindow


class TestArchitecturalFixes(unittest.TestCase):
    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp(prefix="pfm_arch_test_"))

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_format_display_path(self):
        short_path = "C:\\short\\path.txt"
        self.assertEqual(format_display_path(short_path, max_len=50), short_path)

        long_path = "C:\\very\\long\\path\\to\\some\\deeply\\nested\\directory\\structure\\and\\finally\\the\\file.txt"
        formatted = format_display_path(long_path, max_len=30)
        self.assertLessEqual(len(formatted), 31)
        self.assertIn("...", formatted)
        self.assertTrue(formatted.startswith("C:\\very"))
        self.assertTrue(formatted.endswith("file.txt"))

    def test_matches_pattern_mask(self):
        # 1. Загальні маски
        self.assertTrue(matches_pattern_mask("test.py", "*.*"))
        self.assertTrue(matches_pattern_mask("test.py", "*"))
        self.assertTrue(matches_pattern_mask("Makefile", "*.*"))
        self.assertTrue(matches_pattern_mask(".gitignore", "*.*"))

        # 2. Маска без розширення *.
        self.assertTrue(matches_pattern_mask("Makefile", "*."))
        self.assertTrue(matches_pattern_mask("README", "*."))
        self.assertFalse(matches_pattern_mask("README.md", "*."))

        # 3. Кілька масок через ; або , або пробіл
        multi_mask = "*.py; *.txt, *.md"
        self.assertTrue(matches_pattern_mask("main.py", multi_mask))
        self.assertTrue(matches_pattern_mask("notes.txt", multi_mask))
        self.assertTrue(matches_pattern_mask("README.md", multi_mask))
        self.assertFalse(matches_pattern_mask("image.png", multi_mask))

        # 4. Префіксна маска name.*
        self.assertTrue(matches_pattern_mask("config.json", "config.*"))
        self.assertTrue(matches_pattern_mask("config.yaml", "config.*"))
        self.assertTrue(matches_pattern_mask("config", "config.*"))
        self.assertFalse(matches_pattern_mask("other.json", "config.*"))

    def test_search_service_standalone(self):
        # Створюємо тестову файлову структуру
        sub_dir = self.temp_dir / "subdir"
        sub_dir.mkdir()
        f1 = self.temp_dir / "hello.txt"
        f1.write_text("Hello world! PFM search test.", encoding="utf-8")
        f2 = sub_dir / "code.py"
        f2.write_text("def hello():\n    return 'Hello from python!'\n", encoding="utf-8")
        f3 = self.temp_dir / "binary.bin"
        f3.write_bytes(b"\x00\x01\x02\x03\x00Hello\x00")

        # 1. Пошук за маскою *.py
        res_py = SearchService.search(self.temp_dir, mask="*.py", recursive=True)
        self.assertEqual(len(res_py), 1)
        self.assertEqual(res_py[0].filename, "code.py")

        # 2. Пошук за текстом 'Hello'
        res_text = SearchService.search(
            self.temp_dir,
            mask="*.*",
            search_text="Hello",
            recursive=True,
            case_sensitive=True
        )
        found_names = [r.filename for r in res_text]
        self.assertIn("hello.txt", found_names)
        self.assertIn("code.py", found_names)
        # Бінарний файл повинен бути відсіяний
        self.assertNotIn("binary.bin", found_names)

        # 3. Пошук за RegEx
        res_regex = SearchService.search(
            self.temp_dir,
            mask="*.*",
            search_text=r"def\s+\w+\(\):",
            use_regex=True,
            recursive=True
        )
        self.assertEqual(len(res_regex), 1)
        self.assertEqual(res_regex[0].filename, "code.py")

    def test_disk_analyzer_service_standalone(self):
        # Створюємо тестову файлову структуру
        sub1 = self.temp_dir / "folder1"
        sub1.mkdir()
        (sub1 / "large.bin").write_bytes(b"A" * 5000)
        (sub1 / "small.txt").write_bytes(b"B" * 100)
        (self.temp_dir / ".env").write_bytes(b"SECRET=123")

        result = DiskAnalyzerService.analyze(self.temp_dir)
        self.assertIsNotNone(result)
        self.assertEqual(result.files_count, 3)
        self.assertEqual(result.dirs_count, 1)
        self.assertGreaterEqual(result.total_size, 5100)

        # Перевірка ТОП-50: перший елемент повинен бути large.bin
        top_names = [name for sz, name, p in result.top_files]
        self.assertEqual(top_names[0], "large.bin")

        # Перевірка статистики розширень: .env класифікується як <без розширення>
        self.assertIn("<без розширення>", result.ext_stats)
        self.assertIn(".bin", result.ext_stats)
        self.assertIn(".txt", result.ext_stats)

    def test_main_window_should_ignore_event(self):
        # Mock Tk root and widgets
        mock_root = MagicMock()
        mock_toplevel_dialog = MagicMock()

        # Екземпляр-заглушка для MainWindow
        mw = MainWindow.__new__(MainWindow)
        mw.root = mock_root

        # 1. Подія з дочірнього діалогового вікна (Toplevel != MainWindow.root)
        event_from_dialog = MagicMock()
        event_from_dialog.widget.winfo_toplevel.return_value = mock_toplevel_dialog
        self.assertTrue(mw._should_ignore_event(event_from_dialog, allow_in_editor=True))
        self.assertTrue(mw._should_ignore_event(event_from_dialog, allow_in_editor=False))

        # 2. Подія з MainWindow у звичайному віджеті (Treeview, Frame)
        import tkinter as tk
        normal_widget = MagicMock(spec=tk.Frame)
        normal_widget.winfo_toplevel.return_value = mock_root
        event_normal = MagicMock()
        event_normal.widget = normal_widget
        self.assertFalse(mw._should_ignore_event(event_normal, allow_in_editor=False))

        # 3. Подія з текстового поля вводу в MainWindow (Entry)
        entry_widget = MagicMock(spec=tk.Entry)
        entry_widget.winfo_toplevel.return_value = mock_root
        event_entry = MagicMock()
        event_entry.widget = entry_widget
        # Якщо allow_in_editor=False — подія повинна ігноруватися
        self.assertTrue(mw._should_ignore_event(event_entry, allow_in_editor=False))
        # Якщо allow_in_editor=True — подія дозволена
        self.assertFalse(mw._should_ignore_event(event_entry, allow_in_editor=True))


if __name__ == "__main__":
    unittest.main()

