"""
Тест виділення та зняття виділення за маскою (+ / -):
1. Робота універсальних масок *.* та * для всіх файлів та папок (включаючи файли без розширення).
2. Робота маски *. для елементів без розширення (README, Makefile).
3. Робота комбінованих масок (наприклад: *.txt; *.log або *.png, *.jpg).
4. Опція include_dirs (включення/виключення папок).
5. Робота зняття виділення за маскою (select=False).
6. UI діалогу MaskSelectDialog (прапорець каталогів, передача параметрів).
"""
import sys
import tempfile
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import ConfigManager
from ui.file_panel import FilePanel
from ui.themes import ThemeManager
from ui.dialogs.mask_dialog import MaskSelectDialog

def create_test_env(tmp_path: Path):
    root = tk.Tk()
    root.withdraw()

    # Створюємо різноманітні файли та папки:
    # 1. Звичайні файли з розширенням
    (tmp_path / "document.pdf").write_text("pdf")
    (tmp_path / "image.png").write_text("png")
    (tmp_path / "photo.jpg").write_text("jpg")
    (tmp_path / "app.log").write_text("log")

    # 2. Файли без розширення (раніше не виділялись через *.*!)
    (tmp_path / "README").write_text("readme")
    (tmp_path / "Makefile").write_text("makefile")
    (tmp_path / "LICENSE").write_text("license")

    # 3. Папки (без розширення та з крапкою)
    (tmp_path / "Projects").mkdir()
    (tmp_path / "MyFolder").mkdir()
    (tmp_path / "backup.2026").mkdir()

    config_mgr = ConfigManager(tmp_path / "config.json")
    theme = ThemeManager().current

    panel = FilePanel(
        root,
        panel_id="left",
        initial_path=tmp_path,
        theme=theme,
        config_mgr=config_mgr,
        on_focus_callback=lambda p: None
    )

    return root, panel


