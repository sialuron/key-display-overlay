"""入力プロバイダの抽象インターフェースと統合マネージャ。

新しいデバイス（例: XInput / DirectInput コントローラー、MIDI/フットペダル等）を
追加する際は `InputProvider` を継承し、`InputManager.register()` に登録するだけで
履歴エンジンとオーバーレイ UI にそのまま統合できる。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable

from ..models import DeviceType, InputEvent

EventCallback = Callable[[InputEvent], None]


class InputProvider(ABC):
    """デバイス入力を監視して `InputEvent` を発行する抽象基底クラス。"""

    @property
    @abstractmethod
    def name(self) -> str:
        """プロバイダの識別名。"""

    @property
    @abstractmethod
    def device_types(self) -> tuple[DeviceType, ...]:
        """このプロバイダが扱うデバイス種別。"""

    @abstractmethod
    def start(self, callback: EventCallback) -> None:
        """監視を開始し、入力発生時に `callback(event)` を呼び出す。"""

    @abstractmethod
    def stop(self) -> None:
        """監視を停止し、スレッドや OS リソースを解放する。"""


class InputManager:
    """複数の `InputProvider` を同時に束ねてライフサイクル管理するマネージャ。"""

    def __init__(self) -> None:
        self._providers: list[InputProvider] = []
        self._running: bool = False

    @property
    def providers(self) -> tuple[InputProvider, ...]:
        return tuple(self._providers)

    def register(self, provider: InputProvider) -> None:
        """プロバイダを追加登録する。"""
        self._providers.append(provider)

    def start_all(self, callback: EventCallback) -> None:
        """登録済みの全プロバイダを起動する。"""
        if self._running:
            return
        started: list[InputProvider] = []
        try:
            for provider in self._providers:
                provider.start(callback)
                started.append(provider)
        except Exception:
            for provider in reversed(started):
                try:
                    provider.stop()
                except Exception:
                    pass
            raise
        self._running = True

    def stop_all(self) -> None:
        """登録済みの全プロバイダを安全に停止する。"""
        for provider in reversed(self._providers):
            try:
                provider.stop()
            except Exception:
                pass
        self._running = False
