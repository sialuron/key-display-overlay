"""Windows 向けウィンドウ拡張スタイル（最前面・クリック透過・非アクティブ化）制御。

ゲームプロセスには一切介入せず、自プロセスのウィンドウ属性のみを操作する。
"""

from __future__ import annotations

import ctypes
import sys

GWL_EXSTYLE = -20

WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000

HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020


def apply_overlay_window_style(hwnd: int, *, click_through: bool) -> bool:
    """指定 HWND に対して最前面・透過・クリック透過スタイルを適用する。

    Returns:
        Windows 上で適用に成功した場合 True、非 Windows 環境では False。
    """
    if sys.platform != "win32" or not hwnd:
        return False

    user32 = ctypes.windll.user32
    if hasattr(user32, "GetWindowLongPtrW"):
        get_long = user32.GetWindowLongPtrW
        set_long = user32.SetWindowLongPtrW
        long_type = ctypes.c_ssize_t
    else:
        get_long = user32.GetWindowLongW
        set_long = user32.SetWindowLongW
        long_type = ctypes.c_int32

    get_long.argtypes = [ctypes.c_void_p, ctypes.c_int32]
    get_long.restype = long_type
    set_long.argtypes = [ctypes.c_void_p, ctypes.c_int32, long_type]
    set_long.restype = long_type

    user32.SetWindowPos.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_uint32,
    ]
    user32.SetWindowPos.restype = ctypes.c_int32

    style = int(get_long(hwnd, GWL_EXSTYLE))
    style |= WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW

    if click_through:
        style |= WS_EX_TRANSPARENT | WS_EX_NOACTIVATE
    else:
        style &= ~(WS_EX_TRANSPARENT | WS_EX_NOACTIVATE)

    set_long(hwnd, GWL_EXSTYLE, style)
    user32.SetWindowPos(
        hwnd,
        ctypes.c_void_p(HWND_TOPMOST),
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
    )
    return True


def apply_floating_button_style(hwnd: int) -> bool:
    """ロック切替ボタン用の独立ウィンドウに最前面・非アクティブ・クリック可能スタイルを適用する。

    メインのオーバーレイ本体は `WS_EX_TRANSPARENT` でゲームへクリックを貫通させつつ、
    この小さなボタンウィンドウだけはクリックを受け取れるようにする。
    """
    if sys.platform != "win32" or not hwnd:
        return False

    user32 = ctypes.windll.user32
    if hasattr(user32, "GetWindowLongPtrW"):
        get_long = user32.GetWindowLongPtrW
        set_long = user32.SetWindowLongPtrW
        long_type = ctypes.c_ssize_t
    else:
        get_long = user32.GetWindowLongW
        set_long = user32.SetWindowLongW
        long_type = ctypes.c_int32

    get_long.argtypes = [ctypes.c_void_p, ctypes.c_int32]
    get_long.restype = long_type
    set_long.argtypes = [ctypes.c_void_p, ctypes.c_int32, long_type]
    set_long.restype = long_type

    user32.SetWindowPos.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_uint32,
    ]
    user32.SetWindowPos.restype = ctypes.c_int32

    style = int(get_long(hwnd, GWL_EXSTYLE))
    style |= WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    style &= ~WS_EX_TRANSPARENT

    set_long(hwnd, GWL_EXSTYLE, style)
    user32.SetWindowPos(
        hwnd,
        ctypes.c_void_p(HWND_TOPMOST),
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
    )
    return True


def keep_window_topmost(hwnd: int) -> bool:
    """仮想フルスクリーン切替時でも最前面表示を維持するための軽量リフレッシュ。"""
    if sys.platform != "win32" or not hwnd:
        return False
    user32 = ctypes.windll.user32
    user32.SetWindowPos.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_uint32,
    ]
    user32.SetWindowPos.restype = ctypes.c_int32
    return bool(
        user32.SetWindowPos(
            hwnd,
            ctypes.c_void_p(HWND_TOPMOST),
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
        )
    )
