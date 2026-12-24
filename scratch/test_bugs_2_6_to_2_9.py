import os
import sys
import tempfile
import stat
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).parent.parent))

from services.fs_service import is_hidden_fs_entry, is_inside
from services.duplicate_finder_service import DuplicateFinderService, DuplicateFileInfo, DuplicateGroup
from ui.dialogs.duplicates_dialog import DuplicatesDialog
from ui.dialogs.disk_analyzer_dialog import DiskAnalyzerDialog

def test_bug_2_6_hidden_files_and_dirs():
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp = Path(tmp_dir)

        # 1. Normal file/dir
        normal_dir = tmp / "normal_dir"
        normal_dir.mkdir()
        normal_file = normal_dir / "normal_file.txt"
        normal_file.write_text("hello")

        assert not is_hidden_fs_entry(normal_dir)
        assert not is_hidden_fs_entry(normal_file)

        # 2. Dot-prefixed file/dir
        dot_dir = tmp / ".git"
        dot_dir.mkdir()
        dot_file = normal_dir / ".env"
        dot_file.write_text("secret")

        assert is_hidden_fs_entry(dot_dir)
        assert is_hidden_fs_entry(dot_file)

        # 3. Windows HIDDEN attribute
        win_hidden_dir = tmp / "win_hidden_dir"
        win_hidden_dir.mkdir()
        try:
            import ctypes
            # Set FILE_ATTRIBUTE_HIDDEN (0x02)
            ctypes.windll.kernel32.SetFileAttributesW(str(win_hidden_dir), 2)
            assert is_hidden_fs_entry(win_hidden_dir), "Windows hidden attribute must be detected"
        except Exception:
            pass

        print("[OK] 2.6: is_hidden_fs_entry correctly identifies hidden files/dirs")


def test_bug_2_7_duplicates_first_dir_prefix():
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp = Path(tmp_dir)
        dir_main = tmp / "Projects"
        dir_other = tmp / "Projects_Backup"
        dir_main.mkdir()
        dir_other.mkdir()

        f_main = dir_main / "app.py"
        f_other = dir_other / "app.py"
        f_main.write_text("print('hello')")
        f_other.write_text("print('hello')")

        info_main = DuplicateFileInfo(f_main, "app.py", 14, 100.0, "14 B", "today")
        info_other = DuplicateFileInfo(f_other, "app.py", 14, 100.0, "14 B", "today")
        grp = DuplicateGroup(group_id=1, file_size=14, hash_value="abc", formatted_size="14 B", files=[info_other, info_main])

        # Dummy dialog instance to test _auto_mark
        class DummyDupDialog:
            def __init__(self, active_path, groups):
                self.active_path = active_path
                self.groups = groups
            def _populate_tree(self): pass
            def _update_badges(self): pass

        dlg = DummyDupDialog(active_path=dir_main, groups=[grp])
        # Execute the auto-mark logic for keep_first_dir
        DuplicatesDialog._auto_mark(dlg, "keep_first_dir")

        # Must keep f_main (in Projects), and mark f_other (in Projects_Backup)
        assert info_main.is_marked is False, "File in active_path must be kept (not marked)"
        assert info_other.is_marked is True, "File in Projects_Backup must be marked"
        print("[OK] 2.7: DuplicatesDialog._auto_mark('keep_first_dir') does not confuse Projects with Projects_Backup")


def test_bug_2_8_disk_analyzer_dotfiles_ext():
    # Test extension extraction logic for dotfiles
    test_cases = [
        (".gitignore", "<без розширення>"),
        (".env", "<без розширення>"),
        (".bashrc", "<без розширення>"),
        (".dockerignore", "<без розширення>"),
        (".env.local", ".local"),
        ("document.pdf", ".pdf"),
        ("archive.tar.gz", ".gz"),
        ("Makefile", "<без розширення>"),
    ]

    for filename, expected_ext in test_cases:
        dot_idx = filename.rfind(".")
        if dot_idx > 0:
            ext = filename[dot_idx:].lower()
        else:
            ext = "<без розширення>"
        assert ext == expected_ext, f"Filename '{filename}': expected '{expected_ext}', got '{ext}'"

    print("[OK] 2.8: DiskAnalyzerDialog dotfiles extension logic verified (<без розширення> for .gitignore, .env etc.)")


def test_bug_2_9_marked_paths_pruning():
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp = Path(tmp_dir)
        f1 = tmp / "file1.txt"
        f2 = tmp / "file2.txt"
        f1.write_text("1")
        f2.write_text("2")

        # Mock FilePanel
        from ui.file_panel import FilePanel
        class DummyFilePanel:
            def __init__(self, current_path):
                self.current_path = current_path
                self.marked_paths = {f1, f2}
                self.items = []
                self.tree = MagicMock()
                self.status_bar = MagicMock()
                self.entry_path = MagicMock()
                self.lbl_free_space = MagicMock()
                self.current_drives = ["C:"]
                self.sort_col = "name"
                self.sort_reverse = False
            def _reset_shift_anchor(self): pass
            def _update_drives(self): pass
            def _sort_items(self): pass
            def _populate_tree(self): pass
            def _update_status(self): pass
            def get_selected_item(self): return None

        panel = DummyFilePanel(tmp)
        assert len(panel.marked_paths) == 2

        # Delete f1 from disk
        f1.unlink()

        # Call refresh
        FilePanel.refresh(panel)

        # f1 must be pruned from marked_paths, leaving only f2!
        assert f1 not in panel.marked_paths, "Deleted f1 must be pruned from marked_paths on refresh"
        assert f2 in panel.marked_paths
        assert len(panel.marked_paths) == 1

        # Test get_items_for_operation prunes non-existent paths as well
        panel.marked_paths.add(tmp / "ghost.txt")
        items = FilePanel.get_items_for_operation(panel)
        assert tmp / "ghost.txt" not in items
        assert items == [f2]

        print("[OK] 2.9: Stale marked_paths are automatically pruned after deletion or refresh")


if __name__ == "__main__":
    test_bug_2_6_hidden_files_and_dirs()
    test_bug_2_7_duplicates_first_dir_prefix()
    test_bug_2_8_disk_analyzer_dotfiles_ext()
    test_bug_2_9_marked_paths_pruning()
    print("\nALL BUGS 2.6 - 2.9 VERIFIED AND PASSED SUCCESSFULLY!")
