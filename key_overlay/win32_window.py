"""Windows 向けウィンドウ拡張スタイル（最前面・クリック透過・非アクティブ化）制御。

ゲームプロセスには一切介入せず、自プロセスのウィンドウ属性のみを操作する。
"""

from __future__ import annotations

from collections.abc import Sequence
import ctypes
from pathlib import Path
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

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
ERROR_ALREADY_EXISTS = 183


def normalize_exe_path(path: str) -> str:
    """実行ファイルパスを比較用に正規化する（大文字小文字・スラッシュ・引用符を吸収）。"""
    cleaned = path.strip().strip('"').strip("'")
    if not cleaned:
        return ""
    # Windows パス区切りを統一し、大文字小文字を区別せずに比較できるようにする
    normalized = cleaned.replace("/", "\\")
    while "\\\\" in normalized and not normalized.startswith("\\\\"):
        normalized = normalized.replace("\\\\", "\\")
    return normalized.rstrip("\\").lower()


def is_target_exe_active(foreground_path: str | None, target_exe_path: str) -> bool:
    """最前面ウィンドウの実行ファイルパスが、指定された対象 EXE パスと一致するか判定する。"""
    target_norm = normalize_exe_path(target_exe_path)
    if not target_norm or not foreground_path:
        return False
    fg_norm = normalize_exe_path(foreground_path)
    if not fg_norm:
        return False
    return fg_norm == target_norm


def get_foreground_executable_path() -> str | None:
    """現在アクティブ（最前面）なウィンドウの実行ファイル（.exe）のフルパスを返す。

    Windows 標準の最小権限フラグ `PROCESS_QUERY_LIMITED_INFORMATION` のみを使用し、
    対象プロセスのメモリ読み取りや介入は一切行わない。
    """
    if sys.platform != "win32":
        return None

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    user32.GetWindowThreadProcessId.restype = ctypes.c_uint32

    kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int32, ctypes.c_uint32]
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.QueryFullProcessImageNameW.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_wchar_p,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    kernel32.QueryFullProcessImageNameW.restype = ctypes.c_int32
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = ctypes.c_int32

    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None

    pid = ctypes.c_uint32(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return None

    h_proc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not h_proc:
        return None

    try:
        buf_len = ctypes.c_uint32(1024)
        buf = ctypes.create_unicode_buffer(buf_len.value)
        ok = kernel32.QueryFullProcessImageNameW(h_proc, 0, buf, ctypes.byref(buf_len))
        if not ok:
            return None
        return buf.value
    finally:
        kernel32.CloseHandle(h_proc)


class SingleInstanceGuard:
    """Windows Named Mutex による二重起動防止ガード（非 Windows では常に成功）。"""

    def __init__(self, mutex_name: str = "Local\\NGSKeyDisplayOverlay_SingleInstance") -> None:
        self.mutex_name = mutex_name
        self._handle: int | None = None
        self.already_running: bool = False

    def acquire(self) -> bool:
        """排他ロックの取得を試みる。既に別インスタンスが起動中なら False を返す。"""
        if sys.platform != "win32":
            return True

        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.c_wchar_p]
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.GetLastError.argtypes = []
        kernel32.GetLastError.restype = ctypes.c_uint32
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_int32

        handle = kernel32.CreateMutexW(None, False, self.mutex_name)
        if not handle:
            return True

        last_err = int(kernel32.GetLastError())
        if last_err == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            self.already_running = True
            return False

        self._handle = int(handle)
        return True

    def release(self) -> None:
        if sys.platform == "win32" and self._handle:
            kernel32 = ctypes.windll.kernel32
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle.restype = ctypes.c_int32
            kernel32.CloseHandle(self._handle)
            self._handle = None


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


def keep_window_stack_topmost(
    front_hwnds: Sequence[int],
    back_hwnd: int | None = None,
) -> bool:
    """複数の最前面ウィンドウの前後関係を崩さずに一括で最前面維持する。

    `front_hwnds`（フローティング操作ボタン群）を先頭から順に最前面 (`HWND_TOPMOST`) に置き、
    `back_hwnd`（メインのオーバーレイ本体）をその直後へ挿入する。
    `back_hwnd` を先に `HWND_TOPMOST` へ上げると一瞬だけボタンより手前に出てしまい
    ボタンのちらつきやホバー解除の原因になるため、`BeginDeferWindowPos` で原子的に適用する。
    """
    if sys.platform != "win32":
        return False

    ordered: list[int] = [int(h) for h in front_hwnds if h]
    if back_hwnd:
        bh = int(back_hwnd)
        if bh not in ordered:
            ordered.append(bh)
    if not ordered:
        return False

    user32 = ctypes.windll.user32
    flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE

    user32.BeginDeferWindowPos.argtypes = [ctypes.c_int32]
    user32.BeginDeferWindowPos.restype = ctypes.c_void_p
    user32.DeferWindowPos.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_uint32,
    ]
    user32.DeferWindowPos.restype = ctypes.c_void_p
    user32.EndDeferWindowPos.argtypes = [ctypes.c_void_p]
    user32.EndDeferWindowPos.restype = ctypes.c_int32

    hdwp = user32.BeginDeferWindowPos(len(ordered))
    if hdwp:
        prev_hwnd: int | None = None
        for hwnd in ordered:
            insert_after = HWND_TOPMOST if prev_hwnd is None else prev_hwnd
            hdwp = user32.DeferWindowPos(
                hdwp,
                ctypes.c_void_p(hwnd),
                ctypes.c_void_p(insert_after),
                0,
                0,
                0,
                0,
                flags,
            )
            if not hdwp:
                break
            prev_hwnd = hwnd
        if hdwp and user32.EndDeferWindowPos(hdwp):
            return True

    # フォールバック: 手前側から順に配置し、背面ウィンドウは直前の手前ウィンドウの後ろに挿入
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
    prev_hwnd = None
    ok = True
    for hwnd in ordered:
        insert_after = HWND_TOPMOST if prev_hwnd is None else prev_hwnd
        res = user32.SetWindowPos(
            ctypes.c_void_p(hwnd),
            ctypes.c_void_p(insert_after),
            0,
            0,
            0,
            0,
            flags,
        )
        ok = ok and bool(res)
        prev_hwnd = hwnd
    return ok


def extract_exe_basename(path: str) -> str:
    """実行ファイルパスから表示用のファイル名部分（例: pso2.exe）を取り出す。"""
    cleaned = path.strip().strip('"').strip("'")
    if not cleaned:
        return ""
    return Path(cleaned.replace("\\", "/")).name
