"""大画面モード用の入力ビジュアライザ状態管理・レイアウト計算モジュール。

GUI フレームワーク（PySide6）に依存しない純粋 Python ロジックとして実装し、
70%（71キー）キーボード・マウス（サイドボタン付き）・ゲームパッド（Xbox 配置）の
押下状態・アナログ軸・フェード発光・レスポンシブ配置計算を担う。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import math
import time

from .models import DeviceType, InputAction, InputEvent, KeyCategory
from .presets import normalize_combo_key

DEFAULT_FLASH_FADE_SEC = 0.20
MOUSE_MOTION_DECAY_TAU = 0.09
MOUSE_MOTION_NORM_SCALE = 28.0

# 75%（86キー・ファンクション行付き）キーボードの論理幅・論理高（キーキャップ単位 u）
KEYBOARD_GRID_WIDTH_U = 17.0
KEYBOARD_GRID_HEIGHT_U = 6.2


@dataclass(frozen=True)
class KeycapDef:
    """キーボード上の 1 キー定義（キーキャップ単位 u）。"""

    code: str
    label: str
    x_u: float
    y_u: float
    w_u: float = 1.0
    h_u: float = 1.0
    category: KeyCategory = KeyCategory.ACTION
    alt_codes: tuple[str, ...] = ()


# 75%（86キー・ファンクション行 F1〜F12＋メイン＋ナビ＋独立矢印、テンキーなし）配列定義
KEYBOARD_75_LAYOUT: tuple[KeycapDef, ...] = (
    # Row 0 (y=0.0): Esc + F1〜F4 + F5〜F8 + F9〜F12 + Prt / Pau
    KeycapDef("KEY_ESC", "Esc", 0.0, 0.0, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_F1", "F1", 1.5, 0.0, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_F2", "F2", 2.5, 0.0, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_F3", "F3", 3.5, 0.0, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_F4", "F4", 4.5, 0.0, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_F5", "F5", 6.0, 0.0, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_F6", "F6", 7.0, 0.0, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_F7", "F7", 8.0, 0.0, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_F8", "F8", 9.0, 0.0, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_F9", "F9", 10.5, 0.0, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_F10", "F10", 11.5, 0.0, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_F11", "F11", 12.5, 0.0, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_F12", "F12", 13.5, 0.0, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_PRTSC", "Prt", 15.0, 0.0, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_PAUSE", "Pau", 16.0, 0.0, 1.0, 1.0, KeyCategory.ACTION, ("KEY_SCRLK",)),
    # Row 1 (y=1.2): 半/全 + 1〜0 + - ^ ¥ + BS + Ins / Hm
    KeycapDef("KEY_HANKAKU_ZENKAKU", "半/全", 0.0, 1.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_1", "1", 1.0, 1.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_2", "2", 2.0, 1.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_3", "3", 3.0, 1.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_4", "4", 4.0, 1.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_5", "5", 5.0, 1.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_6", "6", 6.0, 1.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_7", "7", 7.0, 1.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_8", "8", 8.0, 1.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_9", "9", 9.0, 1.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_0", "0", 10.0, 1.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_OEM_MINUS", "-", 11.0, 1.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_OEM_7", "^", 12.0, 1.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_OEM_5", "¥", 13.0, 1.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_BACKSPACE", "BS", 14.0, 1.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_INS", "Ins", 15.0, 1.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_HOME", "Hm", 16.0, 1.2, 1.0, 1.0, KeyCategory.ACTION),
    # Row 2 (y=2.2): Tab + Q〜P + @ [ + 縦長 Enter + Del / End
    KeycapDef("KEY_TAB", "Tab", 0.0, 2.2, 1.5, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_Q", "Q", 1.5, 2.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_W", "W", 2.5, 2.2, 1.0, 1.0, KeyCategory.MOVEMENT),
    KeycapDef("KEY_E", "E", 3.5, 2.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_R", "R", 4.5, 2.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_T", "T", 5.5, 2.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_Y", "Y", 6.5, 2.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_U", "U", 7.5, 2.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_I", "I", 8.5, 2.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_O", "O", 9.5, 2.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_P", "P", 10.5, 2.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_OEM_3", "@", 11.5, 2.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_OEM_4", "[", 12.5, 2.2, 1.25, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_ENTER", "Ent", 13.75, 2.2, 1.25, 2.0, KeyCategory.ACTION, ("KEY_NUMENTER",)),
    KeycapDef("KEY_DEL", "Del", 15.0, 2.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_END", "End", 16.0, 2.2, 1.0, 1.0, KeyCategory.ACTION),
    # Row 3 (y=3.2): Caps + A〜L + ; : ]（右端は Row 2 の縦長 Enter が接続）+ PU / PD
    KeycapDef("KEY_CAPSLOCK", "Caps", 0.0, 3.2, 1.75, 1.0, KeyCategory.MODIFIER),
    KeycapDef("KEY_A", "A", 1.75, 3.2, 1.0, 1.0, KeyCategory.MOVEMENT),
    KeycapDef("KEY_S", "S", 2.75, 3.2, 1.0, 1.0, KeyCategory.MOVEMENT),
    KeycapDef("KEY_D", "D", 3.75, 3.2, 1.0, 1.0, KeyCategory.MOVEMENT),
    KeycapDef("KEY_F", "F", 4.75, 3.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_G", "G", 5.75, 3.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_H", "H", 6.75, 3.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_J", "J", 7.75, 3.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_K", "K", 8.75, 3.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_L", "L", 9.75, 3.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_OEM_PLUS", ";", 10.75, 3.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_OEM_1", ":", 11.75, 3.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_OEM_6", "]", 12.75, 3.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_PGUP", "PU", 15.0, 3.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_PGDN", "PD", 16.0, 3.2, 1.0, 1.0, KeyCategory.ACTION),
    # Row 4 (y=4.2): Shift + Z〜M + , . / \ + RShift + ↑
    KeycapDef("KEY_LSHIFT", "Shift", 0.0, 4.2, 2.25, 1.0, KeyCategory.MODIFIER),
    KeycapDef("KEY_Z", "Z", 2.25, 4.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_X", "X", 3.25, 4.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_C", "C", 4.25, 4.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_V", "V", 5.25, 4.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_B", "B", 6.25, 4.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_N", "N", 7.25, 4.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_M", "M", 8.25, 4.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_OEM_COMMA", ",", 9.25, 4.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_OEM_PERIOD", ".", 10.25, 4.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_OEM_2", "/", 11.25, 4.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_OEM_102", "\\", 12.25, 4.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_RSHIFT", "Shift", 13.25, 4.2, 1.75, 1.0, KeyCategory.MODIFIER),
    KeycapDef("KEY_UP", "↑", 15.0, 4.2, 1.0, 1.0, KeyCategory.MOVEMENT),
    # Row 5 (y=5.2): Ctrl Win Alt 無変 Space 変換 かな RAlt RCtrl + ← ↓ →
    KeycapDef("KEY_LCTRL", "Ctrl", 0.0, 5.2, 1.5, 1.0, KeyCategory.MODIFIER),
    KeycapDef("KEY_LWIN", "Win", 1.5, 5.2, 1.0, 1.0, KeyCategory.MODIFIER),
    KeycapDef("KEY_LALT", "Alt", 2.5, 5.2, 1.25, 1.0, KeyCategory.MODIFIER),
    KeycapDef("KEY_NONCONVERT", "無変", 3.75, 5.2, 1.25, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_SPACE", "Space", 5.0, 5.2, 4.5, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_CONVERT", "変換", 9.5, 5.2, 1.25, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_KANA", "かな", 10.75, 5.2, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_RALT", "Alt", 11.75, 5.2, 1.25, 1.0, KeyCategory.MODIFIER),
    KeycapDef("KEY_RCTRL", "Ctrl", 13.0, 5.2, 1.0, 1.0, KeyCategory.MODIFIER, ("KEY_RWIN",)),
    KeycapDef("KEY_LEFT", "←", 14.0, 5.2, 1.0, 1.0, KeyCategory.MOVEMENT),
    KeycapDef("KEY_DOWN", "↓", 15.0, 5.2, 1.0, 1.0, KeyCategory.MOVEMENT),
    KeycapDef("KEY_RIGHT", "→", 16.0, 5.2, 1.0, 1.0, KeyCategory.MOVEMENT),
)

# 後方互換エイリアス
KEYBOARD_70_LAYOUT = KEYBOARD_75_LAYOUT
TKL_KEYBOARD_LAYOUT = KEYBOARD_75_LAYOUT
LEFT_HALF_KEYBOARD_LAYOUT = KEYBOARD_75_LAYOUT


class InputVisualizerState:
    """キーボード・マウス・ゲームパッドのリアルタイム入力状態と残光タイマーを管理する。"""

    def __init__(self) -> None:
        self._pressed: set[str] = set()
        self._recent_triggers: dict[str, float] = {}
        self._axes: dict[str, float] = {
            "GP_AXIS_LX": 0.0,
            "GP_AXIS_LY": 0.0,
            "GP_AXIS_RX": 0.0,
            "GP_AXIS_RY": 0.0,
            "GP_AXIS_LT": 0.0,
            "GP_AXIS_RT": 0.0,
        }
        self._mouse_raw_x: float = 0.0
        self._mouse_raw_y: float = 0.0
        self._mouse_move_at: float = 0.0
        self.gamepad_seen: bool = False

    def _decay_mouse_raw(self, now: float) -> tuple[float, float]:
        if self._mouse_raw_x == 0.0 and self._mouse_raw_y == 0.0:
            return (0.0, 0.0)
        dt = max(0.0, now - self._mouse_move_at)
        if dt <= 0.0:
            return (self._mouse_raw_x, self._mouse_raw_y)
        factor = math.exp(-dt / MOUSE_MOTION_DECAY_TAU)
        return (self._mouse_raw_x * factor, self._mouse_raw_y * factor)

    def process_event(self, event: InputEvent) -> bool:
        """入力イベントを反映し、ビジュアライザ再描画が必要なら True を返す。"""
        if event.device_type == DeviceType.GAMEPAD:
            self.gamepad_seen = True

        ts = event.timestamp if event.timestamp > 0 else time.monotonic()

        if event.action == InputAction.PRESS:
            was_pressed = event.code in self._pressed
            self._pressed.add(event.code)
            self._recent_triggers[event.code] = ts
            return not was_pressed or True

        if event.action == InputAction.RELEASE:
            removed = event.code in self._pressed
            self._pressed.discard(event.code)
            if removed:
                # 離した直後に滑らかな減衰発光を残す
                self._recent_triggers[event.code] = ts
            return removed

        if event.action == InputAction.WHEEL:
            self._recent_triggers[event.code] = ts
            return True

        if event.action == InputAction.AXIS:
            if event.code in ("MOUSE_MOVE_DX", "MOUSE_MOVE_DY"):
                delta = float(event.value)
                if delta == 0.0:
                    return False
                rx, ry = self._decay_mouse_raw(ts)
                if event.code == "MOUSE_MOVE_DX":
                    rx = max(-160.0, min(160.0, rx + delta))
                else:
                    ry = max(-160.0, min(160.0, ry + delta))
                self._mouse_raw_x = rx
                self._mouse_raw_y = ry
                self._mouse_move_at = max(self._mouse_move_at, ts)
                return True

            old_val = self._axes.get(event.code, 0.0)
            new_val = max(-1.0, min(1.0, float(event.value)))
            if old_val != new_val:
                self._axes[event.code] = new_val
                return True
            return False

        return False

    def mouse_motion_vector(self, now: float) -> tuple[float, float]:
        """マウスの X / Y 軸移動・加速ベクトル `(-1.0..1.0, -1.0..1.0)` を返す（+X=右, +Y=下）。"""
        rx, ry = self._decay_mouse_raw(now)
        vx = math.tanh(rx / MOUSE_MOTION_NORM_SCALE)
        vy = math.tanh(ry / MOUSE_MOTION_NORM_SCALE)
        if math.hypot(vx, vy) < 0.03:
            return (0.0, 0.0)
        return (vx, vy)

    def is_pressed(self, code: str, *, alt_codes: tuple[str, ...] = ()) -> bool:
        if code in self._pressed:
            return True
        return any(c in self._pressed for c in alt_codes)

    def glow_for(
        self,
        code: str,
        now: float,
        *,
        alt_codes: tuple[str, ...] = (),
        fade_sec: float = DEFAULT_FLASH_FADE_SEC,
    ) -> float:
        """指定コードの発光強度 (0.0 〜 1.0) を返す。押下中は 1.0、解放・瞬間入力後は滑らかに減衰。"""
        if self.is_pressed(code, alt_codes=alt_codes):
            return 1.0
        if fade_sec <= 0.0:
            return 0.0
        best = 0.0
        for candidate in (code, *alt_codes):
            ts = self._recent_triggers.get(candidate)
            if ts is None:
                continue
            age = max(0.0, now - ts)
            if age < fade_sec:
                intensity = 1.0 - (age / fade_sec)
                if intensity > best:
                    best = intensity
        return best

    def axis_value(self, code: str) -> float:
        return self._axes.get(code, 0.0)

    def has_active_animation(
        self,
        now: float,
        *,
        fade_sec: float = DEFAULT_FLASH_FADE_SEC,
    ) -> bool:
        """減衰中の残光またはマウス移動ベクトルがあるか確認し、期限切れを自動掃除する。"""
        expired = [
            code
            for code, ts in self._recent_triggers.items()
            if code not in self._pressed and (now - ts) >= fade_sec
        ]
        for code in expired:
            self._recent_triggers.pop(code, None)
        has_trigger_glow = any(
            code not in self._pressed and (now - ts) < fade_sec
            for code, ts in self._recent_triggers.items()
        )
        mx, my = self.mouse_motion_vector(now)
        if mx == 0.0 and my == 0.0:
            self._mouse_raw_x = 0.0
            self._mouse_raw_y = 0.0
            return has_trigger_glow
        return True

    def release_all(self) -> None:
        self._pressed.clear()
        self._mouse_raw_x = 0.0
        self._mouse_raw_y = 0.0
        for key in list(self._axes):
            self._axes[key] = 0.0

    def clear(self) -> None:
        self._pressed.clear()
        self._recent_triggers.clear()
        self._mouse_raw_x = 0.0
        self._mouse_raw_y = 0.0
        for key in list(self._axes):
            self._axes[key] = 0.0


def compute_big_screen_log_rect(
    screen_w: int,
    screen_h: int,
    preferred_log_width: int,
) -> tuple[int, int, int, int]:
    """大画面モード時に右側へ表示する縦ログパネルの既定矩形 `(x, y, w, h)` を計算する。

    右上フローティングバー・右下チャット入力欄に被らない右側エリア
    （x≈78.2%, y≈9.1%, w≈19.25%, h≈69.6% / 右余白≈2.5%, 下余白≈21.3%）に初期配置し、
    大画面編集中は 4 辺リサイズおよび全画面内の自由なドラッグ移動ができる。
    """
    _ = preferred_log_width  # 既定サイズはモニター解像度比（赤枠サイズ感）を基準とし、調整はカスタムサイズで保持
    safe_w = max(320, int(screen_w))
    safe_h = max(240, int(screen_h))

    right_margin = max(8, int(round(safe_w * 0.025)))
    max_log_w = max(260, safe_w - 320 - right_margin) if safe_w >= 620 else max(240, safe_w // 2)
    log_w = min(max(260, int(round(safe_w * 0.1925))), max_log_w)
    x = max(8, safe_w - right_margin - log_w)

    y = max(44, int(round(safe_h * 0.091)))
    max_log_h = max(220, safe_h - y - 8)
    log_h = min(max(220, int(round(safe_h * 0.696))), max_log_h)
    if y + log_h > safe_h - 8:
        y = max(8, safe_h - 8 - log_h)

    return (x, y, log_w, log_h)


_BIG_SCREEN_BOTTOM_BASELINE_RATIO = 0.8835


def compute_big_screen_horizontal_log_rect(
    screen_w: int,
    screen_h: int,
) -> tuple[int, int, int, int]:
    """大画面モードの横読みログパネル矩形 `(x, y, w, h)` を計算する。

    PSO2:NGS の下部サブパレット直上・左下ビジュアライザと右側 DPS 表示の間の
    中央下部エリア（x≈30.5%〜61.4%, 下端≈88.35% 揃え・高さ≈8.35%）に配置する。
    """
    safe_w = max(320, int(screen_w))
    safe_h = max(240, int(screen_h))

    x = int(round(safe_w * 0.305))
    w = max(220, int(round(safe_w * 0.309)))
    if x + w > safe_w - 8:
        w = max(180, safe_w - 8 - x)
    if x + w > safe_w - 8:
        x = max(8, safe_w - 8 - w)

    bottom_y = min(safe_h - 8, int(round(safe_h * _BIG_SCREEN_BOTTOM_BASELINE_RATIO)))
    h = max(92, min(185, int(round(safe_h * 0.0835))))
    y = max(8, bottom_y - h)

    return (x, y, w, h)


def compute_big_screen_edit_panel_rect(
    screen_w: int,
    screen_h: int,
    preferred_log_width: int,
) -> tuple[int, int, int, int]:
    """大画面・横読みログ編集中のみ右上に表示するコンパクト編集パネルの矩形を返す。"""
    safe_w = max(320, int(screen_w))
    safe_h = max(240, int(screen_h))
    max_w = max(260, safe_w - 320) if safe_w >= 620 else max(240, safe_w // 2)
    panel_w = min(max(300, int(preferred_log_width)), max_w)
    panel_h = min(max(180, safe_h), 266)
    return (safe_w - panel_w, 0, panel_w, panel_h)


def compute_visualizer_dock_rects(
    area_w: int,
    area_h: int,
    *,
    show_keyboard: bool = True,
    show_mouse: bool = True,
    show_gamepad: bool = True,
    include_hidden: bool = False,
) -> dict[str, tuple[int, int, int, int]]:
    """画面左下（PSO2:NGS HP/PP バー直上）の入力ビジュアライザ各カード矩形を計算する。

    キーボード・マウス・ゲームパッドを隙間なく横並び（下端≈88.35% で横ログと下端揃え、
    高さ≈10.6%）に初期配置し、ロック前後や一部デバイス OFF 時もサイズ・位置が変わらないよう
    常に全 3 デバイス基準で算出してから非表示分のみ除外する。
    """
    all_devices: tuple[tuple[str, float, bool], ...] = (
        ("keyboard", 2.65, show_keyboard),
        ("mouse", 0.70, show_mouse),
        ("gamepad", 1.42, show_gamepad),
    )
    if area_w < 160 or area_h < 120:
        return {}
    if not include_hidden and not any(vis for _, _, vis in all_devices):
        return {}

    margin_left = 8
    margin_right = 8
    gap = 0
    avail_w = max(120, area_w - margin_left - margin_right)
    bottom_y = min(area_h - 8, int(round(area_h * _BIG_SCREEN_BOTTOM_BASELINE_RATIO)))
    # 75%（6行）キーボード＋マウス＋ゲームパッドの標準高さ（画面高の約 10.6%）
    base_h = max(76, min(240, int(round(area_h * 0.106))))

    # 常に 3 デバイス合計のアスペクト比で高さを算出することでロック前後のサイズ変動を防止
    total_aspect = sum(ratio for _, ratio, _ in all_devices)
    total_gaps = gap * (len(all_devices) - 1)
    max_h_for_width = int((avail_w - total_gaps) / max(0.1, total_aspect))
    max_h_for_height = max(72, bottom_y - 8)
    card_h = max(72, min(base_h, max_h_for_width, max_h_for_height))

    start_x = margin_left
    top_y = max(8, bottom_y - card_h)

    rects: dict[str, tuple[int, int, int, int]] = {}
    cursor_x = start_x
    for dev_key, ratio, is_visible in all_devices:
        w = max(56, int(round(card_h * ratio)))
        if include_hidden or is_visible:
            rects[dev_key] = (cursor_x, top_y, w, card_h)
        cursor_x += w + gap

    return rects


@dataclass(frozen=True)
class SnapGuide:
    """ドラッグ中のマグネット吸着ガイド線（垂直 'v' または水平 'h'）。"""

    orientation: str  # "v" | "h"
    pos: int
    start: int
    end: int


def snap_panel_rect(
    x: int,
    y: int,
    w: int,
    h: int,
    *,
    screen_w: int,
    screen_h: int,
    other_rects: dict[str, tuple[int, int, int, int]],
    snap_threshold: int = 14,
    edge_margin: int = 8,
) -> tuple[int, int, list[SnapGuide]]:
    """ドラッグ中のパネル矩形を他パネルの辺や画面端にマグネット吸着させる。

    パネル同士は辺がぴったり吸い付く（隙間 0）ほか、左端／右端／上端／下端／中央揃えにも吸着する。
    """
    safe_sw = max(1, int(screen_w))
    safe_sh = max(1, int(screen_h))
    max_x = max(0, safe_sw - w)
    max_y = max(0, safe_sh - h)

    raw_x = max(0, min(max_x, int(round(x))))
    raw_y = max(0, min(max_y, int(round(y))))
    thresh = max(0, int(snap_threshold))

    # --- X 軸吸着候補: (距離, 吸着後x, ガイド線x, ガイドy開始, ガイドy終了) ---
    best_x: tuple[int, int, int, int, int] | None = None

    def _consider_x(cand_x: int, guide_x: int, gy0: int, gy1: int) -> None:
        nonlocal best_x
        if cand_x < 0 or cand_x > max_x:
            return
        dist = abs(raw_x - cand_x)
        if dist <= thresh and (best_x is None or dist < best_x[0]):
            best_x = (dist, cand_x, guide_x, gy0, gy1)

    # 1. 他パネルとの X 吸着（辺の吸い付き・端揃え・中央揃え）
    for ox, oy, ow, oh in other_rects.values():
        gy0 = min(raw_y, oy)
        gy1 = max(raw_y + h, oy + oh)
        # 左辺 ↔ 他パネル右辺（ぴったり吸い付き）
        _consider_x(ox + ow, ox + ow, gy0, gy1)
        # 右辺 ↔ 他パネル左辺（ぴったり吸い付き）
        _consider_x(ox - w, ox, gy0, gy1)
        # 左辺揃え / 右辺揃え / 中央揃え
        _consider_x(ox, ox, gy0, gy1)
        _consider_x(ox + ow - w, ox + ow, gy0, gy1)
        _consider_x(ox + (ow - w) // 2, ox + ow // 2, gy0, gy1)

    # 2. 画面端・画面中央への X 吸着
    _consider_x(0, 0, 0, safe_sh)
    _consider_x(edge_margin, edge_margin, 0, safe_sh)
    _consider_x(max_x, safe_sw, 0, safe_sh)
    _consider_x(max_x - edge_margin, safe_sw - edge_margin, 0, safe_sh)
    _consider_x((safe_sw - w) // 2, safe_sw // 2, 0, safe_sh)

    snapped_x = best_x[1] if best_x is not None else raw_x

    # --- Y 軸吸着候補: (距離, 吸着後y, ガイド線y, ガイドx開始, ガイドx終了) ---
    best_y: tuple[int, int, int, int, int] | None = None

    def _consider_y(cand_y: int, guide_y: int, gx0: int, gx1: int) -> None:
        nonlocal best_y
        if cand_y < 0 or cand_y > max_y:
            return
        dist = abs(raw_y - cand_y)
        if dist <= thresh and (best_y is None or dist < best_y[0]):
            best_y = (dist, cand_y, guide_y, gx0, gx1)

    # 1. 他パネルとの Y 吸着（上下辺の吸い付き・端揃え・中央揃え）
    for ox, oy, ow, oh in other_rects.values():
        gx0 = min(snapped_x, ox)
        gx1 = max(snapped_x + w, ox + ow)
        # 上辺 ↔ 他パネル下辺（ぴったり吸い付き）
        _consider_y(oy + oh, oy + oh, gx0, gx1)
        # 下辺 ↔ 他パネル上辺（ぴったり吸い付き）
        _consider_y(oy - h, oy, gx0, gx1)
        # 上辺揃え / 下辺揃え / 中央揃え
        _consider_y(oy, oy, gx0, gx1)
        _consider_y(oy + oh - h, oy + oh, gx0, gx1)
        _consider_y(oy + (oh - h) // 2, oy + oh // 2, gx0, gx1)

    # 2. 画面端・画面中央への Y 吸着
    _consider_y(0, 0, 0, safe_sw)
    _consider_y(edge_margin, edge_margin, 0, safe_sw)
    _consider_y(max_y, safe_sh, 0, safe_sw)
    _consider_y(max_y - edge_margin, safe_sh - edge_margin, 0, safe_sw)
    _consider_y((safe_sh - h) // 2, safe_sh // 2, 0, safe_sw)

    snapped_y = best_y[1] if best_y is not None else raw_y

    guides: list[SnapGuide] = []
    if best_x is not None:
        guides.append(SnapGuide("v", best_x[2], best_x[3], best_x[4]))
    if best_y is not None:
        guides.append(SnapGuide("h", best_y[2], best_y[3], best_y[4]))
    return (snapped_x, snapped_y, guides)


BIG_SCREEN_PANEL_MIN_SIZES: dict[str, tuple[int, int]] = {
    "keyboard": (220, 84),
    "mouse": (64, 92),
    "gamepad": (120, 88),
    "timer": (136, 56),
    "info": (124, 54),
    "ocr_palette": (44, 18),
    "horizontal_log": (220, 86),
    "vertical_log": (260, 220),
}


JAPANESE_WEEKDAYS: tuple[str, ...] = ("月", "火", "水", "木", "金", "土", "日")


@dataclass(frozen=True)
class InfoTickerFrame:
    """情報パネル（年月日／時分／自由記入欄）の 1 フレーム描画状態。"""

    slide_kind: str  # "date" | "time" | "memo"
    title: str
    text: str
    alpha: float  # 0.0〜1.0（フェードアウト→フェードイン）
    slide_index: int
    slide_count: int
    animating: bool


def format_japanese_date(dt: datetime) -> str:
    """ローカル日時を `YYYY/MM/DD (曜)` 形式にフォーマットする。"""
    weekday_jp = JAPANESE_WEEKDAYS[dt.weekday() % 7]
    return f"{dt.year:04d}/{dt.month:02d}/{dt.day:02d} ({weekday_jp})"


def format_hour_minute(dt: datetime) -> str:
    """ローカル日時を `HH:MM` 形式にフォーマットする。"""
    return f"{dt.hour:02d}:{dt.minute:02d}"


def evaluate_info_ticker_frame(
    elapsed_sec: float,
    *,
    now_dt: datetime,
    free_text: str = "",
    hold_sec: float = 3.6,
    fade_out_sec: float = 0.45,
    fade_in_sec: float = 0.45,
) -> InfoTickerFrame:
    """経過秒数から、フェードアウト→フェードインで交互表示する現在フレームを計算する。

    - 自由記入欄が空欄の場合は `年月日（曜日）` と `時分` の 2 項目のみ交互表示する。
    - 自由記入欄に文字がある場合は `年月日（曜日）` → `時分` → `自由記入欄` の 3 項目を交互表示する。
    """
    slides: list[tuple[str, str, str]] = [
        ("date", "DATE", format_japanese_date(now_dt)),
        ("time", "TIME", format_hour_minute(now_dt)),
    ]
    cleaned_memo = str(free_text or "").strip()
    if cleaned_memo:
        slides.append(("memo", "MEMO", cleaned_memo))

    count = len(slides)
    h_sec = max(0.2, float(hold_sec))
    fo_sec = max(0.05, float(fade_out_sec))
    fi_sec = max(0.05, float(fade_in_sec))
    slot_sec = h_sec + fo_sec + fi_sec

    t = max(0.0, float(elapsed_sec))
    slot_idx = int(t // slot_sec) % count
    u = t % slot_sec

    if u < h_sec:
        active_idx = slot_idx
        alpha = 1.0
        animating = False
    elif u < h_sec + fo_sec:
        p = max(0.0, min(1.0, (u - h_sec) / fo_sec))
        eased = p * p * (3.0 - 2.0 * p)
        active_idx = slot_idx
        alpha = max(0.0, 1.0 - eased)
        animating = True
    else:
        p = max(0.0, min(1.0, (u - h_sec - fo_sec) / fi_sec))
        eased = p * p * (3.0 - 2.0 * p)
        active_idx = (slot_idx + 1) % count
        alpha = min(1.0, eased)
        animating = True

    kind, title, text = slides[active_idx]
    return InfoTickerFrame(
        slide_kind=kind,
        title=title,
        text=text,
        alpha=alpha,
        slide_index=active_idx,
        slide_count=count,
        animating=animating,
    )


def compute_big_screen_info_rect(
    screen_w: int,
    screen_h: int,
) -> tuple[int, int, int, int]:
    """大画面モードの情報パネル（日付・時刻・自由記入）矩形 `(x, y, w, h)` を計算する。

    左下 HP/PP バーと下部武器パレットの間の空き領域（x≈20.7%〜29.6%, y≈90.6%〜98.3%）に配置する。
    """
    safe_w = max(320, int(screen_w))
    safe_h = max(240, int(screen_h))

    x = int(round(safe_w * 0.207))
    w = max(124, int(round(safe_w * 0.089)))
    if x + w > safe_w - 8:
        x = max(8, safe_w - 8 - w)
    if x + w > safe_w - 8:
        w = max(110, safe_w - 8 - x)

    y = int(round(safe_h * 0.906))
    h = max(54, min(160, int(round(safe_h * 0.077))))
    if y + h > safe_h - 6:
        y = max(8, safe_h - 6 - h)

    return (x, y, w, h)


def compute_big_screen_ocr_palette_rect(
    screen_w: int,
    screen_h: int,
) -> tuple[int, int, int, int]:
    """武器パレット OCR 監視枠（番号＋番号周囲の色判定）の既定矩形 `(x, y, w, h)` を計算する。

    PSO2:NGS 下部中央の武器パレット左上・武器番号ヘッダ帯（`— 1 —` の周囲のみ: x≈45.3%, y≈88.5%, w≈4.8%, h≈2.8%）
    に初期配置し、PA アイコンの色に影響されずに表／裏パレットと武器番号（1〜6）を安定判定する。
    """
    safe_w = max(320, int(screen_w))
    safe_h = max(240, int(screen_h))

    x = int(round(safe_w * 0.453))
    w = max(44, int(round(safe_w * 0.038)))
    if x + w > safe_w - 4:
        x = max(4, safe_w - 4 - w)

    y = int(round(safe_h * 0.882))
    h = max(18, min(140, int(round(safe_h * 0.024))))
    if y + h > safe_h - 4:
        y = max(4, safe_h - 4 - h)

    return (x, y, w, h)


def resolve_ocr_palette_screen_rect(
    screen_w: int,
    screen_h: int,
    *,
    custom_positions: dict[str, list[float]] | None = None,
    custom_sizes: dict[str, list[float]] | None = None,
) -> tuple[int, int, int, int]:
    """カスタムサイズ・位置を反映した OCR 監視枠の最終矩形 `(x, y, w, h)` を返す。"""
    safe_w = max(320, int(screen_w))
    safe_h = max(240, int(screen_h))
    dx, dy, dw, dh = compute_big_screen_ocr_palette_rect(safe_w, safe_h)
    min_w, min_h = BIG_SCREEN_PANEL_MIN_SIZES.get("ocr_palette", (44, 18))

    if custom_sizes:
        dims = custom_sizes.get("ocr_palette")
        if isinstance(dims, (list, tuple)) and len(dims) == 2:
            try:
                nw, nh = float(dims[0]), float(dims[1])
                if math.isfinite(nw) and math.isfinite(nh):
                    dw = max(min(min_w, safe_w), min(safe_w, int(round(nw * safe_w))))
                    dh = max(min(min_h, safe_h), min(safe_h, int(round(nh * safe_h))))
                    dx = max(0, min(max(0, safe_w - dw), dx))
                    dy = max(0, min(max(0, safe_h - dh), dy))
            except (TypeError, ValueError):
                pass

    if custom_positions:
        pos = custom_positions.get("ocr_palette")
        if isinstance(pos, (list, tuple)) and len(pos) == 2:
            try:
                nx, ny = float(pos[0]), float(pos[1])
                if math.isfinite(nx) and math.isfinite(ny):
                    dx = max(0, min(max(0, safe_w - dw), int(round(nx * safe_w))))
                    dy = max(0, min(max(0, safe_h - dh), int(round(ny * safe_h))))
            except (TypeError, ValueError):
                pass

    return (dx, dy, dw, dh)


class WaitTimerState:
    """一定時間の待機計測用タイマー（スタート／0リセット再スタート／ストップ）。"""

    def __init__(self) -> None:
        self._running: bool = False
        self._started_at: float = 0.0
        self._stopped_elapsed: float = 0.0

    @property
    def running(self) -> bool:
        return self._running

    def start_or_restart(self, now: float) -> None:
        """停止中なら 0 からスタート、計測中でも 0 にリセットして即再スタートする。"""
        self._running = True
        self._started_at = float(now)
        self._stopped_elapsed = 0.0

    def stop(self, now: float) -> None:
        """計測中なら現在の経過時間を保持して停止する。"""
        if not self._running:
            return
        self._stopped_elapsed = max(0.0, float(now) - self._started_at)
        self._running = False

    def reset(self) -> None:
        """経過時間を 0 に戻して停止する。"""
        self._running = False
        self._started_at = 0.0
        self._stopped_elapsed = 0.0

    def elapsed(self, now: float) -> float:
        if self._running:
            return max(0.0, float(now) - self._started_at)
        return max(0.0, self._stopped_elapsed)

    def format_time(self, now: float) -> str:
        total = self.elapsed(now)
        if total >= 3600.0:
            sec_i = int(total)
            hrs = sec_i // 3600
            mins = (sec_i % 3600) // 60
            secs = sec_i % 60
            return f"{hrs}:{mins:02d}:{secs:02d}"
        tenths = int(total * 10.0)
        mins = tenths // 600
        secs = (tenths % 600) // 10
        tenth = tenths % 10
        return f"{mins:02d}:{secs:02d}.{tenth}"


class TimerHotkeyMatcher:
    """待機タイマーのスタート／ストップ用ホットキー（キーボード・マウス・ゲームパッド・同時押し）判定。"""

    def __init__(self, *, start_key: str = "", stop_key: str = "") -> None:
        self._start_codes: frozenset[str] = frozenset()
        self._stop_codes: frozenset[str] = frozenset()
        self._pressed_codes: set[str] = set()
        self.set_bindings(start_key=start_key, stop_key=stop_key)

    def set_bindings(self, *, start_key: str, stop_key: str) -> None:
        self._start_codes = normalize_combo_key(start_key)
        self._stop_codes = normalize_combo_key(stop_key)

    def release_all(self) -> None:
        self._pressed_codes.clear()

    def process_event(self, event: InputEvent) -> str | None:
        """入力イベントを処理し、スタート／ストップ条件を満たした瞬間だけ `'start'` / `'stop'` を返す。"""
        if event.action == InputAction.AXIS:
            return None

        code = event.code.strip().upper()
        if not code:
            return None

        if event.action == InputAction.RELEASE:
            self._pressed_codes.discard(code)
            return None

        if event.action != InputAction.PRESS:
            return None

        is_wheel = code in ("MOUSE_WHEEL_UP", "MOUSE_WHEEL_DOWN")
        if is_wheel:
            active = self._pressed_codes | {code}
        else:
            # 押しっぱなし中の OS キーリピートによる多重発火を防止
            if code in self._pressed_codes:
                return None
            self._pressed_codes.add(code)
            active = self._pressed_codes

        if not self._start_codes and not self._stop_codes:
            return None

        best_action: str | None = None
        best_len = 0
        for action_name, req in (("start", self._start_codes), ("stop", self._stop_codes)):
            if req and code in req and req.issubset(active):
                if len(req) > best_len:
                    best_action = action_name
                    best_len = len(req)
        return best_action


def compute_big_screen_timer_rect(
    screen_w: int,
    screen_h: int,
    *,
    max_right: int | None = None,
) -> tuple[int, int, int, int]:
    """大画面モードの待機タイマーパネル矩形 `(x, y, w, h)` を計算する。

    下部サブパレット右横〜右側縦ログ左側の空き領域（x≈69.9%〜77.6%, y≈91.5%〜98.1%）に配置する。
    """
    safe_w = max(320, int(screen_w))
    safe_h = max(240, int(screen_h))
    right_limit = safe_w - 8 if max_right is None else max(144, min(safe_w - 8, int(max_right)))

    x = int(round(safe_w * 0.699))
    w = max(136, int(round(safe_w * 0.077)))
    if x + w > right_limit:
        x = max(8, right_limit - w)
    if x + w > right_limit:
        w = max(120, right_limit - x)

    y = int(round(safe_h * 0.915))
    h = max(56, min(140, int(round(safe_h * 0.066))))
    if y + h > safe_h - 6:
        y = max(8, safe_h - 6 - h)

    return (x, y, w, h)


def snap_panel_resize(
    start_rect: tuple[int, int, int, int],
    edges: str,
    dx: int,
    dy: int,
    *,
    panel_id: str,
    screen_w: int,
    screen_h: int,
    other_rects: dict[str, tuple[int, int, int, int]],
    snap_threshold: int = 14,
    edge_margin: int = 8,
) -> tuple[int, int, int, int, list[SnapGuide]]:
    """大画面パネルのリサイズ時に最小サイズ・画面内クランプ・他パネル辺へのマグネット吸着を行う。

    `edges` は `"l"`, `"r"`, `"t"`, `"b"` の組み合わせ（例: `"rb"`, `"l"`, `"lt"`）。
    """
    safe_sw = max(1, int(screen_w))
    safe_sh = max(1, int(screen_h))
    min_w, min_h = BIG_SCREEN_PANEL_MIN_SIZES.get(panel_id, (120, 80))
    min_w = min(min_w, safe_sw)
    min_h = min(min_h, safe_sh)
    thresh = max(0, int(snap_threshold))

    sx, sy, sw, sh = start_rect
    left = sx
    right = sx + sw
    top = sy
    bottom = sy + sh

    guides: list[SnapGuide] = []

    if "l" in edges:
        raw_l = max(0, min(right - min_w, sx + int(round(dx))))
        best_l: tuple[int, int, int, int] | None = None

        def _cand_l(val: int, gy0: int, gy1: int) -> None:
            nonlocal best_l
            if val < 0 or val > right - min_w:
                return
            dist = abs(raw_l - val)
            if dist <= thresh and (best_l is None or dist < best_l[0]):
                best_l = (dist, val, gy0, gy1)

        for ox, oy, ow, oh in other_rects.values():
            gy0, gy1 = min(top, oy), max(bottom, oy + oh)
            _cand_l(ox + ow, gy0, gy1)
            _cand_l(ox, gy0, gy1)
        _cand_l(0, 0, safe_sh)
        _cand_l(edge_margin, 0, safe_sh)
        if best_l is not None:
            left = best_l[1]
            guides.append(SnapGuide("v", left, best_l[2], best_l[3]))
        else:
            left = raw_l

    if "r" in edges:
        raw_r = min(safe_sw, max(left + min_w, sx + sw + int(round(dx))))
        best_r: tuple[int, int, int, int] | None = None

        def _cand_r(val: int, gy0: int, gy1: int) -> None:
            nonlocal best_r
            if val < left + min_w or val > safe_sw:
                return
            dist = abs(raw_r - val)
            if dist <= thresh and (best_r is None or dist < best_r[0]):
                best_r = (dist, val, gy0, gy1)

        for ox, oy, ow, oh in other_rects.values():
            gy0, gy1 = min(top, oy), max(bottom, oy + oh)
            _cand_r(ox, gy0, gy1)
            _cand_r(ox + ow, gy0, gy1)
        _cand_r(safe_sw, 0, safe_sh)
        _cand_r(safe_sw - edge_margin, 0, safe_sh)
        if best_r is not None:
            right = best_r[1]
            guides.append(SnapGuide("v", right, best_r[2], best_r[3]))
        else:
            right = raw_r

    if "t" in edges:
        raw_t = max(0, min(bottom - min_h, sy + int(round(dy))))
        best_t: tuple[int, int, int, int] | None = None

        def _cand_t(val: int, gx0: int, gx1: int) -> None:
            nonlocal best_t
            if val < 0 or val > bottom - min_h:
                return
            dist = abs(raw_t - val)
            if dist <= thresh and (best_t is None or dist < best_t[0]):
                best_t = (dist, val, gx0, gx1)

        for ox, oy, ow, oh in other_rects.values():
            gx0, gx1 = min(left, ox), max(right, ox + ow)
            _cand_t(oy + oh, gx0, gx1)
            _cand_t(oy, gx0, gx1)
        _cand_t(0, 0, safe_sw)
        _cand_t(edge_margin, 0, safe_sw)
        if best_t is not None:
            top = best_t[1]
            guides.append(SnapGuide("h", top, best_t[2], best_t[3]))
        else:
            top = raw_t

    if "b" in edges:
        raw_b = min(safe_sh, max(top + min_h, sy + sh + int(round(dy))))
        best_b: tuple[int, int, int, int] | None = None

        def _cand_b(val: int, gx0: int, gx1: int) -> None:
            nonlocal best_b
            if val < top + min_h or val > safe_sh:
                return
            dist = abs(raw_b - val)
            if dist <= thresh and (best_b is None or dist < best_b[0]):
                best_b = (dist, val, gx0, gx1)

        for ox, oy, ow, oh in other_rects.values():
            gx0, gx1 = min(left, ox), max(right, ox + ow)
            _cand_b(oy, gx0, gx1)
            _cand_b(oy + oh, gx0, gx1)
        _cand_b(safe_sh, 0, safe_sw)
        _cand_b(safe_sh - edge_margin, 0, safe_sw)
        if best_b is not None:
            bottom = best_b[1]
            guides.append(SnapGuide("h", bottom, best_b[2], best_b[3]))
        else:
            bottom = raw_b

    return (left, top, max(min_w, right - left), max(min_h, bottom - top), guides)


def resolve_big_screen_panel_rects(
    screen_w: int,
    screen_h: int,
    *,
    preferred_log_width: int,
    log_layout: str,
    show_keyboard: bool,
    show_mouse: bool,
    show_gamepad: bool,
    edit_mode: bool,
    show_timer: bool = True,
    show_info: bool = True,
    custom_positions: dict[str, list[float]] | None = None,
    custom_sizes: dict[str, list[float]] | None = None,
) -> dict[str, tuple[int, int, int, int]]:
    """大画面モードで表示する全パネルの最終矩形（既定＋カスタムサイズ＋カスタム位置）を計算する。"""
    safe_w = max(320, int(screen_w))
    safe_h = max(240, int(screen_h))
    layout = log_layout if log_layout in ("vertical", "horizontal", "both") else "vertical"

    rects: dict[str, tuple[int, int, int, int]] = {}
    vert_rect: tuple[int, int, int, int] | None = None
    horiz_rect: tuple[int, int, int, int] | None = None

    if layout in ("vertical", "both"):
        vert_rect = compute_big_screen_log_rect(safe_w, safe_h, preferred_log_width)
        rects["vertical_log"] = vert_rect

    if layout in ("horizontal", "both"):
        hx, hy, hw, hh = compute_big_screen_horizontal_log_rect(safe_w, safe_h)
        if vert_rect is not None:
            max_right = vert_rect[0] - 6
            if hx + hw > max_right:
                hw = max(160, max_right - hx)
        if hw >= 160:
            horiz_rect = (hx, hy, hw, hh)
            rects["horizontal_log"] = horiz_rect

    # 入力ビジュアライザ各カードの既定サイズ・位置
    viz_right_limit = safe_w
    if vert_rect is not None:
        viz_right_limit = min(viz_right_limit, vert_rect[0])
    if horiz_rect is not None:
        viz_right_limit = min(viz_right_limit, max(160, horiz_rect[0] - 4))

    if viz_right_limit > 160:
        dock_rects = compute_visualizer_dock_rects(
            viz_right_limit,
            safe_h,
            show_keyboard=show_keyboard,
            show_mouse=show_mouse,
            show_gamepad=show_gamepad,
            include_hidden=edit_mode,
        )
        rects.update(dock_rects)

    if edit_mode or show_timer:
        timer_max_right = (vert_rect[0] - 6) if vert_rect is not None else None
        rects["timer"] = compute_big_screen_timer_rect(
            safe_w,
            safe_h,
            max_right=timer_max_right,
        )

    if edit_mode or show_info:
        rects["info"] = compute_big_screen_info_rect(safe_w, safe_h)

    # OCR 監視枠はロック解除中（編集画面）のみ描画・ドラッグ配置対象に含める（ロック中は非表示で画面を隠さない）
    if edit_mode:
        rects["ocr_palette"] = compute_big_screen_ocr_palette_rect(safe_w, safe_h)

    # 1. カスタムサイズ（正規化幅・高）を安全にクランプ適用
    if custom_sizes:
        for panel_id, (dx, dy, dw, dh) in list(rects.items()):
            dims = custom_sizes.get(panel_id)
            if not isinstance(dims, (list, tuple)) or len(dims) != 2:
                continue
            try:
                nw = float(dims[0])
                nh = float(dims[1])
            except (TypeError, ValueError):
                continue
            if not (math.isfinite(nw) and math.isfinite(nh)):
                continue
            min_w, min_h = BIG_SCREEN_PANEL_MIN_SIZES.get(panel_id, (120, 80))
            cw = max(min(min_w, safe_w), min(safe_w, int(round(nw * safe_w))))
            ch = max(min(min_h, safe_h), min(safe_h, int(round(nh * safe_h))))
            cx = max(0, min(max(0, safe_w - cw), dx))
            cy = max(0, min(max(0, safe_h - ch), dy))
            rects[panel_id] = (cx, cy, cw, ch)

    # 2. カスタム位置（正規化座標 0.0〜1.0）を安全にクランプ適用
    if custom_positions:
        for panel_id, (dx, dy, dw, dh) in list(rects.items()):
            pos = custom_positions.get(panel_id)
            if not isinstance(pos, (list, tuple)) or len(pos) != 2:
                continue
            try:
                nx = float(pos[0])
                ny = float(pos[1])
            except (TypeError, ValueError):
                continue
            if not (math.isfinite(nx) and math.isfinite(ny)):
                continue
            cx = max(0, min(max(0, safe_w - dw), int(round(nx * safe_w))))
            cy = max(0, min(max(0, safe_h - dh), int(round(ny * safe_h))))
            rects[panel_id] = (cx, cy, dw, dh)

    return rects


@dataclass(frozen=True)
class FloatingBarLayout:
    """右上の常時操作ボタンバー（大画面・アプリ限定・ロック・最小化・終了 / 最大化）の寸法定義。"""

    big_screen_w: int
    streamer_w: int
    lock_w: int
    minimize_w: int
    quit_w: int
    restore_w: int
    inner_gap: int
    height: int
    font_pt: int
    corner_radius: float
    border_width: float

    @property
    def full_width(self) -> int:
        return (
            self.big_screen_w
            + self.inner_gap
            + self.streamer_w
            + self.inner_gap
            + self.lock_w
            + self.inner_gap
            + self.minimize_w
            + self.inner_gap
            + self.quit_w
        )


def compute_floating_bar_layout(*, big_screen: bool) -> FloatingBarLayout:
    """通常モード／大画面モードに応じた右上フローティング操作バーのレイアウトを返す。

    大画面モードでは見やすく邪魔にならない中型サイズ（高さ 38px・10pt 太字）で表示し、
    最小化ボタンの左端が最大化ボタン幅に収まるよう `restore_w >= minimize_w + inner_gap + quit_w` を保つ。
    """
    if big_screen:
        return FloatingBarLayout(
            big_screen_w=88,
            streamer_w=108,
            lock_w=92,
            minimize_w=40,
            quit_w=72,
            restore_w=122,
            inner_gap=5,
            height=38,
            font_pt=10,
            corner_radius=7.0,
            border_width=1.6,
        )
    return FloatingBarLayout(
        big_screen_w=62,
        streamer_w=84,
        lock_w=66,
        minimize_w=28,
        quit_w=52,
        restore_w=86,
        inner_gap=4,
        height=28,
        font_pt=8,
        corner_radius=6.0,
        border_width=1.4,
    )


def compute_floating_bar_geometry(
    overlay_x: int,
    overlay_y: int,
    overlay_w: int,
    *,
    minimized: bool,
    full_width: int,
    minimized_width: int,
    height: int,
    margin: int = 8,
) -> tuple[int, int, int, int]:
    """オーバーレイ右上のフローティング操作バー矩形 `(x, y, w, h)` を計算する。

    最小化 ON/OFF を切り替えても右端・上端の位置が一致するため、
    最小化ボタンを押した同じカーソル位置からワンタッチで最大化（復元）できる。
    """
    bar_w = max(24, int(minimized_width if minimized else full_width))
    bar_h = max(18, int(height))
    bar_x = int(overlay_x) + int(overlay_w) - bar_w - int(margin)
    bar_y = int(overlay_y) + int(margin)
    return (bar_x, bar_y, bar_w, bar_h)
