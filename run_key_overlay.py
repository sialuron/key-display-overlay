"""PSO2:NGS 格ゲー風キーディスプレイ起動ラッパー。

使い方:
    python run_key_overlay.py            # Windows で Raw Input 監視を開始
    python run_key_overlay.py --demo     # デモ操作で見た目・配置を確認
    python run_key_overlay.py --edit     # 最初から配置調整モードで起動
"""

from key_overlay.main import main

if __name__ == "__main__":
    raise SystemExit(main())
