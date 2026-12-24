"""
Тест механізму переривання (скасування) копіювання файлів та каталогів у TaskRunner.
"""
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import ui_dispatch
from services.task_runner import TaskRunner, copy_file_cancellable, copy_dir_cancellable

def test_copy_cancellation():
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        src_dir = tmp_path / "src"
        dst_dir = tmp_path / "dst"
        src_dir.mkdir()
        dst_dir.mkdir()

        # 1. Створюємо великий файл (25 МБ) для тестування переривання
        big_file = src_dir / "large_file.dat"
        chunk_1mb = b"X" * (1024 * 1024)
        with open(big_file, "wb") as f:
            for _ in range(25):
                f.write(chunk_1mb)

        target_file = dst_dir / "large_file.dat"

        # Тест 1: Переривання copy_file_cancellable під час передачі
        cancel_ev = threading.Event()
        chunks_seen = []

        def on_chunk(copied, total):
            chunks_seen.append(copied)
            if len(chunks_seen) >= 3:
                # Перериваємо після запису 3 МБ
                cancel_ev.set()

        success = copy_file_cancellable(big_file, target_file, cancel_ev, on_chunk)
        assert success is False, "Copying must return False when cancelled"
        assert not target_file.exists(), "Target file must be removed after cancellation to avoid corrupted file"
        print("[OK] copy_file_cancellable aborts immediately and cleans up partial file")

        # Тест 2: Повне копіювання без скасування
        cancel_ev_none = threading.Event()
        success_full = copy_file_cancellable(big_file, target_file, cancel_ev_none)
        assert success_full is True, "Copying must succeed when not cancelled"
        assert target_file.exists(), "Target file must exist after full copy"
        assert target_file.stat().st_size == big_file.stat().st_size, "File sizes must match"
        target_file.unlink()
        print("[OK] copy_file_cancellable succeeds completely when not cancelled")

        # Тест 3: TaskRunner.copy_items з перериванням
        cancel_ev_tr = threading.Event()
        completed_results = []
        progress_calls = []

        def on_prog(msg, pct):
            progress_calls.append((msg, pct))
            # Скасовуємо на першому ж прогресі
            if pct > 0.05:
                cancel_ev_tr.set()

        def on_done(success, err):
            completed_results.append((success, err))

        TaskRunner.copy_items(
            items=[big_file],
            dest_folder=dst_dir,
            conflict_mode="overwrite_all",
            ask_conflict_callback=lambda s, t: "overwrite",
            on_progress=on_prog,
            on_complete=on_done,
            cancel_event=cancel_ev_tr
        )

        # Очікуємо завершення та прокачуємо ui_dispatch чергу
        start_t = time.time()
        while not completed_results and (time.time() - start_t < 5.0):
            while not ui_dispatch._queue.empty():
                ui_dispatch._queue.get_nowait()()
            time.sleep(0.01)

        while not ui_dispatch._queue.empty():
            ui_dispatch._queue.get_nowait()()

        assert len(completed_results) == 1, "on_done must be called exactly once"
        suc, err = completed_results[0]
        assert suc is False, "Result must be False on cancellation"
        assert "скасовано" in err.lower() or "перервано" in err.lower()
        assert not (dst_dir / "large_file.dat").exists(), "Partial file must be deleted"
        print("[OK] TaskRunner.copy_items successfully aborts and reports cancellation")

        # Тест 4: Переривання копіювання папки з багатьма файлами
        folder_src = src_dir / "my_folder"
        folder_src.mkdir()
        for i in range(10):
            (folder_src / f"sub_{i}.dat").write_bytes(chunk_1mb * 2)

        folder_dst = dst_dir / "my_folder"
        cancel_ev_dir = threading.Event()
        dir_res = []

        def on_prog_dir(msg, pct):
            if pct > 0.1:
                cancel_ev_dir.set()

        def on_done_dir(success, err):
            dir_res.append((success, err))

        TaskRunner.copy_items(
            items=[folder_src],
            dest_folder=dst_dir,
            conflict_mode="overwrite_all",
            ask_conflict_callback=lambda s, t: "overwrite",
            on_progress=on_prog_dir,
            on_complete=on_done_dir,
            cancel_event=cancel_ev_dir
        )

        start_t = time.time()
        while not dir_res and (time.time() - start_t < 5.0):
            while not ui_dispatch._queue.empty():
                ui_dispatch._queue.get_nowait()()
            time.sleep(0.01)

        while not ui_dispatch._queue.empty():
            ui_dispatch._queue.get_nowait()()

        assert len(dir_res) == 1, "on_done must be called for folder copy"
        d_suc, d_err = dir_res[0]
        assert d_suc is False, "Folder copy must report False on cancellation"
        print("[OK] TaskRunner.copy_items handles folder copy cancellation cleanly")

    print("\nALL COPY CANCELLATION TESTS PASSED!")

if __name__ == "__main__":
    test_copy_cancellation()
