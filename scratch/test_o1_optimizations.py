import sys
import unittest
from pathlib import Path
import tkinter as tk
from tkinter import ttk

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.fs_service import FileItem
from services.duplicate_finder_service import DuplicateGroup, DuplicateFileInfo
from config import ConfigManager
from ui.file_panel import FilePanel
from ui.dialogs.duplicates_dialog import DuplicatesDialog
from ui.dialogs.checksum_dialog import ChecksumDialog
from ui.themes import ThemeManager


class TestO1Optimizations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()
        cls.theme_mgr = ThemeManager()
        cls.theme = cls.theme_mgr.get_available_themes()["classic_blue"]

    @classmethod
    def tearDownClass(cls):
        try:
            cls.root.destroy()
        except Exception:
            pass

    def test_file_panel_cached_status(self):
        config_mgr = ConfigManager()
        panel = FilePanel(
            self.root,
            "left",
            Path("C:/"),
            self.theme,
            config_mgr,
            on_focus_callback=lambda p: None
        )
        # Mock items
        item_up = FileItem(path=Path("C:/"), name="..", size=0, modified=0.0, is_dir=True, is_up_dir=True)
        item_folder = FileItem(path=Path("C:/test_dir"), name="test_dir", size=0, modified=0.0, is_dir=True)
        item_f1 = FileItem(path=Path("C:/file1.txt"), name="file1.txt", size=1000, modified=0.0, is_dir=False)
        item_f2 = FileItem(path=Path("C:/file2.txt"), name="file2.txt", size=2500, modified=0.0, is_dir=False)

        panel.items = [item_up, item_folder, item_f1, item_f2]
        panel._recalculate_folder_totals()

        self.assertEqual(panel._total_count, 3)  # excludes ".."
        self.assertEqual(panel._total_size, 3500)  # excludes directories

        # Without marks
        panel._update_status()
        self.assertIn("Елементів: 3 (3.4 KB)", panel.status_bar.cget("text"))
        self.assertNotIn("Виділено", panel.status_bar.cget("text"))

        # With 1 marked file
        panel.marked_paths = {item_f2.path}
        panel._update_status()
        self.assertIn("Виділено: 1 (2.4 KB)", panel.status_bar.cget("text"))

        panel.destroy()

    def test_duplicates_dialog_o1_lookup(self):
        diag = DuplicatesDialog(self.root, Path("C:/"), other_path=None, theme=self.theme)

        # Create dummy groups
        groups = []
        for gid in range(1, 50):
            files = [
                DuplicateFileInfo(
                    path=Path(f"C:/dir1/file_{gid}.txt"),
                    name=f"file_{gid}.txt",
                    size=100,
                    modified=1000.0,
                    formatted_size="100 B",
                    formatted_date="2026-01-01"
                ),
                DuplicateFileInfo(
                    path=Path(f"C:/dir2/file_{gid}.txt"),
                    name=f"file_{gid}.txt",
                    size=100,
                    modified=1000.0,
                    formatted_size="100 B",
                    formatted_date="2026-01-01"
                )
            ]
            groups.append(DuplicateGroup(
                group_id=gid,
                file_size=100,
                hash_value="dummyhash",
                formatted_size="100 B",
                files=files
            ))

        diag._on_search_completed(groups)

        self.assertEqual(len(diag._groups_by_id), 49)

        # Lookup by iid should use _groups_by_id directly
        res = diag._find_file_info_by_iid("file_25_1")
        self.assertIsNotNone(res)
        grp, f_info, f_idx = res
        self.assertEqual(grp.group_id, 25)
        self.assertEqual(f_idx, 1)
        self.assertEqual(f_info.name, "file_25.txt")

        # Toggle mark for group
        diag._toggle_group_mark(25)
        self.assertTrue(grp.files[0].is_marked)
        self.assertTrue(grp.files[1].is_marked)

        diag.destroy()

    def test_checksum_dialog_o1_lookup(self):
        diag = ChecksumDialog(self.root, [Path("C:/dummy.txt")], theme=self.theme)

        # Add records
        r1 = {
            "idx": 1,
            "name": "file1.bin",
            "path": Path("C:/file1.bin"),
            "size_bytes": 100,
            "size_str": "100 B",
            "hashes": {"MD5": "5d41402abc4b2a76b9719d911017c592"}
        }
        r2 = {
            "idx": 2,
            "name": "file2.bin",
            "path": Path("C:/file2.bin"),
            "size_bytes": 200,
            "size_str": "200 B",
            "hashes": {"MD5": "7d793037a0760186574b0282f2f435e7"}
        }

        diag.calculated_results.extend([r1, r2])
        diag._results_by_idx[1] = r1
        diag._results_by_idx[2] = r2
        diag._insert_calc_row(r1)
        diag._insert_calc_row(r2)

        # Check hash match
        diag.entry_compare_hash.insert(0, "5d41402abc4b2a76b9719d911017c592")
        diag._check_verify_match()
        self.assertIn("ЗБІГАЄТЬСЯ", diag.lbl_verify_badge.cget("text"))
        self.assertIn("file1.bin", diag.lbl_verify_badge.cget("text"))

        diag.destroy()


if __name__ == "__main__":
    unittest.main()
