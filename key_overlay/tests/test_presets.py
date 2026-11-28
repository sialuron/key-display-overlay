"""ActionPreset と PresetManager のユニットテスト。"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from key_overlay.models import KeyBadge, KeyCategory
from key_overlay.presets import (
    DEFAULT_PRESETS_DIR,
    ActionPreset,
    PresetManager,
    normalize_key_token,
    sanitize_preset_id,
)


class TestPresets(unittest.TestCase):
    def test_normalize_key_token_supports_internal_and_human_names(self) -> None:
        self.assertEqual(normalize_key_token("MOUSE_LMB"), "MOUSE_LMB")
        self.assertEqual(normalize_key_token("LMB"), "MOUSE_LMB")
        self.assertEqual(normalize_key_token("lmb"), "MOUSE_LMB")
        self.assertEqual(normalize_key_token("Shift"), "KEY_LSHIFT")
        self.assertEqual(normalize_key_token("Space"), "KEY_SPACE")
        self.assertEqual(normalize_key_token("e"), "KEY_E")
        self.assertEqual(normalize_key_token("F5"), "KEY_F5")
        self.assertEqual(normalize_key_token("Wheel↑"), "MOUSE_WHEEL_UP")
        self.assertEqual(normalize_key_token("Wheel↓"), "MOUSE_WHEEL_DOWN")

    def test_resolve_single_multi_and_combo_priority(self) -> None:
        preset = ActionPreset(
            preset_id="ngs",
            name="NGS Test",
            bindings={
                "LMB": "通常攻撃",
                "RMB": "武器アクション",
                "Shift": "ステップ回避",
                "KEY_E": "決定",
            },
            combos={
                "Shift+LMB": "ステップアタック",
            },
        )

        # 単体キー
        b_lmb = KeyBadge("MOUSE_LMB", "LMB", KeyCategory.MOUSE)
        self.assertEqual(preset.resolve_for_badges([b_lmb]), "通常攻撃")

        # 同時押しコンボが単体より優先される
        b_shift = KeyBadge("KEY_LSHIFT", "Shift", KeyCategory.MODIFIER)
        self.assertEqual(preset.resolve_for_badges([b_shift, b_lmb]), "ステップアタック")

        # コンボ + 追加キーは両方表示される
        b_e = KeyBadge("KEY_E", "E", KeyCategory.ACTION)
        self.assertEqual(preset.resolve_for_badges([b_shift, b_lmb, b_e]), "ステップアタック / 決定")

        # コンボ定義なしの同時押しは "/" 結合
        b_rmb = KeyBadge("MOUSE_RMB", "RMB", KeyCategory.MOUSE)
        self.assertEqual(preset.resolve_for_badges([b_lmb, b_rmb]), "通常攻撃 / 武器アクション")

        # 未登録キーは空文字
        b_z = KeyBadge("KEY_Z", "Z", KeyCategory.ACTION)
        self.assertEqual(preset.resolve_for_badges([b_z]), "")

    def test_preset_manager_save_reload_delete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mgr = PresetManager(Path(tmp))
            self.assertEqual(mgr.list_presets(), [])

            preset = ActionPreset(
                preset_id=sanitize_preset_id("Hunter PA"),
                name="ハンター用",
                bindings={"MOUSE_LMB": "通常攻撃", "MOUSE_MB4": "ストリークキャリバー"},
                combos={"Shift+LMB": "ステップアタック"},
            )
            saved_path = mgr.save_preset(preset)
            self.assertTrue(saved_path.exists())

            reloaded = PresetManager(Path(tmp))
            loaded = reloaded.get("hunter_pa")
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(loaded.name, "ハンター用")
            self.assertEqual(loaded.resolve_single_code("MOUSE_MB4"), "ストリークキャリバー")

            self.assertTrue(reloaded.delete_preset("hunter_pa"))
            self.assertIsNone(reloaded.get("hunter_pa"))

    def test_bundled_pso2ngs_default_preset_loads(self) -> None:
        mgr = PresetManager(DEFAULT_PRESETS_DIR)
        default = mgr.get("pso2ngs_default")
        self.assertIsNotNone(default)
        assert default is not None
        self.assertEqual(default.resolve_single_code("MOUSE_LMB"), "通常攻撃")
        self.assertEqual(default.resolve_single_code("MOUSE_RMB"), "武器アクション")


if __name__ == "__main__":
    unittest.main()
