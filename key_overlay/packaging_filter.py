"""PyInstaller ビルド時の未使用・GPL 専用バイナリ／プラグイン除外フィルタ。

本アプリケーションは `PySide6` の `QtCore` / `QtGui` / `QtWidgets`（すべて LGPLv3）のみを使用するが、
PyInstaller の標準 Qt フックは `plugins/` 配下の全プラグインを自動収集するため、
放置すると未使用の GPLv3 専用モジュール（`Qt6VirtualKeyboard.dll` / `qtvirtualkeyboardplugin.dll`）や
それに連鎖する `Qt6Qml*` / `Qt6Quick` / `Qt6Pdf` / `Qt6Svg` / `Qt6OpenGL` / `Qt6Network` /
`opengl32sw.dll` 等まで配布フォルダへ同梱されてしまう。

本モジュールは `key_display_overlay.spec` および単体テスト・CI 検証から共通利用できる純粋関数として、
不要バイナリ・プラグイン・ヘルプ翻訳ファイルの除外判定を提供する。
"""

from __future__ import annotations

from typing import Iterable, TypeVar

# 本アプリ（QtCore / QtGui / QtWidgets のみ使用）では一切使用しない Qt6 DLL プレフィックス（小文字）
EXCLUDED_QT_DLL_PREFIXES: tuple[str, ...] = (
    # GPLv3 専用モジュール（LGPLv3 非対応）
    "qt6virtualkeyboard",
    "qt6charts",
    "qt6datavisualization",
    "qt6waylandcompositor",
    "qt6quick3d",
    "qt6httpserver",
    # 未使用の QML / Quick / Web / Multimedia / 3D / Network / OpenGL / PDF / SVG 等
    "qt6qml",
    "qt6quick",
    "qt6pdf",
    "qt6svg",
    "qt6opengl",
    "qt6network",
    "qt6webengine",
    "qt6webview",
    "qt6shadertools",
    "qt6multimedia",
    "qt6spatialaudio",
    "qt63d",
    "qt6bluetooth",
    "qt6nfc",
    "qt6positioning",
    "qt6location",
    "qt6remoteobjects",
    "qt6scxml",
    "qt6sensors",
    "qt6serialbus",
    "qt6serialport",
    "qt6sql",
    "qt6statemachine",
    "qt6test",
    "qt6texttospeech",
    "qt6uitools",
    "qt6webchannel",
    "qt6websockets",
    "qt6xml",
    "qt6help",
    "qt6designer",
)

# ファイル名完全一致（小文字）で除外する未使用ネイティブバイナリ・プラグイン
EXCLUDED_EXACT_BINARIES: frozenset[str] = frozenset(
    {
        # GPLv3 専用の Qt Virtual Keyboard プラグイン
        "qtvirtualkeyboardplugin.dll",
        # 未使用のソフトウェア OpenGL ラスタライザ（Mesa llvmpipe, 約 20MB）および DirectX シェーダコンパイラ
        "opengl32sw.dll",
        "d3dcompiler_47.dll",
        "dxcompiler.dll",
        "dxil.dll",
        # 未使用の SVG アイコンエンジン・TUIO UDP タッチプラグイン
        "qsvgicon.dll",
        "qtuiotouchplugin.dll",
    }
)

# `plugins/imageformats/` 内で維持するプラグイン（アプリアイコン `.ico` 読み込み用のみ。PNG/BMP は Qt6Gui 内蔵）
ALLOWED_IMAGEFORMAT_PLUGINS: frozenset[str] = frozenset(
    {
        "qico.dll",
    }
)

_TocEntry = TypeVar("_TocEntry", bound=tuple)


def should_exclude_bundled_file(dest_path: str) -> bool:
    """PyInstaller の配布先相対パス `dest_path` を同梱対象から除外すべきなら `True` を返す。"""
    norm = dest_path.replace("\\", "/").strip("/").lower()
    if norm.startswith("_internal/"):
        norm = norm[len("_internal/") :]
    if not norm:
        return False

    base = norm.rsplit("/", 1)[-1]
    slash_norm = f"/{norm}"

    if base in EXCLUDED_EXACT_BINARIES:
        return True

    if base.endswith(".dll") and base.startswith(EXCLUDED_QT_DLL_PREFIXES):
        return True

    # platforminputcontexts 配下の VirtualKeyboard 系プラグインを確実に除外
    if "/plugins/platforminputcontexts/" in slash_norm and "virtualkeyboard" in base:
        return True

    # imageformats は .ico 以外の未使用コーデック（qpdf / qsvg / qtiff / qwebp / qjpeg 等）を除外
    if "/plugins/imageformats/" in slash_norm and base.endswith(".dll"):
        if base not in ALLOWED_IMAGEFORMAT_PLUGINS:
            return True

    # 未使用の Qt Assistant ヘルプビューア用翻訳ファイル (qt_help_*.qm) を除外
    if "/translations/" in slash_norm and base.startswith("qt_help_") and base.endswith(".qm"):
        return True

    return False


def filter_pyinstaller_toc(toc_entries: Iterable[_TocEntry]) -> list[_TocEntry]:
    """PyInstaller の TOC (`(dest_name, src_name, typecode)` タプル列) から未使用エントリを除外する。"""
    return [entry for entry in toc_entries if not should_exclude_bundled_file(str(entry[0]))]
