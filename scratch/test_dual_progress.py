"""
Тест функціоналу подвійного прогрес-бару (Dual ProgressBar):
1. Перевірка UI ProgressDialog (існування двох прогрес-барів: поточного файлу та загального).
2. Робота update_progress з 2 та 4 аргументами.
3. Робота TaskRunner.copy_items з передачею (text, fraction, file_fraction, file_message).
4. Зворотна сумісність TaskRunner з застарілими 2-параметричними callback'ами.
"""
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import tkinter as tk
from core import ui_dispatch
from services.task_runner import TaskRunner
from ui.dialogs.progress_dialog import ProgressDialog

def test_progress_dialog_ui():
    root = tk.Tk()
    root.withdraw()
    cancel_ev = threading.Event()
    theme = {
        "bg": "#1e1e1e",
        "panel_bg": "#252526",
        "panel_fg": "#cccccc",
        "toolbar_btn_bg": "#333333",
        "toolbar_fg": "#ffffff",
        "active_panel_border": "#007acc",
        "font_family": "Segoe UI",
        "font_size": 10
    }

    dlg = ProgressDialog(root, "Тест подвійного прогресу", cancel_ev, theme)

    # Перевірка наявності елементів інтерфейсу
    assert hasattr(dlg, "prog_file"), "ProgressDialog must have prog_file"
    assert hasattr(dlg, "prog_total"), "ProgressDialog must have prog_total"
    assert hasattr(dlg, "lbl_file"), "ProgressDialog must have lbl_file"
    assert hasattr(dlg, "lbl_total"), "ProgressDialog must have lbl_total"
    assert hasattr(dlg, "lbl_file_pct"), "ProgressDialog must have lbl_file_pct"
    assert hasattr(dlg, "lbl_total_pct"), "ProgressDialog must have lbl_total_pct"

    # Перевірка оновлення через 4 параметри
    dlg.update_progress("Загальний прогрес 50%", 0.5, 0.75, "file.txt (7.5/10.0 MB)")
    assert dlg.prog_total["value"] == 50
    assert dlg.prog_file["value"] == 75
    assert "75%" in dlg.lbl_file_pct.cget("text")
    assert "50%" in dlg.lbl_total_pct.cget("text")
    assert "file.txt" in dlg.lbl_file.cget("text")
    assert "Загальний" in dlg.lbl_total.cget("text")

    # Перевірка оновлення через 2 параметри (fallback)
    dlg.update_progress("Крок 20%", 0.2)
    assert dlg.prog_total["value"] == 20
    assert dlg.prog_file["value"] == 20

    dlg.destroy()
    root.destroy()
    print("[OK] ProgressDialog UI and dual progressbar updates verified")


def test_task_runner_dual_progress_dispatch():
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        src_dir = tmp_path / "src"
        dst_dir = tmp_path / "dst"
        src_dir.mkdir()
        dst_dir.mkdir()

        # Створюємо 2 тестових файли (по 3 МБ кожен)
        chunk_1mb = b"A" * (1024 * 1024)
        f1 = src_dir / "test1.dat"
        f2 = src_dir / "test2.dat"
        with open(f1, "wb") as f:
            for _ in range(3):
                f.write(chunk_1mb)
        with open(f2, "wb") as f:
            for _ in range(3):
                f.write(chunk_1mb)

        recorded_progress = []
        completed = []
        cancel_ev = threading.Event()

        def on_prog_4arg(tot_msg, tot_pct, file_pct, file_msg):
            recorded_progress.append((tot_msg, tot_pct, file_pct, file_msg))

        def on_done(success, err):
            completed.append((success, err))

        TaskRunner.copy_items(
            items=[f1, f2],
            dest_folder=dst_dir,
            conflict_mode="overwrite_all",
            ask_conflict_callback=lambda s, t: "overwrite",
            on_progress=on_prog_4arg,
            on_complete=on_done,
            cancel_event=cancel_ev
        )

        start = time.time()
        while not completed and (time.time() - start < 5.0):
            while not ui_dispatch._queue.empty():
                ui_dispatch._queue.get_nowait()()
            time.sleep(0.01)

        while not ui_dispatch._queue.empty():
            ui_dispatch._queue.get_nowait()()

        assert len(completed) == 1 and completed[0][0] is True, "Copying must succeed"
        assert len(recorded_progress) > 0, "Progress must be reported"

        # Перевіряємо, що у записаних викликах є значення для поточного файлу
        has_file_progress = any(
            fp is not None and fm is not None and "MB" in fm
            for _, tp, fp, fm in recorded_progress
        )
        assert has_file_progress, "TaskRunner must report per-file progress with MB transferred"

        # Перевірка зворотної сумісності: передача callback з 2 аргументами не повинна викликати TypeError
        recorded_2arg = []
        completed_2arg = []
        def on_prog_2arg(tot_msg, tot_pct):
            recorded_2arg.append((tot_msg, tot_pct))

        def on_done_2arg(success, err):
            completed_2arg.append((success, err))

        TaskRunner.copy_items(
            items=[f1],
            dest_folder=dst_dir,
            conflict_mode="overwrite_all",
            ask_conflict_callback=lambda s, t: "overwrite",
            on_progress=on_prog_2arg,
            on_complete=on_done_2arg,
            cancel_event=threading.Event()
        )

        start = time.time()
        while not completed_2arg and (time.time() - start < 5.0):
            while not ui_dispatch._queue.empty():
                ui_dispatch._queue.get_nowait()()
            time.sleep(0.01)

        while not ui_dispatch._queue.empty():
            ui_dispatch._queue.get_nowait()()

        assert len(completed_2arg) == 1 and completed_2arg[0][0] is True, "2-arg copy must succeed"
        assert len(recorded_2arg) > 0, "2-arg progress callback must be called successfully"
        print("[OK] TaskRunner dual-progress and backward-compatibility verified")


if __name__ == "__main__":
    test_progress_dialog_ui()
    test_task_runner_dual_progress_dispatch()
    print("\nALL DUAL PROGRESS TESTS PASSED SUCCESSFULLY!")
