import os
import sys
import tempfile
import unittest
from pathlib import Path
import tkinter as tk
from unittest.mock import patch, MagicMock

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import ConfigManager
from ui.themes import ThemeManager
from ui.file_panel import FilePanel
from core.models import FileItem


class TestShiftEnterExplorer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()
        cls.theme = ThemeManager().get_available_themes()["classic_blue"]
        cls.config_mgr = ConfigManager()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.root.destroy()
        except Exception:
            pass

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root_path = Path(self.temp_dir.name)

        # Create test subfolder and files
        self.subfolder = self.root_path / "my_subfolder"
        self.subfolder.mkdir()
        self.test_file = self.root_path / "test_file.txt"
        self.test_file.write_text("content", encoding="utf-8")

        self.panel = FilePanel(
            self.root,
            "left",
            self.subfolder,
            self.theme,
            self.config_mgr,
            on_focus_callback=lambda p: None
        )
        self.root.update()

    def tearDown(self):
        try:
            self.panel.destroy()
        except Exception:
            pass
        try:
            self.temp_dir.cleanup()
        except Exception:
            pass

    def test_open_in_explorer_on_up_dir(self):
        """Перевірка відкриття батьківської папки у Explorer на елементі [..]."""
        # Find index of ".."
        up_idx = None
        for i, it in enumerate(self.panel.items):
            if it.is_up_dir:
                up_idx = i
                break

        self.assertIsNotNone(up_idx, "Expected '..' item in panel items")
        self.panel.tree.selection_set(str(up_idx))
        self.panel.tree.focus(str(up_idx))

        with patch("os.startfile") as mock_startfile:
            self.panel.open_in_explorer()
            self.assertEqual(mock_startfile.call_count, 1)
            opened_path = Path(mock_startfile.call_args[0][0])
            self.assertEqual(opened_path, self.root_path, "Expected parent folder to be opened in Explorer")

    def test_open_in_explorer_on_subfolder(self):
        """Перевірка відкриття підпапки у Explorer."""
        # Navigate to root_path to see my_subfolder in list
        self.panel.navigate_to(self.root_path)
        self.root.update()

        sub_idx = None
        for i, it in enumerate(self.panel.items):
            if it.name == "my_subfolder":
                sub_idx = i
                break

        self.assertIsNotNone(sub_idx, "Expected 'my_subfolder' item in panel items")
        self.panel.tree.selection_set(str(sub_idx))
        self.panel.tree.focus(str(sub_idx))

        with patch("os.startfile") as mock_startfile:
            self.panel.open_in_explorer()
            self.assertEqual(mock_startfile.call_count, 1)
            opened_path = Path(mock_startfile.call_args[0][0])
            self.assertEqual(opened_path, self.subfolder, "Expected subfolder to be opened in Explorer")

    def test_shift_enter_event_calls_open_in_explorer(self):
        """Перевірка спрацювання методу open_in_explorer при Shift+Enter."""
        with patch.object(self.panel, "open_in_explorer") as mock_explorer:
            # 1. Direct call to _on_shift_enter
            self.panel._on_shift_enter()
            self.assertEqual(mock_explorer.call_count, 1)

            # 2. Call to _on_enter with Shift state modifier (state=1)
            event_shift = MagicMock()
            event_shift.state = 1
            self.panel._on_enter(event_shift)
            self.assertEqual(mock_explorer.call_count, 2)

            # 3. Call to _on_enter without Shift (regular Enter) -> should NOT call open_in_explorer
            event_no_shift = MagicMock()
            event_no_shift.state = 0
            with patch.object(self.panel, "open_selected") as mock_open:
                self.panel._on_enter(event_no_shift)
                self.assertEqual(mock_explorer.call_count, 2)
                self.assertEqual(mock_open.call_count, 1)


if __name__ == "__main__":
    unittest.main()

