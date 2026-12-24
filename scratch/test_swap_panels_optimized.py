import os
import sys
import unittest
import tempfile
import shutil
from pathlib import Path
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import tkinter as tk
from config import ConfigManager
from ui.themes import ThemeManager
from core.models import FileItem
from services.fs_service import FileSystemService
from ui.file_panel import FilePanel
from ui.main_window import MainWindow


class TestSwapPanelsOptimized(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.root.destroy()
        except Exception:
            pass

    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp(prefix="pfm_swap_test_"))
        self.left_dir = self.temp_dir / "left_dir"
        self.right_dir = self.temp_dir / "right_dir"
        self.left_dir.mkdir()
        self.right_dir.mkdir()

        (self.left_dir / "file_left.txt").write_text("left")
        (self.right_dir / "file_right.txt").write_text("right")

        self.cfg_file = self.temp_dir / "config.json"
        self.config_mgr = ConfigManager(self.cfg_file)

        theme = ThemeManager().current

        self.left_panel = FilePanel(
            self.root,
            panel_id="left",
            initial_path=self.left_dir,
            theme=theme,
            config_mgr=self.config_mgr,
            on_focus_callback=lambda p: None
        )
        self.right_panel = FilePanel(
            self.root,
            panel_id="right",
            initial_path=self.right_dir,
            theme=theme,
            config_mgr=self.config_mgr,
            on_focus_callback=lambda p: None
        )

        self.mw = MainWindow.__new__(MainWindow)
        self.mw.root = self.root
        self.mw.left_panel = self.left_panel
        self.mw.right_panel = self.right_panel
        self.mw.active_panel = self.left_panel
        self.mw.config_mgr = self.config_mgr

    def tearDown(self):
        try:
            self.config_mgr._dirty = False
            self.left_panel.destroy()
            self.right_panel.destroy()
        except Exception:
            pass
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_swap_panels_does_not_call_list_directory(self):
        # На початку обидві панелі завантажили свої папки
        self.assertEqual(self.left_panel.current_path, self.left_dir)
        self.assertEqual(self.right_panel.current_path, self.right_dir)

        # Налаштовуємо специфічний стан для кожної панелі
        self.left_panel.sort_col = "size"
        self.left_panel.sort_reverse = True
        self.left_panel.marked_paths = {self.left_dir / "file_left.txt"}

        self.right_panel.sort_col = "date"
        self.right_panel.sort_reverse = False
        self.right_panel.marked_paths = {self.right_dir / "file_right.txt"}

        # Патчимо FileSystemService.list_directory, щоб відстежити звернення до диска
        with patch.object(FileSystemService, "list_directory", wraps=FileSystemService.list_directory) as mock_list_dir:
            res = self.mw.action_swap_panels()
            self.assertEqual(res, "break")

            # ГОЛОВНА ПЕРЕВІРКА: list_directory НЕ викликався жодного разу!
            self.assertEqual(mock_list_dir.call_count, 0, "list_directory should NOT be called during panel swap!")

        # Перевіряємо, що ліва панель отримала стан правої
        self.assertEqual(self.left_panel.current_path, self.right_dir)
        self.assertEqual(self.left_panel.sort_col, "date")
        self.assertEqual(self.left_panel.sort_reverse, False)
        self.assertIn(self.right_dir / "file_right.txt", self.left_panel.marked_paths)

        # Перевіряємо, що права панель отримала стан лівої
        self.assertEqual(self.right_panel.current_path, self.left_dir)
        self.assertEqual(self.right_panel.sort_col, "size")
        self.assertEqual(self.right_panel.sort_reverse, True)
        self.assertIn(self.left_dir / "file_left.txt", self.right_panel.marked_paths)

        # Обмінюємо ще раз — повертається в початковий стан (знову без звернень до диска)
        with patch.object(FileSystemService, "list_directory", wraps=FileSystemService.list_directory) as mock_list_dir2:
            self.mw.action_swap_panels()
            self.assertEqual(mock_list_dir2.call_count, 0)

        self.assertEqual(self.left_panel.current_path, self.left_dir)
        self.assertEqual(self.right_panel.current_path, self.right_dir)


if __name__ == "__main__":
    unittest.main()
