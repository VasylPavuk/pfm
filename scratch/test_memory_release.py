import os
import sys
import unittest
import tempfile
import shutil
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from services.fs_service import release_unused_memory


class TestMemoryRelease(unittest.TestCase):
    def test_release_unused_memory_runs_safely(self):
        # 1. Виділяємо великий список об'єктів
        large_data = [f"path_to_item_number_{i}_in_deep_folder_structure.dat" for i in range(200000)]
        self.assertEqual(len(large_data), 200000)

        # 2. Видаляємо посилання
        del large_data

        # 3. Викликаємо release_unused_memory
        try:
            release_unused_memory()
        except Exception as e:
            self.fail(f"release_unused_memory raised an unexpected exception: {e}")


if __name__ == "__main__":
    unittest.main()

