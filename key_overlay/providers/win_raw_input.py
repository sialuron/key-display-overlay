"""Windows Raw Input API を用いた読み取り専用のキーボード・マウス入力プロバイダ。

特徴:
- グローバルフック (`SetWindowsHookEx`) を一切使用せず、`RegisterRawInputDevices`
  (`RIDEV_INPUTSINK`) により OS から読み取り専用で生入力を受け取る。
- 外部パッケージ不要（Python 標準の `ctypes` のみで動作）。
- 専用スレッド上に非表示の Message-Only Window (`HWND_MESSAGE`) を立てて受信するため、
  UI ウィンドウの状態やクリック透過切替に影響されない。
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from typing import Callable

from ..models import DeviceType, InputAction, InputEvent, KeyCategory
from .base import EventCallback, InputProvider

# --- Win32 定数 ---
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_INPUT = 0x00FF

HID_USAGE_PAGE_GENERIC = 0x01
HID_USAGE_GENERIC_MOUSE = 0x02
HID_USAGE_GENERIC_KEYBOARD = 0x06

RIDEV_INPUTSINK = 0x00000100
RID_INPUT = 0x10000003

RIM_TYPEMOUSE = 0
RIM_TYPEKEYBOARD = 1

RI_KEY_MAKE = 0x0000
RI_KEY_BREAK = 0x0001
RI_KEY_E0 = 0x0002
RI_KEY_E1 = 0x0004

RI_MOUSE_LEFT_BUTTON_DOWN = 0x0001
RI_MOUSE_LEFT_BUTTON_UP = 0x0002
RI_MOUSE_RIGHT_BUTTON_DOWN = 0x0004
RI_MOUSE_RIGHT_BUTTON_UP = 0x0008
RI_MOUSE_MIDDLE_BUTTON_DOWN = 0x0010
RI_MOUSE_MIDDLE_BUTTON_UP = 0x0020
RI_MOUSE_BUTTON_4_DOWN = 0x0040
RI_MOUSE_BUTTON_4_UP = 0x0080
RI_MOUSE_BUTTON_5_DOWN = 0x0100
RI_MOUSE_BUTTON_5_UP = 0x0200
RI_MOUSE_WHEEL = 0x0400
MOUSE_MOVE_ABSOLUTE = 0x0001

MAPVK_VSC_TO_VK_EX = 3

VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4
VK_RMENU = 0xA5


# --- ctypes 構造体定義（64bit / 32bit Windows 両対応、Linux でもテスト可能） ---
class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [
        ("usUsagePage", ctypes.c_uint16),
        ("usUsage", ctypes.c_uint16),
        ("dwFlags", ctypes.c_uint32),
        ("hwndTarget", ctypes.c_void_p),
    ]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [
        ("dwType", ctypes.c_uint32),
        ("dwSize", ctypes.c_uint32),
        ("hDevice", ctypes.c_void_p),
        ("wParam", ctypes.c_size_t),
    ]


class _RAWMOUSE_BUTTONS(ctypes.Structure):
    _fields_ = [
        ("usButtonFlags", ctypes.c_uint16),
        ("usButtonData", ctypes.c_uint16),
    ]


class _RAWMOUSE_UNION(ctypes.Union):
    _fields_ = [
        ("ulButtons", ctypes.c_uint32),
        ("buttons", _RAWMOUSE_BUTTONS),
    ]


class RAWMOUSE(ctypes.Structure):
    _anonymous_ = ("_u",)
    _fields_ = [
        ("usFlags", ctypes.c_uint16),
        ("_u", _RAWMOUSE_UNION),
        ("ulRawButtons", ctypes.c_uint32),
        ("lLastX", ctypes.c_int32),
        ("lLastY", ctypes.c_int32),
        ("ulExtraInformation", ctypes.c_uint32),
    ]


class RAWKEYBOARD(ctypes.Structure):
    _fields_ = [
        ("MakeCode", ctypes.c_uint16),
        ("Flags", ctypes.c_uint16),
        ("Reserved", ctypes.c_uint16),
        ("VKey", ctypes.c_uint16),
        ("Message", ctypes.c_uint32),
        ("ExtraInformation", ctypes.c_uint32),
    ]


class _RAWINPUT_DATA(ctypes.Union):
    _fields_ = [
        ("mouse", RAWMOUSE),
        ("keyboard", RAWKEYBOARD),
    ]


class RAWINPUT(ctypes.Structure):
    _fields_ = [
        ("header", RAWINPUTHEADER),
        ("data", _RAWINPUT_DATA),
    ]


class POINT(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_int32),
        ("y", ctypes.c_int32),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("message", ctypes.c_uint32),
        ("wParam", ctypes.c_size_t),
        ("lParam", ctypes.c_ssize_t),
        ("time", ctypes.c_uint32),
        ("pt", POINT),
    ]


# WNDPROC コールバック型（Windows では WINFUNCTYPE を使う）
if sys.platform == "win32":
    WNDPROC = ctypes.WINFUNCTYPE(
        ctypes.c_ssize_t,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_size_t,
        ctypes.c_ssize_t,
    )
else:
    WNDPROC = ctypes.CFUNCTYPE(
        ctypes.c_ssize_t,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_size_t,
        ctypes.c_ssize_t,
    )


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_uint32),
        ("style", ctypes.c_uint32),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int32),
        ("cbWndExtra", ctypes.c_int32),
        ("hInstance", ctypes.c_void_p),
        ("hIcon", ctypes.c_void_p),
        ("hCursor", ctypes.c_void_p),
        ("hbrBackground", ctypes.c_void_p),
        ("lpszMenuName", ctypes.c_wchar_p),
        ("lpszClassName", ctypes.c_wchar_p),
        ("hIconSm", ctypes.c_void_p),
    ]


# --- 仮想キーコード → (内部コード, 表示ラベル, カテゴリ) ---
_SPECIAL_VK_MAP: dict[int, tuple[str, str, KeyCategory]] = {
    0x08: ("KEY_BACKSPACE", "BS", KeyCategory.ACTION),
    0x09: ("KEY_TAB", "Tab", KeyCategory.ACTION),
    0x0D: ("KEY_ENTER", "Enter", KeyCategory.ACTION),
    0x13: ("KEY_PAUSE", "Pause", KeyCategory.ACTION),
    0x14: ("KEY_CAPSLOCK", "Caps", KeyCategory.MODIFIER),
    0x1B: ("KEY_ESC", "Esc", KeyCategory.ACTION),
    0x1C: ("KEY_CONVERT", "変換", KeyCategory.ACTION),
    0x1D: ("KEY_NONCONVERT", "無変換", KeyCategory.ACTION),
    0x20: ("KEY_SPACE", "Space", KeyCategory.ACTION),
    0x21: ("KEY_PGUP", "PgUp", KeyCategory.ACTION),
    0x22: ("KEY_PGDN", "PgDn", KeyCategory.ACTION),
    0x23: ("KEY_END", "End", KeyCategory.ACTION),
    0x24: ("KEY_HOME", "Home", KeyCategory.ACTION),
    0x25: ("KEY_LEFT", "←", KeyCategory.MOVEMENT),
    0x26: ("KEY_UP", "↑", KeyCategory.MOVEMENT),
    0x27: ("KEY_RIGHT", "→", KeyCategory.MOVEMENT),
    0x28: ("KEY_DOWN", "↓", KeyCategory.MOVEMENT),
    0x2C: ("KEY_PRTSC", "PrtSc", KeyCategory.ACTION),
    0x2D: ("KEY_INS", "Ins", KeyCategory.ACTION),
    0x2E: ("KEY_DEL", "Del", KeyCategory.ACTION),
    0x5B: ("KEY_LWIN", "Win", KeyCategory.MODIFIER),
    0x5C: ("KEY_RWIN", "RWin", KeyCategory.MODIFIER),
    0x6A: ("KEY_NUM_MUL", "Num*", KeyCategory.ACTION),
    0x6B: ("KEY_NUM_ADD", "Num+", KeyCategory.ACTION),
    0x6D: ("KEY_NUM_SUB", "Num-", KeyCategory.ACTION),
    0x6E: ("KEY_NUM_DOT", "Num.", KeyCategory.ACTION),
    0x6F: ("KEY_NUM_DIV", "Num/", KeyCategory.ACTION),
    0x90: ("KEY_NUMLOCK", "NumLk", KeyCategory.MODIFIER),
    0x91: ("KEY_SCRLK", "ScrLk", KeyCategory.ACTION),
    0xA0: ("KEY_LSHIFT", "Shift", KeyCategory.MODIFIER),
    0xA1: ("KEY_RSHIFT", "RShift", KeyCategory.MODIFIER),
    0xA2: ("KEY_LCTRL", "Ctrl", KeyCategory.MODIFIER),
    0xA3: ("KEY_RCTRL", "RCtrl", KeyCategory.MODIFIER),
    0xA4: ("KEY_LALT", "Alt", KeyCategory.MODIFIER),
    0xA5: ("KEY_RALT", "RAlt", KeyCategory.MODIFIER),
    # 記号キー（JIS / US 共通性の高い表現）
    0xBA: ("KEY_OEM_1", ":", KeyCategory.ACTION),
    0xBB: ("KEY_OEM_PLUS", ";", KeyCategory.ACTION),
    0xBC: ("KEY_OEM_COMMA", ",", KeyCategory.ACTION),
    0xBD: ("KEY_OEM_MINUS", "-", KeyCategory.ACTION),
    0xBE: ("KEY_OEM_PERIOD", ".", KeyCategory.ACTION),
    0xBF: ("KEY_OEM_2", "/", KeyCategory.ACTION),
    0xC0: ("KEY_OEM_3", "@", KeyCategory.ACTION),
    0xDB: ("KEY_OEM_4", "[", KeyCategory.ACTION),
    0xDC: ("KEY_OEM_5", "\\", KeyCategory.ACTION),
    0xDD: ("KEY_OEM_6", "]", KeyCategory.ACTION),
    0xDE: ("KEY_OEM_7", "^", KeyCategory.ACTION),
    0xE2: ("KEY_OEM_102", "\\_", KeyCategory.ACTION),
    0xF2: ("KEY_KANA", "かな", KeyCategory.ACTION),
    0xF3: ("KEY_HANKAKU_ZENKAKU", "半/全", KeyCategory.ACTION),
    0xF4: ("KEY_HANKAKU_ZENKAKU", "半/全", KeyCategory.ACTION),
}

# JIS キーボードの「半角/全角」「かな」は OS/IME 仕様で 0xF3/0xF4 がトグル入れ替わりしたり
# BREAK（離上）自体が送られない環境があるため、押下時に即座に解放する瞬間入力として扱う
_INSTANT_TOGGLE_VKEYS = frozenset({0xF2, 0xF3, 0xF4})

_WASD_VK_CODES = {ord("W"), ord("A"), ord("S"), ord("D")}

_MOUSE_BUTTON_TABLE: tuple[tuple[int, str, str, InputAction], ...] = (
    (RI_MOUSE_LEFT_BUTTON_DOWN, "MOUSE_LMB", "LMB", InputAction.PRESS),
    (RI_MOUSE_LEFT_BUTTON_UP, "MOUSE_LMB", "LMB", InputAction.RELEASE),
    (RI_MOUSE_RIGHT_BUTTON_DOWN, "MOUSE_RMB", "RMB", InputAction.PRESS),
    (RI_MOUSE_RIGHT_BUTTON_UP, "MOUSE_RMB", "RMB", InputAction.RELEASE),
    (RI_MOUSE_MIDDLE_BUTTON_DOWN, "MOUSE_MMB", "MMB", InputAction.PRESS),
    (RI_MOUSE_MIDDLE_BUTTON_UP, "MOUSE_MMB", "MMB", InputAction.RELEASE),
    (RI_MOUSE_BUTTON_4_DOWN, "MOUSE_MB4", "MB4", InputAction.PRESS),
    (RI_MOUSE_BUTTON_4_UP, "MOUSE_MB4", "MB4", InputAction.RELEASE),
    (RI_MOUSE_BUTTON_5_DOWN, "MOUSE_MB5", "MB5", InputAction.PRESS),
    (RI_MOUSE_BUTTON_5_UP, "MOUSE_MB5", "MB5", InputAction.RELEASE),
)


def resolve_vkey_info(
    vkey: int,
    make_code: int,
    flags: int,
    map_vkey_ex: Callable[[int, int], int] | None = None,
) -> tuple[str, str, KeyCategory] | None:
    """Raw Input の仮想キー情報から `(code, label, category)` を解決する。"""
    if vkey == 0xFF or vkey == 0:
        return None

    is_e0 = bool(flags & RI_KEY_E0)

    # 左右の修飾キーを判別（Microsoft 公式推奨手順）
    if vkey == VK_SHIFT:
        if map_vkey_ex is not None:
            mapped = map_vkey_ex(make_code, MAPVK_VSC_TO_VK_EX)
            vkey = mapped if mapped in (VK_LSHIFT, VK_RSHIFT) else VK_LSHIFT
        else:
            vkey = VK_RSHIFT if make_code == 0x36 else VK_LSHIFT
    elif vkey == VK_CONTROL:
        vkey = VK_RCONTROL if is_e0 else VK_LCONTROL
    elif vkey == VK_MENU:
        vkey = VK_RMENU if is_e0 else VK_LMENU
    elif vkey == VK_RETURN and is_e0:
        return ("KEY_NUMENTER", "NumEnter", KeyCategory.ACTION)

    if vkey in _SPECIAL_VK_MAP:
        return _SPECIAL_VK_MAP[vkey]

    # 英字 A-Z
    if 0x41 <= vkey <= 0x5A:
        ch = chr(vkey)
        category = KeyCategory.MOVEMENT if vkey in _WASD_VK_CODES else KeyCategory.ACTION
        return (f"KEY_{ch}", ch, category)

    # 上段数字 0-9
    if 0x30 <= vkey <= 0x39:
        ch = chr(vkey)
        return (f"KEY_{ch}", ch, KeyCategory.ACTION)

    # テンキー 0-9
    if 0x60 <= vkey <= 0x69:
        num = vkey - 0x60
        return (f"KEY_NUM{num}", f"Num{num}", KeyCategory.ACTION)

    # ファンクションキー F1-F24
    if 0x70 <= vkey <= 0x87:
        fn = vkey - 0x6F
        return (f"KEY_F{fn}", f"F{fn}", KeyCategory.ACTION)

    return (f"KEY_VK_{vkey:02X}", f"VK_{vkey:02X}", KeyCategory.ACTION)


def parse_raw_input_buffer(
    raw_bytes: bytes | bytearray,
    timestamp: float,
    map_vkey_ex: Callable[[int, int], int] | None = None,
) -> list[InputEvent]:
    """`GetRawInputData` で取得した生バイト列を正規化 `InputEvent` リストへ変換する。

    純粋関数のため、Windows 以外の環境でもバイナリ構造体を使った単体テストが可能。
    """
    header_size = ctypes.sizeof(RAWINPUTHEADER)
    if len(raw_bytes) < header_size:
        return []

    header = RAWINPUTHEADER.from_buffer_copy(raw_bytes, 0)
    events: list[InputEvent] = []

    if header.dwType == RIM_TYPEKEYBOARD:
        kb_size = ctypes.sizeof(RAWKEYBOARD)
        if len(raw_bytes) < header_size + kb_size:
            return []
        kb = RAWKEYBOARD.from_buffer_copy(raw_bytes, header_size)
        info = resolve_vkey_info(kb.VKey, kb.MakeCode, kb.Flags, map_vkey_ex=map_vkey_ex)
        if info is None:
            return []
        code, label, category = info
        is_break = bool(kb.Flags & RI_KEY_BREAK)

        if kb.VKey in _INSTANT_TOGGLE_VKEYS:
            if is_break:
                return []
            events.append(
                InputEvent(
                    device_type=DeviceType.KEYBOARD,
                    code=code,
                    label=label,
                    action=InputAction.PRESS,
                    category=category,
                    timestamp=timestamp,
                )
            )
            events.append(
                InputEvent(
                    device_type=DeviceType.KEYBOARD,
                    code=code,
                    label=label,
                    action=InputAction.RELEASE,
                    category=category,
                    timestamp=timestamp,
                )
            )
        else:
            action = InputAction.RELEASE if is_break else InputAction.PRESS
            events.append(
                InputEvent(
                    device_type=DeviceType.KEYBOARD,
                    code=code,
                    label=label,
                    action=action,
                    category=category,
                    timestamp=timestamp,
                )
            )
    elif header.dwType == RIM_TYPEMOUSE:
        mouse_size = ctypes.sizeof(RAWMOUSE)
        if len(raw_bytes) < header_size + mouse_size:
            return []
        mouse = RAWMOUSE.from_buffer_copy(raw_bytes, header_size)
        btn_flags = mouse.buttons.usButtonFlags

        for flag_bit, code, label, action in _MOUSE_BUTTON_TABLE:
            if btn_flags & flag_bit:
                events.append(
                    InputEvent(
                        device_type=DeviceType.MOUSE,
                        code=code,
                        label=label,
                        action=action,
                        category=KeyCategory.MOUSE,
                        timestamp=timestamp,
                    )
                )

        if btn_flags & RI_MOUSE_WHEEL:
            # usButtonData は符号付き 16bit（通常 +120 / -120）
            delta = ctypes.c_int16(mouse.buttons.usButtonData).value
            if delta > 0:
                events.append(
                    InputEvent(
                        device_type=DeviceType.MOUSE,
                        code="MOUSE_WHEEL_UP",
                        label="Wheel↑",
                        action=InputAction.WHEEL,
                        category=KeyCategory.WHEEL,
                        timestamp=timestamp,
                        value=1.0,
                    )
                )
            elif delta < 0:
                events.append(
                    InputEvent(
                        device_type=DeviceType.MOUSE,
                        code="MOUSE_WHEEL_DOWN",
                        label="Wheel↓",
                        action=InputAction.WHEEL,
                        category=KeyCategory.WHEEL,
                        timestamp=timestamp,
                        value=-1.0,
                    )
                )

        if not (mouse.usFlags & MOUSE_MOVE_ABSOLUTE):
            dx = int(mouse.lLastX)
            dy = int(mouse.lLastY)
            if dx != 0:
                events.append(
                    InputEvent(
                        device_type=DeviceType.MOUSE,
                        code="MOUSE_MOVE_DX",
                        label="MX",
                        action=InputAction.AXIS,
                        category=KeyCategory.MOUSE,
                        timestamp=timestamp,
                        value=float(dx),
                    )
                )
            if dy != 0:
                events.append(
                    InputEvent(
                        device_type=DeviceType.MOUSE,
                        code="MOUSE_MOVE_DY",
                        label="MY",
                        action=InputAction.AXIS,
                        category=KeyCategory.MOUSE,
                        timestamp=timestamp,
                        value=float(dy),
                    )
                )

    return events


class WindowsRawInputProvider(InputProvider):
    """Windows Raw Input API（キーボード＋マウス）監視プロバイダ。"""

    def __init__(self, capture_keyboard: bool = True, capture_mouse: bool = True) -> None:
        self._capture_keyboard = capture_keyboard
        self._capture_mouse = capture_mouse
        self._thread: threading.Thread | None = None
        self._ready_event = threading.Event()
        self._start_error: BaseException | None = None
        self._hwnd: int | None = None
        self._callback: EventCallback | None = None
        self._wndproc_ref = None  # GC 防止用参照
        self._pending_mouse_dx: float = 0.0
        self._pending_mouse_dy: float = 0.0
        self._last_mouse_move_emit: float = 0.0

    @property
    def name(self) -> str:
        return "WindowsRawInputProvider"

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
                "WindowsRawInputProvider は Windows 専用です。"
                "動作確認には `--demo` オプションを使用してください。"
            )
        if self._thread is not None and self._thread.is_alive():
            return

        self._callback = callback
        self._ready_event.clear()
        self._start_error = None
        self._hwnd = None

        self._thread = threading.Thread(
            target=self._message_loop,
            name="WinRawInputThread",
            daemon=True,
        )
        self._thread.start()
        self._ready_event.wait(timeout=5.0)
        if self._start_error is not None:
            raise self._start_error

    def stop(self) -> None:
        if sys.platform == "win32" and self._hwnd:
            user32 = ctypes.windll.user32
            user32.PostMessageW.argtypes = [
                ctypes.c_void_p,
                ctypes.c_uint32,
                ctypes.c_size_t,
                ctypes.c_ssize_t,
            ]
            user32.PostMessageW.restype = ctypes.c_int32
            user32.PostMessageW(self._hwnd, WM_CLOSE, 0, 0)
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
        self._hwnd = None

    def _message_loop(self) -> None:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._configure_win32_signatures(user32, kernel32)

        hinstance = kernel32.GetModuleHandleW(None)
        class_name = f"NgsKeyOverlayRawInput_{id(self)}"

        def wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_INPUT:
                self._on_wm_input(user32, lparam)
                return 0
            if msg == WM_CLOSE:
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc_ref = WNDPROC(wnd_proc)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinstance
        wc.lpszClassName = class_name

        atom = user32.RegisterClassExW(ctypes.byref(wc))
        if not atom:
            self._start_error = OSError(f"RegisterClassExW failed: err={kernel32.GetLastError()}")
            self._ready_event.set()
            return

        hwnd_message = ctypes.c_void_p(-3)
        hwnd = user32.CreateWindowExW(
            0,
            class_name,
            "NgsKeyOverlayRawInputSink",
            0,
            0,
            0,
            0,
            0,
            hwnd_message,
            None,
            hinstance,
            None,
        )
        if not hwnd:
            self._start_error = OSError(f"CreateWindowExW failed: err={kernel32.GetLastError()}")
            user32.UnregisterClassW(class_name, hinstance)
            self._ready_event.set()
            return

        devices: list[RAWINPUTDEVICE] = []
        if self._capture_keyboard:
            devices.append(
                RAWINPUTDEVICE(
                    usUsagePage=HID_USAGE_PAGE_GENERIC,
                    usUsage=HID_USAGE_GENERIC_KEYBOARD,
                    dwFlags=RIDEV_INPUTSINK,
                    hwndTarget=hwnd,
                )
            )
        if self._capture_mouse:
            devices.append(
                RAWINPUTDEVICE(
                    usUsagePage=HID_USAGE_PAGE_GENERIC,
                    usUsage=HID_USAGE_GENERIC_MOUSE,
                    dwFlags=RIDEV_INPUTSINK,
                    hwndTarget=hwnd,
                )
            )

        dev_array = (RAWINPUTDEVICE * len(devices))(*devices)
        ok = user32.RegisterRawInputDevices(
            dev_array, len(devices), ctypes.sizeof(RAWINPUTDEVICE)
        )
        if not ok:
            self._start_error = OSError(
                f"RegisterRawInputDevices failed: err={kernel32.GetLastError()}"
            )
            user32.DestroyWindow(hwnd)
            user32.UnregisterClassW(class_name, hinstance)
            self._ready_event.set()
            return

        self._hwnd = hwnd
        self._ready_event.set()

        msg = MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        user32.UnregisterClassW(class_name, hinstance)

    def _on_wm_input(self, user32: ctypes.WinDLL, hrawinput: int) -> None:
        size = ctypes.c_uint32(0)
        header_size = ctypes.sizeof(RAWINPUTHEADER)
        res = user32.GetRawInputData(
            ctypes.c_void_p(hrawinput),
            RID_INPUT,
            None,
            ctypes.byref(size),
            header_size,
        )
        if res == 0xFFFFFFFF or size.value == 0:
            return

        buf = ctypes.create_string_buffer(size.value)
        written = user32.GetRawInputData(
            ctypes.c_void_p(hrawinput),
            RID_INPUT,
            buf,
            ctypes.byref(size),
            header_size,
        )
        if written == 0xFFFFFFFF or written < header_size:
            return

        timestamp = time.monotonic()
        events = parse_raw_input_buffer(
            buf.raw[:written],
            timestamp=timestamp,
            map_vkey_ex=user32.MapVirtualKeyW,
        )
        if self._callback is not None:
            non_move_events: list[InputEvent] = []
            for ev in events:
                if ev.code == "MOUSE_MOVE_DX":
                    self._pending_mouse_dx += ev.value
                elif ev.code == "MOUSE_MOVE_DY":
                    self._pending_mouse_dy += ev.value
                else:
                    non_move_events.append(ev)

            for ev in non_move_events:
                self._callback(ev)

            if (self._pending_mouse_dx != 0.0 or self._pending_mouse_dy != 0.0) and (
                (timestamp - self._last_mouse_move_emit) >= 0.008 or bool(non_move_events)
            ):
                if self._pending_mouse_dx != 0.0:
                    self._callback(
                        InputEvent(
                            device_type=DeviceType.MOUSE,
                            code="MOUSE_MOVE_DX",
                            label="MX",
                            action=InputAction.AXIS,
                            category=KeyCategory.MOUSE,
                            timestamp=timestamp,
                            value=self._pending_mouse_dx,
                        )
                    )
                if self._pending_mouse_dy != 0.0:
                    self._callback(
                        InputEvent(
                            device_type=DeviceType.MOUSE,
                            code="MOUSE_MOVE_DY",
                            label="MY",
                            action=InputAction.AXIS,
                            category=KeyCategory.MOUSE,
                            timestamp=timestamp,
                            value=self._pending_mouse_dy,
                        )
                    )
                self._pending_mouse_dx = 0.0
                self._pending_mouse_dy = 0.0
                self._last_mouse_move_emit = timestamp

    @staticmethod
    def _configure_win32_signatures(user32: ctypes.WinDLL, kernel32: ctypes.WinDLL) -> None:
        kernel32.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
        kernel32.GetModuleHandleW.restype = ctypes.c_void_p
        kernel32.GetLastError.argtypes = []
        kernel32.GetLastError.restype = ctypes.c_uint32

        user32.DefWindowProcW.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_size_t,
            ctypes.c_ssize_t,
        ]
        user32.DefWindowProcW.restype = ctypes.c_ssize_t

        user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
        user32.RegisterClassExW.restype = ctypes.c_uint16

        user32.UnregisterClassW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p]
        user32.UnregisterClassW.restype = ctypes.c_int32

        user32.CreateWindowExW.argtypes = [
            ctypes.c_uint32,
            ctypes.c_wchar_p,
            ctypes.c_wchar_p,
            ctypes.c_uint32,
            ctypes.c_int32,
            ctypes.c_int32,
            ctypes.c_int32,
            ctypes.c_int32,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        user32.CreateWindowExW.restype = ctypes.c_void_p

        user32.DestroyWindow.argtypes = [ctypes.c_void_p]
        user32.DestroyWindow.restype = ctypes.c_int32

        user32.PostQuitMessage.argtypes = [ctypes.c_int32]
        user32.PostQuitMessage.restype = None

        user32.GetMessageW.argtypes = [
            ctypes.POINTER(MSG),
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
        ]
        user32.GetMessageW.restype = ctypes.c_int32

        user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
        user32.TranslateMessage.restype = ctypes.c_int32

        user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
        user32.DispatchMessageW.restype = ctypes.c_ssize_t

        user32.RegisterRawInputDevices.argtypes = [
            ctypes.POINTER(RAWINPUTDEVICE),
            ctypes.c_uint32,
            ctypes.c_uint32,
        ]
        user32.RegisterRawInputDevices.restype = ctypes.c_int32

        user32.GetRawInputData.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_uint32,
        ]
        user32.GetRawInputData.restype = ctypes.c_uint32

        user32.MapVirtualKeyW.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
        user32.MapVirtualKeyW.restype = ctypes.c_uint32
