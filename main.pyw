"""
Точка входу в програму файлового менеджера.
Розширення .pyw дозволяє запускати програму без вікна консолі.
Запуск: pythonw main.pyw або подвійний клік на файл у Windows.
"""
import sys
import tkinter as tk
from ui.main_window import MainWindow

def main():
    root = tk.Tk()
    # Підтримка високої роздільної здатності (DPI awareness) та власної іконки на панелі завдань Windows
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("pfm.python.filemanager.1.0")
        except Exception:
            pass

    app = MainWindow(root)
    root.mainloop()

if __name__ == "__main__":
    main()
