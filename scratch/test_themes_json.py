import sys
import json
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui.themes import ThemeManager, load_themes_from_disk, THEMES

def test_themes_json():
    # 1. Перевірка завантаження реальних JSON тем із папки themes/
    assert "classic_blue" in THEMES
    assert "solarized_dark" in THEMES
    assert "antigravity_dark" in THEMES
    assert "modern_dark" in THEMES
    print("✓ Successfully loaded all themes from themes/*.json files:", list(THEMES.keys()))

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)

        # 2. Додавання нової теми
        custom_theme = {
            "name": "Amber Retro",
            "bg": "#221100",
            "fg": "#FFAA00",
            "panel_bg": "#1A0C00",
            "panel_fg": "#FFAA00",
            "header_bg": "#442200",
            "header_fg": "#FFDD55"
            # решта ключів відсутні — має спрацювати fallback
        }
        (tmp_path / "amber_retro.json").write_text(json.dumps(custom_theme), encoding="utf-8")

        mgr = ThemeManager("amber_retro", themes_dir=tmp_path)
        assert mgr.current_key == "amber_retro"
        curr = mgr.current
        assert curr["name"] == "Amber Retro"
        assert curr["bg"] == "#221100"
        # Перевірка fallback для ключів, які не були вказані
        assert "toolbar_bg" in curr
        assert "terminal_prompt" in curr
        print("✓ Custom theme with fallback keys loaded successfully:", curr["name"])

        # 3. Перевірка списку назв тем
        display_names = mgr.get_theme_display_names()
        keys = [k for k, _ in display_names]
        assert "amber_retro" in keys
        print("✓ Theme display names contains amber_retro:", display_names)

        # 4. Додавання другої теми та перемикання
        custom_blue = {
            "name": "Custom Blue",
            "bg": "#000088",
            "fg": "#FFFFFF"
        }
        (tmp_path / "custom_blue.json").write_text(json.dumps(custom_blue), encoding="utf-8")
        mgr.reload_themes()

        listener_called = []
        mgr.add_listener(lambda t: listener_called.append(t["name"]))
        mgr.set_theme("custom_blue")
        assert mgr.current_key == "custom_blue"
        assert len(listener_called) == 1
        assert "Custom Blue" in listener_called[0]
        print("✓ Theme switching and listener notification works correctly")

    print("ALL THEME JSON TESTS PASSED!")

if __name__ == "__main__":
    test_themes_json()
