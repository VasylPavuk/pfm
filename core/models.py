"""
Моделі даних для файлового менеджера.
"""
from typing import Optional
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from core.constants import get_file_icon

@dataclass
class FileItem:
    """Представлення окремого файлу чи каталогу."""
    name: str
    path: Path
    is_dir: bool
    size: int
    modified: float
    is_up_dir: bool = False
    is_selected: bool = False
    calculated_size: Optional[int] = None

    @property
    def extension(self) -> str:
        """Повертає розширення файлу у верхньому регістрі."""
        if self.is_dir or self.is_up_dir:
            return "<DIR>"
        return self.path.suffix.upper().lstrip(".")

    @property
    def formatted_size(self) -> str:
        """Форматування розміру у B, KB, MB, GB."""
        if self.is_up_dir:
            return ""
        if self.is_dir:
            if self.calculated_size is not None:
                size_bytes = self.calculated_size
            else:
                return "<DIR>"
        else:
            size_bytes = self.size

        if size_bytes < 1024:
            return f"{size_bytes} B"
        elif size_bytes < 1024 * 1024:
            return f"{size_bytes / 1024:.1f} KB"
        elif size_bytes < 1024 * 1024 * 1024:
            return f"{size_bytes / (1024 * 1024):.1f} MB"
        else:
            return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"

    @property
    def formatted_date(self) -> str:
        """Форматування дати останньої зміни."""
        if self.is_up_dir or not self.modified:
            return ""
        try:
            dt = datetime.fromtimestamp(self.modified)
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            return ""

    @property
    def icon(self) -> str:
        """Повертає іконку."""
        if self.is_up_dir:
            return "📁"
        return get_file_icon(self.is_dir, self.path.suffix)