def test_mask_selection_suite():
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        root, panel = create_test_env(tmp_path)

        # Очікувані елементи:
        # [..] + 3 папки + 7 файлів = 11 елементів
        items_map = {item.name: item for item in panel.items if not item.is_up_dir}
        assert len(items_map) == 10, f"Expected 10 items, got {len(items_map)}"

        # -------------------------------------------------------------
        # ТЕСТ 1: Маска *.* виділяє ВСІ файли та ВСІ папки
        # -------------------------------------------------------------
        panel.marked_paths.clear()
        panel.mark_by_mask("*.*", select=True, include_dirs=True)

        # Перевіряємо, що папки виділились
        assert items_map["Projects"].path in panel.marked_paths, "Folder Projects must be marked by *.*"
        assert items_map["MyFolder"].path in panel.marked_paths, "Folder MyFolder must be marked by *.*"
        assert items_map["backup.2026"].path in panel.marked_paths, "Folder backup.2026 must be marked by *.*"

        # Перевіряємо, що файли БЕЗ розширення виділились
        assert items_map["README"].path in panel.marked_paths, "README (no ext) must be marked by *.*"
        assert items_map["Makefile"].path in panel.marked_paths, "Makefile (no ext) must be marked by *.*"
        assert items_map["LICENSE"].path in panel.marked_paths, "LICENSE (no ext) must be marked by *.*"

        # Перевіряємо, що файли з розширенням виділились
        assert items_map["document.pdf"].path in panel.marked_paths
        assert items_map["image.png"].path in panel.marked_paths
        assert len(panel.marked_paths) == 10, f"All 10 items must be marked, got {len(panel.marked_paths)}"
        print("[OK] Test 1: *.* successfully marks ALL items (folders, extensionless, and normal files)")

        # -------------------------------------------------------------
        # ТЕСТ 2: Зняття виділення за маскою *.* (select=False)
        # -------------------------------------------------------------
        panel.mark_by_mask("*.*", select=False, include_dirs=True)
        assert len(panel.marked_paths) == 0, "All items must be deselected by *.* with select=False"
        print("[OK] Test 2: *.* successfully deselects ALL items")

        # -------------------------------------------------------------
        # ТЕСТ 3: Маска *.* з include_dirs=False (тільки файли, без папок)
        # -------------------------------------------------------------
        panel.mark_by_mask("*.*", select=True, include_dirs=False)
        assert items_map["Projects"].path not in panel.marked_paths, "Folders must NOT be marked when include_dirs=False"
        assert items_map["MyFolder"].path not in panel.marked_paths
        assert items_map["README"].path in panel.marked_paths, "README must be marked"
        assert items_map["document.pdf"].path in panel.marked_paths, "document.pdf must be marked"
        assert len(panel.marked_paths) == 7, f"Expected 7 files marked, got {len(panel.marked_paths)}"
        print("[OK] Test 3: *.* with include_dirs=False marks only files (excluding folders)")

        # -------------------------------------------------------------
        # ТЕСТ 4: Маска *. (тільки файли без розширення)
        # -------------------------------------------------------------
        panel.marked_paths.clear()
        panel.mark_by_mask("*.", select=True, include_dirs=False)
        assert items_map["README"].path in panel.marked_paths
        assert items_map["Makefile"].path in panel.marked_paths
        assert items_map["LICENSE"].path in panel.marked_paths
        assert items_map["document.pdf"].path not in panel.marked_paths
        assert len(panel.marked_paths) == 3
        print("[OK] Test 4: *. successfully marks only files without extensions")

        # -------------------------------------------------------------
        # ТЕСТ 5: Комбінована маска: *.png; *.jpg
        # -------------------------------------------------------------
        panel.marked_paths.clear()
        panel.mark_by_mask("*.png; *.jpg", select=True, include_dirs=False)
        assert items_map["image.png"].path in panel.marked_paths
        assert items_map["photo.jpg"].path in panel.marked_paths
        assert items_map["document.pdf"].path not in panel.marked_paths
        assert len(panel.marked_paths) == 2
        print("[OK] Test 5: Multi-pattern '*.png; *.jpg' successfully marks both extensions")

        # -------------------------------------------------------------
        # ТЕСТ 6: Вибіркове зняття виділення за маскою (select=False)
        # -------------------------------------------------------------
        panel.mark_by_mask("*.*", select=True, include_dirs=True)  # виділяємо всі 10
        panel.mark_by_mask("*.pdf, *.png", select=False, include_dirs=True)  # знімаємо з pdf та png
        assert items_map["document.pdf"].path not in panel.marked_paths
        assert items_map["image.png"].path not in panel.marked_paths
        assert items_map["photo.jpg"].path in panel.marked_paths
        assert items_map["README"].path in panel.marked_paths
        assert len(panel.marked_paths) == 8
        print("[OK] Test 6: Selective deselection by mask '*.pdf, *.png' works correctly")

        # -------------------------------------------------------------
        # ТЕСТ 7: MaskSelectDialog перевірка UI та зворотного виклику
        # -------------------------------------------------------------
        dialog_calls = []
        def on_dialog_confirm(mask, inc_dirs):
            dialog_calls.append((mask, inc_dirs))

        dlg = MaskSelectDialog(root, is_select=True, theme=ThemeManager().current, on_confirm=on_dialog_confirm)
        assert dlg.entry.get() == "*.*", "Dialog entry must default to *.*"
        assert dlg.var_include_dirs.get() is True, "include_dirs must default to True"

        # Симулюємо натискання застосувати
        dlg._apply()
        assert len(dialog_calls) == 1
        assert dialog_calls[0] == ("*.*", True)
        print("[OK] Test 7: MaskSelectDialog UI and callback parameters verified")

        root.destroy()

    print("\nALL 7 MASK SELECTION TESTS PASSED SUCCESSFULLY!")

if __name__ == "__main__":
    test_mask_selection_suite()
