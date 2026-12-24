import os
import sys
sys.path.insert(0, os.path.abspath("."))
import time
import tempfile
import threading
from pathlib import Path
from services.task_runner import TaskRunner
from core import ui_dispatch

def test_skip_all():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        src = p / "src"
        dest = p / "dest"
        src.mkdir()
        dest.mkdir()

        # Файли
        (src / "file1.txt").write_text("file 1 content")
        (src / "file2.txt").write_text("file 2 content")
        (src / "file3.txt").write_text("file 3 content")

        # В dest вже є file1.txt
        (dest / "file1.txt").write_text("old file 1")

        items = [src / "file1.txt", src / "file2.txt", src / "file3.txt"]

        completed = threading.Event()
        result_holder = {}

        def on_complete(success, err):
            result_holder["success"] = success
            result_holder["error"] = err
            completed.set()

        cancel_ev = threading.Event()
        prog_calls = []

        def on_progress(*args):
            prog_calls.append(args)

        # Test 1: окремі файли з skip_all
        TaskRunner.copy_items(
            items=items,
            dest_folder=dest,
            conflict_mode="skip_all",
            ask_conflict_callback=lambda s, d: "skip_all",
            on_progress=on_progress,
            on_complete=on_complete,
            cancel_event=cancel_ev
        )

        for _ in range(50):
            while not ui_dispatch._queue.empty():
                try:
                    ui_dispatch._queue.get_nowait()()
                except Exception:
                    pass
            if completed.is_set():
                break
            time.sleep(0.05)

        print("Test 1 (individual files): Completed =", completed.is_set())
        assert (dest / "file1.txt").read_text() == "old file 1"
        assert (dest / "file2.txt").exists()
        assert (dest / "file3.txt").exists()

        # Test 2: Папка з файлами, частина з яких існує в dest (skip_all від початку)
        src_folder = p / "folder_src"
        src_folder.mkdir()
        (src_folder / "existing.txt").write_text("new version of existing")
        (src_folder / "brand_new.txt").write_text("brand new file")

        dest_folder = dest / "folder_src"
        dest_folder.mkdir()
        (dest_folder / "existing.txt").write_text("original existing")

        completed.clear()
        result_holder.clear()

        TaskRunner.copy_items(
            items=[src_folder],
            dest_folder=dest,
            conflict_mode="skip_all",
            ask_conflict_callback=lambda s, d: "skip_all",
            on_progress=on_progress,
            on_complete=on_complete,
            cancel_event=cancel_ev
        )

        for _ in range(50):
            while not ui_dispatch._queue.empty():
                try:
                    ui_dispatch._queue.get_nowait()()
                except Exception:
                    pass
            if completed.is_set():
                break
            time.sleep(0.05)

        print("Test 2 (folder with existing folder): Completed =", completed.is_set())
        assert (dest_folder / "existing.txt").read_text() == "original existing"
        assert (dest_folder / "brand_new.txt").exists()

        # Test 3: Папка з файлами в режимі "ask", де користувач обирає "skip_all" при першому конфлікті
        src_folder3 = p / "folder_src3"
        src_folder3.mkdir()
        (src_folder3 / "ex1.txt").write_text("new ex1")
        (src_folder3 / "ex2.txt").write_text("new ex2")
        (src_folder3 / "new1.txt").write_text("new file 1")

        dest_folder3 = dest / "folder_src3"
        dest_folder3.mkdir()
        (dest_folder3 / "ex1.txt").write_text("orig ex1")
        (dest_folder3 / "ex2.txt").write_text("orig ex2")

        completed.clear()
        result_holder.clear()

        ask_calls = []
        def ask_cb(s, d):
            ask_calls.append((s.name, d.name))
            return "skip_all"

        TaskRunner.copy_items(
            items=[src_folder3],
            dest_folder=dest,
            conflict_mode="ask",
            ask_conflict_callback=ask_cb,
            on_progress=on_progress,
            on_complete=on_complete,
            cancel_event=cancel_ev
        )

        for _ in range(50):
            while not ui_dispatch._queue.empty():
                try:
                    ui_dispatch._queue.get_nowait()()
                except Exception:
                    pass
            if completed.is_set():
                break
            time.sleep(0.05)

        print("Test 3 (ask -> skip_all in folder): Completed =", completed.is_set())
        print("Ask calls count:", len(ask_calls))
        assert len(ask_calls) == 1, f"Expected ask to be called exactly once, but called {len(ask_calls)} times"
        assert (dest_folder3 / "ex1.txt").read_text() == "orig ex1"
        assert (dest_folder3 / "ex2.txt").read_text() == "orig ex2"
        assert (dest_folder3 / "new1.txt").exists()

        print("ALL SKIP_ALL TESTS PASSED SUCCESSFULLY!")

if __name__ == "__main__":
    test_skip_all()
