"""PSO2:NGS 格ゲー風キーディスプレイ（透過オーバーレイ）エントリーポイント。"""

from __future__ import annotations

import argparse
from pathlib import Path
import signal
import sys

from .config import DEFAULT_CONFIG_PATH, OverlayConfig
from .logger import JsonlInputLogger
from .providers import (
    DemoInputProvider,
    InputManager,
    WindowsPollingInputProvider,
    WindowsRawInputProvider,
    XInputGamepadProvider,
    is_running_as_admin,
)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="PSO2:NGS 向け 格ゲー風キーディスプレイ（最前面・透過・クリック透過）"
    )
    parser.add_argument(
        "--backend",
        choices=("raw", "poll"),
        default="raw",
        help=(
            "Windows の入力取得方式。"
            "raw = Raw Input API（ホイール対応・管理者権限ゲーム中は管理者実行が必要）、"
            "poll = GetAsyncKeyState 120Hz ポーリング（通常権限でも動作しやすい代替方式）"
        ),
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="実入力の代わりに PSO2:NGS 風のデモ操作を再生（UI確認・配置調整用）",
    )
    parser.add_argument(
        "--edit",
        action="store_true",
        help="起動直後から配置調整モード（クリック透過 OFF）で開く",
    )
    parser.add_argument(
        "--preset",
        type=str,
        default=None,
        help="使用するプリセット ID（例: pso2ngs_default、空文字 \"\" で OFF）",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help=f"設定 JSON ファイルのパス (既定: {DEFAULT_CONFIG_PATH})",
    )
    parser.add_argument(
        "--log-jsonl",
        type=Path,
        default=None,
        help="入力イベントを JSONL ファイルへ記録する（将来の戦闘解析連携用）",
    )
    return parser


def _safe_print(msg: str, *, err: bool = False) -> None:
    stream = sys.stderr if err else sys.stdout
    if stream is not None:
        print(msg, file=stream)


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError as exc:
        _safe_print(
            "PySide6 がインストールされていません。以下を実行してください:\n"
            "  pip install -r requirements.txt",
            err=True,
        )
        raise SystemExit(1) from exc

    from .paths import ensure_bundled_presets_copied
    from .ui.overlay_window import KeyOverlayWindow
    from .win32_window import SingleInstanceGuard

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    signal.signal(signal.SIGINT, lambda *_args: app.quit())

    instance_guard = SingleInstanceGuard()
    if not instance_guard.acquire():
        _safe_print("[Info] すでに別ウィンドウで起動しているため終了します。", err=True)
        QMessageBox.information(
            None,
            "NGS Key Display Overlay",
            "すでに本アプリが起動しています。\n\n"
            "画面右上の「🔒 ロック」ボタン、またはタスクトレイの「K」アイコンから操作してください。",
        )
        return 0

    try:
        ensure_bundled_presets_copied()

        config = OverlayConfig.load(args.config)
        if args.edit:
            config.click_through = False
        if args.preset is not None:
            config.active_preset = args.preset

        event_logger: JsonlInputLogger | None = None
        if args.log_jsonl is not None:
            event_logger = JsonlInputLogger(args.log_jsonl)
            event_logger.open()

        window = KeyOverlayWindow(
            config=config,
            config_path=args.config,
            event_logger=event_logger,
        )

        manager = InputManager()
        if args.demo or sys.platform != "win32":
            if not args.demo and sys.platform != "win32":
                _safe_print(
                    "[Info] 非 Windows 環境のため、デモ入力モード (--demo) で起動します。",
                    err=True,
                )
            else:
                _safe_print("[Info] デモ入力モード (--demo) で起動しました。")
            manager.register(DemoInputProvider(loop=True))
        elif args.backend == "poll":
            _safe_print("[Info] 入力バックエンド: GetAsyncKeyState ポーリング (120Hz) + XInput ゲームパッド")
            manager.register(WindowsPollingInputProvider(capture_keyboard=True, capture_mouse=True))
            manager.register(XInputGamepadProvider())
        else:
            admin = is_running_as_admin()
            _safe_print(
                f"[Info] 入力バックエンド: Windows Raw Input API + XInput (管理者権限: {'ON' if admin else 'OFF'})"
            )
            if not admin:
                _safe_print(
                    "[Hint] PSO2:NGS フォーカス中にキーが反応しない場合は、"
                    "PowerShell を「管理者として実行」して起動するか、`--backend poll` をお試しください。"
                )
            manager.register(WindowsRawInputProvider(capture_keyboard=True, capture_mouse=True))
            manager.register(XInputGamepadProvider())

        try:
            manager.start_all(window.enqueue_event)
            window.show()
            return app.exec()
        except Exception as exc:
            _safe_print(f"[Error] 起動に失敗しました: {exc}", err=True)
            QMessageBox.critical(
                None,
                "NGS Key Display Overlay - 起動エラー",
                f"入力監視の開始に失敗しました。\n\n詳細: {exc}",
            )
            return 1
        finally:
            manager.stop_all()
            if event_logger is not None:
                event_logger.close()
    finally:
        instance_guard.release()


if __name__ == "__main__":
    raise SystemExit(main())
