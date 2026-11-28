"""デバイス非依存の入力イベントおよび履歴表示モデル。

キーボード・マウスだけでなく、将来的にゲームパッド（XInput / DirectInput）等の
入力デバイスを追加できるよう、共通のデータモデルを定義する。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import time


class DeviceType(str, Enum):
    """入力デバイスの種別。"""

    KEYBOARD = "keyboard"
    MOUSE = "mouse"
    GAMEPAD = "gamepad"  # 将来拡張用
    VIRTUAL = "virtual"  # デモ・テスト用


class InputAction(str, Enum):
    """入力アクションの種別。"""

    PRESS = "press"
    RELEASE = "release"
    WHEEL = "wheel"  # マウスホイール等の瞬間入力（リリースなし）
    AXIS = "axis"  # 将来拡張用（スティック・トリガー等のアナログ値）


class KeyCategory(str, Enum):
    """UI での色分け・スタイル分類に使うカテゴリ。"""

    MOVEMENT = "movement"
    MOUSE = "mouse"
    WHEEL = "wheel"
    MODIFIER = "modifier"
    ACTION = "action"
    GAMEPAD = "gamepad"


@dataclass(frozen=True)
class InputEvent:
    """全プロバイダ共通の正規化済み入力イベント。

    Attributes:
        device_type: 入力デバイス種別。
        code: デバイス内で一意な識別子（例: "KEY_W", "MOUSE_LMB", "GP_A"）。
        label: UI 表示用のデフォルトラベル（例: "W", "LMB", "Shift"）。
        action: 押下・解放・ホイール等のアクション種別。
        category: 表示カラーリング用カテゴリ。
        timestamp: イベント発生時刻（`time.monotonic()` 基準の秒）。
        value: アナログ入力やホイール方向（+1/-1）などの補助値。
    """

    device_type: DeviceType
    code: str
    label: str
    action: InputAction
    category: KeyCategory = KeyCategory.ACTION
    timestamp: float = field(default_factory=time.monotonic)
    value: float = 1.0


@dataclass(frozen=True)
class KeyBadge:
    """履歴行の中に並ぶ個別のキー/ボタン表示バッジ。"""

    code: str
    label: str
    category: KeyCategory
    is_held: bool = False


@dataclass
class HistoryEntry:
    """格ゲー風キーディスプレイの 1 行分のデータ。

    Attributes:
        entry_id: 行の一意連番。
        started_at: 行が開始された時刻（monotonic 秒）。
        ended_at: ホールド（押下継続）が終了した時刻。None の場合は現在継続中。
        direction: WASD 8方向アイコン（"↑", "↗", ..., "・"）。無効時は None。
        badges: この行に含まれる同時押しキー・マウスバッジ一覧。
        active_codes: この行のホールド計測対象となっている入力コード集合。
        is_instant_only: ホイール等の瞬間入力のみで構成される行かどうか。
    """

    entry_id: int
    started_at: float
    ended_at: float | None = None
    direction: str | None = None
    badges: list[KeyBadge] = field(default_factory=list)
    active_codes: set[str] = field(default_factory=set)
    is_instant_only: bool = False
    is_back_palette: bool = False

    def duration_seconds(self, now: float) -> float:
        """この入力の継続時間（秒）を返す。"""
        end = self.ended_at if self.ended_at is not None else now
        return max(0.0, end - self.started_at)

    def duration_frames(self, now: float, fps: int = 60, max_frames: int = 999) -> int:
        """継続時間を指定 FPS（既定 60fps）のフレーム数に変換する（最小 1f）。"""
        if self.is_instant_only:
            return 1
        frames = int(self.duration_seconds(now) * fps) + 1
        return max(1, min(frames, max_frames))
