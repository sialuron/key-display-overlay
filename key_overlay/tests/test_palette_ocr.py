"""武器パレット OCR（色判定・数字認識）・自動採番・設定・レイアウトのユニットテスト。"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from key_overlay.config import OverlayConfig
from key_overlay.history import KeyHistoryEngine
from key_overlay.models import DeviceType, InputAction, InputEvent, KeyCategory
from key_overlay.palette_ocr import (
    _DIGIT_TEMPLATES_RAW,
    PaletteOcrTracker,
    detect_back_palette_orange,
    recognize_weapon_digit,
)
from key_overlay.presets import (
    BACK_PALETTE_MODE_HOLD,
    WeaponPalette,
    next_available_weapon_number,
    normalize_fixed_weapon_tabs,
    parse_weapon_tab_number,
    resolve_weapon_index_for_number,
)
from key_overlay.visualizer_state import (
    resolve_big_screen_panel_rects,
    resolve_ocr_palette_screen_rect,
)


def _make_solid_rgb(
    width: int,
    height: int,
    color: tuple[int, int, int],
    *,
    extra_stride: int = 0,
) -> tuple[bytearray, int]:
    stride = width * 3 + extra_stride
    buf = bytearray(stride * height)
    r, g, b = color
    for y in range(height):
        row_off = y * stride
        for x in range(width):
            off = row_off + x * 3
            buf[off] = r
            buf[off + 1] = g
            buf[off + 2] = b
    return buf, stride


def _render_synthetic_palette_with_digit(
    digit: int,
    *,
    bg_color: tuple[int, int, int],
    width: int = 160,
    height: int = 100,
    scale: int = 1,
    extra_stride: int = 0,
) -> tuple[bytearray, int]:
    buf, stride = _make_solid_rgb(width, height, bg_color, extra_stride=extra_stride)
    rows = _DIGIT_TEMPLATES_RAW[digit][0]
    ox = 12
    oy = 8
    for ry, row in enumerate(rows):
        for rx, ch in enumerate(row):
            if ch != "#":
                continue
            for sy in range(scale):
                for sx in range(scale):
                    px = ox + rx * scale + sx
                    py = oy + ry * scale + sy
                    if 0 <= px < width and 0 <= py < height:
                        off = py * stride + px * 3
                        buf[off] = 248
                        buf[off + 1] = 248
                        buf[off + 2] = 248
    return buf, stride


class TestPaletteOcr(unittest.TestCase):
    def test_detect_back_palette_orange_and_blue(self) -> None:
        orange_buf, orange_stride = _make_solid_rgb(120, 80, (195, 112, 40), extra_stride=4)
        is_back, ratio = detect_back_palette_orange(
            orange_buf, 120, 80, bytes_per_line=orange_stride, currently_back=False
        )
        self.assertTrue(is_back)
        self.assertGreater(ratio, 0.90)

        blue_buf, blue_stride = _make_solid_rgb(120, 80, (28, 72, 120), extra_stride=4)
        is_back_blue, ratio_blue = detect_back_palette_orange(
            blue_buf, 120, 80, bytes_per_line=blue_stride, currently_back=True
        )
        self.assertFalse(is_back_blue)
        self.assertLess(ratio_blue, 0.05)

    def test_detect_back_palette_hysteresis(self) -> None:
        # 無彩色暗背景に対してオレンジ比率をヒステリシス帯 (0.22 <= score < 0.34) にして検証
        w, h = 100, 100
        buf, stride = _make_solid_rgb(w, h, (45, 45, 45))
        for y in range(4, 24):
            row_off = y * stride
            for x in range(w):
                off = row_off + x * 3
                buf[off] = 205
                buf[off + 1] = 115
                buf[off + 2] = 35

        still_front, ratio1 = detect_back_palette_orange(
            buf, w, h, bytes_per_line=stride, currently_back=False
        )
        still_back, ratio2 = detect_back_palette_orange(
            buf, w, h, bytes_per_line=stride, currently_back=True
        )
        self.assertAlmostEqual(ratio1, ratio2, places=4)
        self.assertGreaterEqual(ratio1, 0.22)
        self.assertLess(ratio1, 0.34)
        self.assertFalse(still_front)
        self.assertTrue(still_back)

    def test_front_palette_navy_returns_even_with_orange_pa_icons(self) -> None:
        # 表パレット特有の紺・スレート青灰背景の中に、赤・オレンジ系の PA アイコンが大きく並んでいても
        # 裏パレット状態 (currently_back=True) から確実に表パレット (False) へ戻ることを検証
        w, h = 130, 68
        buf, stride = _make_solid_rgb(w, h, (35, 65, 95))
        # 中央帯（PA アイコン 3 枠相当）を赤・オレンジ系で塗りつぶす
        for y in range(int(h * 0.26), int(h * 0.72)):
            row_off = y * stride
            for x in range(int(w * 0.14), int(w * 0.86)):
                off = row_off + x * 3
                buf[off] = 185
                buf[off + 1] = 85
                buf[off + 2] = 40

        is_back_from_true, _ = detect_back_palette_orange(
            buf, w, h, bytes_per_line=stride, currently_back=True
        )
        is_back_from_false, _ = detect_back_palette_orange(
            buf, w, h, bytes_per_line=stride, currently_back=False
        )
        self.assertFalse(is_back_from_true)
        self.assertFalse(is_back_from_false)

    def test_compact_header_only_roi_color_and_digit(self) -> None:
        # 番号と番号の周囲のみのコンパクト監視枠（64x22）で、表(紺)⇔裏(オレンジ)と中央数字 1〜6 を検証
        w, h = 64, 22
        for is_back_bg, bg in ((False, (34, 43, 62)), (True, (105, 73, 50))):
            for digit in range(1, 7):
                buf, stride = _make_solid_rgb(w, h, bg)
                rows = _DIGIT_TEMPLATES_RAW[digit][0]
                ox = (w - 10) // 2
                oy = (h - 14) // 2
                for ry, row in enumerate(rows):
                    for rx, ch in enumerate(row):
                        if ch == "#":
                            off = (oy + ry) * stride + (ox + rx) * 3
                            buf[off : off + 3] = bytes((246, 246, 246))
                # 裏状態からでも表背景なら確実に False へ戻り、表状態からでも裏背景なら True になる
                det_from_true, _ = detect_back_palette_orange(buf, w, h, bytes_per_line=stride, currently_back=True)
                det_from_false, _ = detect_back_palette_orange(buf, w, h, bytes_per_line=stride, currently_back=False)
                self.assertEqual(det_from_true, is_back_bg)
                self.assertEqual(det_from_false, is_back_bg)
                d, conf = recognize_weapon_digit(buf, w, h, bytes_per_line=stride)
                self.assertEqual(d, digit, f"compact header bg={bg} expected={digit} got={d} conf={conf:.3f}")

    def test_recognize_weapon_digits_1_to_6_on_front_and_back_backgrounds(self) -> None:
        backgrounds = [
            (195, 110, 42),  # 裏パレット（オレンジ系）
            (28, 72, 118),   # 表パレット（青系）
        ]
        for bg in backgrounds:
            for digit in range(1, 7):
                buf, stride = _render_synthetic_palette_with_digit(
                    digit, bg_color=bg, width=160, height=100, scale=1, extra_stride=2
                )
                detected, conf = recognize_weapon_digit(buf, 160, 100, bytes_per_line=stride)
                self.assertEqual(detected, digit, f"bg={bg}, expected={digit}, got={detected}, conf={conf:.3f}")
                self.assertGreater(conf, 0.50)

    def test_palette_ocr_tracker_debounce_and_occlusion_hold(self) -> None:
        tracker = PaletteOcrTracker(digit_confirm_frames=2)

        buf3, stride3 = _render_synthetic_palette_with_digit(3, bg_color=(195, 110, 42))
        res1 = tracker.analyze_rgb(buf3, 160, 100, bytes_per_line=stride3)
        self.assertTrue(res1.is_back_palette)
        self.assertIsNone(res1.weapon_number)  # 1フレーム目は未確定

        res2 = tracker.analyze_rgb(buf3, 160, 100, bytes_per_line=stride3)
        self.assertTrue(res2.is_back_palette)
        self.assertEqual(res2.weapon_number, 3)  # 2フレーム連続で確定

        # 数字が一時的に隠れても最後の確定番号を保持する
        blank_buf, blank_stride = _make_solid_rgb(160, 100, (28, 72, 118))
        res3 = tracker.analyze_rgb(blank_buf, 160, 100, bytes_per_line=blank_stride)
        self.assertFalse(res3.is_back_palette)
        self.assertEqual(res3.weapon_number, 3)

        # 別番号「5」も 2 フレーム連続で確定する
        buf5, stride5 = _render_synthetic_palette_with_digit(5, bg_color=(28, 72, 118))
        res4 = tracker.analyze_rgb(buf5, 160, 100, bytes_per_line=stride5)
        self.assertEqual(res4.weapon_number, 3)
        res5 = tracker.analyze_rgb(buf5, 160, 100, bytes_per_line=stride5)
        self.assertEqual(res5.weapon_number, 5)

    def test_recognize_right_stem_and_thin_digit_one(self) -> None:
        # 日本語ゴシック風（右寄せ縦棒＋左上フック、下セリフなし）の「1」と極細 1px 幅の「1」を検証
        for bg in ((28, 72, 118), (195, 110, 42)):
            # 1) 右寄せフック型「1」(5x10)
            buf, stride = _make_solid_rgb(160, 100, bg)
            gothic_one = [
                "...##",
                ".####",
                "###.#",
                "...##",
                "...##",
                "...##",
                "...##",
                "...##",
                "...##",
                "...##",
            ]
            for ry, row in enumerate(gothic_one):
                for rx, ch in enumerate(row):
                    if ch == "#":
                        off = (8 + ry) * stride + (12 + rx) * 3
                        buf[off : off + 3] = bytes((248, 248, 248))
            det, conf = recognize_weapon_digit(buf, 160, 100, bytes_per_line=stride)
            self.assertEqual(det, 1, f"gothic_one failed on bg={bg}: got={det} conf={conf:.3f}")

            # 2) 極細 1px 幅の縦棒「1」(1x9)
            thin_buf, thin_stride = _make_solid_rgb(160, 100, bg)
            for ry in range(9):
                off = (8 + ry) * thin_stride + 14 * 3
                thin_buf[off : off + 3] = bytes((248, 248, 248))
            det_thin, conf_thin = recognize_weapon_digit(thin_buf, 160, 100, bytes_per_line=thin_stride)
            self.assertEqual(det_thin, 1, f"thin_one failed on bg={bg}: got={det_thin} conf={conf_thin:.3f}")


class TestWeaponAutoNumberingAndOcrIntegration(unittest.TestCase):
    def test_normalize_fixed_weapon_tabs_always_returns_1_to_6(self) -> None:
        # 「武器1」や欠番プリセットが常に ["1", "2", "3", "4", "5", "6"] へ正規化されること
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

    def test_parse_and_next_available_weapon_number(self) -> None:
        self.assertEqual(parse_weapon_tab_number("1"), 1)
        self.assertEqual(parse_weapon_tab_number(" 6 "), 6)
        self.assertEqual(parse_weapon_tab_number("武器3"), 3)
        self.assertIsNone(parse_weapon_tab_number("0"))
        self.assertIsNone(parse_weapon_tab_number("7"))
        self.assertIsNone(parse_weapon_tab_number("メイン"))

        self.assertEqual(next_available_weapon_number([]), 1)
        self.assertEqual(next_available_weapon_number(["1"]), 2)
        # 欠番（2）があれば最小の空き番号を埋める
        self.assertEqual(next_available_weapon_number(["1", "3"]), 2)
        # 1〜6 がすべて埋まっていれば None
        full_names = [str(i) for i in range(1, 7)]
        self.assertIsNone(next_available_weapon_number(full_names))

    def test_resolve_weapon_index_for_number(self) -> None:
        weapons = [WeaponPalette(name="1"), WeaponPalette(name="3"), WeaponPalette(name="5")]
        self.assertEqual(resolve_weapon_index_for_number(weapons, 1), 0)
        self.assertEqual(resolve_weapon_index_for_number(weapons, 3), 1)
        self.assertEqual(resolve_weapon_index_for_number(weapons, 5), 2)
        self.assertIsNone(resolve_weapon_index_for_number(weapons, 7))

        # 旧プリセットで自由名が使われている場合は 1 始まりインデックスへフォールバック
        legacy = [WeaponPalette(name="メイン"), WeaponPalette(name="サブ")]
        self.assertEqual(resolve_weapon_index_for_number(legacy, 1), 0)
        self.assertEqual(resolve_weapon_index_for_number(legacy, 2), 1)
        self.assertIsNone(resolve_weapon_index_for_number(legacy, 3))

    def test_history_engine_ocr_back_palette_override(self) -> None:
        engine = KeyHistoryEngine(OverlayConfig())
        engine.set_back_palette_config({"KEY_LSHIFT"}, BACK_PALETTE_MODE_HOLD)

        self.assertFalse(engine.is_back_palette_active())

        # OCR 強制 ON
        self.assertTrue(engine.set_ocr_back_palette_override(True))
        self.assertTrue(engine.is_back_palette_active())

        # Shift 押下中でも OCR 強制 OFF が優先される
        engine.process_event(
            InputEvent(
                device_type=DeviceType.KEYBOARD,
                code="KEY_LSHIFT",
                label="Shift",
                action=InputAction.PRESS,
                category=KeyCategory.MODIFIER,
                timestamp=1.0,
            )
        )
        self.assertTrue(engine.set_ocr_back_palette_override(False))
        self.assertFalse(engine.is_back_palette_active())

        # OCR 解除 (None) で既存のキー押下判定に戻る
        self.assertTrue(engine.set_ocr_back_palette_override(None))
        self.assertTrue(engine.is_back_palette_active())
        engine.process_event(
            InputEvent(
                device_type=DeviceType.KEYBOARD,
                code="KEY_LSHIFT",
                label="Shift",
                action=InputAction.RELEASE,
                category=KeyCategory.MODIFIER,
                timestamp=1.2,
            )
        )
        self.assertFalse(engine.is_back_palette_active())

    def test_config_and_visualizer_ocr_palette_rect(self) -> None:
        cfg = OverlayConfig(
            ocr_auto_detect_enabled=True,
            big_screen_panel_positions={"ocr_palette": [0.45, 0.85]},
            big_screen_panel_sizes={"ocr_palette": [0.15, 0.12]},
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "config.json"
            cfg.save(cfg_path)
            restored = OverlayConfig.load(cfg_path)
        self.assertTrue(restored.ocr_auto_detect_enabled)
        self.assertEqual(restored.big_screen_panel_positions["ocr_palette"], [0.45, 0.85])
        self.assertEqual(restored.big_screen_panel_sizes["ocr_palette"], [0.15, 0.12])

        # 編集モード中のみ ocr_palette パネルが含まれ、ロック時は含まれない
        edit_rects = resolve_big_screen_panel_rects(
            1920,
            1080,
            preferred_log_width=320,
            log_layout="vertical",
            show_keyboard=True,
            show_mouse=True,
            show_gamepad=False,
            edit_mode=True,
            custom_positions=restored.big_screen_panel_positions,
            custom_sizes=restored.big_screen_panel_sizes,
        )
        locked_rects = resolve_big_screen_panel_rects(
            1920,
            1080,
            preferred_log_width=320,
            log_layout="vertical",
            show_keyboard=True,
            show_mouse=True,
            show_gamepad=False,
            edit_mode=False,
            custom_positions=restored.big_screen_panel_positions,
            custom_sizes=restored.big_screen_panel_sizes,
        )
        self.assertIn("ocr_palette", edit_rects)
        self.assertNotIn("ocr_palette", locked_rects)

        rx, ry, rw, rh = resolve_ocr_palette_screen_rect(
            1920,
            1080,
            custom_positions=restored.big_screen_panel_positions,
            custom_sizes=restored.big_screen_panel_sizes,
        )
        self.assertGreaterEqual(rx, 0)
        self.assertGreaterEqual(ry, 0)
        self.assertGreaterEqual(rw, 44)
        self.assertGreaterEqual(rh, 18)
        self.assertLessEqual(rx + rw, 1920)
        self.assertLessEqual(ry + rh, 1080)

    def test_paint_ocr_palette_roi_card_renders_guide_and_top_right_toggle(self) -> None:
        import importlib.util
        import os

        if importlib.util.find_spec("PySide6") is None:
            self.skipTest("PySide6 not installed in this environment")

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtCore import QRect, Qt
        from PySide6.QtGui import QImage, QPainter
        from PySide6.QtWidgets import QApplication
        from key_overlay.ui.input_visualizer import paint_ocr_palette_roi_card

        app = QApplication.instance() or QApplication([])
        self.assertIsNotNone(app)

        img = QImage(1920, 1080, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        card = QRect(870, 952, 74, 26)
        vp = QRect(0, 0, 1920, 1080)

        painter = QPainter(img)
        toggle_rect, guide_rect = paint_ocr_palette_roi_card(
            painter,
            card,
            is_on=False,
            viewport_rect=vp,
        )
        painter.end()

        # 右上ボタンが赤枠の上側・右端に揃って配置され、実際に不透明ピクセルが描画されること
        self.assertFalse(toggle_rect.isEmpty())
        self.assertEqual(toggle_rect.right(), card.right())
        self.assertLess(toggle_rect.bottom(), card.top())
        self.assertGreater(img.pixelColor(toggle_rect.center()).alpha(), 150)

        # 赤枠の内側中央はほぼ完全透明（色汚染なし）であること
        self.assertLessEqual(img.pixelColor(card.center()).alpha(), 2)

        # 説明カードが赤枠の右側に配置され、赤枠と重ならず不透明描画されていること（ドラッグ移動用矩形）
        self.assertFalse(guide_rect.isEmpty())
        self.assertGreater(guide_rect.left(), card.right())
        self.assertFalse(guide_rect.intersects(card))
        self.assertGreater(img.pixelColor(guide_rect.center()).alpha(), 150)


if __name__ == "__main__":
    unittest.main()
