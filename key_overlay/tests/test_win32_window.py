"""win32_window モジュールの配信者モードパス判定・二重起動ガードのユニットテスト。"""

from __future__ import annotations

import unittest

from key_overlay.win32_window import (
    SingleInstanceGuard,
    extract_exe_basename,
    is_target_exe_active,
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


if __name__ == "__main__":
    unittest.main()
