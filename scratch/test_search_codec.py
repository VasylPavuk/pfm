import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from ui.dialogs.search_dialog import SearchDialog

class DummySearchDialog(SearchDialog):
    """Підклас для виклику методів SearchDialog без відкриття вікна."""
    def __init__(self):
        pass

def test_search_codec_and_binary():
    dialog = DummySearchDialog()

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp = Path(tmp_dir)

        # 1. Binary file with null bytes (like a zip or exe)
        bin_file = tmp / "binary_sample.bin"
        bin_content = b"\x00\x01\x02\x03TestSearchWord\x00\x00" * 100
        bin_file.write_bytes(bin_content)

        matches_bin = dialog._count_file_matches(
            path=bin_file,
            text="TestSearchWord",
            case_sensitive=True,
            use_regex=False
        )
        assert matches_bin == 0, f"Expected 0 matches for binary file, got {matches_bin}"
        print("[OK] 2.10: Binary file correctly skipped (0 matches)")

        # 2. Windows-1251 (CP1251) file with Cyrillic text
        cp1251_file = tmp / "document_cp1251.txt"
        ukr_text = "Привіт, світе! Це перевірка пошуку кирилиці в кодуванні CP1251."
        cp1251_file.write_bytes(ukr_text.encode("cp1251"))

        matches_cp1251 = dialog._count_file_matches(
            path=cp1251_file,
            text="кирилиці",
            case_sensitive=False,
            use_regex=False
        )
        assert matches_cp1251 == 1, f"Expected 1 match in CP1251 file, got {matches_cp1251}"
        print("[OK] 2.10: CP1251 file with Ukrainian Cyrillic matched successfully")

        # 3. UTF-16 with BOM file
        utf16_file = tmp / "document_utf16.txt"
        utf16_text = "Тестовий рядок у форматі UTF-16 LE з BOM."
        utf16_file.write_bytes(utf16_text.encode("utf-16"))

        matches_utf16 = dialog._count_file_matches(
            path=utf16_file,
            text="форматі",
            case_sensitive=False,
            use_regex=False
        )
        assert matches_utf16 == 1, f"Expected 1 match in UTF-16 file, got {matches_utf16}"
        print("[OK] 2.10: UTF-16 BOM file matched successfully")

        # 4. UTF-8 file
        utf8_file = tmp / "document_utf8.txt"
        utf8_text = "Стандартний UTF-8 документ із двома співпадіннями: код і код."
        utf8_file.write_bytes(utf8_text.encode("utf-8"))

        matches_utf8 = dialog._count_file_matches(
            path=utf8_file,
            text="код",
            case_sensitive=False,
            use_regex=False
        )
        assert matches_utf8 == 2, f"Expected 2 matches in UTF-8 file, got {matches_utf8}"
        print("[OK] 2.10: UTF-8 file matched successfully")

    print("\nALL SEARCH ENCODING AND BINARY TESTS PASSED SUCCESSFULLY!")

if __name__ == "__main__":
    test_search_codec_and_binary()

