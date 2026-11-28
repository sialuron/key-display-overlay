"""PSO2:NGS 格ゲー風キーディスプレイ（透過オーバーレイ）エントリーポイント。"""

from __future__ import annotations

import argparse
from pathlib import Path
import signal
import sys

from .config import DEFAULT_CONFIG_PATH, OverlayConfig
from .logger import JsonlInputLogger
from .providers import DemoInputProvider, InputManager, WindowsRawInputProvider


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="PSO2:NGS 向け 格ゲー風キーディスプレイ（最前面・透過・クリック透過）"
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


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        from PySide6.QtWidgets import QApplication
    except ImportError as exc:
        print(
            "PySide6 がインストールされていません。以下を実行してください:\n"
            "  pip install -r requirements.txt",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc

    from .ui.overlay_window import KeyOverlayWindow

    config = OverlayConfig.load(args.config)
    if args.edit:
        config.click_through = False

    event_logger: JsonlInputLogger | None = None
    if args.log_jsonl is not None:
        event_logger = JsonlInputLogger(args.log_jsonl)
        event_logger.open()

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    signal.signal(signal.SIGINT, lambda *_args: app.quit())

    window = KeyOverlayWindow(
        config=config,
        config_path=args.config,
        event_logger=event_logger,
    )

    manager = InputManager()
    if args.demo or sys.platform != "win32":
        if not args.demo and sys.platform != "win32":
            print(
                "[Info] 非 Windows 環境のため、デモ入力モード (--demo) で起動します。",
                file=sys.stderr,
            )
        manager.register(DemoInputProvider(loop=True))
    else:
        manager.register(WindowsRawInputProvider(capture_keyboard=True, capture_mouse=True))
        # 将来ゲームパッド対応を有効にする場合は、ここにプロバイダを追加するだけ:
        # manager.register(XInputGamepadProvider(user_index=0))

    try:
        manager.start_all(window.enqueue_event)
        window.show()
        return app.exec()
    finally:
        manager.stop_all()
        if event_logger is not None:
            event_logger.close()


if __name__ == "__main__":
    raise SystemExit(main())
