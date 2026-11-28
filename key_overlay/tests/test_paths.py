"""paths.py（通常実行・PyInstaller 凍結 EXE 実行時のパス解決と初回展開）のユニットテスト。"""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

from key_overlay import paths


class TestPathsFrozenCompatibility(unittest.TestCase):
    def test_non_frozen_paths_point_to_repository(self) -> None:
        self.assertFalse(paths.is_frozen())
        self.assertTrue(paths.get_default_presets_dir().name == "presets")
        self.assertTrue(paths.get_default_config_path().name == "overlay_config.json")

    def test_frozen_paths_and_initial_preset_copy_without_overwriting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            exe_dir = tmp_path / "install"
            bundle_dir = tmp_path / "meipass"
            exe_dir.mkdir()
            (bundle_dir / "presets").mkdir(parents=True)
            (bundle_dir / "presets" / "pso2ngs_default.json").write_text(
                '{"name": "Bundled Default"}', encoding="utf-8"
            )
            fake_exe = exe_dir / "NGSKeyDisplayOverlay.exe"

            with (
                mock.patch.object(sys, "frozen", True, create=True),
                mock.patch.object(sys, "_MEIPASS", str(bundle_dir), create=True),
                mock.patch.object(sys, "executable", str(fake_exe)),
            ):
                self.assertTrue(paths.is_frozen())
                self.assertEqual(paths.get_app_dir(), exe_dir.resolve())
                self.assertEqual(
                    paths.get_default_config_path(),
                    exe_dir.resolve() / "overlay_config.json",
                )
                self.assertEqual(
                    paths.get_default_presets_dir(),
                    exe_dir.resolve() / "presets",
                )

                # 初回展開で同梱プリセットが EXE 隣の presets/ へコピーされる
                dest = paths.ensure_bundled_presets_copied()
                copied = dest / "pso2ngs_default.json"
                self.assertTrue(copied.exists())
                self.assertIn("Bundled Default", copied.read_text(encoding="utf-8"))

                # ユーザーが編集した後は再実行しても上書きされない
                copied.write_text('{"name": "User Edited"}', encoding="utf-8")
                paths.ensure_bundled_presets_copied()
                self.assertIn("User Edited", copied.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
