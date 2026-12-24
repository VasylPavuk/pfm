import os
import sys
import tempfile
import time
from pathlib import Path
import unittest
from unittest.mock import patch
import tkinter as tk
from tkinter import ttk

# Ensure project root is in path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.fs_service import calculate_folder_stats, FileSystemService
from services.duplicate_finder_service import DuplicateFinderService


class TestFolderStatsAndDuplicateService(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

        # Create nested test structure
        # /sub1/
        #    file1.txt (100 bytes)
        #    file2.txt (100 bytes - duplicate of file1)
        # /sub2/
        #    file3.txt (50 bytes)
        #    /subsub/
        #       file4.txt (100 bytes - duplicate of file1)
        sub1 = self.root / "sub1"
        sub1.mkdir()
        sub2 = self.root / "sub2"
        sub2.mkdir()
        subsub = sub2 / "subsub"
        subsub.mkdir()

        content_100 = b"A" * 100
        (sub1 / "file1.txt").write_bytes(content_100)
        (sub1 / "file2.txt").write_bytes(content_100)
        (sub2 / "file3.txt").write_bytes(b"B" * 50)
        (subsub / "file4.txt").write_bytes(content_100)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_calculate_folder_stats(self):
        dirs_cnt, files_cnt, total_bytes = calculate_folder_stats(self.root)
        self.assertEqual(dirs_cnt, 3)  # sub1, sub2, subsub
        self.assertEqual(files_cnt, 4)
        self.assertEqual(total_bytes, 350)  # 100 + 100 + 50 + 100

    def test_calculate_folder_stats_cancel(self):
        # Cancel immediately
        dirs_cnt, files_cnt, total_bytes = calculate_folder_stats(
            self.root,
            cancel_check=lambda: True
        )
        self.assertEqual(dirs_cnt, 0)
        self.assertEqual(files_cnt, 0)
        self.assertEqual(total_bytes, 0)

    def test_duplicate_finder_cached_stat(self):
        # Spy on Path.stat to count how many times stat is called on files
        original_stat = Path.stat
        file_stat_calls = {}

        def counted_stat(path_self, *args, **kwargs):
            res = original_stat(path_self, *args, **kwargs)
            # Use res.st_mode so we don't call stat recursively
            import stat as stat_mod
            if stat_mod.S_ISREG(res.st_mode):
                p_obj = Path(path_self)
                file_stat_calls[p_obj] = file_stat_calls.get(p_obj, 0) + 1
            return res

        with patch.object(Path, "stat", side_effect=counted_stat, autospec=True):
            groups = DuplicateFinderService.find_duplicates(
                search_dirs=[str(self.root)],
                name_mask="*.*",
                min_size_bytes=1,
                match_criteria="content",
                include_subfolders=True
            )

        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0].files), 3)
        self.assertEqual(groups[0].file_size, 100)

        # There are 4 total files created in setUp.
        # Each file should have stat() called EXACTLY ONCE during the entire run
        # because file_meta caches the results for Phase 2, Phase 3, and final grouping.
        self.assertEqual(len(file_stat_calls), 4)
        for path_key, count in file_stat_calls.items():
            self.assertEqual(count, 1, f"File {path_key} was stat'ed {count} times instead of 1!")

    def test_treeview_batch_delete(self):
        tk_root = tk.Tk()
        tk_root.withdraw()
        try:
            tree = ttk.Treeview(tk_root)
            # 1. Deleting empty children should not raise error
            children = tree.get_children()
            if children:
                tree.delete(*children)
            self.assertEqual(len(tree.get_children()), 0)

            # 2. Insert items and batch delete
            for i in range(100):
                tree.insert("", "end", iid=f"item_{i}", text=f"Item {i}")
            self.assertEqual(len(tree.get_children()), 100)

            children = tree.get_children()
            if children:
                tree.delete(*children)
            self.assertEqual(len(tree.get_children()), 0)
        finally:
            tk_root.destroy()


if __name__ == "__main__":
    unittest.main()
