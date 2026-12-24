import unittest
import tkinter as tk
import tempfile
import shutil
import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui.themes import DEFAULT_THEME_FALLBACK
from ui.dialogs.delete_dialog import DeleteConfirmDialog


class TestDeleteConfirmDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()
        cls.test_dir = Path(tempfile.mkdtemp(prefix="pfm_test_del_"))

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()
        shutil.rmtree(cls.test_dir, ignore_errors=True)

    def test_single_file_dialog_defaults(self):
        file1 = self.test_dir / "sample.txt"
        file1.write_text("Hello World 12345", encoding="utf-8")

        result_recycle = []

        def on_confirm(to_rec: bool):
            result_recycle.append(to_rec)

        dlg = DeleteConfirmDialog(
            parent=self.root,
            items=[file1],
            theme=DEFAULT_THEME_FALLBACK,
            is_permanent_default=False,
            on_confirm=on_confirm
        )
        self.root.update_idletasks()

        # Check title & single item info
        self.assertIn("F8", dlg.title())
        self.assertEqual(dlg.lbl_title.cget("text"), "Видалити об'єкт?")
        self.assertIn("sample.txt", dlg.lbl_subtitle.cget("text"))

        # In Windows default mode is recycle
        if dlg.is_windows:
            self.assertEqual(dlg.var_mode.get(), "recycle")
            self.assertIn("В Кошик", dlg.btn_confirm.cget("text"))

        # Confirm
        dlg._on_confirm()
        self.root.update_idletasks()

        self.assertTrue(dlg.confirmed)
        self.assertEqual(len(result_recycle), 1)
        if dlg.is_windows:
            self.assertTrue(result_recycle[0])

    def test_single_file_permanent_mode(self):
        file1 = self.test_dir / "sample_perm.txt"
        file1.write_text("Permanent deletion test", encoding="utf-8")

        result_recycle = []

        def on_confirm(to_rec: bool):
            result_recycle.append(to_rec)

        dlg = DeleteConfirmDialog(
            parent=self.root,
            items=[file1],
            theme=DEFAULT_THEME_FALLBACK,
            is_permanent_default=True,
            on_confirm=on_confirm
        )
        self.root.update_idletasks()

        # Check Shift+F8 title and mode
        self.assertIn("Shift+F8", dlg.title())
        self.assertEqual(dlg.var_mode.get(), "permanent")
        self.assertIn("Знищити назавжди", dlg.btn_confirm.cget("text"))
        self.assertIn("УВАГА", dlg.lbl_warning_note.cget("text"))

        # Confirm
        dlg._on_confirm()
        self.root.update_idletasks()

        self.assertTrue(dlg.confirmed)
        self.assertFalse(dlg.to_recycle)
        self.assertEqual(result_recycle, [False])

    def test_multi_items_preview_and_summary(self):
        f1 = self.test_dir / "file1.dat"
        f2 = self.test_dir / "file2.dat"
        d1 = self.test_dir / "folder1"
        f1.write_bytes(b"x" * 1024)
        f2.write_bytes(b"y" * 2048)
        d1.mkdir(exist_ok=True)

        items = [f1, f2, d1]
        dlg = DeleteConfirmDialog(
            parent=self.root,
            items=items,
            theme=DEFAULT_THEME_FALLBACK,
            is_permanent_default=False
        )
        self.root.update_idletasks()

        # Check multi item properties
        self.assertEqual(dlg.lbl_title.cget("text"), "Видалити 3 елемент(ів)?")
        self.assertTrue(hasattr(dlg, "items_listbox"))
        self.assertEqual(dlg.items_listbox.size(), 3)

        # Test shift-delete toggle hotkey inside dialog
        if dlg.is_windows:
            dlg.var_mode.set("recycle")
            dlg._update_mode_ui()
            self.assertEqual(dlg.var_mode.get(), "recycle")

            # Simulate Shift-Delete
            dlg._set_permanent_mode()
            self.assertEqual(dlg.var_mode.get(), "permanent")
            self.assertIn("Знищити назавжди", dlg.btn_confirm.cget("text"))

        dlg._on_cancel()
        self.root.update_idletasks()
        self.assertFalse(dlg.confirmed)


if __name__ == "__main__":
    unittest.main()
