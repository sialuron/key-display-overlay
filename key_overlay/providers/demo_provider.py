"""動作確認・配置調整用のデモ入力プロバイダ。

PSO2:NGS の典型的な戦闘操作（移動・ステップ回避・武器アクション・PA・サブパレット・
ホイール切替）を模擬再生する。Windows 以外での UI 確認や、実機での配置調整に使える。
"""

from __future__ import annotations

import threading
import time

from ..models import DeviceType, InputAction, InputEvent, KeyCategory
from .base import EventCallback, InputProvider

# (待機秒, DeviceType, code, label, InputAction, KeyCategory)
_DEMO_SEQUENCE: list[tuple[float, DeviceType, str, str, InputAction, KeyCategory]] = [
    # 前進しながら左クリック通常攻撃
    (0.35, DeviceType.KEYBOARD, "KEY_W", "W", InputAction.PRESS, KeyCategory.MOVEMENT),
    (0.25, DeviceType.MOUSE, "MOUSE_LMB", "LMB", InputAction.PRESS, KeyCategory.MOUSE),
    (0.18, DeviceType.MOUSE, "MOUSE_LMB", "LMB", InputAction.RELEASE, KeyCategory.MOUSE),
    # 右前斜め移動 + ステップ回避 (Shift)
    (0.15, DeviceType.KEYBOARD, "KEY_D", "D", InputAction.PRESS, KeyCategory.MOVEMENT),
    (0.02, DeviceType.KEYBOARD, "KEY_LSHIFT", "Shift", InputAction.PRESS, KeyCategory.MODIFIER),
    (0.20, DeviceType.KEYBOARD, "KEY_LSHIFT", "Shift", InputAction.RELEASE, KeyCategory.MODIFIER),
    # ステップカウンター (LMB)
    (0.10, DeviceType.MOUSE, "MOUSE_LMB", "LMB", InputAction.PRESS, KeyCategory.MOUSE),
    (0.14, DeviceType.MOUSE, "MOUSE_LMB", "LMB", InputAction.RELEASE, KeyCategory.MOUSE),
    (0.08, DeviceType.KEYBOARD, "KEY_W", "W", InputAction.RELEASE, KeyCategory.MOVEMENT),
    (0.05, DeviceType.KEYBOARD, "KEY_D", "D", InputAction.RELEASE, KeyCategory.MOVEMENT),
    # 武器アクション (RMB 長押しガード)
    (0.20, DeviceType.MOUSE, "MOUSE_RMB", "RMB", InputAction.PRESS, KeyCategory.MOUSE),
    (0.45, DeviceType.MOUSE, "MOUSE_RMB", "RMB", InputAction.RELEASE, KeyCategory.MOUSE),
    # PA チャージ (サイドボタン MB4 長押し)
    (0.18, DeviceType.MOUSE, "MOUSE_MB4", "MB4", InputAction.PRESS, KeyCategory.MOUSE),
    (0.65, DeviceType.MOUSE, "MOUSE_MB4", "MB4", InputAction.RELEASE, KeyCategory.MOUSE),
    # ジャンプ (Space) + フォトンブラスト (F)
    (0.22, DeviceType.KEYBOARD, "KEY_SPACE", "Space", InputAction.PRESS, KeyCategory.ACTION),
    (0.02, DeviceType.KEYBOARD, "KEY_F", "F", InputAction.PRESS, KeyCategory.ACTION),
    (0.18, DeviceType.KEYBOARD, "KEY_SPACE", "Space", InputAction.RELEASE, KeyCategory.ACTION),
    (0.10, DeviceType.KEYBOARD, "KEY_F", "F", InputAction.RELEASE, KeyCategory.ACTION),
    # パレット切替（ホイール上下）+ サブパレット E
    (0.30, DeviceType.MOUSE, "MOUSE_WHEEL_UP", "Wheel↑", InputAction.WHEEL, KeyCategory.WHEEL),
    (0.25, DeviceType.KEYBOARD, "KEY_E", "E", InputAction.PRESS, KeyCategory.ACTION),
    (0.16, DeviceType.KEYBOARD, "KEY_E", "E", InputAction.RELEASE, KeyCategory.ACTION),
    (0.25, DeviceType.MOUSE, "MOUSE_WHEEL_DOWN", "Wheel↓", InputAction.WHEEL, KeyCategory.WHEEL),
    # 左後ろへ退避
    (0.20, DeviceType.KEYBOARD, "KEY_S", "S", InputAction.PRESS, KeyCategory.MOVEMENT),
    (0.015, DeviceType.KEYBOARD, "KEY_A", "A", InputAction.PRESS, KeyCategory.MOVEMENT),
    (0.35, DeviceType.KEYBOARD, "KEY_S", "S", InputAction.RELEASE, KeyCategory.MOVEMENT),
    (0.05, DeviceType.KEYBOARD, "KEY_A", "A", InputAction.RELEASE, KeyCategory.MOVEMENT),
]


class DemoInputProvider(InputProvider):
    """PSO2:NGS 風の操作列をループ再生するデモプロバイダ。"""

    def __init__(self, loop: bool = True) -> None:
        self._loop = loop
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def name(self) -> str:
        return "DemoInputProvider"

    @property
    def device_types(self) -> tuple[DeviceType, ...]:
        return (DeviceType.VIRTUAL, DeviceType.KEYBOARD, DeviceType.MOUSE)

    def start(self, callback: EventCallback) -> None:
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            args=(callback,),
            name="DemoInputThread",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None

    def _run_loop(self, callback: EventCallback) -> None:
        while not self._stop_event.is_set():
            for delay, dev_type, code, label, action, category in _DEMO_SEQUENCE:
                if self._stop_event.wait(delay):
                    return
                callback(
                    InputEvent(
                        device_type=dev_type,
                        code=code,
                        label=label,
                        action=action,
                        category=category,
                        timestamp=time.monotonic(),
                    )
                )
            if not self._loop:
                break
            if self._stop_event.wait(0.8):
                return
