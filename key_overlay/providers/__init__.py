"""入力プロバイダ群（Windows Raw Input / デモ / 将来拡張用ゲームパッド）。"""

from .base import EventCallback, InputManager, InputProvider
from .demo_provider import DemoInputProvider
from .gamepad_stub import XInputGamepadProviderStub
from .win_raw_input import WindowsRawInputProvider

__all__ = [
    "EventCallback",
    "InputManager",
    "InputProvider",
    "WindowsRawInputProvider",
    "DemoInputProvider",
    "XInputGamepadProviderStub",
]
