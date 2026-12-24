import os
import sys
import json
import unittest
import tempfile
import shutil
from pathlib import Path

# Додаємо корінь проєкту
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from config import ConfigManager


class TestConfigManagerSaveOnExitOnly(unittest.TestCase):
    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp(prefix="pfm_cfg_test_"))
        self.cfg_file = self.temp_dir / "config.json"

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_in_memory_only_during_runtime(self):
        mgr = ConfigManager(self.cfg_file)
        # До створення файлу на диску його ще не існує
        self.assertFalse(self.cfg_file.exists())

        # 1. Зміна шляхів при навігації
        for i in range(25):
            mgr.set("left_path", f"C:\\folder_{i}")
            mgr.set("right_path", f"D:\\folder_{i}")
            self.assertEqual(mgr.get("left_path"), f"C:\\folder_{i}")
            self.assertEqual(mgr.get("right_path"), f"D:\\folder_{i}")

        # 2. Додавання команд в історію
        for cmd in ["dir", "cd ..", "git status", "cls"]:
            mgr.add_command(cmd)

        # 3. Додавання закладок
        mgr.add_bookmark("My Bookmark", "C:\\Users")

        # 4. Зміна теми
        mgr.set("theme", "modern_dark")

        # Переконуємось, що ЖОДНОГО запису на диск під час роботи НЕ відбулося!
        self.assertFalse(self.cfg_file.exists())

        # 5. Тепер імітуємо вихід із програми (on_quit / atexit / save)
        mgr.save()

        # Файл створено та містить усі накопичені зміни
        self.assertTrue(self.cfg_file.exists())
        with open(self.cfg_file, "r", encoding="utf-8") as f:
            disk_data = json.load(f)

        self.assertEqual(disk_data["left_path"], "C:\\folder_24")
        self.assertEqual(disk_data["right_path"], "D:\\folder_24")
        self.assertEqual(disk_data["theme"], "modern_dark")
        self.assertIn("cls", disk_data["command_history"])
        self.assertTrue(any(b["name"] == "My Bookmark" for b in disk_data["bookmarks"]))

    def test_flush_only_writes_when_dirty(self):
        mgr = ConfigManager(self.cfg_file)
        # Спочатку зберігаємо чистий стан
        mgr.save()
        mtime_initial = self.cfg_file.stat().st_mtime_ns

        # flush без змін не перезаписує файл
        mgr.flush()
        self.assertEqual(self.cfg_file.stat().st_mtime_ns, mtime_initial)

        # Робимо зміну
        mgr.set("window_geometry", "1200x900")
        mgr.flush()
        # Тепер файл оновлено
        with open(self.cfg_file, "r", encoding="utf-8") as f:
            disk_data = json.load(f)
        self.assertEqual(disk_data["window_geometry"], "1200x900")


if __name__ == "__main__":
    unittest.main()
