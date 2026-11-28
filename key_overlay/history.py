"""格ゲー風キーディスプレイ（コマンド履歴）のコアエンジン。

OS や GUI フレームワークに一切依存しない純粋な Python ロジックとして設計しており、
ユニットテストや将来のゲームパッド・ログ再生機能にもそのまま利用できる。
"""

from __future__ import annotations

from collections import deque
import time

from .config import OverlayConfig
from .models import HistoryEntry, InputAction, InputEvent, KeyBadge, KeyCategory

WASD_CODES = frozenset({"KEY_W", "KEY_A", "KEY_S", "KEY_D"})

# (dx, dy) -> 8方向矢印アイコン (dx: -1=左, +1=右 / dy: -1=上, +1=下)
DIRECTION_GLYPHS: dict[tuple[int, int], str] = {
    (0, 0): "・",
    (0, -1): "↑",
    (1, -1): "↗",
    (1, 0): "→",
    (1, 1): "↘",
    (0, 1): "↓",
    (-1, 1): "↙",
    (-1, 0): "←",
    (-1, -1): "↖",
}


class KeyHistoryEngine:
    """入力イベント列を格ゲー風の履歴エントリ列へ変換・保持するエンジン。"""

    def __init__(self, config: OverlayConfig) -> None:
        self.config = config
        self._pressed: dict[str, InputEvent] = {}
        self._entries: deque[HistoryEntry] = deque(maxlen=config.max_rows)
        self._next_entry_id: int = 1
        self._last_direction: str = "・"

    @property
    def entries(self) -> list[HistoryEntry]:
        """最新を先頭 (index 0) とした履歴エントリのリストを返す。"""
        return list(self._entries)

    def sync_max_rows(self) -> None:
        """設定変更後に最大保持行数を同期する。"""
        if self._entries.maxlen != self.config.max_rows:
            self._entries = deque(
                list(self._entries)[: self.config.max_rows],
                maxlen=self.config.max_rows,
            )

    def is_pressed(self, code: str) -> bool:
        """指定コードが現在押下中かどうかを返す。"""
        return code in self._pressed

    def current_direction(self) -> str:
        """現在の WASD 押下状態から 8 方向アイコンを計算する（SOCD ニュートラル）。"""
        dx = int("KEY_D" in self._pressed) - int("KEY_A" in self._pressed)
        dy = int("KEY_S" in self._pressed) - int("KEY_W" in self._pressed)
        return DIRECTION_GLYPHS[(dx, dy)]

    def get_pressed_badges(self) -> list[KeyBadge]:
        """現在押下中の入力をバッジ一覧として返す（上部インジケーターバー用）。"""
        badges: list[KeyBadge] = []
        if self.config.wasd_as_direction:
            direction = self.current_direction()
            if direction != "・":
                badges.append(
                    KeyBadge(
                        code="DIR_WASD",
                        label=direction,
                        category=KeyCategory.MOVEMENT,
                        is_held=True,
                    )
                )
        for code, event in self._pressed.items():
            if self.config.wasd_as_direction and code in WASD_CODES:
                continue
            badges.append(
                KeyBadge(
                    code=code,
                    label=self.config.resolve_label(code, event.label),
                    category=event.category,
                    is_held=True,
                )
            )
        return badges

    def clear(self) -> None:
        """履歴をすべて消去する（現在押下中の物理状態は維持）。"""
        self._entries.clear()

    def release_all(self, timestamp: float | None = None) -> None:
        """すべての押下状態を強制解放する。"""
        ts = timestamp if timestamp is not None else time.monotonic()
        self._pressed.clear()
        self._last_direction = "・"
        if self._entries and self._entries[0].ended_at is None:
            self._entries[0].ended_at = ts

    def process_event(self, event: InputEvent) -> bool:
        """1 件の入力イベントを処理し、表示内容に変化があった場合 True を返す。"""
        if event.code in self.config.ignore_codes:
            return False

        self.sync_max_rows()

        if event.action == InputAction.PRESS:
            return self._handle_press(event)
        if event.action == InputAction.RELEASE:
            return self._handle_release(event)
        if event.action == InputAction.WHEEL:
            return self._handle_wheel(event)
        return False

    def _handle_press(self, event: InputEvent) -> bool:
        # キーリピート（すでに押下中の再 PRESS）を抑制
        if event.code in self._pressed:
            return False

        self._pressed[event.code] = event

        if self.config.wasd_as_direction and event.code in WASD_CODES:
            return self._handle_wasd_change(event.timestamp, is_press=True)

        badge = KeyBadge(
            code=event.code,
            label=self.config.resolve_label(event.code, event.label),
            category=event.category,
            is_held=True,
        )
        current_dir = self.current_direction() if self.config.wasd_as_direction else None

        # 同時押しマージ判定：直近行が許容時間窓内に作られており、同じキーが未登録なら同一行へ統合
        if self._entries:
            latest = self._entries[0]
            elapsed_ms = (event.timestamp - latest.started_at) * 1000.0
            already_in_row = any(b.code == event.code for b in latest.badges)
            if (
                not latest.is_instant_only
                and elapsed_ms <= self.config.merge_window_ms
                and not already_in_row
            ):
                latest.badges.append(badge)
                latest.active_codes.add(event.code)
                if current_dir is not None and current_dir != "・":
                    latest.direction = current_dir
                latest.ended_at = None
                return True

        # 直前の未確定行を閉じて新しい行を先頭に追加
        self._close_latest_entry(event.timestamp)
        entry = HistoryEntry(
            entry_id=self._allocate_id(),
            started_at=event.timestamp,
            direction=current_dir,
            badges=[badge],
            active_codes={event.code},
        )
        self._entries.appendleft(entry)
        return True

    def _handle_release(self, event: InputEvent) -> bool:
        if event.code not in self._pressed:
            return False

        self._pressed.pop(event.code, None)

        if self.config.wasd_as_direction and event.code in WASD_CODES:
            return self._handle_wasd_change(event.timestamp, is_press=False)

        # 最新行のホールド対象コードがすべて離されたら継続時間カウントを確定
        if self._entries:
            latest = self._entries[0]
            if latest.ended_at is None and event.code in latest.active_codes:
                still_held = any(code in self._pressed for code in latest.active_codes)
                if not still_held:
                    latest.ended_at = event.timestamp
        return True

    def _handle_wheel(self, event: InputEvent) -> bool:
        badge = KeyBadge(
            code=event.code,
            label=self.config.resolve_label(event.code, event.label),
            category=event.category,
            is_held=False,
        )
        current_dir = self.current_direction() if self.config.wasd_as_direction else None
        self._close_latest_entry(event.timestamp)
        entry = HistoryEntry(
            entry_id=self._allocate_id(),
            started_at=event.timestamp,
            ended_at=event.timestamp,
            direction=current_dir,
            badges=[badge],
            active_codes=set(),
            is_instant_only=True,
        )
        self._entries.appendleft(entry)
        return True

    def _handle_wasd_change(self, timestamp: float, *, is_press: bool) -> bool:
        new_dir = self.current_direction()
        prev_dir = self._last_direction
        self._last_direction = new_dir

        if new_dir == prev_dir:
            return False

        active_wasd = {c for c in WASD_CODES if c in self._pressed}

        # ニュートラルへ戻った場合は、方向のみ行のカウントを終了する
        if new_dir == "・":
            if self._entries:
                latest = self._entries[0]
                if latest.ended_at is None and not latest.badges:
                    latest.ended_at = timestamp
            return True

        # 斜め入力（W→W+D 等）や方向＋アクションの同時入力が短い時間窓内なら直近行へ統合
        if is_press and self._entries:
            latest = self._entries[0]
            elapsed_ms = (timestamp - latest.started_at) * 1000.0
            if not latest.is_instant_only and elapsed_ms <= self.config.merge_window_ms:
                latest.direction = new_dir
                if not latest.badges:
                    latest.active_codes = set(active_wasd)
                return True

        if not self.config.show_direction_only_changes:
            return True

        # 新しい方向入力行を追加
        self._close_latest_entry(timestamp)
        entry = HistoryEntry(
            entry_id=self._allocate_id(),
            started_at=timestamp,
            direction=new_dir,
            badges=[],
            active_codes=set(active_wasd),
        )
        self._entries.appendleft(entry)
        return True

    def _close_latest_entry(self, timestamp: float) -> None:
        if self._entries and self._entries[0].ended_at is None:
            self._entries[0].ended_at = timestamp

    def _allocate_id(self) -> int:
        entry_id = self._next_entry_id
        self._next_entry_id += 1
        return entry_id
