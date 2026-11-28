"""オプションの入力イベント JSONL ロガー。

将来的に戦闘録画（ngs-combat-analyzer）とキー入力履歴を時刻同期させて
分析したい場合に `--log-jsonl` で有効化できる。
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import TextIO

from .models import InputEvent


class JsonlInputLogger:
    """正規化済み InputEvent を JSON Lines 形式で追記保存するロガー。"""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._fp: TextIO | None = None
        self._start_monotonic: float | None = None

    def open(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fp = self.path.open("a", encoding="utf-8")

    def write(self, event: InputEvent, keyword: str = "") -> None:
        if self._fp is None:
            return
        if self._start_monotonic is None:
            self._start_monotonic = event.timestamp
        record: dict[str, object] = {
            "wall_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "rel_sec": round(event.timestamp - self._start_monotonic, 4),
            "device": event.device_type.value,
            "code": event.code,
            "label": event.label,
            "action": event.action.value,
            "category": event.category.value,
            "value": event.value,
        }
        if keyword:
            record["keyword"] = keyword
        self._fp.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._fp.flush()

    def close(self) -> None:
        if self._fp is not None:
            self._fp.close()
            self._fp = None
