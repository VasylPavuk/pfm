import os
import sys
import tempfile
import tkinter as tk
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

from services.batch_rename_service import BatchRenameService, RenamePlan, RenameConflict
from ui.dialogs.batch_rename_dialog import BatchRenameDialog

def test_batch_rename_regex_logic():
    with tempfile.TemporaryDirectory() as tmp_dir, \
         patch("tkinter.messagebox.showinfo"), \
         patch("tkinter.messagebox.showwarning"):
        tmp = Path(tmp_dir)

        f1 = tmp / "photo_001.jpg"
        f2 = tmp / "photo_002.jpg"
        f3 = tmp / "photo_003.png"
        existing = tmp / "image_001.jpg"

        f1.write_text("1")
        f2.write_text("2")
        f3.write_text("3")
        existing.write_text("existing")

        files = [f1, f2, f3]

        # 1. Test Conflict: Renaming to already existing file on disk (EXISTS_ON_DISK)
        # photo_001.jpg -> image_001.jpg (which exists!)
        plans, conflicts = BatchRenameService.evaluate(
            paths=files,
            search_regex=r"^photo_(.*)$",
            replace_template=r"image_\1"
        )
        assert len(conflicts) == 1, f"Expected 1 conflict, got {len(conflicts)}"
        assert conflicts[0].conflict_type == "EXISTS_ON_DISK"
        assert conflicts[0].original_name == "photo_001.jpg"
        assert "існує на диску" in conflicts[0].reason
        print("[OK] Test 1: Conflict with existing file on disk correctly detected")

        # 2. Test Conflict: Multiple files renaming to the same name (COLLISION)
        # photo_001.jpg and photo_002.jpg both renaming to same.jpg
        plans, conflicts = BatchRenameService.evaluate(
            paths=[f1, f2],
            search_regex=r"^photo_.*$",
            replace_template=r"same.jpg"
        )
        assert len(conflicts) == 2, f"Expected 2 collision conflicts, got {len(conflicts)}"
        assert conflicts[0].conflict_type == "COLLISION"
        assert conflicts[1].conflict_type == "COLLISION"
        assert "Колізія" in conflicts[0].reason
        print("[OK] Test 2: Collision (multiple files to one name) correctly detected")

        # 3. Test Invalid Windows name (invalid chars, trailing space/dot)
        plans, conflicts = BatchRenameService.evaluate(
            paths=[f1],
            search_regex=r"^photo_001\.jpg$",
            replace_template=r"bad_name?.jpg"
        )
        assert len(conflicts) == 1
        assert conflicts[0].conflict_type == "INVALID_NAME"
        print("[OK] Test 3: Invalid Windows characters correctly rejected")

        # 4. Test Success: No conflicts found -> plans ready
        plans, conflicts = BatchRenameService.evaluate(
            paths=[f1, f2, f3],
            search_regex=r"^photo_(\d+)\.(jpg|png)$",
            replace_template=r"vacation_\1.\2"
        )
        assert len(conflicts) == 0, f"Expected 0 conflicts, got {len(conflicts)}"
        assert len(plans) == 3
        assert plans[0].new_name == "vacation_001.jpg"
        assert plans[1].new_name == "vacation_002.jpg"
        assert plans[2].new_name == "vacation_003.png"
        print("[OK] Test 4: Conflict-free evaluation produces correct RenamePlan")

        # 5. Test Execution: Renaming files on disk
        success, errors, tx = BatchRenameService.execute_rename(plans)
        assert success == 3
        assert len(errors) == 0
        assert (tmp / "vacation_001.jpg").exists()
        assert (tmp / "vacation_002.jpg").exists()
        assert (tmp / "vacation_003.png").exists()
        assert not f1.exists()
        print("[OK] Test 5: Two-phase safe rename executed successfully on disk")

        # 6. Test Rollback (Undo)
        rolled_back, rb_errs = BatchRenameService.rollback(tx)
        assert rolled_back == 3
        assert f1.exists()
        assert f2.exists()
        assert f3.exists()
        assert not (tmp / "vacation_001.jpg").exists()
        print("[OK] Test 6: Rollback (Undo) restored original files on disk")


from unittest.mock import patch

def test_batch_rename_dialog_ui():
    root = tk.Tk()
    root.withdraw()

    theme = {
        "bg": "#ffffff", "fg": "#000000", "header_bg": "#f0f0f0", "header_fg": "#000000",
        "panel_bg": "#f9f9f9", "panel_fg": "#000000", "select_bg": "#0078d7", "select_fg": "#ffffff",
        "toolbar_bg": "#e0e0e0", "toolbar_fg": "#000000", "toolbar_btn_bg": "#d0d0d0",
        "font_family": "Segoe UI", "font_size": 9
    }

    with tempfile.TemporaryDirectory() as tmp_dir, \
         patch("tkinter.messagebox.showinfo"), \
         patch("tkinter.messagebox.showwarning"):
        tmp = Path(tmp_dir)
        a = tmp / "item_a.txt"
        b = tmp / "item_b.txt"
        target_dup = tmp / "dest_a.txt"
        a.write_text("a")
        b.write_text("b")
        target_dup.write_text("dup")

        dlg = BatchRenameDialog(root, [a, b], theme)
        root.update()

        # Check initial state
        assert dlg.btn_apply["state"] == "disabled"

        # Case 1: Conflict trigger (item_a.txt -> dest_a.txt which exists)
        dlg.entry_regex.insert(0, r"^item_([a-z])\.txt$")
        dlg.entry_replace.insert(0, r"dest_\1.txt")
        dlg._evaluate()
        root.update()

        # Must have conflict and apply button disabled
        assert dlg.btn_apply["state"] == "disabled"
        assert len(dlg.current_conflicts) == 1
        children = dlg.tree.get_children()
        assert len(children) == 1  # 1 conflict listed in tree
        print("[OK] UI Test 1: Conflict shows in Treeview and disables rename button")

        # Case 2: Resolve conflict to unique pattern
        dlg.entry_replace.delete(0, tk.END)
        dlg.entry_replace.insert(0, r"renamed_\1.txt")
        dlg._evaluate()
        root.update()

        assert dlg.btn_apply["state"] == "normal"
        assert len(dlg.current_conflicts) == 0
        assert len(dlg.current_plans) == 2
        children = dlg.tree.get_children()
        assert len(children) == 2  # 2 ready items in tree
        print("[OK] UI Test 2: Valid pattern enables rename button and shows ready preview")

        # Case 3: Execute rename
        dlg._on_execute()
        root.update()

        assert (tmp / "renamed_a.txt").exists()
        assert (tmp / "renamed_b.txt").exists()
        assert not a.exists()
        assert dlg.btn_undo["state"] == "normal"
        print("[OK] UI Test 3: Renaming executed from UI and undo enabled")

        # Case 4: Undo from UI
        dlg._on_undo()
        root.update()

        assert a.exists()
        assert b.exists()
        assert not (tmp / "renamed_a.txt").exists()
        print("[OK] UI Test 4: Undo from UI restored files")

        dlg._on_close()

    root.destroy()
    print("\nALL BATCH RENAME REGEX TESTS PASSED SUCCESSFULLY!")

if __name__ == "__main__":
    test_batch_rename_regex_logic()
    test_batch_rename_dialog_ui()
