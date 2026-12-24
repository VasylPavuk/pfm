"""
Сервіс порівняння вмісту файлів (FileDiffService).
Забезпечує:
- Визначення типу файлу (текстовий чи бінарний);
- Автовизначення кодування текстових файлів (UTF-8, UTF-8-BOM, CP1251, Latin-1);
- Порівняння тексту через difflib.SequenceMatcher з нормалізацією (пробіли, регістр);
- Вирівнювання рядків (Side-by-Side alignment) з заповнювачами (padding);
- Внутрішньорядкове підсвічування змінених фрагментів (intra-line highlighting);
- Порівняння бінарних файлів (розмір, хеші, перший розбіжний байт).
"""
import hashlib
from dataclasses import dataclass, field
import difflib
from pathlib import Path
from typing import List, Tuple, Optional, Dict, Any


@dataclass
class DiffLinePair:
    """Пара рядків для паралельного відображення у двох колонках."""
    left_num: Optional[int]
    left_text: str
    left_type: str  # 'equal', 'delete', 'replace', 'empty'
    left_highlights: List[Tuple[int, int]]  # [(start_col, end_col), ...]

    right_num: Optional[int]
    right_text: str
    right_type: str  # 'equal', 'insert', 'replace', 'empty'
    right_highlights: List[Tuple[int, int]]


@dataclass
class DiffResult:
    """Результат порівняння двох файлів."""
    left_path: Path
    right_path: Path
    is_binary: bool
    are_identical: bool
    lines: List[DiffLinePair]
    diff_blocks_count: int
    diff_block_indices: List[int]
    left_encoding: str = ""
    right_encoding: str = ""
    left_size: int = 0
    right_size: int = 0
    binary_info: Optional[Dict[str, Any]] = None


