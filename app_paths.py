"""
app_paths.py — Nơi duy nhất quyết định file nằm ở đâu.

• Chạy từ mã nguồn (python main.pyw): mọi thứ nằm trong thư mục dự án như trước
  (database/japanese.db, settings.json, app.log).
• Chạy bản đóng gói (.exe, PyInstaller): thư mục cài đặt chỉ đọc nên dữ liệu người dùng
  nằm ở  %LOCALAPPDATA%\\JapaneseDictionaryPDK  (Windows) hoặc ~/.local/share/JapaneseDictionaryPDK;
  cập nhật hay gỡ cài đặt app KHÔNG làm mất dữ liệu.
• Chế độ portable: đặt file trống  portable.txt  cạnh file .exe → dữ liệu nằm ở thư mục  data\\  cạnh .exe
  (chép cả thư mục sang máy khác / USB là dùng được).
• Biến môi trường JPDIC_DATA_DIR (nếu đặt) ghi đè thư mục dữ liệu.
"""
import os
import sys

APP_DIR_NAME = "JapaneseDictionaryPDK"
_ROOT = os.path.dirname(os.path.abspath(__file__))


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> str:
    """Thư mục chứa mã + tài nguyên chỉ đọc (assets/, infrastructure/data/...)."""
    if is_frozen():
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return _ROOT


def resource_path(*parts: str) -> str:
    return os.path.join(resource_dir(), *parts)


def _exe_dir() -> str:
    return os.path.dirname(os.path.abspath(sys.executable))


def is_portable() -> bool:
    return is_frozen() and os.path.exists(os.path.join(_exe_dir(), "portable.txt"))


def data_dir() -> str:
    """Thư mục ghi dữ liệu người dùng (tự tạo)."""
    env = os.environ.get("JPDIC_DATA_DIR")
    if env:
        d = os.path.abspath(env)
    elif not is_frozen():
        return _ROOT
    elif is_portable():
        d = os.path.join(_exe_dir(), "data")
    elif os.name == "nt":
        d = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), APP_DIR_NAME)
    else:
        d = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), APP_DIR_NAME)
    os.makedirs(d, exist_ok=True)
    return d


def db_path() -> str:
    if is_frozen() or os.environ.get("JPDIC_DATA_DIR"):
        return os.path.join(data_dir(), "japanese.db")
    return os.path.join(_ROOT, "database", "japanese.db")


def settings_path() -> str:
    return os.path.join(data_dir(), "settings.json")


def log_path() -> str:
    return os.path.join(data_dir(), "app.log")
