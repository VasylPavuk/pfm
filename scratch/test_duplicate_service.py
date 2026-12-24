import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from services.duplicate_finder_service import DuplicateFinderService

def test_duplicate_service():
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)

        dir_a = tmp_path / "folder_a"
        dir_b = tmp_path / "folder_b"
        dir_a.mkdir()
        dir_b.mkdir()

        # 1. Створюємо файли-дублікати
        content1 = b"Identical Duplicate Content 1234567890" * 200
        f1_a = dir_a / "photo1.jpg"
        f1_b = dir_b / "photo1_copy.jpg"
        f1_a.write_bytes(content1)
        f1_b.write_bytes(content1)

        # 2. Файли однакового розміру, але різного вмісту
        content2_a = b"AAAA" * 50
        content2_b = b"BBBB" * 50
        (dir_a / "same_size_diff_a.dat").write_bytes(content2_a)
        (dir_b / "same_size_diff_b.dat").write_bytes(content2_b)

        # 3. Унікальний файл
        (dir_a / "unique.txt").write_bytes(b"Unique file content")

        # Тест пошуку
        groups = DuplicateFinderService.find_duplicates(
            search_dirs=[dir_a, dir_b],
            name_mask="*.*",
            min_size_bytes=1,
            match_criteria="content"
        )

        assert len(groups) == 1, f"Expected 1 group, got {len(groups)}"
        grp = groups[0]
        assert len(grp.files) == 2
        file_names = {f.name for f in grp.files}
        assert file_names == {"photo1.jpg", "photo1_copy.jpg"}
        assert grp.wasted_size == len(content1)
        print("✓ DuplicateFinderService accurately identified identical duplicates and filtered out different files of same size!")

        # Тест фільтрації за маскою
        groups_txt = DuplicateFinderService.find_duplicates(
            search_dirs=[dir_a, dir_b],
            name_mask="*.txt"
        )
        assert len(groups_txt) == 0
        print("✓ Mask filtering verified successfully")

        # Тест звіту
        report_path = tmp_path / "report.txt"
        DuplicateFinderService.export_report_to_text(groups, report_path)
        assert report_path.exists()
        assert "photo1.jpg" in report_path.read_text(encoding="utf-8")
        print("✓ Duplicate report exported successfully")

        # Тест переміщення в ізоляцію
        quarantine = tmp_path / "quarantine"
        to_move = [f1_b]
        suc, errs, msgs = DuplicateFinderService.move_duplicates(to_move, quarantine)
        assert suc == 1
        assert (quarantine / "photo1_copy.jpg").exists()
        assert not f1_b.exists()
        print("✓ Duplicate file quarantine move succeeded")

        # Тест прямого видалення
        suc, errs, msgs = DuplicateFinderService.delete_duplicates([f1_a], to_recycle_bin=False)
        assert suc == 1
        assert not f1_a.exists()
        print("✓ Duplicate deletion succeeded")

    print("ALL DUPLICATE SERVICE TESTS PASSED!")

if __name__ == "__main__":
    test_duplicate_service()
