import sys
import tempfile
import zlib
import hashlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from services.checksum_service import ChecksumService

def test_checksum_service():
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        test_file = tmp_path / "sample.txt"
        content = b"Hello, Orthodox File Manager Checksum Test!\n"
        test_file.write_bytes(content)

        # 1. Тест однопрохідного обчислення всіх хешів
        algs = ["CRC32", "MD5", "SHA-1", "SHA-256", "SHA-512"]
        results = ChecksumService.calculate_file_checksums(test_file, algs)

        # Еталонні значення
        expected_crc = f"{zlib.crc32(content) & 0xFFFFFFFF:08X}"
        expected_md5 = hashlib.md5(content).hexdigest()
        expected_sha1 = hashlib.sha1(content).hexdigest()
        expected_sha256 = hashlib.sha256(content).hexdigest()
        expected_sha512 = hashlib.sha512(content).hexdigest()

        assert results["CRC32"] == expected_crc, f"CRC32 mismatch: {results['CRC32']} != {expected_crc}"
        assert results["MD5"] == expected_md5, f"MD5 mismatch: {results['MD5']} != {expected_md5}"
        assert results["SHA-1"] == expected_sha1, f"SHA-1 mismatch: {results['SHA-1']} != {expected_sha1}"
        assert results["SHA-256"] == expected_sha256, f"SHA-256 mismatch: {results['SHA-256']} != {expected_sha256}"
        assert results["SHA-512"] == expected_sha512, f"SHA-512 mismatch: {results['SHA-512']} != {expected_sha512}"
        print("✓ All 5 hash algorithms calculated accurately in single pass!")

        # 2. Тест генерації файлу хешів
        data_records = [{
            "name": "sample.txt",
            "path": test_file,
            "hashes": results
        }]

        sha256_content = ChecksumService.generate_checksum_file_content(data_records, "SHA-256")
        assert f"{expected_sha256}  sample.txt" in sha256_content

        sfv_content = ChecksumService.generate_checksum_file_content(data_records, "CRC32")
        assert f"sample.txt {expected_crc}" in sfv_content
        print("✓ Checksum file generation works for SHA-256 and SFV/CRC32")

        # 3. Тест парсингу створеного файлу
        chk_file = tmp_path / "sample.sha256"
        chk_file.write_text(sha256_content, encoding="utf-8")
        parsed = ChecksumService.parse_checksum_file(chk_file)
        assert len(parsed) == 1
        assert parsed[0]["filename"] == "sample.txt"
        assert parsed[0]["expected_hash"] == expected_sha256
        assert parsed[0]["algorithm"] == "SHA-256"
        print("✓ Parsed generated SHA-256 file correctly:", parsed)

        # 4. Тест парсингу SFV
        sfv_file = tmp_path / "sample.sfv"
        sfv_file.write_text(sfv_content, encoding="utf-8")
        parsed_sfv = ChecksumService.parse_checksum_file(sfv_file)
        assert len(parsed_sfv) == 1
        assert parsed_sfv[0]["filename"] == "sample.txt"
        assert parsed_sfv[0]["expected_hash"] == expected_crc
        assert parsed_sfv[0]["algorithm"] == "CRC32"
        print("✓ Parsed generated SFV file correctly:", parsed_sfv)

    print("ALL CHECKSUM SERVICE TESTS PASSED!")

if __name__ == "__main__":
    test_checksum_service()
