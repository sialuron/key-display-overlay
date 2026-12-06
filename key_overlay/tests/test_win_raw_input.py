"""Windows Raw Input 構造体アライメントおよびバイナリパースのユニットテスト。"""

from __future__ import annotations

import ctypes
import unittest

from key_overlay.models import DeviceType, InputAction, KeyCategory
from key_overlay.providers.win_raw_input import (
    RAWINPUT,
    RAWINPUTDEVICE,
    RAWINPUTHEADER,
    RAWKEYBOARD,
    RAWMOUSE,
    RI_KEY_BREAK,
    RI_KEY_E0,
    RI_MOUSE_BUTTON_4_DOWN,
    RI_MOUSE_LEFT_BUTTON_DOWN,
    RI_MOUSE_RIGHT_BUTTON_UP,
    RI_MOUSE_WHEEL,
    RIM_TYPEKEYBOARD,
    RIM_TYPEMOUSE,
    VK_CONTROL,
    VK_LSHIFT,
    VK_RETURN,
    VK_RSHIFT,
    VK_SHIFT,
    parse_raw_input_buffer,
)


class TestWinRawInputParsing(unittest.TestCase):
    def test_struct_sizes_and_alignment(self) -> None:
        ptr_size = ctypes.sizeof(ctypes.c_void_p)
        if ptr_size == 8:
            self.assertEqual(ctypes.sizeof(RAWINPUTDEVICE), 16)
            self.assertEqual(ctypes.sizeof(RAWINPUTHEADER), 24)
        else:
            self.assertEqual(ctypes.sizeof(RAWINPUTDEVICE), 12)
            self.assertEqual(ctypes.sizeof(RAWINPUTHEADER), 16)

        # RAWMOUSE は usFlags(2) + padding(2) + union(4) + 4*4 = 24 bytes
        self.assertEqual(ctypes.sizeof(RAWMOUSE), 24)
        self.assertEqual(RAWMOUSE._u.offset, 4)
        self.assertEqual(ctypes.sizeof(RAWKEYBOARD), 16)

    def test_parse_keyboard_press_release_and_modifiers(self) -> None:
        raw = RAWINPUT()
        raw.header.dwType = RIM_TYPEKEYBOARD
        raw.header.dwSize = ctypes.sizeof(RAWINPUT)
        raw.data.keyboard.VKey = ord("W")
        raw.data.keyboard.MakeCode = 0x11
        raw.data.keyboard.Flags = 0

        events = parse_raw_input_buffer(bytes(raw), timestamp=10.0)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].device_type, DeviceType.KEYBOARD)
        self.assertEqual(events[0].code, "KEY_W")
        self.assertEqual(events[0].label, "W")
        self.assertEqual(events[0].action, InputAction.PRESS)
        self.assertEqual(events[0].category, KeyCategory.MOVEMENT)

        # 右 Shift (MakeCode 0x36) の離し
        raw.data.keyboard.VKey = VK_SHIFT
        raw.data.keyboard.MakeCode = 0x36
        raw.data.keyboard.Flags = RI_KEY_BREAK
        events = parse_raw_input_buffer(
            bytes(raw),
            timestamp=10.5,
            map_vkey_ex=lambda sc, _mode: VK_RSHIFT if sc == 0x36 else VK_LSHIFT,
        )
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].code, "KEY_RSHIFT")
        self.assertEqual(events[0].action, InputAction.RELEASE)

        # 右 Ctrl (E0 フラグ付き)
        raw.data.keyboard.VKey = VK_CONTROL
        raw.data.keyboard.Flags = RI_KEY_E0
        events = parse_raw_input_buffer(bytes(raw), timestamp=11.0)
        self.assertEqual(events[0].code, "KEY_RCTRL")

        # テンキー Enter (E0 フラグ付き)
        raw.data.keyboard.VKey = VK_RETURN
        raw.data.keyboard.Flags = RI_KEY_E0
        events = parse_raw_input_buffer(bytes(raw), timestamp=11.1)
        self.assertEqual(events[0].code, "KEY_NUMENTER")

        # ダミー VKey=0xFF は無視される
        raw.data.keyboard.VKey = 0xFF
        raw.data.keyboard.Flags = 0
        self.assertEqual(parse_raw_input_buffer(bytes(raw), timestamp=11.2), [])

    def test_parse_mouse_multiple_buttons_and_signed_wheel(self) -> None:
        raw = RAWINPUT()
        raw.header.dwType = RIM_TYPEMOUSE
        raw.header.dwSize = ctypes.sizeof(RAWINPUT)
        raw.data.mouse.buttons.usButtonFlags = (
            RI_MOUSE_LEFT_BUTTON_DOWN | RI_MOUSE_RIGHT_BUTTON_UP | RI_MOUSE_BUTTON_4_DOWN
        )

        events = parse_raw_input_buffer(bytes(raw), timestamp=20.0)
        self.assertEqual(
            [(e.code, e.action) for e in events],
            [
                ("MOUSE_LMB", InputAction.PRESS),
                ("MOUSE_RMB", InputAction.RELEASE),
                ("MOUSE_MB4", InputAction.PRESS),
            ],
        )

        # 下方向ホイール (-120 を uint16 表現 0xFF88 として格納)
        raw.data.mouse.buttons.usButtonFlags = RI_MOUSE_WHEEL
        raw.data.mouse.buttons.usButtonData = ctypes.c_uint16(-120).value
        wheel_events = parse_raw_input_buffer(bytes(raw), timestamp=20.5)
        self.assertEqual(len(wheel_events), 1)
        self.assertEqual(wheel_events[0].code, "MOUSE_WHEEL_DOWN")
        self.assertEqual(wheel_events[0].action, InputAction.WHEEL)
        self.assertEqual(wheel_events[0].value, -1.0)

        # 上方向ホイール (+120)
        raw.data.mouse.buttons.usButtonData = 120
        wheel_up = parse_raw_input_buffer(bytes(raw), timestamp=20.6)
        self.assertEqual(wheel_up[0].code, "MOUSE_WHEEL_UP")
        self.assertEqual(wheel_up[0].value, 1.0)

    def test_parse_hankaku_zenkaku_does_not_stick(self) -> None:
        from key_overlay.config import OverlayConfig
        from key_overlay.history import KeyHistoryEngine

        engine = KeyHistoryEngine(OverlayConfig())
        raw = RAWINPUT()
        raw.header.dwType = RIM_TYPEKEYBOARD
        raw.header.dwSize = ctypes.sizeof(RAWINPUT)

        # 0xF3 (全角) の MAKE のみ届き、BREAK が届かない or 0xF4 で BREAK が届くケース
        raw.data.keyboard.VKey = 0xF3
        raw.data.keyboard.Flags = 0
        evs_press = parse_raw_input_buffer(bytes(raw), timestamp=30.0)
        self.assertEqual(
            [(e.code, e.label, e.action) for e in evs_press],
            [
                ("KEY_HANKAKU_ZENKAKU", "半/全", InputAction.PRESS),
                ("KEY_HANKAKU_ZENKAKU", "半/全", InputAction.RELEASE),
            ],
        )
        for ev in evs_press:
            engine.process_event(ev)

        # 押しっぱなしにならず、履歴は確定済み・NOW バーは空になること
        self.assertEqual(engine.get_pressed_badges(), [])
        self.assertEqual(len(engine.entries), 1)
        self.assertEqual(engine.entries[0].ended_at, 30.0)

        # 遅れて 0xF4 の BREAK が来ても無視されること
        raw.data.keyboard.VKey = 0xF4
        raw.data.keyboard.Flags = RI_KEY_BREAK
        self.assertEqual(parse_raw_input_buffer(bytes(raw), timestamp=30.1), [])

    def test_parse_mouse_relative_motion_and_ignore_absolute(self) -> None:
        from key_overlay.providers.win_raw_input import MOUSE_MOVE_ABSOLUTE

        raw = RAWINPUT()
        raw.header.dwType = RIM_TYPEMOUSE
        raw.header.dwSize = ctypes.sizeof(RAWINPUT)
        raw.data.mouse.usFlags = 0
        raw.data.mouse.lLastX = 24
        raw.data.mouse.lLastY = -15

        events = parse_raw_input_buffer(bytes(raw), timestamp=40.0)
        self.assertEqual(
            [(e.code, e.action, e.value) for e in events],
            [
                ("MOUSE_MOVE_DX", InputAction.AXIS, 24.0),
                ("MOUSE_MOVE_DY", InputAction.AXIS, -15.0),
            ],
        )

        # 絶対座標デバイス（ペンタブ等）の移動は相対デルタとして扱わない
        raw.data.mouse.usFlags = MOUSE_MOVE_ABSOLUTE
        raw.data.mouse.lLastX = 32768
        raw.data.mouse.lLastY = 32768
        self.assertEqual(parse_raw_input_buffer(bytes(raw), timestamp=40.1), [])


if __name__ == "__main__":
    unittest.main()
