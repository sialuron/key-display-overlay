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
    WeaponPalette,
    normalize_fixed_weapon_tabs,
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
        self.assertEqual(
            default.resolve_single_code("MOUSE_LMB", is_back_palette=True),
            "PA3（裏）",
        )
        self.assertTrue(default.is_switch_key("KEY_R"))
        self.assertEqual([w.name for w in default.weapons], ["1", "2", "3", "4", "5", "6"])

    def test_back_palette_hold_mode_and_history_snapshots(self) -> None:
        from key_overlay.config import OverlayConfig
        from key_overlay.history import KeyHistoryEngine
        from key_overlay.models import DeviceType, InputAction, InputEvent
        from key_overlay.presets import BACK_PALETTE_MODE_HOLD

        preset = ActionPreset(
            preset_id="ngs_hold",
            name="NGS Hold",
            bindings={"LMB": "通常攻撃", "Space": "ジャンプ", "R": "裏切替"},
            back_bindings={"LMB": "PA3（裏）"},
            switch_keys=["R"],
            back_palette_mode=BACK_PALETTE_MODE_HOLD,
        )
        engine = KeyHistoryEngine(OverlayConfig(merge_window_ms=40))
        engine.set_back_palette_config(preset.normalized_switch_codes, preset.back_palette_mode)

        # 1. 表パレットで LMB -> 通常攻撃
        engine.process_event(
            InputEvent(DeviceType.MOUSE, "MOUSE_LMB", "LMB", InputAction.PRESS, KeyCategory.MOUSE, 1.000)
        )
        engine.process_event(
            InputEvent(DeviceType.MOUSE, "MOUSE_LMB", "LMB", InputAction.RELEASE, KeyCategory.MOUSE, 1.010)
        )

        # 2. 直後 (20ms 後) に R を押しても、直前の表 LMB 行にはマージされず独立する
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_R", "R", InputAction.PRESS, KeyCategory.ACTION, 1.020)
        )
        self.assertTrue(engine.is_back_palette_active())
        self.assertEqual(len(engine.entries), 2)
        self.assertFalse(engine.entries[1].is_back_palette)  # 過去の表 LMB 行は表のまま！

        # 3. R を押した 15ms 後に LMB -> R 行にマージされて裏パレット行になる
        engine.process_event(
            InputEvent(DeviceType.MOUSE, "MOUSE_LMB", "LMB", InputAction.PRESS, KeyCategory.MOUSE, 1.035)
        )
        self.assertEqual(len(engine.entries), 2)
        self.assertTrue(engine.entries[0].is_back_palette)
        kw_back, used_back = preset.resolve_for_badges_detail(
            engine.entries[0].badges, is_back_palette=engine.entries[0].is_back_palette
        )
        self.assertEqual(kw_back, "PA3（裏）")
        self.assertTrue(used_back)

        # 4. R 押しっぱなしで裏未定義の Space -> 表の「ジャンプ」にフォールバック (used_back=False)
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_SPACE", "Space", InputAction.PRESS, KeyCategory.ACTION, 1.200)
        )
        kw_space, used_back_space = preset.resolve_for_badges_detail(
            engine.entries[0].badges, is_back_palette=engine.entries[0].is_back_palette
        )
        self.assertEqual(kw_space, "ジャンプ")
        self.assertFalse(used_back_space)

        # 5. R を離すと表パレットに戻るが、過去履歴の裏 LMB 行は裏のまま保持される
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_R", "R", InputAction.RELEASE, KeyCategory.ACTION, 1.300)
        )
        self.assertFalse(engine.is_back_palette_active())
        # 最古の表 LMB 行は表のまま
        kw_front, used_front = preset.resolve_for_badges_detail(
            engine.entries[-1].badges, is_back_palette=engine.entries[-1].is_back_palette
        )
        self.assertEqual(kw_front, "通常攻撃")
        self.assertFalse(used_front)

    def test_back_palette_toggle_mode(self) -> None:
        from key_overlay.config import OverlayConfig
        from key_overlay.history import KeyHistoryEngine
        from key_overlay.models import DeviceType, InputAction, InputEvent
        from key_overlay.presets import BACK_PALETTE_MODE_TOGGLE

        preset = ActionPreset(
            preset_id="ngs_toggle",
            name="NGS Toggle",
            bindings={"LMB": "通常攻撃", "R": "裏切替"},
            back_bindings={"LMB": "PA3（裏）"},
            switch_keys=["R"],
            back_palette_mode=BACK_PALETTE_MODE_TOGGLE,
        )
        engine = KeyHistoryEngine(OverlayConfig(merge_window_ms=0))
        engine.set_back_palette_config(preset.normalized_switch_codes, preset.back_palette_mode)

        # R を押して離す -> 裏パレット ON が維持される
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_R", "R", InputAction.PRESS, KeyCategory.ACTION, 1.0)
        )
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_R", "R", InputAction.RELEASE, KeyCategory.ACTION, 1.05)
        )
        self.assertTrue(engine.is_back_palette_active())

        # 裏状態で LMB -> PA3（裏）
        engine.process_event(
            InputEvent(DeviceType.MOUSE, "MOUSE_LMB", "LMB", InputAction.PRESS, KeyCategory.MOUSE, 1.2)
        )
        self.assertTrue(engine.entries[0].is_back_palette)
        self.assertEqual(
            preset.resolve_for_badges(engine.entries[0].badges, is_back_palette=engine.entries[0].is_back_palette),
            "PA3（裏）",
        )

        # 再度 R を押すと表へ戻る
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_R", "R", InputAction.PRESS, KeyCategory.ACTION, 1.5)
        )
        self.assertFalse(engine.is_back_palette_active())

    def test_multi_weapon_tabs_and_switch_keys(self) -> None:
        from key_overlay.config import OverlayConfig
        from key_overlay.history import KeyHistoryEngine
        from key_overlay.models import DeviceType, InputAction, InputEvent
        from key_overlay.presets import MAX_WEAPONS, WeaponPalette

        # 7 個渡しても最大 6 武器に制限される
        preset = ActionPreset(
            preset_id="hunter_multi",
            name="ハンター複数武器",
            switch_keys=["R"],
            weapons=[
                WeaponPalette(
                    name="ソード",
                    bindings={"LMB": "ソード通常", "MB4": "スパイラルエッジ"},
                    back_bindings={"LMB": "ソード裏PA"},
                    switch_keys=["1"],
                ),
                WeaponPalette(
                    name="ワイヤードランス",
                    bindings={"LMB": "ワイヤー通常", "MB4": "ヴェイパー"},
                    back_bindings={"LMB": "ワイヤー裏PA"},
                    switch_keys=["2"],
                ),
                WeaponPalette(name="パルチザン", bindings={"LMB": "パルチ通常"}, switch_keys=["3"]),
                WeaponPalette(name="武器4"),
                WeaponPalette(name="武器5"),
                WeaponPalette(name="武器6"),
                WeaponPalette(name="武器7_無視される"),
            ],
        )
        self.assertEqual(len(preset.weapons), MAX_WEAPONS)
        self.assertEqual(preset.normalized_weapon_switch_map, {"KEY_1": 0, "KEY_2": 1, "KEY_3": 2})

        # 保存・再読み込みで武器タブと switch_keys が保持される
        with tempfile.TemporaryDirectory() as tmp:
            mgr = PresetManager(Path(tmp))
            mgr.save_preset(preset)
            mgr.reload()
            loaded = mgr.get("hunter_multi")
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual([w.name for w in loaded.weapons], ["1", "2", "3", "4", "5", "6"])
            self.assertEqual(loaded.normalized_weapon_switch_map, {"KEY_1": 0, "KEY_2": 1, "KEY_3": 2})

        # KeyHistoryEngine と連動し、武器切替キーでアクティブ武器と表示キーワードが切り替わる
        engine = KeyHistoryEngine(OverlayConfig(merge_window_ms=0))
        engine.set_back_palette_config(preset.normalized_switch_codes, preset.back_palette_mode)
        engine.set_weapon_palette_config(len(preset.weapons), preset.normalized_weapon_switch_map)
        self.assertEqual(engine.active_weapon_index, 0)

        # 武器1（ソード）で LMB を押して離す
        engine.process_event(
            InputEvent(DeviceType.MOUSE, "MOUSE_LMB", "LMB", InputAction.PRESS, KeyCategory.MOUSE, 1.0)
        )
        engine.process_event(
            InputEvent(DeviceType.MOUSE, "MOUSE_LMB", "LMB", InputAction.RELEASE, KeyCategory.MOUSE, 1.05)
        )
        self.assertEqual(engine.entries[0].weapon_index, 0)
        self.assertEqual(
            preset.resolve_for_badges(engine.entries[0].badges, weapon_index=engine.entries[0].weapon_index),
            "ソード通常",
        )

        # キー 2 を押すと武器2へ切替
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_2", "2", InputAction.PRESS, KeyCategory.ACTION, 1.1)
        )
        self.assertEqual(engine.active_weapon_index, 1)
        self.assertEqual(
            preset.resolve_for_badges(engine.entries[0].badges, weapon_index=engine.entries[0].weapon_index),
            "武器切替: 2",
        )

        # 武器2 で LMB -> ワイヤー通常、過去のソード行は「ソード通常」のまま保持
        engine.process_event(
            InputEvent(DeviceType.MOUSE, "MOUSE_LMB", "LMB", InputAction.PRESS, KeyCategory.MOUSE, 1.2)
        )
        self.assertEqual(engine.entries[0].weapon_index, 1)
        self.assertEqual(
            preset.resolve_for_badges(engine.entries[0].badges, weapon_index=engine.entries[0].weapon_index),
            "ワイヤー通常",
        )
        self.assertEqual(
            preset.resolve_for_badges(engine.entries[-1].badges, weapon_index=engine.entries[-1].weapon_index),
            "ソード通常",
        )

    def test_combo_weapon_switch_keys_persist_and_switch(self) -> None:
        from key_overlay.config import OverlayConfig
        from key_overlay.history import KeyHistoryEngine
        from key_overlay.models import DeviceType, InputAction, InputEvent
        from key_overlay.presets import WeaponPalette, normalize_switch_expr

        preset = ActionPreset(
            preset_id="combo_weapon_switch",
            name="同時押し武器切替テスト",
            weapons=[
                WeaponPalette(name="ソード", bindings={"LMB": "ソード通常"}, switch_keys=["Shift+1"]),
                WeaponPalette(name="ライフル", bindings={"LMB": "ライフル通常"}, switch_keys=["Shift+2"]),
            ],
        )

        # 保存・再読み込み後も同時押し武器切替が保持され、expr_map に反映されること
        with tempfile.TemporaryDirectory() as tmp:
            mgr = PresetManager(Path(tmp))
            mgr.save_preset(preset)
            mgr.reload()
            loaded = mgr.get("combo_weapon_switch")
            assert loaded is not None
            expr_map = loaded.normalized_weapon_switch_expr_map
            self.assertEqual(expr_map.get(normalize_switch_expr("Shift+1")), 0)
            self.assertEqual(expr_map.get(normalize_switch_expr("Shift+2")), 1)

        engine = KeyHistoryEngine(OverlayConfig(merge_window_ms=40))
        engine.set_weapon_palette_config(
            len(preset.weapons),
            preset.normalized_weapon_switch_map,
            preset.normalized_weapon_switch_combos,
        )
        self.assertEqual(engine.active_weapon_index, 0)

        # Shift を押しながら 2 を押すと武器2（ライフル）へ切り替わる
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_LSHIFT", "Shift", InputAction.PRESS, KeyCategory.MODIFIER, 1.0)
        )
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_2", "2", InputAction.PRESS, KeyCategory.ACTION, 1.05)
        )
        self.assertEqual(engine.active_weapon_index, 1)

    def test_normalize_fixed_weapon_tabs_always_returns_1_to_6(self) -> None:
        legacy = [
            WeaponPalette(name="武器1", bindings={"LMB": "通常攻撃"}),
            WeaponPalette(name="武器3", bindings={"LMB": "3番攻撃"}, switch_keys=["3"]),
        ]
        normalized = normalize_fixed_weapon_tabs(legacy)
        self.assertEqual([w.name for w in normalized], ["1", "2", "3", "4", "5", "6"])
        self.assertEqual(normalized[0].bindings, {"LMB": "通常攻撃"})
        self.assertEqual(normalized[1].bindings, {})
        self.assertEqual(normalized[2].bindings, {"LMB": "3番攻撃"})
        self.assertEqual(normalized[2].switch_keys, ["3"])

    def test_weapon_switch_auto_resets_back_palette_and_manual_reset_keeps_history(self) -> None:
        from key_overlay.config import OverlayConfig
        from key_overlay.history import KeyHistoryEngine
        from key_overlay.models import DeviceType, InputAction, InputEvent
        from key_overlay.presets import BACK_PALETTE_MODE_HOLD, BACK_PALETTE_MODE_TOGGLE

        # 1. トグル方式: 裏パレット中に武器切替キー（単体・コンボ・ホイール）を押すと自動で表へ初期化されること
        engine = KeyHistoryEngine(OverlayConfig(merge_window_ms=40))
        engine.set_back_palette_config({"KEY_R"}, BACK_PALETTE_MODE_TOGGLE)
        engine.set_weapon_palette_config(
            weapon_count=6,
            switch_map={"KEY_1": 0, "KEY_2": 1, "MOUSE_WHEEL_DOWN": 2},
            switch_combos=[(frozenset({"KEY_LSHIFT", "KEY_3"}), 3)],
        )

        # R で裏パレット ON
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_R", "R", InputAction.PRESS, KeyCategory.ACTION, 1.0)
        )
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_R", "R", InputAction.RELEASE, KeyCategory.ACTION, 1.05)
        )
        self.assertTrue(engine.is_back_palette_active())

        # 武器 2 へ切替 → 自動で表パレットへリセット
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_2", "2", InputAction.PRESS, KeyCategory.ACTION, 1.2)
        )
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_2", "2", InputAction.RELEASE, KeyCategory.ACTION, 1.25)
        )
        self.assertEqual(engine.active_weapon_index, 1)
        self.assertFalse(engine.is_back_palette_active())
        self.assertFalse(engine.entries[0].is_back_palette)

        # 次の攻撃は表パレット扱いになること
        engine.process_event(
            InputEvent(DeviceType.MOUSE, "MOUSE_LMB", "LMB", InputAction.PRESS, KeyCategory.MOUSE, 1.4)
        )
        engine.process_event(
            InputEvent(DeviceType.MOUSE, "MOUSE_LMB", "LMB", InputAction.RELEASE, KeyCategory.MOUSE, 1.45)
        )
        self.assertFalse(engine.entries[0].is_back_palette)

        # 再度裏パレット ON → 同時押し武器切替（Shift+3）でも表へリセットされること
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_R", "R", InputAction.PRESS, KeyCategory.ACTION, 2.0)
        )
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_R", "R", InputAction.RELEASE, KeyCategory.ACTION, 2.05)
        )
        self.assertTrue(engine.is_back_palette_active())
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_LSHIFT", "Shift", InputAction.PRESS, KeyCategory.MODIFIER, 2.2)
        )
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_3", "3", InputAction.PRESS, KeyCategory.ACTION, 2.22)
        )
        self.assertEqual(engine.active_weapon_index, 3)
        self.assertFalse(engine.is_back_palette_active())

        # 再度裏パレット ON → ホイール武器切替でも表へリセットされること
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_R", "R", InputAction.PRESS, KeyCategory.ACTION, 3.0)
        )
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_R", "R", InputAction.RELEASE, KeyCategory.ACTION, 3.05)
        )
        self.assertTrue(engine.is_back_palette_active())
        engine.process_event(
            InputEvent(DeviceType.MOUSE, "MOUSE_WHEEL_DOWN", "Wheel↓", InputAction.WHEEL, KeyCategory.WHEEL, 3.2)
        )
        self.assertEqual(engine.active_weapon_index, 2)
        self.assertFalse(engine.is_back_palette_active())

        # 2. 右上の「表裏リセット」ボタン: 履歴を消さずに裏→表へ強制リセットできること
        engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_R", "R", InputAction.PRESS, KeyCategory.ACTION, 4.0)
        )
        self.assertTrue(engine.is_back_palette_active())
        history_count_before = len(engine.entries)
        self.assertTrue(engine.reset_back_palette())
        self.assertFalse(engine.is_back_palette_active())
        self.assertEqual(len(engine.entries), history_count_before)

        # 3. ホールド方式で切替キーが押しっぱなし張り付きになっても reset_back_palette() で表へ戻せること
        hold_engine = KeyHistoryEngine(OverlayConfig(merge_window_ms=40))
        hold_engine.set_back_palette_config({"KEY_R"}, BACK_PALETTE_MODE_HOLD)
        hold_engine.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_R", "R", InputAction.PRESS, KeyCategory.ACTION, 1.0)
        )
        self.assertTrue(hold_engine.is_back_palette_active())
        self.assertTrue(hold_engine.reset_back_palette())
        self.assertFalse(hold_engine.is_back_palette_active())


if __name__ == "__main__":
    unittest.main()
