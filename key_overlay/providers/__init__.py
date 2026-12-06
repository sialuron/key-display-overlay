"""入力プロバイダ群（Windows Raw Input / デモ / 将来拡張用ゲームパッド）。"""

from .base import EventCallback, InputManager, InputProvider
from .demo_provider import DemoInputProvider
from .gamepad_stub import XInputGamepadProviderStub
from .win_polling_input import WindowsPollingInputProvider, is_running_as_admin
from .win_raw_input import WindowsRawInputProvider
from .win_xinput import XInputGamepadProvider

__all__ = [
    "EventCallback",
    "InputManager",
    "InputProvider",
    "WindowsRawInputProvider",
    "WindowsPollingInputProvider",
    "XInputGamepadProvider",
    "is_running_as_admin",
    "DemoInputProvider",
    "XInputGamepadProviderStub",
]
