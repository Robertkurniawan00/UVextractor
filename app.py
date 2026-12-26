import sys
import os
import traceback
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QIcon
from ui.main_window import MainWindow


def _write_crash_log(err_msg: str) -> str:
    try:
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        log_dir = os.path.join(base, "UVExtractor") if base != os.path.expanduser("~") else os.path.join(base, ".uvextractor")
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, "crash.log")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}]\n{err_msg}\n")
        return log_path
    except Exception:
        return ""


def handle_exception(exc_type, exc_value, exc_traceback):
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return
    err_msg = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
    log_path = _write_crash_log(err_msg)
    print(f"[FATAL ERROR] {err_msg}", file=sys.stderr)
    try:
        from ui.components import show_dialog
        hint = f"\n\nSaved to: {log_path}" if log_path else ""
        show_dialog(
            None,
            "Application Error",
            f"An unexpected error occurred:\n\n{exc_value}{hint}",
            kind="error",
            details=err_msg,
        )
    except Exception:
        pass

sys.excepthook = handle_exception

def main():
    os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
    
    app = QApplication(sys.argv)
    app.setApplicationName("UVExtractor")
    app.setOrganizationName("Robert Kurniawan")

    # Load application icon for taskbar and window
    icon_path = os.path.join(BASE_DIR, "assets", "app.ico")
    if os.path.isfile(icon_path):
        app.setWindowIcon(QIcon(icon_path))
    
    window = MainWindow()
    if os.path.isfile(icon_path):
        window.setWindowIcon(QIcon(icon_path))
    window.show()
    
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
