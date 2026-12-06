"""Windows XInput API を用いた読み取り専用のゲームパッド入力プロバイダ。

特徴:
- Windows 標準の `xinput1_4.dll`（フォールバック `xinput1_3.dll` / `xinput9_1_0.dll`）の
  `XInputGetState` のみを呼び出す完全読み取り専用ポーリング実装。
- グローバルフックやゲームプロセスへの介入を一切行わないため、アンチチート環境でも安全。
- ゲームパッド未接続時は低頻度（約 2Hz）で接続確認し CPU 負荷を抑え、接続時のみ 120Hz で取得する。
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
import math
import sys
import threading
import time

from ..models import DeviceType, InputAction, InputEvent, KeyCategory
from .base import EventCallback, InputProvider

# --- XInput 定数 ---
ERROR_SUCCESS = 0

XINPUT_GAMEPAD_DPAD_UP = 0x0001
XINPUT_GAMEPAD_DPAD_DOWN = 0x0002
XINPUT_GAMEPAD_DPAD_LEFT = 0x0004
XINPUT_GAMEPAD_DPAD_RIGHT = 0x0008
XINPUT_GAMEPAD_START = 0x0010
XINPUT_GAMEPAD_BACK = 0x0020
XINPUT_GAMEPAD_LEFT_THUMB = 0x0040
XINPUT_GAMEPAD_RIGHT_THUMB = 0x0080
XINPUT_GAMEPAD_LEFT_SHOULDER = 0x0100
XINPUT_GAMEPAD_RIGHT_SHOULDER = 0x0200
XINPUT_GAMEPAD_A = 0x1000
XINPUT_GAMEPAD_B = 0x2000
XINPUT_GAMEPAD_X = 0x4000
XINPUT_GAMEPAD_Y = 0x8000

XINPUT_LEFT_THUMB_DEADZONE = 7849
XINPUT_RIGHT_THUMB_DEADZONE = 8689
XINPUT_TRIGGER_THRESHOLD = 30
TRIGGER_PRESS_THRESHOLD = 0.18
TRIGGER_RELEASE_THRESHOLD = 0.10
AXIS_EPSILON = 0.02

# (bitmask, code, label)
XINPUT_BUTTON_TABLE: tuple[tuple[int, str, str], ...] = (
    (XINPUT_GAMEPAD_A, "GP_A", "A"),
    (XINPUT_GAMEPAD_B, "GP_B", "B"),
    (XINPUT_GAMEPAD_X, "GP_X", "X"),
    (XINPUT_GAMEPAD_Y, "GP_Y", "Y"),
    (XINPUT_GAMEPAD_LEFT_SHOULDER, "GP_LB", "LB"),
    (XINPUT_GAMEPAD_RIGHT_SHOULDER, "GP_RB", "RB"),
    (XINPUT_GAMEPAD_BACK, "GP_BACK", "View"),
    (XINPUT_GAMEPAD_START, "GP_START", "Menu"),
    (XINPUT_GAMEPAD_LEFT_THUMB, "GP_LS", "L3"),
    (XINPUT_GAMEPAD_RIGHT_THUMB, "GP_RS", "R3"),
    (XINPUT_GAMEPAD_DPAD_UP, "GP_DPAD_UP", "D↑"),
    (XINPUT_GAMEPAD_DPAD_DOWN, "GP_DPAD_DOWN", "D↓"),
    (XINPUT_GAMEPAD_DPAD_LEFT, "GP_DPAD_LEFT", "D←"),
    (XINPUT_GAMEPAD_DPAD_RIGHT, "GP_DPAD_RIGHT", "D→"),
)


class XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [
        ("wButtons", ctypes.c_uint16),
        ("bLeftTrigger", ctypes.c_uint8),
        ("bRightTrigger", ctypes.c_uint8),
        ("sThumbLX", ctypes.c_int16),
        ("sThumbLY", ctypes.c_int16),
        ("sThumbRX", ctypes.c_int16),
        ("sThumbRY", ctypes.c_int16),
    ]


class XINPUT_STATE(ctypes.Structure):
    _fields_ = [
        ("dwPacketNumber", ctypes.c_uint32),
        ("Gamepad", XINPUT_GAMEPAD),
    ]


@dataclass(frozen=True)
class XInputSnapshot:
    """1 フレーム分の正規化済みゲームパッド状態（純粋 Python テスト用にも利用）。"""

    buttons_mask: int = 0
    lt: float = 0.0
    rt: float = 0.0
    lt_pressed: bool = False
    rt_pressed: bool = False
    lx: float = 0.0
    ly: float = 0.0
    rx: float = 0.0
    ry: float = 0.0


def normalize_stick(raw_x: int, raw_y: int, deadzone: int) -> tuple[float, float]:
    """XInput アナログスティック値 (-32768..32767) に円形デッドゾーンを適用し (-1..1, -1..1) を返す。"""
    fx = float(raw_x)
    fy = float(raw_y)
    mag = math.hypot(fx, fy)
    if mag <= float(deadzone):
        return (0.0, 0.0)
    max_val = 32767.0
    norm_mag = min(1.0, (mag - float(deadzone)) / max(1.0, max_val - float(deadzone)))
    return (
        max(-1.0, min(1.0, (fx / mag) * norm_mag)),
        max(-1.0, min(1.0, (fy / mag) * norm_mag)),
    )


def normalize_trigger(raw_value: int, threshold: int = XINPUT_TRIGGER_THRESHOLD) -> float:
    """XInput トリガー値 (0..255) にデッドゾーンを適用し 0.0..1.0 を返す。"""
    val = max(0, min(255, int(raw_value)))
    if val <= threshold:
        return 0.0
    return min(1.0, (val - threshold) / max(1.0, 255.0 - threshold))


def snapshot_from_gamepad(
    gamepad: XINPUT_GAMEPAD,
    prev: XInputSnapshot | None = None,
) -> XInputSnapshot:
    """`XINPUT_GAMEPAD` 構造体から正規化済み `XInputSnapshot` を生成する。"""
    lt = normalize_trigger(gamepad.bLeftTrigger)
    rt = normalize_trigger(gamepad.bRightTrigger)
    prev_lt_pressed = prev.lt_pressed if prev is not None else False
    prev_rt_pressed = prev.rt_pressed if prev is not None else False
    lt_pressed = (
        lt >= TRIGGER_RELEASE_THRESHOLD if prev_lt_pressed else lt >= TRIGGER_PRESS_THRESHOLD
    )
    rt_pressed = (
        rt >= TRIGGER_RELEASE_THRESHOLD if prev_rt_pressed else rt >= TRIGGER_PRESS_THRESHOLD
    )
    lx, ly = normalize_stick(gamepad.sThumbLX, gamepad.sThumbLY, XINPUT_LEFT_THUMB_DEADZONE)
    rx, ry = normalize_stick(gamepad.sThumbRX, gamepad.sThumbRY, XINPUT_RIGHT_THUMB_DEADZONE)
    return XInputSnapshot(
        buttons_mask=int(gamepad.wButtons),
        lt=lt,
        rt=rt,
        lt_pressed=lt_pressed,
        rt_pressed=rt_pressed,
        lx=lx,
        ly=ly,
        rx=rx,
        ry=ry,
    )


def _axis_changed(old_val: float, new_val: float) -> bool:
    if old_val == new_val:
        return False
    if new_val == 0.0 and old_val != 0.0:
        return True
    return abs(new_val - old_val) >= AXIS_EPSILON


def diff_xinput_snapshots(
    prev: XInputSnapshot,
    curr: XInputSnapshot,
    timestamp: float,
) -> list[InputEvent]:
    """前後 2 つの `XInputSnapshot` の差分から `InputEvent` リストを生成する。"""
    events: list[InputEvent] = []

    # デジタルボタン
    changed_mask = prev.buttons_mask ^ curr.buttons_mask
    if changed_mask:
        for mask, code, label in XINPUT_BUTTON_TABLE:
            if not (changed_mask & mask):
                continue
            action = InputAction.PRESS if (curr.buttons_mask & mask) else InputAction.RELEASE
            events.append(
                InputEvent(
                    device_type=DeviceType.GAMEPAD,
                    code=code,
                    label=label,
                    action=action,
                    category=KeyCategory.GAMEPAD,
                    timestamp=timestamp,
                )
            )

    # トリガー（デジタル閾値イベント）
    if curr.lt_pressed != prev.lt_pressed:
        events.append(
            InputEvent(
                device_type=DeviceType.GAMEPAD,
                code="GP_LT",
                label="LT",
                action=InputAction.PRESS if curr.lt_pressed else InputAction.RELEASE,
                category=KeyCategory.GAMEPAD,
                timestamp=timestamp,
                value=curr.lt,
            )
        )
    if curr.rt_pressed != prev.rt_pressed:
        events.append(
            InputEvent(
                device_type=DeviceType.GAMEPAD,
                code="GP_RT",
                label="RT",
                action=InputAction.PRESS if curr.rt_pressed else InputAction.RELEASE,
                category=KeyCategory.GAMEPAD,
                timestamp=timestamp,
                value=curr.rt,
            )
        )

    # アナログ軸（スティック・トリガー開度）
    for code, label, old_v, new_v in (
        ("GP_AXIS_LT", "LT", prev.lt, curr.lt),
        ("GP_AXIS_RT", "RT", prev.rt, curr.rt),
        ("GP_AXIS_LX", "LX", prev.lx, curr.lx),
        ("GP_AXIS_LY", "LY", prev.ly, curr.ly),
        ("GP_AXIS_RX", "RX", prev.rx, curr.rx),
        ("GP_AXIS_RY", "RY", prev.ry, curr.ry),
    ):
        if _axis_changed(old_v, new_v):
            events.append(
                InputEvent(
                    device_type=DeviceType.GAMEPAD,
                    code=code,
                    label=label,
                    action=InputAction.AXIS,
                    category=KeyCategory.GAMEPAD,
                    timestamp=timestamp,
                    value=new_v,
                )
            )

    return events


def _load_xinput_dll():
    """利用可能な Windows XInput DLL を順に探索してロードする。"""
    if sys.platform != "win32":
        return None
    for dll_name in ("xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll"):
        try:
            dll = ctypes.WinDLL(dll_name)
            dll.XInputGetState.argtypes = [ctypes.c_uint32, ctypes.POINTER(XINPUT_STATE)]
            dll.XInputGetState.restype = ctypes.c_uint32
            return dll
        except OSError:
            continue
    return None


class XInputGamepadProvider(InputProvider):
    """Windows XInput（Xbox 互換コントローラー）を読み取り専用で監視するプロバイダ。"""

    def __init__(self, user_index: int | None = None, poll_hz: int = 120) -> None:
        self.user_index = user_index  # None の場合は 0..3 から最初に見つかった接続パッドを使用
        self.poll_hz = max(30, min(240, int(poll_hz)))
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def name(self) -> str:
        slot = "auto" if self.user_index is None else str(self.user_index)
        return f"XInputGamepadProvider(pad={slot}, {self.poll_hz}Hz)"

    @property
    def device_types(self) -> tuple[DeviceType, ...]:
        return (DeviceType.GAMEPAD,)

    def start(self, callback: EventCallback) -> None:
        if sys.platform != "win32":
            return
        if self._thread is not None and self._thread.is_alive():
            return
        dll = _load_xinput_dll()
        if dll is None:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._poll_loop,
            args=(dll, callback),
            name="XInputGamepadThread",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None

    def _poll_loop(self, dll, callback: EventCallback) -> None:
        interval = 1.0 / float(self.poll_hz)
        idle_interval = 0.5
        state = XINPUT_STATE()
        prev_snapshot = XInputSnapshot()
        active_slot: int | None = self.user_index
        was_connected = False

        while not self._stop_event.is_set():
            connected_slot: int | None = None
            slots = [self.user_index] if self.user_index is not None else (
                [active_slot] + [i for i in range(4) if i != active_slot]
                if active_slot is not None
                else [0, 1, 2, 3]
            )
            for slot in slots:
                if slot is None:
                    continue
                res = int(dll.XInputGetState(slot, ctypes.byref(state)))
                if res == ERROR_SUCCESS:
                    connected_slot = slot
                    break

            now = time.monotonic()
            if connected_slot is None:
                if was_connected:
                    # 切断時は押しっぱなしを防ぐため全ボタン解放＆軸ニュートラルを発行
                    empty = XInputSnapshot()
                    for ev in diff_xinput_snapshots(prev_snapshot, empty, now):
                        callback(ev)
                    prev_snapshot = empty
                    was_connected = False
                active_slot = self.user_index
                self._stop_event.wait(idle_interval)
                continue

            active_slot = connected_slot
            was_connected = True
            curr_snapshot = snapshot_from_gamepad(state.Gamepad, prev_snapshot)
            events = diff_xinput_snapshots(prev_snapshot, curr_snapshot, now)
            if events:
                for ev in events:
                    callback(ev)
                prev_snapshot = curr_snapshot
            else:
                prev_snapshot = curr_snapshot

            self._stop_event.wait(interval)
