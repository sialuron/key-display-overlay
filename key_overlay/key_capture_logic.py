"""プリセット編集時のキー・マウス・同時押し・長押しキャプチャ用純粋ロジック。"""

from __future__ import annotations

from dataclasses import dataclass, field

# 表示・結合時の優先順位（修飾キーを先頭に並べる）
_MODIFIER_ORDER: dict[str, int] = {
    "Ctrl": 0,
    "RCtrl": 1,
    "Shift": 2,
    "RShift": 3,
    "Alt": 4,
    "RAlt": 5,
    "Win": 6,
}

_MOUSE_TOKENS = frozenset({"LMB", "RMB", "MMB", "MB4", "MB5", "Wheel↑", "Wheel↓"})

HOLD_CONFIRM_SECONDS = 0.65


def format_captured_tokens(tokens: list[str]) -> str:
    """キャプチャしたトークン列を見やすい順序（修飾キー → 通常キー → マウス）で `+` 結合する。"""
    unique: list[str] = []
    for t in tokens:
        cleaned = t.strip()
        if cleaned and cleaned not in unique:
            unique.append(cleaned)

    def _sort_key(tok: str) -> tuple[int, int]:
        if tok in _MODIFIER_ORDER:
            return (0, _MODIFIER_ORDER[tok])
        if tok in _MOUSE_TOKENS:
            return (2, unique.index(tok))
        return (1, unique.index(tok))

    ordered = sorted(unique, key=_sort_key)
    return "+".join(ordered)


@dataclass
class KeyCaptureState:
    """キー／マウス単押し・同時押し・長押し確定を管理する純粋状態マシン。"""

    hold_confirm_seconds: float = HOLD_CONFIRM_SECONDS
    pressed: list[str] = field(default_factory=list)
    peak_combo: list[str] = field(default_factory=list)
    combo_changed_at: float | None = None
    confirmed: str | None = None

    def reset(self) -> None:
        self.pressed.clear()
        self.peak_combo.clear()
        self.combo_changed_at = None
        self.confirmed = None

    def press(self, token: str, now: float) -> str | None:
        """キーまたはマウスボタンが押されたときに呼ぶ。"""
        if not token or self.confirmed is not None:
            return self.confirmed
        if token not in self.pressed:
            self.pressed.append(token)
        if token not in self.peak_combo:
            self.peak_combo.append(token)
        self.combo_changed_at = now
        return None

    def release(self, token: str, _now: float) -> str | None:
        """キーまたはマウスボタンが離されたときに呼ぶ。全離上で確定値を返す。"""
        if self.confirmed is not None:
            return self.confirmed
        if token in self.pressed:
            self.pressed.remove(token)
        if not self.pressed and self.peak_combo:
            self.confirmed = format_captured_tokens(self.peak_combo)
            return self.confirmed
        return None

    def wheel(self, token: str) -> str:
        """ホイール回転入力を現在の修飾キー等と結合して即確定する。"""
        combo = list(self.pressed)
        if token not in combo:
            combo.append(token)
        self.peak_combo = combo
        self.confirmed = format_captured_tokens(combo)
        return self.confirmed

    def check_hold_confirm(self, now: float) -> str | None:
        """現在押しっぱなしのキー（単押し／同時押し）が一定時間継続したら自動確定する。"""
        if self.confirmed is not None:
            return self.confirmed
        if (
            self.pressed
            and self.peak_combo
            and self.combo_changed_at is not None
            and (now - self.combo_changed_at) >= self.hold_confirm_seconds
        ):
            self.confirmed = format_captured_tokens(self.peak_combo)
            return self.confirmed
        return None

    def preview_text(self) -> str:
        if self.confirmed:
            return self.confirmed
        if self.peak_combo:
            return format_captured_tokens(self.peak_combo)
        return ""
