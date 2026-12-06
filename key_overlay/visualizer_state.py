"""大画面モード用の入力ビジュアライザ状態管理・レイアウト計算モジュール。

GUI フレームワーク（PySide6）に依存しない純粋 Python ロジックとして実装し、
キーボード（左半分）・マウス（サイドボタン付き）・ゲームパッド（Xbox 配置）の
押下状態・アナログ軸・フェード発光・レスポンシブ配置計算を担う。
"""

from __future__ import annotations

from dataclasses import dataclass
import time

from .models import DeviceType, InputAction, InputEvent, KeyCategory

DEFAULT_FLASH_FADE_SEC = 0.20

# 左半分キーボードの論理幅・論理高（キーキャップ単位 u）
KEYBOARD_GRID_WIDTH_U = 7.25
KEYBOARD_GRID_HEIGHT_U = 5.96


@dataclass(frozen=True)
class KeycapDef:
    """左半分キーボード上の 1 キー定義（キーキャップ単位 u）。"""

    code: str
    label: str
    x_u: float
    y_u: float
    w_u: float = 1.0
    h_u: float = 1.0
    category: KeyCategory = KeyCategory.ACTION
    alt_codes: tuple[str, ...] = ()


# PSO2:NGS の左手操作でよく使う左半分キーボード定義
LEFT_HALF_KEYBOARD_LAYOUT: tuple[KeycapDef, ...] = (
    # Row 0: Esc + F1〜F5
    KeycapDef("KEY_ESC", "Esc", 0.0, 0.0, 1.0, 0.82, KeyCategory.ACTION),
    KeycapDef("KEY_F1", "F1", 1.5, 0.0, 1.0, 0.82, KeyCategory.ACTION),
    KeycapDef("KEY_F2", "F2", 2.5, 0.0, 1.0, 0.82, KeyCategory.ACTION),
    KeycapDef("KEY_F3", "F3", 3.5, 0.0, 1.0, 0.82, KeyCategory.ACTION),
    KeycapDef("KEY_F4", "F4", 4.5, 0.0, 1.0, 0.82, KeyCategory.ACTION),
    KeycapDef("KEY_F5", "F5", 5.5, 0.0, 1.0, 0.82, KeyCategory.ACTION),
    # Row 1: 半/全 + 1〜6
    KeycapDef("KEY_HANKAKU_ZENKAKU", "半/全", 0.0, 0.96, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_1", "1", 1.0, 0.96, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_2", "2", 2.0, 0.96, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_3", "3", 3.0, 0.96, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_4", "4", 4.0, 0.96, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_5", "5", 5.0, 0.96, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_6", "6", 6.0, 0.96, 1.0, 1.0, KeyCategory.ACTION),
    # Row 2: Tab + Q〜T
    KeycapDef("KEY_TAB", "Tab", 0.0, 1.96, 1.5, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_Q", "Q", 1.5, 1.96, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_W", "W", 2.5, 1.96, 1.0, 1.0, KeyCategory.MOVEMENT),
    KeycapDef("KEY_E", "E", 3.5, 1.96, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_R", "R", 4.5, 1.96, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_T", "T", 5.5, 1.96, 1.0, 1.0, KeyCategory.ACTION),
    # Row 3: Caps + A〜G
    KeycapDef("KEY_CAPSLOCK", "Caps", 0.0, 2.96, 1.75, 1.0, KeyCategory.MODIFIER),
    KeycapDef("KEY_A", "A", 1.75, 2.96, 1.0, 1.0, KeyCategory.MOVEMENT),
    KeycapDef("KEY_S", "S", 2.75, 2.96, 1.0, 1.0, KeyCategory.MOVEMENT),
    KeycapDef("KEY_D", "D", 3.75, 2.96, 1.0, 1.0, KeyCategory.MOVEMENT),
    KeycapDef("KEY_F", "F", 4.75, 2.96, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_G", "G", 5.75, 2.96, 1.0, 1.0, KeyCategory.ACTION),
    # Row 4: Shift + Z〜B
    KeycapDef("KEY_LSHIFT", "Shift", 0.0, 3.96, 2.25, 1.0, KeyCategory.MODIFIER, ("KEY_RSHIFT",)),
    KeycapDef("KEY_Z", "Z", 2.25, 3.96, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_X", "X", 3.25, 3.96, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_C", "C", 4.25, 3.96, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_V", "V", 5.25, 3.96, 1.0, 1.0, KeyCategory.ACTION),
    KeycapDef("KEY_B", "B", 6.25, 3.96, 1.0, 1.0, KeyCategory.ACTION),
    # Row 5: Ctrl + Win + Alt + Space
    KeycapDef("KEY_LCTRL", "Ctrl", 0.0, 4.96, 1.25, 1.0, KeyCategory.MODIFIER, ("KEY_RCTRL",)),
    KeycapDef("KEY_LWIN", "Win", 1.25, 4.96, 1.0, 1.0, KeyCategory.MODIFIER, ("KEY_RWIN",)),
    KeycapDef("KEY_LALT", "Alt", 2.25, 4.96, 1.25, 1.0, KeyCategory.MODIFIER, ("KEY_RALT",)),
    KeycapDef("KEY_SPACE", "Space", 3.5, 4.96, 3.75, 1.0, KeyCategory.ACTION),
)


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
        self.gamepad_seen: bool = False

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
            old_val = self._axes.get(event.code, 0.0)
            new_val = max(-1.0, min(1.0, float(event.value)))
            if old_val != new_val:
                self._axes[event.code] = new_val
                return True
            return False

        return False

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
        """減衰中の残光があるか確認し、期限切れエントリを自動掃除する。"""
        expired = [
            code
            for code, ts in self._recent_triggers.items()
            if code not in self._pressed and (now - ts) >= fade_sec
        ]
        for code in expired:
            self._recent_triggers.pop(code, None)
        return any(
            code not in self._pressed and (now - ts) < fade_sec
            for code, ts in self._recent_triggers.items()
        )

    def release_all(self) -> None:
        self._pressed.clear()
        for key in list(self._axes):
            self._axes[key] = 0.0

    def clear(self) -> None:
        self._pressed.clear()
        self._recent_triggers.clear()
        for key in list(self._axes):
            self._axes[key] = 0.0


def compute_big_screen_log_rect(
    screen_w: int,
    screen_h: int,
    preferred_log_width: int,
) -> tuple[int, int, int, int]:
    """大画面モード時に右側固定で表示するログパネルの矩形 `(x, y, w, h)` を計算する。"""
    safe_w = max(320, int(screen_w))
    safe_h = max(240, int(screen_h))
    # 画面幅が狭い場合のみ最低限の左側余白を確保しつつ、通常モニターでは固定幅を維持
    max_log_w = max(260, safe_w - 320) if safe_w >= 620 else max(240, safe_w // 2)
    log_w = min(max(260, int(preferred_log_width)), max_log_w)
    return (safe_w - log_w, 0, log_w, safe_h)


def compute_visualizer_dock_rects(
    area_w: int,
    area_h: int,
    *,
    show_keyboard: bool = True,
    show_mouse: bool = True,
    show_gamepad: bool = True,
) -> dict[str, tuple[int, int, int, int]]:
    """画面下部ドック内のキーボード・マウス・ゲームパッド各カードの矩形を計算する。"""
    devices: list[tuple[str, float]] = []
    # (デバイスキー, 高さに対する横幅アスペクト比)
    if show_keyboard:
        devices.append(("keyboard", 1.56))
    if show_mouse:
        devices.append(("mouse", 0.72))
    if show_gamepad:
        devices.append(("gamepad", 1.48))

    if not devices or area_w < 160 or area_h < 120:
        return {}

    margin_x = 16
    margin_bottom = 16
    gap = 14
    avail_w = max(120, area_w - margin_x * 2)
    # モニター縦幅の約 18〜19% を基準とし、大きすぎず視認性の高い高さに収める
    base_h = max(124, min(192, int(round(area_h * 0.185))))

    total_aspect = sum(ratio for _, ratio in devices)
    total_gaps = gap * (len(devices) - 1)
    max_h_for_width = int((avail_w - total_gaps) / max(0.1, total_aspect))
    card_h = max(92, min(base_h, max_h_for_width, area_h - margin_bottom - 16))

    widths = [max(64, int(round(card_h * ratio))) for _, ratio in devices]
    total_w = sum(widths) + total_gaps
    start_x = max(margin_x, (area_w - total_w) // 2)
    top_y = max(8, area_h - margin_bottom - card_h)

    rects: dict[str, tuple[int, int, int, int]] = {}
    cursor_x = start_x
    for (dev_key, _), w in zip(devices, widths):
        rects[dev_key] = (cursor_x, top_y, w, card_h)
        cursor_x += w + gap

    return rects
