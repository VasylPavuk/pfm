import sys
import unittest
import tkinter as tk
import tempfile
import shutil
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import ConfigManager
from ui.themes import DEFAULT_THEME_FALLBACK
from ui.file_panel import FilePanel


class TestStartupMissingPath(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()
        cls.tmp_dir = Path(tempfile.mkdtemp(prefix="pfm_test_missing_"))

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def test_nonexistent_path_falls_back_to_c_root(self):
        missing = self.tmp_dir / "does_not_exist_12345"
        expected = Path("C:\\") if sys.platform == "win32" else Path("/")
        self.assertEqual(FilePanel.resolve_initial_path(missing), expected)

    def test_none_and_empty_path_fall_back_to_c_root(self):
        expected = Path("C:\\") if sys.platform == "win32" else Path("/")
        self.assertEqual(FilePanel.resolve_initial_path(None), expected)
        self.assertEqual(FilePanel.resolve_initial_path(""), expected)
        self.assertEqual(FilePanel.resolve_initial_path("   "), expected)

    def test_file_instead_of_dir_falls_back_to_c_root(self):
        f = self.tmp_dir / "not_a_dir.txt"
        f.write_text("hello", encoding="utf-8")
        expected = Path("C:\\") if sys.platform == "win32" else Path("/")
        self.assertEqual(FilePanel.resolve_initial_path(f), expected)

    def test_file_panel_initializes_with_missing_dir(self):
        cfg = ConfigManager(filepath=self.tmp_dir / "test_config.json")
        missing = Path("Z:\\nonexistent_drive_or_folder_xyz\\sub")
        expected = Path("C:\\") if sys.platform == "win32" else Path("/")

        panel = FilePanel(
            self.root,
            panel_id="left",
            initial_path=missing,
            theme=DEFAULT_THEME_FALLBACK,
            config_mgr=cfg,
            on_focus_callback=lambda p: None
        )
        self.root.update_idletasks()
        self.assertEqual(panel.current_path, expected)
        self.assertEqual(panel.terminal.current_path, expected)
        panel.destroy()


if __name__ == "__main__":
    unittest.main()
