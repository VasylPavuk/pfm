import sys
import tempfile
import unittest
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.duplicate_finder_service import DuplicateFinderService


class TestDuplicateSelfBug(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

        self.sub = self.root / "subfolder"
        self.sub.mkdir()

        self.file1 = self.root / "file1.txt"
        self.file1.write_text("Hello duplicate test 12345", encoding="utf-8")

        self.file2 = self.sub / "file2.txt"
        self.file2.write_text("Different content xyz", encoding="utf-8")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_duplicate_search_dirs_does_not_duplicate_self(self):
        # Passing the same directory twice or in different cases/slashes
        dirs = [self.root, Path(str(self.root).lower()), self.root]
        groups = DuplicateFinderService.find_duplicates(
            search_dirs=dirs,
            include_subfolders=True
        )
        self.assertEqual(len(groups), 0)

    def test_nested_search_dirs_does_not_duplicate_self(self):
        # Passing parent and child subfolder
        dirs = [self.root, self.sub]
        groups = DuplicateFinderService.find_duplicates(
            search_dirs=dirs,
            include_subfolders=True
        )
        self.assertEqual(len(groups), 0)

    def test_real_duplicates_still_found(self):
        # Add real duplicate in subfolder
        dup_file = self.sub / "file1_copy.txt"
        dup_file.write_text("Hello duplicate test 12345", encoding="utf-8")

        groups = DuplicateFinderService.find_duplicates(
            search_dirs=[self.root, self.sub],
            include_subfolders=True
        )
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0].files), 2)
        paths = {f.path for f in groups[0].files}
        self.assertEqual(paths, {self.file1, dup_file})


if __name__ == "__main__":
    unittest.main()

