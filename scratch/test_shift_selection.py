"""
Тест функціоналу виділення та зняття виділення елементів за допомогою:
- Shift + стрілки (Shift+Down, Shift+Up)
- Shift + Home
- Shift + End
- Збереження раніше виділених елементів
- Зняття виділення при реверсивному русі стрілок
- Скидання anchor при звичайній навігації
"""
import sys
import tempfile
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.models import FileItem
from ui.file_panel import FilePanel
from config import ConfigManager

def create_mock_panel(tmp_path: Path):
    root = tk.Tk()
    root.withdraw()

    # Створюємо тестову файлову структуру
    for i in range(1, 6):
        (tmp_path / f"file_{i:02d}.txt").write_text(f"content {i}")

    from ui.themes import ThemeManager
    theme = ThemeManager().current

    config_mgr = ConfigManager(tmp_path / "config.json")
    panel = FilePanel(
        root,
        panel_id="left",
        initial_path=tmp_path,
        theme=theme,
        config_mgr=config_mgr,
        on_focus_callback=lambda p: None
    )

    return root, panel


def test_shift_selection_suite():
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        root, panel = create_mock_panel(tmp_path)

        # Перевіряємо наявність елементів у панелі
        # Очікуємо: [0]=.., [1]=file_01, [2]=file_02, [3]=file_03, [4]=file_04, [5]=file_05
        assert len(panel.items) == 6, f"Expected 6 items (.. + 5 files), got {len(panel.items)}"
        assert panel.items[0].is_up_dir, "Item 0 must be .."

        # Початковий стан: курсор на file_01 (індекс 1)
        panel.tree.selection_set("1")
        panel.tree.focus("1")
        assert panel.get_current_index() == 1

        # -------------------------------------------------------------
        # ТЕСТ 1: Shift+Down (виділення донизу)
        # -------------------------------------------------------------
        panel.shift_select_down()
        # Повинні бути виділені file_01 (1) та file_02 (2), курсор на 2
        assert panel.get_current_index() == 2
        assert panel.items[1].path in panel.marked_paths
        assert panel.items[2].path in panel.marked_paths
        assert len(panel.marked_paths) == 2
        print("[OK] Test 1: Shift+Down successfully marks initial and next item")

        # Ще один Shift+Down
        panel.shift_select_down()
        # Виділені file_01, file_02, file_03, курсор на 3
        assert panel.get_current_index() == 3
        assert panel.items[3].path in panel.marked_paths
        assert len(panel.marked_paths) == 3
        print("[OK] Test 1.1: Consecutive Shift+Down extends selection to file_03")

        # -------------------------------------------------------------
        # ТЕСТ 2: Реверсивний Shift+Up (зняття виділення при русі назад)
        # -------------------------------------------------------------
        panel.shift_select_up()
        # Курсор повертається на 2, file_03 знімається з виділення!
        assert panel.get_current_index() == 2
        assert panel.items[3].path not in panel.marked_paths, "file_03 must be deselected when reversing"
        assert panel.items[1].path in panel.marked_paths
        assert panel.items[2].path in panel.marked_paths
        assert len(panel.marked_paths) == 2
        print("[OK] Test 2: Reversing with Shift+Up successfully deselects file_03")

        panel.shift_select_up()
        # Курсор повертається на 1, file_02 знімається з виділення
        assert panel.get_current_index() == 1
        assert panel.items[2].path not in panel.marked_paths, "file_02 must be deselected"
        assert panel.items[1].path in panel.marked_paths
        assert len(panel.marked_paths) == 1
        print("[OK] Test 2.1: Reversing to anchor leaves only initial file_01 selected")

        # -------------------------------------------------------------
        # ТЕСТ 3: Скидання anchor при звичайній навігації
        # -------------------------------------------------------------
        panel._reset_shift_anchor()
        panel.marked_paths.clear()
        panel._refresh_row_tags()

        # -------------------------------------------------------------
        # ТЕСТ 4: Shift+End (виділення від поточної позиції до кінця)
        # -------------------------------------------------------------
        panel.tree.selection_set("2")  # file_02
        panel.tree.focus("2")
        panel.shift_select_end()

        # Виділені файли від 2 до 5: file_02, file_03, file_04, file_05 (4 файли)
        assert panel.get_current_index() == 5
        assert panel.items[1].path not in panel.marked_paths, "file_01 should not be selected"
        for i in range(2, 6):
            assert panel.items[i].path in panel.marked_paths, f"file_{i:02d} must be selected"
        assert len(panel.marked_paths) == 4
        print("[OK] Test 4: Shift+End selects all items from cursor to the end")

        # -------------------------------------------------------------
        # ТЕСТ 5: Зняття виділення через Shift+End, коли всі вже виділені
        # -------------------------------------------------------------
        # Скидаємо anchor та курсор ставимо на 2
        panel._reset_shift_anchor()
        panel.tree.selection_set("2")
        panel.tree.focus("2")
        # Оскільки file_02..file_05 вже виділені, повторний Shift+End повинен зняти їхнє виділення!
        panel.shift_select_end()
        for i in range(2, 6):
            assert panel.items[i].path not in panel.marked_paths, f"file_{i:02d} must be deselected"
        assert len(panel.marked_paths) == 0
        print("[OK] Test 5: Shift+End on already-selected range successfully deselects all")

        # -------------------------------------------------------------
        # ТЕСТ 6: Shift+Home (виділення від поточної позиції до початку)
        # -------------------------------------------------------------
        panel._reset_shift_anchor()
        panel.tree.selection_set("4")  # file_04
        panel.tree.focus("4")
        panel.shift_select_home()

        # Курсор на 0 (..), виділені file_01, file_02, file_03, file_04 (елемент [..] не виділяється)
        assert panel.get_current_index() == 0
        assert panel.items[0].path not in panel.marked_paths, ".. must NEVER be marked"
        for i in range(1, 5):
            assert panel.items[i].path in panel.marked_paths, f"file_{i:02d} must be selected"
        assert panel.items[5].path not in panel.marked_paths, "file_05 must not be selected"
        assert len(panel.marked_paths) == 4
        print("[OK] Test 6: Shift+Home selects all items up to the top (skipping ..)")

        # -------------------------------------------------------------
        # ТЕСТ 7: Зняття виділення через Shift+Home, коли всі вже виділені
        # -------------------------------------------------------------
        panel._reset_shift_anchor()
        panel.tree.selection_set("4")  # file_04
        panel.tree.focus("4")
        panel.shift_select_home()
        for i in range(1, 5):
            assert panel.items[i].path not in panel.marked_paths, f"file_{i:02d} must be deselected"
        assert len(panel.marked_paths) == 0
        print("[OK] Test 7: Shift+Home on already-selected items successfully deselects all")

        # -------------------------------------------------------------
        # ТЕСТ 8: Збереження сторонніх виділених файлів
        # -------------------------------------------------------------
        panel._reset_shift_anchor()
        # Виділяємо file_05 окремо (наприклад, клавішею Space)
        panel.marked_paths.add(panel.items[5].path)

        panel.tree.selection_set("1")  # file_01
        panel.tree.focus("1")
        panel.shift_select_down()  # виділяє 1 і 2

        assert panel.items[1].path in panel.marked_paths
        assert panel.items[2].path in panel.marked_paths
        assert panel.items[5].path in panel.marked_paths, "file_05 must remain marked outside Shift range"
        assert len(panel.marked_paths) == 3

        # Реверс Shift+Up
        panel.shift_select_up()
        assert panel.items[2].path not in panel.marked_paths
        assert panel.items[1].path in panel.marked_paths
        assert panel.items[5].path in panel.marked_paths, "file_05 must still remain marked"
        assert len(panel.marked_paths) == 2
        print("[OK] Test 8: Pre-existing marked files outside Shift range are preserved")

        # -------------------------------------------------------------
        # ТЕСТ 9: Shift+Up з нижньої позиції (виділення вгору)
        # -------------------------------------------------------------
        panel._reset_shift_anchor()
        panel.marked_paths.clear()

        panel.tree.selection_set("4")  # file_04
        panel.tree.focus("4")

        panel.shift_select_up()  # виділяє 4 і 3, курсор на 3
        assert panel.get_current_index() == 3
        assert panel.items[4].path in panel.marked_paths
        assert panel.items[3].path in panel.marked_paths
        assert len(panel.marked_paths) == 2

        # Реверс Shift+Down
        panel.shift_select_down()  # курсор назад на 4, 3 знімається з виділення
        assert panel.get_current_index() == 4
        assert panel.items[3].path not in panel.marked_paths
        assert panel.items[4].path in panel.marked_paths
        assert len(panel.marked_paths) == 1
        print("[OK] Test 9: Upward Shift+Up selection and downward reversal works symmetrically")

        root.destroy()

    print("\nALL 9 SHIFT-SELECTION TESTS PASSED SUCCESSFULLY!")

if __name__ == "__main__":
    test_shift_selection_suite()
