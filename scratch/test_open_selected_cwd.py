import sys
import unittest
import tkinter as tk
import tempfile
import shutil
from pathlib import Path
from unittest.mock import patch, MagicMock

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui.themes import DEFAULT_THEME_FALLBACK
from ui.file_panel import FilePanel
from ui.main_window import MainWindow
from core.models import FileItem
from config import ConfigManager


class TestOpenSelectedCwd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()
        cls.test_dir = Path(tempfile.mkdtemp(prefix="pfm_test_cwd_"))

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()
        shutil.rmtree(cls.test_dir, ignore_errors=True)

    def test_open_selected_uses_parent_dir_as_cwd(self):
        sub_dir = self.test_dir / "target_folder"
        sub_dir.mkdir(exist_ok=True)
        file_path = sub_dir / "document.docx"
        file_path.write_text("dummy", encoding="utf-8")

        panel = FilePanel(
            self.root,
            panel_id="left",
            initial_path=sub_dir,
            theme=DEFAULT_THEME_FALLBACK,
            config_mgr=ConfigManager(),
            on_focus_callback=lambda p: None
        )
        self.root.update_idletasks()

        mock_item = FileItem(
            name="document.docx",
            path=file_path,
            is_dir=False,
            size=file_path.stat().st_size,
            modified=file_path.stat().st_mtime
        )

        with patch.object(panel, "get_selected_item", return_value=mock_item):
            if sys.platform == "win32":
                with patch("os.startfile") as mock_startfile:
                    panel.open_selected()
                    mock_startfile.assert_called_once_with(str(file_path), cwd=str(sub_dir))
            else:
                with patch("subprocess.Popen") as mock_popen:
                    panel.open_selected()
                    mock_popen.assert_called_once()
                    self.assertEqual(mock_popen.call_args[1].get("cwd"), str(sub_dir))

        panel.destroy()

    def test_open_file_in_editor_uses_parent_dir_as_cwd(self):
        sub_dir = self.test_dir / "code_folder"
        sub_dir.mkdir(exist_ok=True)
        file_path = sub_dir / "script.py"
        file_path.write_text("print('test')", encoding="utf-8")

        app = MainWindow(self.root)
        app.config_mgr.set("editor", r"C:\fake\editor.exe")

        with patch("subprocess.Popen") as mock_popen:
            app._open_file_in_editor(file_path)
            mock_popen.assert_called_once_with([r"C:\fake\editor.exe", str(file_path)], cwd=str(sub_dir))


if __name__ == "__main__":
    unittest.main()
