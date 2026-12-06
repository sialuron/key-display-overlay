"""Windows `GetAsyncKeyState` ポーリングによる読み取り専用入力プロバイダ。

特徴:
- グローバルフック (`SetWindowsHookEx`) を一切使用せず、`GetAsyncKeyState` の
  読み取り専用ポーリング（既定 120Hz）でキーボードとマウス 5 ボタンを取得する。
- `WM_INPUT` メッセージを経由しないため、UIPI（通常権限アプリ vs 管理者権限ゲーム）
  で Raw Input がブロックされる環境での代替バックエンドとして利用できる。
- 制約: `GetAsyncKeyState` の仕様上、マウスホイール回転は取得できない。
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from typing import Callable

from ..models import DeviceType, InputAction, InputEvent, KeyCategory
from .base import EventCallback, InputProvider
from .win_raw_input import _SPECIAL_VK_MAP, resolve_vkey_info

# マウス 5 ボタンの仮想キーコード
_MOUSE_VK_MAP: dict[int, tuple[str, str, KeyCategory]] = {
    0x01: ("MOUSE_LMB", "LMB", KeyCategory.MOUSE),
    0x02: ("MOUSE_RMB", "RMB", KeyCategory.MOUSE),
    0x04: ("MOUSE_MMB", "MMB", KeyCategory.MOUSE),
    0x05: ("MOUSE_MB4", "MB4", KeyCategory.MOUSE),
    0x06: ("MOUSE_MB5", "MB5", KeyCategory.MOUSE),
}


def build_poll_vkey_table(
    *,
    capture_keyboard: bool = True,
    capture_mouse: bool = True,
) -> dict[int, tuple[DeviceType, str, str, KeyCategory]]:
    """ポーリング監視対象の仮想キーコード辞書を構築する。"""
    table: dict[int, tuple[DeviceType, str, str, KeyCategory]] = {}

    if capture_mouse:
        for vk, (code, label, category) in _MOUSE_VK_MAP.items():
            table[vk] = (DeviceType.MOUSE, code, label, category)

    if capture_keyboard:
        candidate_vks: list[int] = []
        candidate_vks.extend(range(0x30, 0x3A))  # 0-9
        candidate_vks.extend(range(0x41, 0x5B))  # A-Z
        candidate_vks.extend(range(0x60, 0x6A))  # Num0-Num9
        candidate_vks.extend(range(0x70, 0x88))  # F1-F24
        candidate_vks.extend(_SPECIAL_VK_MAP.keys())

        for vk in candidate_vks:
            if vk in table:
                continue
            info = resolve_vkey_info(vk, make_code=0, flags=0)
            if info is None:
                continue
            code, label, category = info
            table[vk] = (DeviceType.KEYBOARD, code, label, category)

    return table


class PollStateTracker:
    """仮想キーの押下状態差分を追跡して `InputEvent` 列を生成する純粋ロジック。"""

    def __init__(
        self,
        vkey_table: dict[int, tuple[DeviceType, str, str, KeyCategory]],
    ) -> None:
        self._vkey_table = vkey_table
        self._pressed: set[int] = set()

    def update(self, pressed_vkeys: set[int], timestamp: float) -> list[InputEvent]:
        """現在押下中の VK 集合を受け取り、前回からの差分イベントを返す。"""
        events: list[InputEvent] = []
        valid_pressed = pressed_vkeys & self._vkey_table.keys()

        newly_pressed = valid_pressed - self._pressed
        newly_released = self._pressed - valid_pressed

        for vk in sorted(newly_pressed):
            dev_type, code, label, category = self._vkey_table[vk]
            events.append(
                InputEvent(
                    device_type=dev_type,
                    code=code,
                    label=label,
                    action=InputAction.PRESS,
                    category=category,
                    timestamp=timestamp,
                )
            )

        for vk in sorted(newly_released):
            dev_type, code, label, category = self._vkey_table[vk]
            events.append(
                InputEvent(
                    device_type=dev_type,
                    code=code,
                    label=label,
                    action=InputAction.RELEASE,
                    category=category,
                    timestamp=timestamp,
                )
            )

        self._pressed = set(valid_pressed)
        return events


def is_running_as_admin() -> bool:
    """Windows 上で管理者権限（Elevated）として実行されているかを返す。"""
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


class WindowsPollingInputProvider(InputProvider):
    """`GetAsyncKeyState` ポーリングによるキーボード＋マウス 5 ボタン監視プロバイダ。"""

    def __init__(
        self,
        *,
        capture_keyboard: bool = True,
        capture_mouse: bool = True,
        poll_hz: int = 120,
    ) -> None:
        self._capture_keyboard = capture_keyboard
        self._capture_mouse = capture_mouse
        self._poll_interval = 1.0 / max(30, min(240, poll_hz))
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def name(self) -> str:
        return "WindowsPollingInputProvider"

    @property
    def device_types(self) -> tuple[DeviceType, ...]:
        types: list[DeviceType] = []
        if self._capture_keyboard:
            types.append(DeviceType.KEYBOARD)
        if self._capture_mouse:
            types.append(DeviceType.MOUSE)
        return tuple(types)

    def start(self, callback: EventCallback) -> None:
        if sys.platform != "win32":
            raise RuntimeError(
                "WindowsPollingInputProvider は Windows 専用です。"
                "動作確認には `--demo` オプションを使用してください。"
            )
        if self._thread is not None and self._thread.is_alive():
            return

        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._poll_loop,
            args=(callback,),
            name="WinPollingInputThread",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None

    def _poll_loop(self, callback: EventCallback) -> None:
        user32 = ctypes.windll.user32
        get_key_state: Callable[[int], int] = user32.GetAsyncKeyState
        user32.GetAsyncKeyState.argtypes = [ctypes.c_int32]
        user32.GetAsyncKeyState.restype = ctypes.c_int16

        class _POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_int32), ("y", ctypes.c_int32)]

        user32.GetCursorPos.argtypes = [ctypes.POINTER(_POINT)]
        user32.GetCursorPos.restype = ctypes.c_int32

        vkey_table = build_poll_vkey_table(
            capture_keyboard=self._capture_keyboard,
            capture_mouse=self._capture_mouse,
        )
        vkeys = tuple(vkey_table.keys())
        tracker = PollStateTracker(vkey_table)

        # 起動時に既に押されているキー（Enter 等）を初期状態として取り込み誤発火を防ぐ
        initial_pressed = {vk for vk in vkeys if get_key_state(vk) & 0x8000}
        tracker.update(initial_pressed, time.monotonic())

        pt = _POINT()
        prev_pos: tuple[int, int] | None = (
            (pt.x, pt.y) if (self._capture_mouse and user32.GetCursorPos(ctypes.byref(pt))) else None
        )

        while not self._stop_event.wait(self._poll_interval):
            now = time.monotonic()
            current_pressed = {vk for vk in vkeys if get_key_state(vk) & 0x8000}
            for ev in tracker.update(current_pressed, now):
                callback(ev)

            if self._capture_mouse and user32.GetCursorPos(ctypes.byref(pt)):
                if prev_pos is not None:
                    dx = pt.x - prev_pos[0]
                    dy = pt.y - prev_pos[1]
                    if dx != 0:
                        callback(
                            InputEvent(
                                device_type=DeviceType.MOUSE,
                                code="MOUSE_MOVE_DX",
                                label="MX",
                                action=InputAction.AXIS,
                                category=KeyCategory.MOUSE,
                                timestamp=now,
                                value=float(dx),
                            )
                        )
                    if dy != 0:
                        callback(
                            InputEvent(
                                device_type=DeviceType.MOUSE,
                                code="MOUSE_MOVE_DY",
                                label="MY",
                                action=InputAction.AXIS,
                                category=KeyCategory.MOUSE,
                                timestamp=now,
                                value=float(dy),
                            )
                        )
                prev_pos = (pt.x, pt.y)