class FileDiffService:
    """Сервіс порівняння двох файлів за вмістом."""

    @staticmethod
    def is_binary_file(path: Path) -> bool:
        """Перевіряє, чи файл є бінарним за наявністю нульових байтів у перших 8 КБ."""
        try:
            with open(path, "rb") as f:
                chunk = f.read(8192)
                return b"\x00" in chunk
        except Exception:
            return False

    @staticmethod
    def read_text_file(path: Path) -> Tuple[List[str], str]:
        """
        Зчитує текстовий файл із спробою найпоширеніших кодувань.
        Повертає список рядків та назву успішного кодування.
        """
        raw = path.read_bytes()
        for enc in ("utf-8-sig", "utf-8", "cp1251", "cp1252", "latin-1"):
            try:
                text = raw.decode(enc)
                return text.splitlines(), enc
            except UnicodeDecodeError:
                continue
        return raw.decode("latin-1", errors="replace").splitlines(), "latin-1"

    @staticmethod
    def compare_binary(path_a: Path, path_b: Path) -> DiffResult:
        """Порівнює два бінарні файли за розміром, хешами та першим розбіжним байтом."""
        size_a = path_a.stat().st_size
        size_b = path_b.stat().st_size

        h_a = hashlib.md5()
        h_b = hashlib.md5()
        sha_a = hashlib.sha256()
        sha_b = hashlib.sha256()

        differ_offset = None
        current_offset = 0

        with open(path_a, "rb") as f_a, open(path_b, "rb") as f_b:
            while True:
                ca = f_a.read(65536)
                cb = f_b.read(65536)

                if ca:
                    h_a.update(ca)
                    sha_a.update(ca)
                if cb:
                    h_b.update(cb)
                    sha_b.update(cb)

                if differ_offset is None and ca != cb:
                    min_len = min(len(ca), len(cb))
                    for i in range(min_len):
                        if ca[i] != cb[i]:
                            differ_offset = current_offset + i
                            break
                    if differ_offset is None:
                        differ_offset = current_offset + min_len

                current_offset += len(ca)

                if not ca and not cb:
                    break

        md5_a = h_a.hexdigest()
        md5_b = h_b.hexdigest()
        sha256_a = sha_a.hexdigest()
        sha256_b = sha_b.hexdigest()

        identical = (size_a == size_b) and (md5_a == md5_b)

        info = {
            "size_a": size_a,
            "size_b": size_b,
            "md5_a": md5_a,
            "md5_b": md5_b,
            "sha256_a": sha256_a,
            "sha256_b": sha256_b,
            "differ_offset": differ_offset
        }

        return DiffResult(
            left_path=path_a,
            right_path=path_b,
            is_binary=True,
            are_identical=identical,
            lines=[],
            diff_blocks_count=0 if identical else 1,
            diff_block_indices=[],
            left_size=size_a,
            right_size=size_b,
            binary_info=info
        )

    @classmethod
    def compare_files(
        cls,
        path_a: Path,
        path_b: Path,
        ignore_whitespace: bool = False,
        ignore_case: bool = False
    ) -> DiffResult:
        """
        Головний метод порівняння двох файлів.
        Автоматично обирає бінарне або текстове порівняння.
        """
        if cls.is_binary_file(path_a) or cls.is_binary_file(path_b):
            return cls.compare_binary(path_a, path_b)

        try:
            lines_a, enc_a = cls.read_text_file(path_a)
            lines_b, enc_b = cls.read_text_file(path_b)
        except Exception:
            # Якщо не вдалося прочитати як текст — перемикаємо на бінарне
            return cls.compare_binary(path_a, path_b)

        size_a = path_a.stat().st_size
        size_b = path_b.stat().st_size

        line_pairs, diff_blocks, block_indices = cls._align_lines(
            lines_a, lines_b,
            ignore_whitespace=ignore_whitespace,
            ignore_case=ignore_case
        )

        identical = (diff_blocks == 0)

        return DiffResult(
            left_path=path_a,
            right_path=path_b,
            is_binary=False,
            are_identical=identical,
            lines=line_pairs,
            diff_blocks_count=diff_blocks,
            diff_block_indices=block_indices,
            left_encoding=enc_a,
            right_encoding=enc_b,
            left_size=size_a,
            right_size=size_b
        )

    @classmethod
    def _align_lines(
        cls,
        lines_a: List[str],
        lines_b: List[str],
        ignore_whitespace: bool = False,
        ignore_case: bool = False
    ) -> Tuple[List[DiffLinePair], int, List[int]]:
        """
        Виконує алгоритм порівняння рядків та вирівнювання з заповнювачами.
        Повертає (line_pairs, diff_blocks_count, block_indices).
        """
        def norm(s: str) -> str:
            val = s
            if ignore_case:
                val = val.lower()
            if ignore_whitespace:
                val = " ".join(val.split())
            return val

        norm_a = [norm(l) for l in lines_a]
        norm_b = [norm(l) for l in lines_b]

        matcher = difflib.SequenceMatcher(None, norm_a, norm_b)
        opcodes = matcher.get_opcodes()

        line_pairs: List[DiffLinePair] = []
        diff_block_indices: List[int] = []

        for tag, i1, i2, j1, j2 in opcodes:
            if tag == "equal":
                count = i2 - i1
                for k in range(count):
                    line_pairs.append(DiffLinePair(
                        left_num=i1 + k + 1,
                        left_text=lines_a[i1 + k],
                        left_type="equal",
                        left_highlights=[],
                        right_num=j1 + k + 1,
                        right_text=lines_b[j1 + k],
                        right_type="equal",
                        right_highlights=[]
                    ))
            elif tag == "replace":
                start_row = len(line_pairs)
                diff_block_indices.append(start_row)

                len_a = i2 - i1
                len_b = j2 - j1
                common = min(len_a, len_b)

                for k in range(common):
                    la = lines_a[i1 + k]
                    lb = lines_b[j1 + k]
                    hl_a, hl_b = cls._intra_line_diff(la, lb)
                    line_pairs.append(DiffLinePair(
                        left_num=i1 + k + 1,
                        left_text=la,
                        left_type="replace",
                        left_highlights=hl_a,
                        right_num=j1 + k + 1,
                        right_text=lb,
                        right_type="replace",
                        right_highlights=hl_b
                    ))

                # Якщо зліва рядків більше — додаємо видалені з порожнім правим
                if len_a > common:
                    for k in range(common, len_a):
                        line_pairs.append(DiffLinePair(
                            left_num=i1 + k + 1,
                            left_text=lines_a[i1 + k],
                            left_type="delete",
                            left_highlights=[],
                            right_num=None,
                            right_text="",
                            right_type="empty",
                            right_highlights=[]
                        ))
                # Якщо справа рядків більше — додаємо вставлені з порожнім лівим
                elif len_b > common:
                    for k in range(common, len_b):
                        line_pairs.append(DiffLinePair(
                            left_num=None,
                            left_text="",
                            left_type="empty",
                            left_highlights=[],
                            right_num=j1 + k + 1,
                            right_text=lines_b[j1 + k],
                            right_type="insert",
                            right_highlights=[]
                        ))

            elif tag == "delete":
                start_row = len(line_pairs)
                diff_block_indices.append(start_row)
                for i in range(i1, i2):
                    line_pairs.append(DiffLinePair(
                        left_num=i + 1,
                        left_text=lines_a[i],
                        left_type="delete",
                        left_highlights=[],
                        right_num=None,
                        right_text="",
                        right_type="empty",
                        right_highlights=[]
                    ))

            elif tag == "insert":
                start_row = len(line_pairs)
                diff_block_indices.append(start_row)
                for j in range(j1, j2):
                    line_pairs.append(DiffLinePair(
                        left_num=None,
                        left_text="",
                        left_type="empty",
                        left_highlights=[],
                        right_num=j + 1,
                        right_text=lines_b[j],
                        right_type="insert",
                        right_highlights=[]
                    ))

        diff_blocks_count = len(diff_block_indices)
        return line_pairs, diff_blocks_count, diff_block_indices

    @staticmethod
    def _intra_line_diff(line_a: str, line_b: str) -> Tuple[List[Tuple[int, int]], List[Tuple[int, int]]]:
        """
        Знаходить точні змінені відрізки всередині двох відповідних рядків (character-level diff).
        Повертає списки індексів (start, end) для line_a та line_b.
        """
        if not line_a or not line_b:
            return [], []

        sm = difflib.SequenceMatcher(None, line_a, line_b)
        hl_a: List[Tuple[int, int]] = []
        hl_b: List[Tuple[int, int]] = []

        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag in ("replace", "delete") and i2 > i1:
                hl_a.append((i1, i2))
            if tag in ("replace", "insert") and j2 > j1:
                hl_b.append((j1, j2))

        return hl_a, hl_b

