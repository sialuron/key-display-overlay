"""オーバーレイ設定の読み書きとデフォルト値定義。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import math
import os
from pathlib import Path


from .paths import get_default_config_path
from .themes import DEFAULT_THEME_ID, normalize_theme_id

DEFAULT_CONFIG_PATH = get_default_config_path()


FONT_SIZE_MIN = 9
FONT_SIZE_MAX = 28
SUPPORTED_FPS_OPTIONS = (30, 60, 120, 144, 160)
DURATION_DISPLAY_MODES = ("frames", "seconds", "milliseconds")
IDLE_CLEAR_OPTIONS = (0, 5, 10, 20, 30)
FOOTER_RESERVED_HEIGHT = 24
BIG_SCREEN_LOG_WIDTH = 420
BIG_SCREEN_LOG_WIDTH_MIN = 300
BIG_SCREEN_LOG_WIDTH_MAX = 640
BIG_SCREEN_LOG_LAYOUTS = ("vertical", "horizontal", "both")
DEFAULT_BIG_SCREEN_LOG_LAYOUT = "both"
BIG_SCREEN_PANEL_IDS = (
    "keyboard",
    "mouse",
    "gamepad",
    "timer",
    "info",
    "ocr_palette",
    "horizontal_log",
    "vertical_log",
)


def compute_row_height_for_font(font_size: int) -> int:
    """フォントサイズに見合った 1 行の高さ (px) を計算する。"""
    clamped_font = max(FONT_SIZE_MIN, min(FONT_SIZE_MAX, int(font_size)))
    return max(22, min(60, int(round(clamped_font * 1.65 + 9))))


def compute_max_rows_for_height(
    window_height: int,
    row_height: int,
    *,
    header_height: int = 28,
    show_footer: bool = True,
) -> int:
    """ウィンドウの縦幅と行の高さから表示・保持すべき最大ログ行数を計算する。"""
    # ロック時の上余白 (8) + ヘッダー/NOW バー (28) + 隙間 (6) + 下余白 (8) + フッター領域
    footer_h = FOOTER_RESERVED_HEIGHT if show_footer else 0
    reserved_h = 8 + header_height + 6 + 8 + footer_h
    available_h = max(0, int(window_height) - reserved_h)
    safe_row_h = max(18, int(row_height))
    return max(4, min(120, available_h // safe_row_h))


@dataclass
class OverlayConfig:
    """格ゲー風キーディスプレイの設定。"""

    # ウィンドウ配置・サイズ
    x: int = 40
    y: int = 160
    width: int = 400
    height: int = 560

    # 表示スタイル
    max_rows: int = 16
    newest_on_top: bool = True  # True: 新しい入力が上 / False: 新しい入力が下
    wasd_as_direction: bool = True  # True: WASD を 8 方向矢印として表示
    show_direction_only_changes: bool = True  # 方向キーだけの変化も新しい行に記録
    show_current_pressed_bar: bool = True  # 上部に「現在押下中」バーを表示
    show_frame_count: bool = True  # 左側に継続時間（フレーム数 / 秒 / ms）を表示
    fps_base: int = 60  # 30 / 60 / 120 / 144 / 160 等
    duration_display_mode: str = "frames"  # "frames" | "seconds" | "milliseconds"
    enable_animations: bool = True  # True: グラフィカル演出＆スライドアニメーション ON
    show_session_timer: bool = True  # True: 画面下部に起動時間（プレイ時間）を表示
    idle_auto_clear_seconds: int = 10  # 無操作時にログを一気に流してクリアする秒数 (0 = OFF)
    merge_window_ms: int = 40  # 同時押しとして 1 行にまとめる許容時間 (ms)

    # 配信者モード（指定 .exe がアクティブな間のみ入力を記録・表示）
    streamer_mode_enabled: bool = False
    streamer_target_exe: str = ""

    # 大画面モード（モニターサイズ化＋右側縦ログ／下部中央横ログ＋下部デバイス入力可視化）
    big_screen_mode: bool = False
    big_screen_log_width: int = BIG_SCREEN_LOG_WIDTH
    big_screen_log_layout: str = DEFAULT_BIG_SCREEN_LOG_LAYOUT  # "vertical" | "horizontal" | "both"
    big_screen_show_keyboard: bool = True
    big_screen_show_mouse: bool = True
    big_screen_show_gamepad: bool = True
    big_screen_show_timer: bool = True
    big_screen_timer_start_key: str = ""
    big_screen_timer_stop_key: str = ""
    big_screen_show_info: bool = True
    big_screen_info_text: str = ""
    ocr_auto_detect_enabled: bool = False
    big_screen_panel_positions: dict[str, list[float]] = field(default_factory=dict)
    big_screen_panel_sizes: dict[str, list[float]] = field(default_factory=dict)

    # プリセット（特定キー → アクションキーワードをログ右端に表示）
    active_preset: str = "pso2ngs_default"  # "" でプリセット OFF

    # 見た目・透過度
    theme: str = DEFAULT_THEME_ID  # black / white / blue / red / green / light_blue / pink / beige / brown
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
        if not isinstance(raw, dict):
            return cls()

        valid_fields = cls.__dataclass_fields__
        filtered = {k: v for k, v in raw.items() if k in valid_fields}
        try:
            cfg = cls(**filtered)
            cfg.clamp()
            return cfg
        except (TypeError, ValueError):
            return cls()

    def save(self, path: Path | str | None = None) -> Path:
        """現在の設定を JSON ファイルに安全（アトミック）に保存する。"""
        self.clamp()
        target = Path(path) if path else DEFAULT_CONFIG_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(asdict(self), ensure_ascii=False, indent=2) + "\n"
        tmp_path = target.with_suffix(target.suffix + ".tmp")
        tmp_path.write_text(payload, encoding="utf-8")
        os.replace(tmp_path, target)
        return target

    def clamp(self) -> None:
        """設定値が異常範囲にならないよう丸める。"""
        self.width = max(260, min(1600, int(self.width)))
        self.height = max(200, min(2160, int(self.height)))
        self.font_size = max(FONT_SIZE_MIN, min(FONT_SIZE_MAX, int(self.font_size)))
        self.row_height = max(22, min(60, int(self.row_height)))
        self.max_rows = max(4, min(120, int(self.max_rows)))
        self.fps_base = max(30, min(240, int(self.fps_base)))
        if self.duration_display_mode not in DURATION_DISPLAY_MODES:
            self.duration_display_mode = "frames"
        self.idle_auto_clear_seconds = max(0, min(300, int(self.idle_auto_clear_seconds)))
        self.merge_window_ms = max(0, min(200, int(self.merge_window_ms)))
        self.opacity = max(0.2, min(1.0, float(self.opacity)))
        self.panel_background_alpha = max(0, min(220, int(self.panel_background_alpha)))
        self.theme = normalize_theme_id(self.theme)
        self.streamer_mode_enabled = bool(self.streamer_mode_enabled)
        self.streamer_target_exe = str(self.streamer_target_exe or "").strip()
        self.big_screen_mode = bool(self.big_screen_mode)
        self.big_screen_log_width = max(
            BIG_SCREEN_LOG_WIDTH_MIN,
            min(BIG_SCREEN_LOG_WIDTH_MAX, int(self.big_screen_log_width)),
        )
        if self.big_screen_log_layout not in BIG_SCREEN_LOG_LAYOUTS:
            self.big_screen_log_layout = DEFAULT_BIG_SCREEN_LOG_LAYOUT
        self.big_screen_show_keyboard = bool(self.big_screen_show_keyboard)
        self.big_screen_show_mouse = bool(self.big_screen_show_mouse)
        self.big_screen_show_gamepad = bool(self.big_screen_show_gamepad)
        self.big_screen_show_timer = bool(self.big_screen_show_timer)
        self.big_screen_timer_start_key = str(self.big_screen_timer_start_key or "").strip()[:64]
        self.big_screen_timer_stop_key = str(self.big_screen_timer_stop_key or "").strip()[:64]
        self.big_screen_show_info = bool(self.big_screen_show_info)
        self.big_screen_info_text = str(self.big_screen_info_text or "").strip()[:120]
        self.ocr_auto_detect_enabled = bool(self.ocr_auto_detect_enabled)
        cleaned_positions: dict[str, list[float]] = {}
        if isinstance(self.big_screen_panel_positions, dict):
            for panel_id, coords in self.big_screen_panel_positions.items():
                if panel_id not in BIG_SCREEN_PANEL_IDS:
                    continue
                if not isinstance(coords, (list, tuple)) or len(coords) != 2:
                    continue
                try:
                    nx = float(coords[0])
                    ny = float(coords[1])
                except (TypeError, ValueError):
                    continue
                if not (math.isfinite(nx) and math.isfinite(ny)):
                    continue
                cleaned_positions[panel_id] = [
                    round(max(0.0, min(1.0, nx)), 6),
                    round(max(0.0, min(1.0, ny)), 6),
                ]
        self.big_screen_panel_positions = cleaned_positions

        cleaned_sizes: dict[str, list[float]] = {}
        if isinstance(self.big_screen_panel_sizes, dict):
            for panel_id, dims in self.big_screen_panel_sizes.items():
                if panel_id not in BIG_SCREEN_PANEL_IDS:
                    continue
                if not isinstance(dims, (list, tuple)) or len(dims) != 2:
                    continue
                try:
                    nw = float(dims[0])
                    nh = float(dims[1])
                except (TypeError, ValueError):
                    continue
                if not (math.isfinite(nw) and math.isfinite(nh)):
                    continue
                min_norm = 0.010 if panel_id == "ocr_palette" else 0.02
                cleaned_sizes[panel_id] = [
                    round(max(min_norm, min(1.0, nw)), 6),
                    round(max(min_norm, min(1.0, nh)), 6),
                ]
        self.big_screen_panel_sizes = cleaned_sizes

    def sync_metrics_to_layout(self) -> None:
        """現在のフォントサイズとウィンドウ縦幅に合わせて行高・最大行数を同期する。"""
        self.clamp()
        self.row_height = compute_row_height_for_font(self.font_size)
        self.max_rows = compute_max_rows_for_height(
            self.height,
            self.row_height,
            show_footer=self.show_session_timer,
        )

    def resolve_label(self, code: str, default_label: str) -> str:
        """カスタム別名が設定されていればそれを返す。"""
        return self.key_aliases.get(code, default_label)
