import sys
import tempfile
import time
import unittest
from pathlib import Path
import tkinter as tk
from unittest.mock import patch

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui.themes import ThemeManager
from ui.dialogs.search_dialog import SearchDialog


class TestSearchDialogFocusAndEnter(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.theme = ThemeManager().get_available_themes()["classic_blue"]
        self.temp_dir = tempfile.TemporaryDirectory()
        self.start_path = Path(self.temp_dir.name)

    def tearDown(self):
        try:
            self.temp_dir.cleanup()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass

    def test_focus_on_entry_mask_at_startup(self):
        dlg = SearchDialog(self.root, self.start_path, self.theme)
        self.root.update()
        time.sleep(0.08)
        self.root.update()

        focused_widget = dlg.focus_get()
        self.assertEqual(focused_widget, dlg.entry_mask, f"Expected entry_mask to have focus, but got {focused_widget}")

        # Verify that the text "*.*" in entry_mask is selected
        self.assertTrue(dlg.entry_mask.selection_present(), "Expected selection to be present in entry_mask")
        self.assertEqual(dlg.entry_mask.selection_get(), "*.*")

        dlg.destroy()

    def test_enter_key_triggers_search(self):
        dlg = SearchDialog(self.root, self.start_path, self.theme)
        self.root.update()

        with patch.object(dlg, "_start_search") as mock_start:
            # 1. Simulate Enter in entry_mask
            dlg.entry_mask.focus_set()
            self.root.update()
            dlg.entry_mask.event_generate("<Return>")
            self.root.update()
            self.assertEqual(mock_start.call_count, 1, "Enter in entry_mask should call _start_search")

            # 2. Simulate Enter in entry_text
            dlg.entry_text.focus_set()
            self.root.update()
            dlg.entry_text.event_generate("<Return>")
            self.root.update()
            self.assertEqual(mock_start.call_count, 2, "Enter in entry_text should call _start_search")

            # 3. Simulate Enter in entry_dir
            dlg.entry_dir.focus_set()
            self.root.update()
            dlg.entry_dir.event_generate("<Return>")
            self.root.update()
            self.assertEqual(mock_start.call_count, 3, "Enter in entry_dir should call _start_search")

        dlg.destroy()

    def test_tree_enter_navigates_to_file_when_selected(self):
        test_file = self.start_path / "hello.txt"
        test_file.write_text("world", encoding="utf-8")

        dlg = SearchDialog(self.root, self.start_path, self.theme)
        self.root.update()

        # Insert dummy row into tree
        item_id = dlg.tree.insert("", "end", values=("hello.txt", str(self.start_path), "5 B", "-"))
        dlg.tree.selection_set(item_id)
        dlg.tree.focus(item_id)
        dlg.tree.focus_set()
        self.root.update()

        with patch.object(dlg, "_go_to_selected") as mock_go, patch.object(dlg, "_start_search") as mock_start:
            dlg.tree.event_generate("<Return>")
            self.root.update()
            self.assertEqual(mock_go.call_count, 1, "Enter on tree with selection should call _go_to_selected")
            self.assertEqual(mock_start.call_count, 0, "_start_search should not be called when item is selected in tree")

        dlg.destroy()


if __name__ == "__main__":
    unittest.main()
