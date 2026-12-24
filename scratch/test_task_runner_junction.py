import os
import sys
sys.path.insert(0, os.path.abspath("."))
import time
import tempfile
import threading
from pathlib import Path
from services.task_runner import TaskRunner
from services.fs_service import is_link_or_junction
from core import ui_dispatch

def test_task_runner_junction_copy():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        src_root = p / "source"
        dest_root = p / "dest"
        src_root.mkdir()
        dest_root.mkdir()

        # Створюємо реальну папку з файлом
        real_dir = p / "real_dir"
        real_dir.mkdir()
        (real_dir / "secret.txt").write_text("top secret junction data", encoding="utf-8")

        # 1. Top-level junction
        top_junction = src_root / "top_junc"
        import _winapi
        _winapi.CreateJunction(str(real_dir), str(top_junction))

        # 2. Папка, що містить всередині вкладений junction
        container = src_root / "container_dir"
        container.mkdir()
        (container / "regular.txt").write_text("regular file", encoding="utf-8")
        nested_junction = container / "nested_junc"
        _winapi.CreateJunction(str(real_dir), str(nested_junction))

        assert is_link_or_junction(top_junction), "top_junction must be recognized as link/junction"
        assert is_link_or_junction(nested_junction), "nested_junction must be recognized as link/junction"

        # Запускаємо TaskRunner.copy_items
        completed = threading.Event()
        result_holder = {}

        def on_complete(success, err):
            result_holder["success"] = success
            result_holder["error"] = err
            completed.set()

        cancel_ev = threading.Event()
        t = TaskRunner.copy_items(
            items=[top_junction, container],
            dest_folder=dest_root,
            conflict_mode="overwrite",
            ask_conflict_callback=lambda s, d: "overwrite",
            on_progress=lambda *a: None,
            on_complete=on_complete,
            cancel_event=cancel_ev
        )

        # Очікуємо виконання
        for _ in range(50):
            while not ui_dispatch._queue.empty():
                try:
                    ui_dispatch._queue.get_nowait()()
                except Exception:
                    pass
            if completed.is_set():
                break
            time.sleep(0.05)

        while not ui_dispatch._queue.empty():
            try:
                ui_dispatch._queue.get_nowait()()
            except Exception:
                pass

        print("Task completed:", completed.is_set())
        print("Result:", result_holder)

        assert result_holder.get("success") is True, f"Copying junctions failed: {result_holder.get('error')}"

        # Перевіряємо результати в dest_root
        copied_top_junc = dest_root / "top_junc"
        copied_container = dest_root / "container_dir"
        copied_nested_junc = copied_container / "nested_junc"
        copied_regular = copied_container / "regular.txt"

        assert copied_top_junc.exists(), "copied_top_junc must exist"
        assert is_link_or_junction(copied_top_junc), "copied_top_junc must be a link/junction"
        assert (copied_top_junc / "secret.txt").read_text(encoding="utf-8") == "top secret junction data"

        assert copied_container.exists(), "copied_container must exist"
        assert copied_regular.read_text(encoding="utf-8") == "regular file"
        assert copied_nested_junc.exists(), "copied_nested_junc must exist"
        assert is_link_or_junction(copied_nested_junc), "copied_nested_junc must be a link/junction"
        assert (copied_nested_junc / "secret.txt").read_text(encoding="utf-8") == "top secret junction data"

        print("ALL TASK RUNNER JUNCTION TESTS PASSED!")

if __name__ == "__main__":
    test_task_runner_junction_copy()

