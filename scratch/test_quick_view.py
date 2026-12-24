import sys
import unittest
import tkinter as tk
import tempfile
import shutil
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui.themes import DEFAULT_THEME_FALLBACK
from ui.quick_view_panel import QuickViewPanel, PIL_AVAILABLE
from core.models import FileItem
from core import ui_dispatch
from PIL import Image


class TestQuickView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()
        ui_dispatch.install(cls.root, interval_ms=10)
        cls.test_dir = Path(tempfile.mkdtemp(prefix="pfm_test_qv_"))

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()
        shutil.rmtree(cls.test_dir, ignore_errors=True)

    def test_text_preview(self):
        txt_file = self.test_dir / "sample.py"
        txt_file.write_text("print('Hello from QuickView')\n# Line 2\n", encoding="utf-8")

        item = FileItem(
            name="sample.py",
            path=txt_file,
            is_dir=False,
            size=txt_file.stat().st_size,
            modified=txt_file.stat().st_mtime
        )

        qv = QuickViewPanel(self.root, theme=DEFAULT_THEME_FALLBACK)
        qv.schedule_preview(item, self.test_dir)
        self.root.update_idletasks()

        # Check loading/debounce view
        self.assertEqual(qv._current_view, "loading")
        self.assertIn("sample.py", qv.lbl_loading_name.cget("text"))

        # Trigger execution directly (simulating 1-second timeout)
        qv._execute_preview(item, self.test_dir)
        self.root.update_idletasks()

        self.assertEqual(qv._current_view, "text")
        text_content = qv.text_area.get("1.0", "end").strip()
        self.assertIn("Hello from QuickView", text_content)
        self.assertIn("sample.py", qv.lbl_title.cget("text"))
        qv.stop()
        qv.destroy()

    def test_hex_preview_for_binary(self):
        bin_file = self.test_dir / "test.bin"
        bin_file.write_bytes(b"\x00\x01\x02\x03\x04\x05\xFF\xFE\xFD")

        item = FileItem(
            name="test.bin",
            path=bin_file,
            is_dir=False,
            size=bin_file.stat().st_size,
            modified=bin_file.stat().st_mtime
        )

        qv = QuickViewPanel(self.root, theme=DEFAULT_THEME_FALLBACK)
        qv._execute_preview(item, self.test_dir)
        self.root.update_idletasks()

        self.assertEqual(qv._current_view, "hex")
        hex_content = qv.hex_area.get("1.0", "end")
        self.assertIn("00000000", hex_content)
        self.assertIn("00 01 02 03 04 05 FF FE FD", hex_content)
        qv.stop()
        qv.destroy()

    def test_image_preview(self):
        if not PIL_AVAILABLE:
            self.skipTest("PIL not available")

        img_file = self.test_dir / "test_img.png"
        img = Image.new("RGB", (120, 80), color=(255, 0, 0))
        img.save(img_file, format="PNG")

        item = FileItem(
            name="test_img.png",
            path=img_file,
            is_dir=False,
            size=img_file.stat().st_size,
            modified=img_file.stat().st_mtime
        )

        qv = QuickViewPanel(self.root, theme=DEFAULT_THEME_FALLBACK)
        qv._execute_preview(item, self.test_dir)
        self.root.update_idletasks()

        self.assertEqual(qv._current_view, "image")
        self.assertIn("120", qv.lbl_subtitle.cget("text"))
        self.assertIn("80", qv.lbl_subtitle.cget("text"))
        self.assertIsNotNone(qv._photo_image)
        qv.stop()
        qv.destroy()

    def test_folder_preview(self):
        sub_dir = self.test_dir / "subfolder"
        sub_dir.mkdir(exist_ok=True)
        (sub_dir / "f1.txt").write_text("file 1", encoding="utf-8")
        (sub_dir / "f2.txt").write_text("file 2", encoding="utf-8")
        (sub_dir / "nested").mkdir(exist_ok=True)

        item = FileItem(
            name="subfolder",
            path=sub_dir,
            is_dir=True,
            size=0,
            modified=sub_dir.stat().st_mtime
        )

        qv = QuickViewPanel(self.root, theme=DEFAULT_THEME_FALLBACK)
        qv._execute_preview(item, self.test_dir)
        self.root.update_idletasks()

        self.assertEqual(qv._current_view, "folder")

        # Wait for scan thread to complete
        if qv._scan_thread:
            qv._scan_thread.join(timeout=2.0)
        import time
        for _ in range(10):
            time.sleep(0.02)
            self.root.update()

        self.assertEqual(qv.lbl_folder_dirs.cget("text"), "1")
        self.assertEqual(qv.lbl_folder_files.cget("text"), "2")
        qv.stop()
        qv.destroy()

    def test_file_panel_quickview_integration(self):
        from ui.file_panel import FilePanel
        from config import ConfigManager

        cfg = ConfigManager()
        panel = FilePanel(
            self.root,
            panel_id="right",
            initial_path=self.test_dir,
            theme=DEFAULT_THEME_FALLBACK,
            config_mgr=cfg,
            on_focus_callback=lambda p: None
        )
        self.root.update_idletasks()

        self.assertFalse(panel.is_quick_view_active)
        self.assertEqual(panel.notebook.index("current"), 0)

        closed = []
        tabbed_out = []

        # Show QuickView
        panel.show_quick_view(on_close=lambda: closed.append(True), on_tab_out=lambda: tabbed_out.append(True))
        self.root.update_idletasks()

        self.assertTrue(panel.is_quick_view_active)
        tabs = panel.notebook.tabs()
        self.assertIn(str(panel.quickview_panel), tabs)
        self.assertEqual(panel.notebook.select(), str(panel.quickview_panel))

        # Test Tab out handler from QuickView
        panel.quickview_panel._handle_tab_key()
        self.assertEqual(tabbed_out, [True])

        # Test close button
        panel.quickview_panel._on_close_clicked()
        self.assertEqual(closed, [True])

        # Hide QuickView
        panel.hide_quick_view()
        self.root.update_idletasks()
        self.assertFalse(panel.is_quick_view_active)
        self.assertNotIn(str(panel.quickview_panel), panel.notebook.tabs())

        panel.destroy()


if __name__ == "__main__":
    unittest.main()
