import os
import sys
sys.path.insert(0, os.path.abspath("."))
import time
import tempfile
import tkinter as tk
from pathlib import Path

from ui.dialogs.copy_move_dialog import CopyMoveDialog
from core import ui_dispatch

def test_copy_move_dialog_scope():
    root = tk.Tk()
    root.withdraw()

    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        src_dir = p / "source"
        dest1 = p / "dest1"
        dest2 = p / "dest2"
        src_dir.mkdir()
        dest1.mkdir()
        dest2.mkdir()

        # Source files and folder
        (src_dir / "doc1.txt").write_bytes(b"A" * 1024)
        (src_dir / "doc2.txt").write_bytes(b"B" * 2048)
        sub = src_dir / "subfolder"
        sub.mkdir()
        (sub / "nested.txt").write_bytes(b"C" * 4096)

        # Dest1: має doc1.txt та subfolder/nested.txt (2 колізії!)
        (dest1 / "doc1.txt").write_bytes(b"X" * 500)
        d1_sub = dest1 / "subfolder"
        d1_sub.mkdir()
        (d1_sub / "nested.txt").write_bytes(b"Y" * 700)

        # Dest2: повністю порожній (0 колізій!)

        items = [src_dir / "doc1.txt", src_dir / "doc2.txt", sub]

        theme = {
            "bg": "#ffffff", "fg": "#000000", "font_family": "Segoe UI", "font_size": 10,
            "toolbar_bg": "#f0f0f0", "toolbar_fg": "#000000", "header_bg": "#222222", "header_fg": "#ffffff",
            "panel_bg": "#f8f8f8", "panel_fg": "#000000", "select_bg": "#00aaaa", "select_fg": "#ffffff",
            "toolbar_btn_bg": "#e0e0e0"
        }

        confirmed_dest = []
        confirmed_mode = []

        def on_confirm(d, m):
            confirmed_dest.append(d)
            confirmed_mode.append(m)

        # 1. Відкриваємо діалог для dest1
        dlg = CopyMoveDialog(
            parent=root,
            is_move=False,
            items=items,
            default_dest=dest1,
            theme=theme,
            on_confirm=on_confirm
        )

        # Очікуємо обчислення фонового потоку та оновлення UI
        start_t = time.time()
        while time.time() - start_t < 3.0:
            while not ui_dispatch._queue.empty():
                try:
                    ui_dispatch._queue.get_nowait()()
                except Exception:
                    pass
            root.update()
            if "Скоуп" in dlg.lbl_scope_stats.cget("text"):
                break
            time.sleep(0.05)

        stats_text = dlg.lbl_scope_stats.cget("text")
        conflicts_text = dlg.lbl_scope_conflicts.cget("text")
        print("Initial stats text:", stats_text)
        print("Initial conflicts text:", conflicts_text)

        assert "3 файлів" in stats_text
        assert "1 папок" in stats_text
        assert "7.0 KB" in stats_text
        assert "2 існуючих файлів" in conflicts_text
        assert "1.2 KB" in conflicts_text # 500 + 700 байт

        # 2. Змінюємо цільовий каталог на dest2 (де немає колізій)
        dlg.entry_dest.delete(0, tk.END)
        dlg.entry_dest.insert(0, str(dest2))
        dlg._start_scope_evaluation()

        start_t = time.time()
        while time.time() - start_t < 3.0:
            while not ui_dispatch._queue.empty():
                try:
                    ui_dispatch._queue.get_nowait()()
                except Exception:
                    pass
            root.update()
            if "Конфліктів немає" in dlg.lbl_scope_conflicts.cget("text"):
                break
            time.sleep(0.05)

        conflicts_text2 = dlg.lbl_scope_conflicts.cget("text")
        print("Dest2 conflicts text:", conflicts_text2)
        assert "Конфліктів немає" in conflicts_text2

        # 3. Перевірка _apply
        dlg.combo_conflict.current(len(dlg.combo_conflict["values"]) - 1) # skip_all
        dlg._apply()

        assert len(confirmed_dest) == 1
        assert confirmed_dest[0] == dest2
        assert confirmed_mode[0] == "skip_all"

        print("ALL SCOPE & CONFLICT EVALUATION TESTS PASSED!")

    root.destroy()

if __name__ == "__main__":
    test_copy_move_dialog_scope()
