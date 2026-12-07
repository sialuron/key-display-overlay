"""PyInstaller 同梱バイナリ除外フィルタ（GPL 専用モジュール・未使用 DLL 排除）の単体テスト。"""

from __future__ import annotations

import unittest

from key_overlay.packaging_filter import filter_pyinstaller_toc, should_exclude_bundled_file


class TestPackagingFilter(unittest.TestCase):
    def test_excludes_gpl_only_virtual_keyboard_binaries(self) -> None:
        gpl_only_paths = [
            r"PySide6\Qt6VirtualKeyboard.dll",
            r"PySide6\plugins\platforminputcontexts\qtvirtualkeyboardplugin.dll",
            "_internal/PySide6/Qt6VirtualKeyboard.dll",
            "_internal/PySide6/plugins/platforminputcontexts/qtvirtualkeyboardplugin.dll",
            r"PySide6\Qt6Charts.dll",
            r"PySide6\Qt6DataVisualization.dll",
            r"PySide6\Qt6WaylandCompositor.dll",
            r"PySide6\Qt6Quick3D.dll",
        ]
        for path in gpl_only_paths:
            with self.subTest(path=path):
                self.assertTrue(should_exclude_bundled_file(path))

    def test_excludes_unused_transitive_qt_dlls_plugins_and_help_qm(self) -> None:
        unused_paths = [
            r"PySide6\Qt6Qml.dll",
            r"PySide6\Qt6QmlMeta.dll",
            r"PySide6\Qt6QmlModels.dll",
            r"PySide6\Qt6QmlWorkerScript.dll",
            r"PySide6\Qt6Quick.dll",
            r"PySide6\Qt6Pdf.dll",
            r"PySide6\Qt6Svg.dll",
            r"PySide6\Qt6OpenGL.dll",
            r"PySide6\Qt6Network.dll",
            r"PySide6\opengl32sw.dll",
            r"PySide6\plugins\generic\qtuiotouchplugin.dll",
            r"PySide6\plugins\iconengines\qsvgicon.dll",
            r"PySide6\plugins\imageformats\qpdf.dll",
            r"PySide6\plugins\imageformats\qsvg.dll",
            r"PySide6\plugins\imageformats\qtiff.dll",
            r"PySide6\plugins\imageformats\qwebp.dll",
            r"PySide6\plugins\imageformats\qjpeg.dll",
            r"PySide6\plugins\imageformats\qgif.dll",
            r"PySide6\translations\qt_help_ja.qm",
            r"PySide6\translations\qt_help_en.qm",
        ]
        for path in unused_paths:
            with self.subTest(path=path):
                self.assertTrue(should_exclude_bundled_file(path))

    def test_preserves_required_lgplv3_qt_runtime_and_app_assets(self) -> None:
        required_paths = [
            r"PySide6\Qt6Core.dll",
            r"PySide6\Qt6Gui.dll",
            r"PySide6\Qt6Widgets.dll",
            r"PySide6\QtCore.pyd",
            r"PySide6\QtGui.pyd",
            r"PySide6\QtWidgets.pyd",
            r"PySide6\pyside6.abi3.dll",
            r"shiboken6\shiboken6.abi3.dll",
            r"shiboken6\Shiboken.pyd",
            r"PySide6\plugins\platforms\qwindows.dll",
            r"PySide6\plugins\platforms\qdirect2d.dll",
            r"PySide6\plugins\styles\qmodernwindowsstyle.dll",
            r"PySide6\plugins\imageformats\qico.dll",
            r"PySide6\translations\qtbase_ja.qm",
            r"PySide6\translations\qt_ja.qm",
            "python312.dll",
            "_ctypes.pyd",
            r"presets\pso2ngs_default.json",
        ]
        for path in required_paths:
            with self.subTest(path=path):
                self.assertFalse(should_exclude_bundled_file(path))

    def test_filter_pyinstaller_toc_preserves_tuple_structure(self) -> None:
        sample_toc = [
            (r"PySide6\Qt6Core.dll", r"C:\venv\Qt6Core.dll", "BINARY"),
            (r"PySide6\Qt6VirtualKeyboard.dll", r"C:\venv\Qt6VirtualKeyboard.dll", "BINARY"),
            (
                r"PySide6\plugins\platforminputcontexts\qtvirtualkeyboardplugin.dll",
                r"C:\venv\qtvirtualkeyboardplugin.dll",
                "BINARY",
            ),
            (r"PySide6\plugins\platforms\qwindows.dll", r"C:\venv\qwindows.dll", "BINARY"),
        ]
        filtered = filter_pyinstaller_toc(sample_toc)
        self.assertEqual(
            [entry[0] for entry in filtered],
            [
                r"PySide6\Qt6Core.dll",
                r"PySide6\plugins\platforms\qwindows.dll",
            ],
        )


if __name__ == "__main__":
    unittest.main()
