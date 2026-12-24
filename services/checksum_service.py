"""
Сервіс обчислення та перевірки контрольних сум (ChecksumService).
- Підтримка CRC32, MD5, SHA-1, SHA-256, SHA-512.
- Однопрохідне потокове обчислення декількох хешів одночасно (економія дискового I/O).
- Парсинг та збереження файлів контрольних сум (.sfv, .md5, .sha1, .sha256).
- Підтримка відстеження прогресу та безпечного скасування.
"""
import os
import zlib
import hashlib
import time
from pathlib import Path
from typing import Dict, Any, List, Optional, Callable, Tuple

AVAILABLE_ALGORITHMS = ["CRC32", "MD5", "SHA-1", "SHA-256", "SHA-512"]

class ChecksumService:
    """Сервіс потокового обчислення хешів та роботи з контрольними файлами."""

    @staticmethod
    def calculate_file_checksums(
        file_path: Path,
        algorithms: List[str],
        chunk_size: int = 128 * 1024,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None
    ) -> Dict[str, str]:
        """
        Однопрохідне обчислення вказаних хешів для одного файлу.
        Повертає словник {algorithm_name: hex_string}.
        """
        alg_lower = [a.upper() for a in algorithms]
        calc_crc32 = "CRC32" in alg_lower
        hash_objs = {}

        if "MD5" in alg_lower:
            hash_objs["MD5"] = hashlib.md5()
        if "SHA-1" in alg_lower:
            hash_objs["SHA-1"] = hashlib.sha1()
        if "SHA-256" in alg_lower:
            hash_objs["SHA-256"] = hashlib.sha256()
        if "SHA-512" in alg_lower:
            hash_objs["SHA-512"] = hashlib.sha512()

        crc_val = 0
        try:
            total_size = file_path.stat().st_size
        except (OSError, PermissionError):
            total_size = 0
        bytes_read = 0

        try:
            with open(file_path, "rb") as f:
                while True:
                    if cancel_check and cancel_check():
                        return {}

                    chunk = f.read(chunk_size)
                    if not chunk:
                        break

                    if calc_crc32:
                        crc_val = zlib.crc32(chunk, crc_val)

                    for h in hash_objs.values():
                        h.update(chunk)

                    bytes_read += len(chunk)
                    if progress_callback:
                        progress_callback(bytes_read, total_size)
        except (OSError, PermissionError):
            return {}

        results: Dict[str, str] = {}
        if calc_crc32:
            results["CRC32"] = f"{crc_val & 0xFFFFFFFF:08X}"

        for name, h in hash_objs.items():
            results[name] = h.hexdigest().lower()

        return results

    @staticmethod
    def detect_algorithm_from_hash(hash_str: str) -> Optional[str]:
        """Визначає ймовірний алгоритм за довжиною хеш-рядка."""
        clean = hash_str.strip().lower()
        length = len(clean)
        if length == 8:
            return "CRC32"
        elif length == 32:
            return "MD5"
        elif length == 40:
            return "SHA-1"
        elif length == 64:
            return "SHA-256"
        elif length == 128:
            return "SHA-512"
        return None

    @staticmethod
    def detect_algorithm_from_filename(filename: str) -> str:
        """Визначає алгоритм за розширенням файлу списку хешів."""
        ext = Path(filename).suffix.lower()
        if ext == ".sfv" or ext == ".crc":
            return "CRC32"
        elif ext == ".md5":
            return "MD5"
        elif ext == ".sha1":
            return "SHA-1"
        elif ext == ".sha256":
            return "SHA-256"
        elif ext == ".sha512":
            return "SHA-512"
        return "SHA-256"

    @staticmethod
    def parse_checksum_file(checksum_file_path: Path) -> List[Dict[str, Any]]:
        """
        Парсить файл контрольних сум (.sfv, .md5, .sha256 тощо).
        Повертає список словників:
        [
          {"filename": "test.txt", "expected_hash": "...", "algorithm": "..."},
          ...
        ]
        """
        items = []
        default_alg = ChecksumService.detect_algorithm_from_filename(checksum_file_path.name)

        with open(checksum_file_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith(";") or line.startswith("#"):
                    continue

                # Формат BSD: MD5 (filename) = hash
                if line.startswith(("MD5 (", "SHA1 (", "SHA256 (", "SHA512 (")):
                    try:
                        alg_part, rest = line.split(" (", 1)
                        fname, hash_val = rest.split(") = ", 1)
                        items.append({
                            "filename": fname.strip(),
                            "expected_hash": hash_val.strip().lower(),
                            "algorithm": alg_part.strip().upper().replace("SHA1", "SHA-1").replace("SHA256", "SHA-256").replace("SHA512", "SHA-512")
                        })
                        continue
                    except Exception:
                        pass

                # Формат SFV: filename hash (CRC32 в кінці)
                parts = line.rsplit(None, 1)
                if len(parts) == 2:
                    candidate_fname, candidate_hash = parts[0], parts[1]
                    # Якщо 2-га частина 8 символів — це SFV/CRC32
                    if len(candidate_hash) == 8 and all(c in "0123456789abcdefABCDEF" for c in candidate_hash):
                        items.append({
                            "filename": candidate_fname.strip(),
                            "expected_hash": candidate_hash.strip().upper(),
                            "algorithm": "CRC32"
                        })
                        continue

                # Стандартний формат GNU / coreutils: hash [* ]filename
                parts = line.split(None, 1)
                if len(parts) == 2:
                    candidate_hash, candidate_fname = parts[0], parts[1]
                    if candidate_fname.startswith("*"):
                        candidate_fname = candidate_fname[1:]
                    detected_alg = ChecksumService.detect_algorithm_from_hash(candidate_hash) or default_alg
                    expected_h = candidate_hash.strip().upper() if detected_alg == "CRC32" else candidate_hash.strip().lower()
                    items.append({
                        "filename": candidate_fname.strip(),
                        "expected_hash": expected_h,
                        "algorithm": detected_alg
                    })

        return items

    @staticmethod
    def generate_checksum_file_content(
        results: List[Dict[str, Any]],
        algorithm: str,
        relative_to_dir: Optional[Path] = None
    ) -> str:
        """
        Формує текстовий вміст для збереження у файл контрольних сум.
        """
        lines = [
            f"; Generated by Python Orthodox File Manager (PFM)",
            f"; Algorithm: {algorithm}",
            f"; Date: {time.strftime('%Y-%m-%d %H:%M:%S')}",
            ""
        ]

        for item in results:
            path_obj = item.get("path")
            if relative_to_dir and path_obj:
                try:
                    rel_name = str(path_obj.relative_to(relative_to_dir))
                except Exception:
                    rel_name = path_obj.name
            else:
                rel_name = item.get("name") or (path_obj.name if path_obj else "unknown")

            h_val = item.get("hashes", {}).get(algorithm, "")
            if not h_val:
                continue

            if algorithm.upper() == "CRC32":
                # SFV формат: filename CRC32
                lines.append(f"{rel_name} {h_val.upper()}")
            else:
                # GNU coreutils формат: hash  filename
                lines.append(f"{h_val.lower()}  {rel_name}")

        lines.append("")
        return "\n".join(lines)
