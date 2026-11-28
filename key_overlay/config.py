"""オーバーレイ設定の読み書きとデフォルト値定義。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path


DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "overlay_config.json"


@dataclass
class OverlayConfig:
    """格ゲー風キーディスプレイの設定。"""

    # ウィンドウ配置・サイズ
    x: int = 40
    y: int = 160
    width: int = 340
    height: int = 560

    # 表示スタイル
    max_rows: int = 16
    newest_on_top: bool = True  # True: 新しい入力が上 / False: 新しい入力が下
    wasd_as_direction: bool = True  # True: WASD を 8 方向矢印として表示
    show_direction_only_changes: bool = True  # 方向キーだけの変化も新しい行に記録
    show_current_pressed_bar: bool = True  # 上部に「現在押下中」バーを表示
    show_frame_count: bool = True  # 左側に 60fps フレーム数を表示
    fps_base: int = 60
    merge_window_ms: int = 40  # 同時押しとして 1 行にまとめる許容時間 (ms)

    # 見た目・透過度
    font_family: str = "Segoe UI"
    font_size: int = 13
    row_height: int = 30
    opacity: float = 0.92  # バッジ・文字の全体不透明度 (0.2 〜 1.0)
    fade_old_rows: bool = True  # 古い行に向かって少し透明度を下げる
    panel_background_alpha: int = 0  # 0 = 完全透過, 1〜220 = 半透明バックパネル

    # 動作設定
    click_through: bool = True  # 起動時からクリック透過 ON
    ignore_codes: list[str] = field(default_factory=list)  # 非表示にしたいコード

    # キー表示名のカスタム別名（例: {"MOUSE_MB4": "PA1", "KEY_Q": "回避"}）
    key_aliases: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path | str | None = None) -> "OverlayConfig":
        """JSON ファイルから設定を読み込む。存在しない場合はデフォルトを返す。"""
        target = Path(path) if path else DEFAULT_CONFIG_PATH
        if not target.exists():
            return cls()
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls()

        valid_fields = cls.__dataclass_fields__
        filtered = {k: v for k, v in raw.items() if k in valid_fields}
        cfg = cls(**filtered)
        cfg.clamp()
        return cfg

    def save(self, path: Path | str | None = None) -> Path:
        """現在の設定を JSON ファイルに保存する。"""
        self.clamp()
        target = Path(path) if path else DEFAULT_CONFIG_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return target

    def clamp(self) -> None:
        """設定値が異常範囲にならないよう丸める。"""
        self.width = max(200, min(1200, int(self.width)))
        self.height = max(160, min(1400, int(self.height)))
        self.max_rows = max(4, min(40, int(self.max_rows)))
        self.fps_base = max(30, min(240, int(self.fps_base)))
        self.merge_window_ms = max(0, min(200, int(self.merge_window_ms)))
        self.font_size = max(9, min(28, int(self.font_size)))
        self.row_height = max(22, min(56, int(self.row_height)))
        self.opacity = max(0.2, min(1.0, float(self.opacity)))
        self.panel_background_alpha = max(0, min(220, int(self.panel_background_alpha)))

    def resolve_label(self, code: str, default_label: str) -> str:
        """カスタム別名が設定されていればそれを返す。"""
        return self.key_aliases.get(code, default_label)
