import os
import sys
import time
import tempfile
import shutil
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from services.fs_service import should_overwrite_file, get_unique_target_path
from services.task_runner import TaskRunner
from ui.dialogs.conflict_dialog import ConflictDialog
import tkinter as tk

def test_overwrite_modes():
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp = Path(tmp_dir)
        src_dir = tmp / "src"
        dest_dir = tmp / "dest"
        src_dir.mkdir()
        dest_dir.mkdir()

        # 1. Test should_overwrite_file
        f_src = src_dir / "test1.txt"
        f_dst = dest_dir / "test1.txt"

        f_src.write_text("Hello source newer and bigger", encoding="utf-8")
        f_dst.write_text("Old", encoding="utf-8")

        # Set timestamps: src newer than dst
        now = time.time()
        os.utime(f_dst, (now - 100, now - 100))
        os.utime(f_src, (now, now))

        # overwrite_older: src is newer -> True
        assert should_overwrite_file(f_src, f_dst, "overwrite_older") is True

        # overwrite_smaller: dst is 3 bytes, src is 29 bytes -> dst is smaller -> True
        assert should_overwrite_file(f_src, f_dst, "overwrite_smaller") is True

        # overwrite_different: different size and mtime -> True
        assert should_overwrite_file(f_src, f_dst, "overwrite_different") is True

        # Now make dst newer and bigger
        f_dst.write_text("A very long destination file content that is bigger", encoding="utf-8")
        os.utime(f_dst, (now + 100, now + 100))

        # overwrite_older: src is older than dst -> False
        assert should_overwrite_file(f_src, f_dst, "overwrite_older") is False

        # overwrite_smaller: dst is bigger than src -> False
        assert should_overwrite_file(f_src, f_dst, "overwrite_smaller") is False

        # overwrite_different: still different -> True
        assert should_overwrite_file(f_src, f_dst, "overwrite_different") is True

        print("[OK] should_overwrite_file logic verified")

        # 2. Test get_unique_target_path
        target_orig = dest_dir / "unique.txt"
        assert get_unique_target_path(target_orig) == target_orig

        target_orig.write_text("1")
        assert get_unique_target_path(target_orig) == dest_dir / "unique (1).txt"

        (dest_dir / "unique (1).txt").write_text("2")
        assert get_unique_target_path(target_orig) == dest_dir / "unique (2).txt"

        print("[OK] get_unique_target_path verified")

        # 3. Test TaskRunner with overwrite_older
        # Setup:
        # src: f_older.txt (mtime = now - 50), f_newer.txt (mtime = now)
        # dest: f_older.txt (mtime = now), f_newer.txt (mtime = now - 50)
        t_src = tmp / "task_src"
        t_dest = tmp / "task_dest"
        t_src.mkdir()
        t_dest.mkdir()

        (t_src / "f_older.txt").write_text("src older content")
        (t_dest / "f_older.txt").write_text("dest newer content")
        os.utime(t_src / "f_older.txt", (now - 50, now - 50))
        os.utime(t_dest / "f_older.txt", (now, now))

        (t_src / "f_newer.txt").write_text("src newer content")
        (t_dest / "f_newer.txt").write_text("dest older content")
        os.utime(t_src / "f_newer.txt", (now, now))
        os.utime(t_dest / "f_newer.txt", (now - 50, now - 50))

        done_event = threading.Event()
        result = {}

        def on_done(success, err):
            result["success"] = success
            result["err"] = err
            done_event.set()

        TaskRunner.copy_items(
            items=[t_src / "f_older.txt", t_src / "f_newer.txt"],
            dest_folder=t_dest,
            conflict_mode="overwrite_older",
            ask_conflict_callback=lambda s, t: "skip",
            on_progress=lambda *args: None,
            on_complete=on_done,
            cancel_event=threading.Event()
        )

        for _ in range(50):
            from core import ui_dispatch
            while not ui_dispatch._queue.empty():
                try:
                    ui_dispatch._queue.get_nowait()()
                except Exception:
                    pass
            if done_event.is_set():
                break
            time.sleep(0.05)

        assert result.get("success") is True

        # f_older.txt on dest should NOT be overwritten (kept "dest newer content")
        assert (t_dest / "f_older.txt").read_text() == "dest newer content"
        # f_newer.txt on dest SHOULD be overwritten (became "src newer content")
        assert (t_dest / "f_newer.txt").read_text() == "src newer content"

        print("[OK] TaskRunner copy_items with overwrite_older verified")

        # 4. Test TaskRunner with rename_new
        r_src = tmp / "rename_src"
        r_dest = tmp / "rename_dest"
        r_src.mkdir()
        r_dest.mkdir()

        (r_src / "file.txt").write_text("from src")
        (r_dest / "file.txt").write_text("existing in dest")

        done_event2 = threading.Event()
        result2 = {}

        def on_done2(success, err):
            result2["success"] = success
            result2["err"] = err
            done_event2.set()

        TaskRunner.copy_items(
            items=[r_src / "file.txt"],
            dest_folder=r_dest,
            conflict_mode="rename_new",
            ask_conflict_callback=lambda s, t: "skip",
            on_progress=lambda *args: None,
            on_complete=on_done2,
            cancel_event=threading.Event()
        )

        for _ in range(50):
            from core import ui_dispatch
            while not ui_dispatch._queue.empty():
                try:
                    ui_dispatch._queue.get_nowait()()
                except Exception:
                    pass
            if done_event2.is_set():
                break
            time.sleep(0.05)

        assert result2.get("success") is True
        # Both files exist!
        assert (r_dest / "file.txt").read_text() == "existing in dest"
        assert (r_dest / "file (1).txt").read_text() == "from src"

        print("[OK] TaskRunner copy_items with rename_new verified")

    # 5. Test ConflictDialog buttons and results
    root = tk.Tk()
    root.withdraw()
    theme = {
        "bg": "#ffffff", "fg": "#000000", "header_bg": "#f0f0f0", "header_fg": "#000000",
        "panel_bg": "#f9f9f9", "panel_fg": "#000000", "select_bg": "#0078d7", "select_fg": "#ffffff",
        "toolbar_bg": "#e0e0e0", "toolbar_fg": "#000000", "toolbar_btn_bg": "#d0d0d0",
        "font_family": "Segoe UI", "font_size": 9
    }

    src_p = Path("src_dummy.txt")
    dst_p = Path("dst_dummy.txt")
    dlg = ConflictDialog(root, src_p, dst_p, theme)
    root.update()

    # Verify buttons exist in dlg
    # Choose overwrite_older
    dlg._choose("overwrite_older")
    assert dlg.result == "overwrite_older"
    print("[OK] ConflictDialog button action overwrite_older verified")

    root.destroy()
    print("ALL OVERWRITE MODES AND CONFLICT DIALOG TESTS PASSED!")

if __name__ == "__main__":
    test_overwrite_modes()