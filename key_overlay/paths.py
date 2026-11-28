"""通常 Python 実行と PyInstaller 単体 EXE (`sys.frozen`) の両方で安全にパスを解決するモジュール。

EXE 実行時は設定 JSON とプリセットフォルダを `.exe` と同じディレクトリに配置し、
初回起動時に EXE 内部に同梱された既定プリセットを自動展開する。
"""

from __future__ import annotations

from pathlib import Path
import shutil
import sys


def is_frozen() -> bool:
    """PyInstaller 等で凍結された実行ファイルとして動作中かどうかを返す。"""
    return bool(getattr(sys, "frozen", False))


def get_app_dir() -> Path:
    """設定やユーザープリセットを永続保存するベースディレクトリを返す。"""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_bundle_dir() -> Path:
    """読み取り専用の同梱リソースが展開されているディレクトリを返す。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if is_frozen() and meipass:
        return Path(meipass)
    return Path(__file__).resolve().parent.parent


def get_default_config_path() -> Path:
    """既定の `overlay_config.json` パスを返す。"""
    if is_frozen():
        return get_app_dir() / "overlay_config.json"
    return Path(__file__).resolve().parent / "overlay_config.json"


def get_default_presets_dir() -> Path:
    """既定の `presets/` ディレクトリパスを返す。"""
    return get_app_dir() / "presets"


def ensure_bundled_presets_copied(target_dir: Path | None = None) -> Path:
    """EXE に同梱されたプリセットを、未配置の場合のみ外部 `presets/` へコピーする。

    すでに同名のファイルが存在する場合はユーザー編集を保護するため上書きしない。
    """
    dest = Path(target_dir) if target_dir is not None else get_default_presets_dir()
    bundled = get_bundle_dir() / "presets"

    if not bundled.exists():
        return dest

    try:
        if bundled.resolve() == dest.resolve():
            return dest
    except OSError:
        pass

    dest.mkdir(parents=True, exist_ok=True)
    for src_file in sorted(bundled.glob("*.json")):
        dst_file = dest / src_file.name
        if not dst_file.exists():
            shutil.copy2(src_file, dst_file)
    return dest
