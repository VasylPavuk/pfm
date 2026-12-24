import os
import sys
import unittest
import tempfile
import shutil
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import tkinter as tk
from config import ConfigManager
from services.fs_service import FileSystemService
from ui.themes import ThemeManager, THEMES
from ui.file_panel import FilePanel
from ui.function_bar import FunctionBar
from ui.office_toolbar import OfficeToolbar


class TestThemeUpdateInPlace(unittest.TestCase):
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
        self.temp_dir = Path(tempfile.mkdtemp(prefix="pfm_theme_test_"))
        self.sample_file = self.temp_dir / "sample.txt"
        self.sample_file.write_text("content")

        self.theme_mgr = ThemeManager()
        self.theme1 = self.theme_mgr.get_available_themes()["classic_blue"]
        self.theme2 = self.theme_mgr.get_available_themes()["modern_dark"]

        self.config_mgr = ConfigManager(self.temp_dir / "config.json")

    def tearDown(self):
        self.config_mgr._dirty = False
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_file_panel_update_theme_preserves_cursor_and_no_disk_scan(self):
        panel = FilePanel(
            self.root,
            panel_id="left",
            initial_path=self.temp_dir,
            theme=self.theme1,
            config_mgr=self.config_mgr,
            on_focus_callback=lambda p: None
        )
        try:
            # Виділяємо sample.txt
            panel._select_item_by_name("sample.txt")
            sel_before = panel.get_selected_item()
            self.assertIsNotNone(sel_before)
            self.assertEqual(sel_before.name, "sample.txt")

            # Змінюємо тему
            with patch.object(FileSystemService, "list_directory", wraps=FileSystemService.list_directory) as mock_list_dir:
                panel.update_theme(self.theme2)
                # Переконуємось, що list_directory НЕ викликався
                self.assertEqual(mock_list_dir.call_count, 0)

            # Переконуємось, що виділений елемент зберігся
            sel_after = panel.get_selected_item()
            self.assertIsNotNone(sel_after)
            self.assertEqual(sel_after.name, "sample.txt")
            self.assertEqual(panel.theme["name"], self.theme2["name"])
        finally:
            panel.destroy()

    def test_function_bar_update_theme_does_not_destroy_children(self):
        actions = {f"F{i}": lambda: None for i in range(1, 13)}
        fbar = FunctionBar(self.root, theme=self.theme1, actions=actions)
        try:
            children_before = list(fbar.winfo_children())
            self.assertGreater(len(children_before), 0)

            fbar.update_theme(self.theme2)

            children_after = list(fbar.winfo_children())
            # Віджети не перестворювались, а оновились на місці
            self.assertEqual(children_before, children_after)
        finally:
            fbar.destroy()

    def test_office_toolbar_update_theme_does_not_destroy_children(self):
        actions = {"F3": lambda: None, "F4": lambda: None}
        toolbar = OfficeToolbar(
            self.root,
            theme=self.theme1,
            actions=actions,
            theme_changer=lambda k: None,
            theme_mgr=self.theme_mgr
        )
        try:
            children_before = list(toolbar.winfo_children())
            self.assertGreater(len(children_before), 0)

            toolbar.update_theme(self.theme2)

            children_after = list(toolbar.winfo_children())
            # Віджети в тулбарі оновилися на місці без знищення notebook чи вкладок
            self.assertEqual(children_before, children_after)
        finally:
            toolbar.destroy()


if __name__ == "__main__":
    unittest.main()
