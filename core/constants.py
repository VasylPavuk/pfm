"""
Константи проекту: гарячі клавіші, іконки та конфігурація за замовчуванням.
"""

# Іконки/емодзі для файлів та папок (чистий юнікод, без зовнішніх залежностей)
ICON_FOLDER = "📁"
ICON_FOLDER_UP = "📁"
ICON_FILE = "📄"
ICON_CODE = "📝"
ICON_ARCHIVE = "📦"
ICON_IMAGE = "🖼️"
ICON_EXE = "⚙️"
ICON_AUDIO = "🎵"
ICON_VIDEO = "🎬"

EXT_MAP = {
    # Код і текст
    ".py": ICON_CODE, ".js": ICON_CODE, ".html": ICON_CODE, ".css": ICON_CODE,
    ".json": ICON_CODE, ".txt": ICON_CODE, ".md": ICON_CODE, ".xml": ICON_CODE,
    ".yml": ICON_CODE, ".yaml": ICON_CODE, ".c": ICON_CODE, ".cpp": ICON_CODE,
    ".h": ICON_CODE, ".cs": ICON_CODE, ".java": ICON_CODE, ".sh": ICON_CODE,
    ".bat": ICON_CODE, ".ps1": ICON_CODE,
    # Архіви
    ".zip": ICON_ARCHIVE, ".rar": ICON_ARCHIVE, ".7z": ICON_ARCHIVE,
    ".tar": ICON_ARCHIVE, ".gz": ICON_ARCHIVE,
    # Зображення
    ".png": ICON_IMAGE, ".jpg": ICON_IMAGE, ".jpeg": ICON_IMAGE,
    ".gif": ICON_IMAGE, ".bmp": ICON_IMAGE, ".ico": ICON_IMAGE, ".webp": ICON_IMAGE,
    # Виконувані файли
    ".exe": ICON_EXE, ".msi": ICON_EXE, ".dll": ICON_EXE,
    # Медіа
    ".mp3": ICON_AUDIO, ".wav": ICON_AUDIO, ".flac": ICON_AUDIO,
    ".mp4": ICON_VIDEO, ".mkv": ICON_VIDEO, ".avi": ICON_VIDEO,
}

def get_file_icon(is_dir: bool, ext: str) -> str:
    """Повертає відповідну піктограму для файлу чи папки."""
    if is_dir:
        return ICON_FOLDER
    return EXT_MAP.get(ext.lower(), ICON_FILE)
