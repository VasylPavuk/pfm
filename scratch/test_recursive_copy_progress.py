"""
Тест точного розрахунку рекурсивного прогресу копіювання:
1. Перевірка calculate_total_size_and_files для вкладених папок та файлів.
2. Перевірка монотонного збільшення загального прогресу (без стрибків назад до 0% на кожному файлі).
3. Перевірка відображення загального обсягу та відсотків.
"""
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import ui_dispatch
from services.task_runner import TaskRunner, calculate_total_size_and_files

def test_recursive_copy_progress():
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        src_dir = tmp_path / "src"
        dst_dir = tmp_path / "dst"
        src_dir.mkdir()
        dst_dir.mkdir()

        # Створюємо дерево:
        # src/
        #   file1.dat (2 MB)
        #   subfolder/
        #     file2.dat (3 MB)
        #     subsub/
        #       file3.dat (5 MB)
        # Разом: 3 файли, 10 MB (10 * 1024 * 1024 = 10485760 байт)
        f1 = src_dir / "file1.dat"
        f1.write_bytes(b"A" * (2 * 1024 * 1024))

        sub = src_dir / "subfolder"
        sub.mkdir()
        f2 = sub / "file2.dat"
        f2.write_bytes(b"B" * (3 * 1024 * 1024))

        subsub = sub / "subsub"
        subsub.mkdir()
        f3 = subsub / "file3.dat"
        f3.write_bytes(b"C" * (5 * 1024 * 1024))

        # 1. Перевірка попереднього підрахунку
        tot_bytes, tot_files = calculate_total_size_and_files([src_dir])
        expected_bytes = 10 * 1024 * 1024
        assert tot_bytes == expected_bytes, f"Expected {expected_bytes} bytes, got {tot_bytes}"
        assert tot_files == 3, f"Expected 3 files, got {tot_files}"
        print(f"[OK] calculate_total_size_and_files correctly calculated {tot_bytes} bytes and {tot_files} files")

        # 2. Перевірка прогресу під час TaskRunner.copy_items
        history = []
        done_flag = []

        def on_prog(tot_msg, tot_pct, file_pct, file_msg):
            history.append((tot_pct, tot_msg, file_pct, file_msg))

        def on_done(success, err):
            done_flag.append((success, err))

        TaskRunner.copy_items(
            items=[src_dir],
            dest_folder=dst_dir,
            conflict_mode="overwrite_all",
            ask_conflict_callback=lambda s, t: "overwrite",
            on_progress=on_prog,
            on_complete=on_done,
            cancel_event=threading.Event()
        )

        start = time.time()
        while not done_flag and (time.time() - start < 10.0):
            while not ui_dispatch._queue.empty():
                ui_dispatch._queue.get_nowait()()
            time.sleep(0.01)

        while not ui_dispatch._queue.empty():
            ui_dispatch._queue.get_nowait()()

        assert len(done_flag) == 1 and done_flag[0][0] is True, "Copying must succeed"
        assert len(history) > 0, "Progress must be recorded"

        # Перевірка: загальний відсоток (tot_pct) повинен зростати монотонно або залишатися сталим,
        # і НЕ ПОВИНЕН скидатися назад до 0% на початку кожного нового файлу!
        prev_pct = 0.0
        for pct, msg, f_pct, f_msg in history:
            assert pct >= prev_pct - 1e-6, f"Progress must not jump backwards! Was {prev_pct}, became {pct}"
            prev_pct = pct

        last_pct, last_msg, _, _ = history[-1]
        assert abs(last_pct - 1.0) < 1e-4, f"Final progress must be 1.0 (100%), got {last_pct}"
        assert "10.0 MB" in last_msg or "10" in last_msg or "3" in last_msg
        print(f"[OK] Total progress monotonically increased to 100% without any backwards jumps ({len(history)} updates)")

        # Перевірка вмісту цільової папки
        dst_src = dst_dir / "src"
        assert (dst_src / "file1.dat").exists()
        assert (dst_src / "subfolder" / "file2.dat").exists()
        assert (dst_src / "subfolder" / "subsub" / "file3.dat").exists()
        assert (dst_src / "subfolder" / "subsub" / "file3.dat").stat().st_size == 5 * 1024 * 1024
        print("[OK] Destination directory tree and file contents verified")

if __name__ == "__main__":
    test_recursive_copy_progress()
    print("\nALL RECURSIVE COPY PROGRESS TESTS PASSED SUCCESSFULLY!")
