import sys
import unittest
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui.themes import DEFAULT_THEME_FALLBACK
from ui.terminal_panel import TerminalPanel


class TestTerminalCarriageReturn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def _make_terminal(self):
        term = TerminalPanel(
            self.root,
            current_path=Path.cwd(),
            theme=DEFAULT_THEME_FALLBACK,
            history=[],
            on_history_update=lambda cmd: None
        )
        # Очищаємо привітальний текст для чистоти перевірок
        term.text_out.configure(state="normal")
        term.text_out.delete("1.0", tk.END)
        term.text_out.configure(state="disabled")
        term._cursor_col = None
        return term

    def _get_text(self, term: TerminalPanel) -> str:
        return term.text_out.get("1.0", "end-1c")

    def test_progress_bar_same_line(self):
        term = self._make_terminal()
        term._append_text("Progress: 10%", "stdout")
        term._append_text("\rProgress: 50%", "stdout")
        term._append_text("\rProgress: 100%\n", "stdout")
        self.assertEqual(self._get_text(term), "Progress: 100%\n")
        term.destroy()

    def test_single_chunk_multiple_cr(self):
        term = self._make_terminal()
        term._append_text("Step 1\rStep 2\rStep 3 done", "stdout")
        self.assertEqual(self._get_text(term), "Step 3 done")
        term.destroy()

    def test_partial_overwrite_and_continue(self):
        term = self._make_terminal()
        term._append_text("1234567890", "stdout")
        term._append_text("\rABC", "stdout")
        self.assertEqual(self._get_text(term), "ABC4567890")
        term._append_text("DE", "stdout")
        self.assertEqual(self._get_text(term), "ABCDE67890")
        term._append_text("\nNext line", "stdout")
        self.assertEqual(self._get_text(term), "ABCDE67890\nNext line")
        term.destroy()

    def test_windows_crlf_normal_and_split_chunks(self):
        term = self._make_terminal()
        term._append_text("Line 1\r\nLine 2\r", "stdout")
        term._append_text("\nLine 3\r\n", "stdout")
        self.assertEqual(self._get_text(term), "Line 1\nLine 2\nLine 3\n")
        term.destroy()

    def test_stderr_cr_overwrite(self):
        term = self._make_terminal()
        term._append_text("Downloading 0%\r", "stderr")
        term._append_text("Downloading 100%\n", "stderr")
        self.assertEqual(self._get_text(term), "Downloading 100%\n")
        term.destroy()

    def test_on_command_finished_callback(self):
        finished = []
        term = TerminalPanel(
            self.root,
            current_path=Path.cwd(),
            theme=DEFAULT_THEME_FALLBACK,
            history=[],
            on_history_update=lambda cmd: None,
            on_command_finished=lambda: finished.append(True)
        )
        term.output_queue.put(("done", ""))
        term._check_queue()
        self.assertEqual(finished, [True])
        term.destroy()


if __name__ == "__main__":
    unittest.main()
