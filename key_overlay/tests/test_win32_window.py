"""win32_window モジュールの配信者モードパス判定・二重起動ガードのユニットテスト。"""

from __future__ import annotations

import ctypes
from types import SimpleNamespace
import unittest
from unittest import mock

from key_overlay import win32_window
from key_overlay.win32_window import (
    HWND_TOPMOST,
    SingleInstanceGuard,
    extract_exe_basename,
    is_target_exe_active,
    keep_window_stack_topmost,
    normalize_exe_path,
)


class TestWin32WindowHelpers(unittest.TestCase):
    def test_normalize_and_match_exe_path(self) -> None:
        target = r'  "C:\Program Files (x86)\SEGA\PHANTASYSTARONLINE2\pso2_bin\pso2.exe"  '
        fg_same_case = r"C:\Program Files (x86)\SEGA\PHANTASYSTARONLINE2\pso2_bin\pso2.exe"
        fg_diff_case_slash = "c:/program files (x86)/sega/phantasystaronline2/pso2_bin/PSO2.EXE"
        fg_other_app = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

        self.assertEqual(normalize_exe_path(target), normalize_exe_path(fg_diff_case_slash))
        self.assertTrue(is_target_exe_active(fg_same_case, target))
        self.assertTrue(is_target_exe_active(fg_diff_case_slash, target))
        self.assertFalse(is_target_exe_active(fg_other_app, target))
        self.assertFalse(is_target_exe_active(None, target))
        self.assertFalse(is_target_exe_active(fg_same_case, ""))

    def test_extract_exe_basename(self) -> None:
        self.assertEqual(
            extract_exe_basename(r"C:\Games\SEGA\pso2_bin\pso2.exe"),
            "pso2.exe",
        )
        self.assertEqual(extract_exe_basename(""), "")

    def test_single_instance_guard_acquire_and_release(self) -> None:
        guard = SingleInstanceGuard(mutex_name="Local\\NGSKeyDisplayOverlay_UnitTestMutex")
        self.assertTrue(guard.acquire())
        guard.release()

    def test_keep_window_stack_topmost_preserves_front_over_back_order(self) -> None:
        calls: list[tuple[int, int]] = []

        def _defer(hdwp, hwnd, insert_after, _x, _y, _cx, _cy, _flags):
            calls.append((hwnd.value, insert_after.value))
            return hdwp

        fake_user32 = SimpleNamespace(
            BeginDeferWindowPos=mock.MagicMock(return_value=999),
            DeferWindowPos=mock.MagicMock(side_effect=_defer),
            EndDeferWindowPos=mock.MagicMock(return_value=1),
        )
        fake_windll = SimpleNamespace(user32=fake_user32)
        with (
            mock.patch.object(win32_window.sys, "platform", "win32"),
            mock.patch.object(win32_window.ctypes, "windll", fake_windll, create=True),
        ):
            ok = keep_window_stack_topmost([101, 202], back_hwnd=303)
        self.assertTrue(ok)
        # 手前のフローティングボタン群 (101, 202) を先に HWND_TOPMOST 側へ置き、
        # メインオーバーレイ (303) は必ず 202 の直後（背面）に挿入されること
        self.assertEqual(
            calls,
            [
                (101, ctypes.c_void_p(HWND_TOPMOST).value),
                (202, 101),
                (303, 202),
            ],
        )


if __name__ == "__main__":
    unittest.main()
