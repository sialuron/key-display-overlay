"""カラーテーマ定義（9テーマ・英語統一名称）のユニットテスト。"""

from __future__ import annotations

from dataclasses import fields
import re
import unittest

from key_overlay.models import KeyCategory
from key_overlay.themes import (
    DEFAULT_THEME_ID,
    THEME_ORDER,
    THEMES,
    ThemePalette,
    get_theme,
    list_themes,
    normalize_theme_id,
)

_HEX_COLOR_RE = re.compile(r"^#(?:[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$")


class TestThemes(unittest.TestCase):
    def test_nine_themes_with_unified_english_names(self) -> None:
        expected = [
            ("black", "Black", False),
            ("white", "White", True),
            ("blue", "Blue", False),
            ("red", "Red", False),
            ("green", "Green", False),
            ("light_blue", "Light Blue", False),
            ("pink", "Pink", False),
            ("beige", "Beige", True),
            ("brown", "Brown", False),
        ]
        self.assertEqual(len(THEME_ORDER), 9)
        self.assertEqual(set(THEMES.keys()), set(THEME_ORDER))

        themes = list_themes()
        self.assertEqual(
            [(t.theme_id, t.display_name, t.is_light) for t in themes],
            expected,
        )

    def test_normalize_and_get_theme(self) -> None:
        self.assertEqual(DEFAULT_THEME_ID, "black")
        self.assertEqual(normalize_theme_id(None), "black")
        self.assertEqual(normalize_theme_id(""), "black")
        self.assertEqual(normalize_theme_id("unknown_theme"), "black")

        self.assertEqual(normalize_theme_id("Light Blue"), "light_blue")
        self.assertEqual(normalize_theme_id("LIGHT-BLUE"), "light_blue")
        self.assertEqual(normalize_theme_id("  Beige "), "beige")
        self.assertEqual(normalize_theme_id("BROWN"), "brown")

        self.assertEqual(get_theme("pink").display_name, "Pink")
        self.assertEqual(get_theme("invalid").theme_id, "black")

    def test_all_color_tokens_and_categories_are_valid(self) -> None:
        all_categories = set(KeyCategory)
        non_color_fields = {"theme_id", "display_name", "is_light", "panel_bg_rgb", "category_colors"}

        for palette in list_themes():
            self.assertIsInstance(palette, ThemePalette)
            self.assertEqual(len(palette.panel_bg_rgb), 3)
            for ch in palette.panel_bg_rgb:
                self.assertIsInstance(ch, int)
                self.assertTrue(0 <= ch <= 255)

            self.assertEqual(set(palette.category_colors.keys()), all_categories)
            for cat, quad in palette.category_colors.items():
                self.assertEqual(len(quad), 4, f"{palette.theme_id}:{cat}")
                for hex_str in quad:
                    self.assertRegex(
                        hex_str,
                        _HEX_COLOR_RE,
                        f"Invalid hex in {palette.theme_id}.category_colors[{cat}]: {hex_str}",
                    )

            for f in fields(ThemePalette):
                if f.name in non_color_fields:
                    continue
                val = getattr(palette, f.name)
                self.assertIsInstance(val, str, f"{palette.theme_id}.{f.name}")
                self.assertRegex(
                    val,
                    _HEX_COLOR_RE,
                    f"Invalid hex in {palette.theme_id}.{f.name}: {val}",
                )


if __name__ == "__main__":
    unittest.main()
