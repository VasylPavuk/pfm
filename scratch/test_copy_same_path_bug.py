import os
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from services.fs_service import resolve_copy_target, get_unique_target_path, evaluate_copy_scope_and_conflicts
from services.task_runner import TaskRunner
from core import ui_dispatch

def test_copy_same_path_bug():
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp = Path(tmp_dir)

        # 1. Test folder with dots naming in resolve_copy_target
        folder_with_dot = tmp / "my.project.v1"
        folder_with_dot.mkdir()

        target1 = resolve_copy_target(folder_with_dot, tmp)
        assert target1 == tmp / "my.project.v1 - Копія", f"Expected 'my.project.v1 - Копія', got '{target1.name}'"

        # Create target1 on disk, next copy should be (2)
        target1.mkdir()
        target2 = resolve_copy_target(folder_with_dot, tmp)
        assert target2 == tmp / "my.project.v1 - Копія (2)", f"Expected 'my.project.v1 - Копія (2)', got '{target2.name}'"

        print("[OK] resolve_copy_target folder naming verified")

        # 2. Test file with dots in resolve_copy_target
        file_with_dot = tmp / "archive.tar.gz"
        file_with_dot.write_text("tar gz content")

        file_target1 = resolve_copy_target(file_with_dot, tmp)
        assert file_target1 == tmp / "archive.tar - Копія.gz", f"Expected 'archive.tar - Копія.gz', got '{file_target1.name}'"

        file_target1.write_text("copy 1")
        file_target2 = resolve_copy_target(file_with_dot, tmp)
        assert file_target2 == tmp / "archive.tar - Копія (2).gz", f"Expected 'archive.tar - Копія (2).gz', got '{file_target2.name}'"

        # File without extension
        file_no_ext = tmp / "Makefile"
        file_no_ext.write_text("make")
        no_ext_target = resolve_copy_target(file_no_ext, tmp)
        assert no_ext_target == tmp / "Makefile - Копія"

        print("[OK] resolve_copy_target file naming verified")

        # 3. Test get_unique_target_path for folder with dots
        unique_folder = get_unique_target_path(folder_with_dot)
        assert unique_folder == tmp / "my.project.v1 (1)", f"Expected 'my.project.v1 (1)', got '{unique_folder.name}'"

        print("[OK] get_unique_target_path for folder with dots verified")

        # 4. Test evaluate_copy_scope_and_conflicts when copying folder in same directory
        # Inside folder_with_dot, add some nested files
        (folder_with_dot / "sub").mkdir()
        (folder_with_dot / "sub" / "fileA.txt").write_text("file A")
        (folder_with_dot / "fileB.txt").write_text("file B")

        # Evaluating copy to tmp (same directory as folder_with_dot)
        res = evaluate_copy_scope_and_conflicts([folder_with_dot], tmp)
        assert res is not None
        assert res["total_files"] == 2
        # Crucial check: conflict_files must be 0, NOT 2!
        assert res["conflict_files"] == 0, f"Expected 0 conflicts when copying to same place, got {res['conflict_files']}"

        print("[OK] evaluate_copy_scope_and_conflicts has 0 false conflicts for same-path folder copy")

        # 5. Test TaskRunner.copy_items copying folder with dots in same directory
        done_event = threading.Event()
        result = {}

        def on_done(success, err):
            result["success"] = success
            result["err"] = err
            done_event.set()

        # Copy folder_with_dot into tmp
        # Since target1 (my.project.v1 - Копія) already exists, it should create my.project.v1 - Копія (2)
        TaskRunner.copy_items(
            items=[folder_with_dot],
            dest_folder=tmp,
            conflict_mode="ask",
            ask_conflict_callback=lambda s, t: "skip",
            on_progress=lambda *args: None,
            on_complete=on_done,
            cancel_event=threading.Event()
        )

        for _ in range(50):
            while not ui_dispatch._queue.empty():
                try:
                    ui_dispatch._queue.get_nowait()()
                except Exception:
                    pass
            if done_event.is_set():
                break
            time.sleep(0.05)

        assert result.get("success") is True, f"Copy failed: {result.get('err')}"
        copied_folder = tmp / "my.project.v1 - Копія (2)"
        assert copied_folder.exists()
        assert (copied_folder / "fileB.txt").read_text() == "file B"
        assert (copied_folder / "sub" / "fileA.txt").read_text() == "file A"

        print("[OK] TaskRunner.copy_items successfully copied folder into same place with correct name and nested contents")

    print("\nALL BUG 2.4 TESTS PASSED SUCCESSFULLY!")

if __name__ == "__main__":
    test_copy_same_path_bug()
