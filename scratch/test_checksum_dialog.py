import sys
import tempfile
import tkinter as tk
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from services.checksum_service import ChecksumService
from ui.themes import ThemeManager
from ui.dialogs.checksum_dialog import ChecksumDialog
from ui.dialogs.tools_dialog import ToolsDialog
from core import ui_dispatch

def test_checksum_dialog():
    root = tk.Tk()
    root.withdraw()
    ui_dispatch.install(root)

    theme_mgr = ThemeManager("classic_blue")
    theme = theme_mgr.current

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        file1 = tmp_path / "file1.bin"
        file2 = tmp_path / "file2.txt"

        file1.write_bytes(b"Testing checksum dialog 1234567890")
        file2.write_bytes(b"Orthodox File Manager Rules!")

        # 1. Створення діалогу з цільовими файлами
        dlg = ChecksumDialog(root, [file1, file2], theme, initial_dir=tmp_path)
        root.update()

        assert dlg.winfo_exists()
        assert len(dlg.target_files) == 2
        print("✓ ChecksumDialog created successfully with 2 files")

        # Запуск обчислення синхронно (викликаємо _worker_calculate безпосередньо)
        dlg.is_running = True
        chosen_algs = ["CRC32", "MD5", "SHA-1", "SHA-256", "SHA-512"]
        dlg._worker_calculate(chosen_algs)
        root.update()

        assert len(dlg.calculated_results) == 2
        print("✓ Calculation completed and populated results:", len(dlg.calculated_results))

        # Перевірка інтерактивної звірки хешу
        res0 = dlg.calculated_results[0]
        sha256_0 = res0["hashes"]["SHA-256"]
        dlg.entry_compare_hash.delete(0, tk.END)
        dlg.entry_compare_hash.insert(0, sha256_0)
        dlg._check_verify_match()
        root.update()
        assert "ЗБІГАЄТЬСЯ" in dlg.lbl_verify_badge.cget("text")
        print("✓ Live hash verification badge correctly showed match!")

        # Тест невідповідності
        dlg.entry_compare_hash.delete(0, tk.END)
        dlg.entry_compare_hash.insert(0, "0000000000000000000000000000000000000000000000000000000000000000")
        dlg._check_verify_match()
        root.update()
        assert "НЕ ЗБІГАЄТЬСЯ" in dlg.lbl_verify_badge.cget("text")
        print("✓ Live hash verification badge correctly showed mismatch!")

        dlg.destroy()

        # 2. Тест автоматичного переходу на Вкладку 2 при передачі .sha256 файлу
        data_records = [{
            "name": file1.name,
            "path": file1,
            "hashes": res0["hashes"]
        }]
        sha_content = ChecksumService.generate_checksum_file_content(data_records, "SHA-256")
        sha_file = tmp_path / "checksums.sha256"
        sha_file.write_text(sha_content, encoding="utf-8")

        dlg2 = ChecksumDialog(root, [sha_file], theme, initial_dir=tmp_path)
        root.update()

        # Перевіряємо, що вибрана вкладка перевірки
        current_tab = dlg2.notebook.select()
        assert str(dlg2.tab_verify) in str(current_tab)
        assert dlg2.entry_check_file.get() == str(sha_file)
        print("✓ ChecksumDialog auto-switches to Tab 2 (Verify) when opening .sha256 file")

        # Виконуємо верифікацію
        parsed_items = ChecksumService.parse_checksum_file(sha_file)
        dlg2._worker_verify(parsed_items, tmp_path)
        while not ui_dispatch._queue.empty():
            ui_dispatch._queue.get_nowait()()
        root.update()
        # Перевіряємо елементи в дереві перевірки
        items = dlg2.tree_verify.get_children()
        assert len(items) == 1
        item_vals = dlg2.tree_verify.item(items[0], "values")
        assert "Збігається" in item_vals[0]
        print("✓ Checksum file verification succeeded with status:", item_vals[0])

        dlg2.destroy()

        # 3. Тест виклику з ToolsDialog
        mock_mw = MagicMock()
        tools_dlg = ToolsDialog(root, mock_mw, theme)
        root.update()

        # Натискаємо плитку 4
        tools_dlg._trigger_hotkey("4")
        mock_mw.action_checksums.assert_called_once()
        print("✓ ToolsDialog tile [4] successfully triggers action_checksums")

    root.destroy()
    print("ALL CHECKSUM DIALOG TESTS PASSED!")

if __name__ == "__main__":
    test_checksum_dialog()
