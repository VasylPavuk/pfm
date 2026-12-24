import sys
import tempfile
import unittest
from pathlib import Path
import tkinter as tk

# Ensure project root is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.file_diff_service import FileDiffService, DiffResult
from ui.dialogs.file_diff_dialog import FileDiffDialog
from ui.themes import ThemeManager
from core import ui_dispatch
import time


class TestFileDiff(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root_path = Path(self.temp_dir.name)

        self.file_a = self.root_path / "a.txt"
        self.file_b = self.root_path / "b.txt"

        self.file_a.write_text("def hello():\n    msg = 'hello'\n    return msg\n", encoding="utf-8")
        self.file_b.write_text("def hello():\n    msg = 'world'\n    print(msg)\n    return msg\n", encoding="utf-8")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_text_diff_opcodes(self):
        res = FileDiffService.compare_files(self.file_a, self.file_b)
        self.assertFalse(res.is_binary)
        self.assertFalse(res.are_identical)
        self.assertGreater(res.diff_blocks_count, 0)
        self.assertIn("utf-8", res.left_encoding.lower())

        # Check line 1 is equal
        self.assertEqual(res.lines[0].left_text, "def hello():")
        self.assertEqual(res.lines[0].right_text, "def hello():")
        self.assertEqual(res.lines[0].left_type, "equal")

        # Check line 2 is replace with intra-line diff
        replace_row = res.lines[1]
        self.assertEqual(replace_row.left_type, "replace")
        self.assertEqual(replace_row.right_type, "replace")
        self.assertTrue(len(replace_row.left_highlights) > 0)
        self.assertTrue(len(replace_row.right_highlights) > 0)

    def test_identical_files(self):
        f_dup = self.root_path / "dup.txt"
        f_dup.write_text(self.file_a.read_text(encoding="utf-8"), encoding="utf-8")

        res = FileDiffService.compare_files(self.file_a, f_dup)
        self.assertTrue(res.are_identical)
        self.assertEqual(res.diff_blocks_count, 0)

    def test_ignore_whitespace_and_case(self):
        f1 = self.root_path / "ws1.txt"
        f2 = self.root_path / "ws2.txt"

        f1.write_text("Hello   World\n", encoding="utf-8")
        f2.write_text("hello world\n", encoding="utf-8")

        # Without flags -> different
        res1 = FileDiffService.compare_files(f1, f2, ignore_whitespace=False, ignore_case=False)
        self.assertFalse(res1.are_identical)

        # With flags -> identical
        res2 = FileDiffService.compare_files(f1, f2, ignore_whitespace=True, ignore_case=True)
        self.assertTrue(res2.are_identical)

    def test_binary_diff(self):
        bin_a = self.root_path / "a.bin"
        bin_b = self.root_path / "b.bin"

        bin_a.write_bytes(b"\x00\x01\x02\x03\x04")
        bin_b.write_bytes(b"\x00\x01\x02\x99\x04")

        res = FileDiffService.compare_files(bin_a, bin_b)
        self.assertTrue(res.is_binary)
        self.assertFalse(res.are_identical)
        self.assertEqual(res.binary_info["differ_offset"], 3)

    def test_file_diff_dialog_text(self):
        root = tk.Tk()
        root.withdraw()
        ui_dispatch.install(root)
        try:
            theme_mgr = ThemeManager()
            theme = theme_mgr.get_available_themes()["classic_blue"]

            diag = FileDiffDialog(root, self.file_a, self.file_b, theme)
            for _ in range(50):
                root.update()
                if diag.last_result is not None:
                    break
                time.sleep(0.02)

            self.assertIsNotNone(diag.last_result)
            self.assertFalse(diag.last_result.is_binary)
            self.assertEqual(diag.lbl_left_info.cget("text").split()[0], "a.txt")

            # Test navigation F7
            diag._navigate_diff(1)
            self.assertEqual(diag.current_diff_idx, 0)
            diag._navigate_diff(1)
            self.assertGreaterEqual(diag.current_diff_idx, 0)

            diag.destroy()
        finally:
            root.destroy()

    def test_file_diff_dialog_binary(self):
        bin_a = self.root_path / "a.bin"
        bin_b = self.root_path / "b.bin"
        bin_a.write_bytes(b"\x00\x01\x02\x03\x04")
        bin_b.write_bytes(b"\x00\x01\x02\x03\x04")

        root = tk.Tk()
        root.withdraw()
        ui_dispatch.install(root)
        try:
            theme_mgr = ThemeManager()
            theme = theme_mgr.get_available_themes()["classic_blue"]

            diag = FileDiffDialog(root, bin_a, bin_b, theme)
            for _ in range(50):
                root.update()
                if diag.last_result is not None:
                    break
                time.sleep(0.02)

            self.assertIsNotNone(diag.last_result)
            self.assertTrue(diag.last_result.is_binary)
            self.assertTrue(diag.last_result.are_identical)
            self.assertIn("ідентичні", diag.lbl_status_badge.cget("text"))

            diag.destroy()
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
