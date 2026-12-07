# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec file for building NGSKeyDisplayOverlay (Windows 64bit, --onedir)."""

from pathlib import Path
import re
import sys

project_root = Path(SPECPATH)
sys.path.insert(0, str(project_root))
from key_overlay.packaging_filter import filter_pyinstaller_toc  # noqa: E402

init_text = (project_root / "key_overlay" / "__init__.py").read_text(encoding="utf-8")
ver_match = re.search(r'__version__\s*=\s*"([^"]+)"', init_text)
app_version = ver_match.group(1) if ver_match else "0.0.1"
exe_name = f"NGSKeyDisplayOverlay_v{app_version}"

# Windows PE バージョン情報リソース（Chrome / Defender の誤検知軽減・製品メタデータ明示）
version_info = None
try:
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo,
        StringFileInfo,
        StringStruct,
        StringTable,
        VarFileInfo,
        VarStruct,
        VSVersionInfo,
    )

    ver_nums = [int(x) for x in re.findall(r"\d+", app_version)[:4]]
    while len(ver_nums) < 4:
        ver_nums.append(0)
    ver_tuple = tuple(ver_nums[:4])
    ver_str = ".".join(str(x) for x in ver_tuple)

    version_info = VSVersionInfo(
        ffi=FixedFileInfo(
            filevers=ver_tuple,
            prodvers=ver_tuple,
            mask=0x3F,
            flags=0x0,
            OS=0x40004,       # VOS_NT_WINDOWS32
            fileType=0x1,     # VFT_APP
            subtype=0x0,
            date=(0, 0),
        ),
        kids=[
            StringFileInfo(
                [
                    StringTable(
                        "040904B0",
                        [
                            StringStruct("CompanyName", "sialuron"),
                            StringStruct(
                                "FileDescription",
                                "NGS Key Display Overlay (Unofficial Input & Command History Visualizer)",
                            ),
                            StringStruct("FileVersion", ver_str),
                            StringStruct("InternalName", exe_name),
                            StringStruct("LegalCopyright", "Copyright (c) sialuron"),
                            StringStruct("OriginalFilename", f"{exe_name}.exe"),
                            StringStruct("ProductName", "NGS Key Display Overlay"),
                            StringStruct("ProductVersion", app_version),
                        ],
                    )
                ]
            ),
            VarFileInfo([VarStruct("Translation", [0x0409, 0x04B0])]),
        ],
    )
except Exception:
    version_info = None

# 不要な大型 PySide6 モジュールを除外して配布サイズをスリム化
excluded_modules = [
    "PySide6.Qt3DAnimation",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DExtras",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DRender",
    "PySide6.QtBluetooth",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtDesigner",
    "PySide6.QtGraphs",
    "PySide6.QtHelp",
    "PySide6.QtHttpServer",
    "PySide6.QtLocation",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtNetwork",
    "PySide6.QtNetworkAuth",
    "PySide6.QtNfc",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtPositioning",
    "PySide6.QtPrintSupport",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuick3D",
    "PySide6.QtQuick3DPhysics",
    "PySide6.QtQuickControls2",
    "PySide6.QtQuickTimeline",
    "PySide6.QtQuickWidgets",
    "PySide6.QtRemoteObjects",
    "PySide6.QtScxml",
    "PySide6.QtSensors",
    "PySide6.QtSerialBus",
    "PySide6.QtSerialPort",
    "PySide6.QtSpatialAudio",
    "PySide6.QtSql",
    "PySide6.QtStateMachine",
    "PySide6.QtSvg",
    "PySide6.QtSvgWidgets",
    "PySide6.QtTest",
    "PySide6.QtTextToSpeech",
    "PySide6.QtUiTools",
    "PySide6.QtVirtualKeyboard",
    "PySide6.QtWaylandCompositor",
    "PySide6.QtWebChannel",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebSockets",
    "PySide6.QtXml",
    "tkinter",
    "unittest",
]

datas = [
    (str(project_root / "presets" / "pso2ngs_default.json"), "presets"),
]

icon_path = project_root / "assets" / "app_icon.ico"

a = Analysis(
    [str(project_root / "run_key_overlay.py")],
    pathex=[str(project_root)],
    binaries=[],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excluded_modules,
    noarchive=False,
    optimize=0,
)

# PyInstaller の Qt プラグイン自動収集フック経由で混入する未使用バイナリ・
# GPLv3 専用モジュール (Qt6VirtualKeyboard 等) を除外し、LGPLv3 の必須構成のみを残す
filtered_binaries = filter_pyinstaller_toc(a.binaries)
filtered_datas = filter_pyinstaller_toc(a.datas)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=exe_name,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,      # 黒いコンソール画面を非表示
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    uac_admin=True,     # PSO2:NGS (管理者権限) 上で Raw Input を受信するため自動昇格
    icon=str(icon_path) if icon_path.exists() else None,
    version=version_info,
)

coll = COLLECT(
    exe,
    filtered_binaries,
    filtered_datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=exe_name,
)
