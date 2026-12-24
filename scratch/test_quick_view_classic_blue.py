import sys
import json
import unittest
import tkinter as tk
import tempfile
import shutil
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui.quick_view_panel import QuickViewPanel
from core.models import FileItem
from core import ui_dispatch


class TestQuickViewClassicBlue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()
        ui_dispatch.install(cls.root, interval_ms=10)
        cls.test_dir = Path(tempfile.mkdtemp(prefix="pfm_test_cb_"))

        with open(Path(__file__).resolve().parent.parent / "themes" / "classic_blue.json", encoding="utf-8") as f:
            cls.classic_blue_theme = json.load(f)

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()
        shutil.rmtree(cls.test_dir, ignore_errors=True)

    def test_folder_view_classic_blue_colors(self):
        sub_dir = self.test_dir / "sample_folder"
        sub_dir.mkdir(exist_ok=True)
        (sub_dir / "f1.txt").write_text("file 1", encoding="utf-8")

        item = FileItem(
            name="sample_folder",
            path=sub_dir,
            is_dir=True,
            size=0,
            modified=sub_dir.stat().st_mtime
        )

        qv = QuickViewPanel(self.root, theme=self.classic_blue_theme)
        qv._execute_preview(item, self.test_dir)
        self.root.update_idletasks()

        # Check label foreground colors
        for lbl in qv._folder_title_labels:
            fg = lbl.cget("fg")
            # Should NOT be black (#000000)
            self.assertNotEqual(fg.upper(), "#000000", f"Label {lbl.cget('text')} has black text on blue background!")
            self.assertEqual(fg.upper(), "#FFFFFF")

        for lbl in qv._folder_value_labels:
            fg = lbl.cget("fg")
            self.assertNotEqual(fg.upper(), "#000000")
            # In classic blue, marked_fg is #FFFF00
            self.assertEqual(fg.upper(), "#FFFF00")

        # Check status fg
        status_fg = qv.lbl_folder_status.cget("fg")
        self.assertNotEqual(status_fg.upper(), "#000000")
        self.assertEqual(status_fg.upper(), "#00FFFF")

        # Wait for scan thread
        if qv._scan_thread:
            qv._scan_thread.join(timeout=2.0)
        import time
        for _ in range(5):
            time.sleep(0.02)
            self.root.update()

        qv.stop()
        qv.destroy()


if __name__ == "__main__":
    unittest.main()

