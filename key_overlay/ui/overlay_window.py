"""PySide6 製の格ゲー風キーディスプレイ透過オーバーレイウィンドウ。

主な機能:
- 最前面・背景完全透過・クリック透過（Win32 拡張スタイル併用）
- 60fps QPainter カスタム描画（低負荷・高視認性バッジ）
- システムトレイ常駐メニューからの設定切替・配置調整モード（ドラッグ移動＆リサイズ）
"""

from __future__ import annotations

from datetime import datetime
import math
from pathlib import Path
import queue
import sys
import time
from typing import Callable

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QSystemTrayIcon, QWidget

from ..config import (
    FONT_SIZE_MAX,
    FONT_SIZE_MIN,
    FOOTER_RESERVED_HEIGHT,
    IDLE_CLEAR_OPTIONS,
    SUPPORTED_FPS_OPTIONS,
    OverlayConfig,
    compute_max_rows_for_height,
    compute_row_height_for_font,
)
from .. import __version__
from ..history import KeyHistoryEngine
from ..logger import JsonlInputLogger
from ..models import (
    DeviceType,
    HistoryEntry,
    InputAction,
    InputEvent,
    KeyBadge,
    KeyCategory,
    format_elapsed_hms,
)
from ..palette_ocr import PaletteOcrTracker
from ..presets import (
    ActionPreset,
    PresetManager,
    gamepad_code_to_token,
    resolve_weapon_index_for_number,
)
from ..themes import ThemePalette, get_theme, list_themes
from ..visualizer_state import (
    FloatingBarLayout,
    InputVisualizerState,
    SnapGuide,
    TimerHotkeyMatcher,
    WaitTimerState,
    compute_big_screen_edit_panel_rect,
    compute_big_screen_horizontal_log_rect,
    compute_big_screen_log_rect,
    compute_floating_bar_geometry,
    compute_floating_bar_layout,
    evaluate_info_ticker_frame,
    resolve_big_screen_panel_rects,
    resolve_ocr_palette_screen_rect,
    snap_panel_rect,
    snap_panel_resize,
)
from ..win32_window import (
    apply_floating_button_style,
    apply_overlay_window_style,
    extract_exe_basename,
    get_foreground_executable_path,
    is_target_exe_active,
    keep_window_stack_topmost,
)
from .input_visualizer import (
    compute_timer_button_rects,
    paint_info_ticker_card,
    paint_input_visualizer_dock,
    paint_ocr_palette_roi_card,
    paint_wait_timer_card,
)
from .key_capture import KeyCaptureDialog
from .preset_dialog import PresetEditorDialog
from .streamer_dialog import StreamerModeDialog
from .timer_dialog import TimerSettingsDialog

_RESIZE_HANDLE_SIZE = 18
_BANNER_HEIGHT = 28
_NOW_BAR_HEIGHT = 28
_LOCK_BTN_GAP = 6


def _create_tray_icon() -> QIcon:
    """外部画像ファイル不要でシステムトレイ用アイコンを動的生成する。"""
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    painter.setBrush(QColor("#0F172A"))
    painter.setPen(QPen(QColor("#38BDF8"), 2.0))
    painter.drawRoundedRect(2, 2, 28, 28, 6, 6)

    font = QFont("Segoe UI", 12, QFont.Weight.Bold)
    painter.setFont(font)
    painter.setPen(QColor("#F8FAFC"))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "K")
    painter.end()
    return QIcon(pixmap)


def _create_theme_swatch_icon(swatch_hex: str) -> QIcon:
    """テーマ選択メニュー用の小さなカラースウォッチアイコンを生成する。"""
    pixmap = QPixmap(14, 14)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(swatch_hex))
    painter.setPen(QPen(QColor("#94A3B8"), 1.2))
    painter.drawRoundedRect(1, 1, 12, 12, 3, 3)
    painter.end()
    return QIcon(pixmap)


class LockToggleOverlayButton(QWidget):
    """ロック中でも常時クリック可能な独立フローティング操作バー（大画面＋アプリ限定＋ロック＋最小化＋終了 / 最大化）。

    メインのオーバーレイ本体は `WS_EX_TRANSPARENT` でゲームへクリック貫通させつつ、
    右上に追従するこの小さなウィンドウだけはクリックを受け取れるようにする。
    すべてのボタンを透過なしの塗りつぶしカラーで描画し、通常／アプリ限定／最小化はテーマカラー、
    ロック／解除はオレンジ＆グリーン、終了は赤色で直感的に識別できるようにする。
    最小化時はツール本体を隠し、右上の「最大化」ボタンだけを残してワンタッチで復元できる。
    """

    def __init__(
        self,
        *,
        font_family: str,
        theme: ThemePalette,
        on_toggle: Callable[[], None],
        on_big_screen_mode: Callable[[], None],
        on_streamer_mode: Callable[[], None],
        on_toggle_minimize: Callable[[], None],
        on_quit: Callable[[], None],
        on_context_menu: Callable[[QPoint], None],
    ) -> None:
        super().__init__()
        self._font_family = font_family
        self._theme = theme
        self._on_toggle = on_toggle
        self._on_big_screen_mode = on_big_screen_mode
        self._on_streamer_mode = on_streamer_mode
        self._on_toggle_minimize = on_toggle_minimize
        self._on_quit = on_quit
        self._on_context_menu = on_context_menu
        self._locked = True
        self._big_screen = False
        self._streamer_enabled = False
        self._streamer_paused = False
        self._minimized = False
        self._hovered_part: str | None = None

        self._layout: FloatingBarLayout = compute_floating_bar_layout(big_screen=False)
        self._big_screen_rect = QRect()
        self._streamer_rect = QRect()
        self._lock_rect = QRect()
        self._minimize_rect = QRect()
        self._quit_rect = QRect()
        self._restore_rect = QRect()
        self._rebuild_button_rects()

        self.setWindowTitle("NGS Key Display Floating Controls")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAutoFillBackground(False)
        self.setMouseTracking(True)
        self.setFixedSize(self._layout.full_width, self._layout.height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._update_tooltip()

    def _rebuild_button_rects(self) -> None:
        layout = compute_floating_bar_layout(big_screen=self._big_screen)
        self._layout = layout
        h = layout.height
        gap = layout.inner_gap
        self._big_screen_rect = QRect(0, 0, layout.big_screen_w, h)
        streamer_x = layout.big_screen_w + gap
        self._streamer_rect = QRect(streamer_x, 0, layout.streamer_w, h)
        lock_x = streamer_x + layout.streamer_w + gap
        self._lock_rect = QRect(lock_x, 0, layout.lock_w, h)
        minimize_x = lock_x + layout.lock_w + gap
        self._minimize_rect = QRect(minimize_x, 0, layout.minimize_w, h)
        quit_x = minimize_x + layout.minimize_w + gap
        self._quit_rect = QRect(quit_x, 0, layout.quit_w, h)
        self._restore_rect = QRect(0, 0, layout.restore_w, h)

    def _update_tooltip(self) -> None:
        if self._minimized:
            self.setToolTip("最大化ボタン: クリックですべての項目を元の画面へ戻す（右クリックでメニュー）")
        else:
            self.setToolTip(
                "大画面ボタン: モニターサイズ化（右ログ固定＋下部デバイス可視化）切替\n"
                "アプリ限定ボタン: 指定したアプリ（.exe）操作中だけ記録する設定\n"
                "ロックボタン: ロック / 解除切替（右クリックで詳細メニュー）\n"
                "縮小化ボタン（—）: すべての項目を閉じて最小化（再クリックで最大化）\n"
                "終了ボタン: 現在の設定を保存してアプリを終了"
            )

    def set_bar_geometry(self, x: int, y: int, width: int, height: int) -> None:
        """サイズと位置を 1 ステップで同期更新し、最小化⇔最大化・通常⇔大画面切替時のズレを防ぐ。"""
        size_changed = self.width() != width or self.height() != height
        if self.minimumWidth() != width or self.maximumWidth() != width or self.minimumHeight() != height or self.maximumHeight() != height:
            self.setMinimumSize(width, height)
            self.setMaximumSize(width, height)
        if self.x() != x or self.y() != y or size_changed:
            self.setGeometry(x, y, width, height)
        if size_changed:
            self.update()

    def set_state(
        self,
        *,
        locked: bool,
        big_screen: bool,
        streamer_enabled: bool,
        streamer_paused: bool,
        minimized: bool = False,
        theme: ThemePalette | None = None,
    ) -> None:
        next_theme = theme if theme is not None else self._theme
        big_screen = bool(big_screen)
        minimized = bool(minimized)
        big_screen_changed = self._big_screen != big_screen
        minimized_changed = self._minimized != minimized
        changed = (
            self._locked != locked
            or big_screen_changed
            or self._streamer_enabled != streamer_enabled
            or self._streamer_paused != streamer_paused
            or minimized_changed
            or self._theme.theme_id != next_theme.theme_id
        )
        self._locked = locked
        self._big_screen = big_screen
        self._streamer_enabled = streamer_enabled
        self._streamer_paused = streamer_paused
        self._minimized = minimized
        self._theme = next_theme
        if big_screen_changed:
            self._rebuild_button_rects()
            self._hovered_part = None
        if minimized_changed:
            self._hovered_part = None
            self._update_tooltip()
        if changed:
            self.update()

    def set_locked(self, locked: bool) -> None:
        if self._locked != locked:
            self._locked = locked
            self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        apply_floating_button_style(int(self.winId()))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()
        part: str | None = None
        if self._minimized:
            if self._restore_rect.contains(pos):
                part = "restore"
        elif self._big_screen_rect.contains(pos):
            part = "big_screen"
        elif self._streamer_rect.contains(pos):
            part = "streamer"
        elif self._lock_rect.contains(pos):
            part = "lock"
        elif self._minimize_rect.contains(pos):
            part = "minimize"
        elif self._quit_rect.contains(pos):
            part = "quit"
        if part != self._hovered_part:
            self._hovered_part = part
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        if self._hovered_part is not None:
            self._hovered_part = None
            self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()
        if event.button() == Qt.MouseButton.LeftButton:
            if self._minimized:
                if self._restore_rect.contains(pos):
                    self._on_toggle_minimize()
            elif self._big_screen_rect.contains(pos):
                self._on_big_screen_mode()
            elif self._streamer_rect.contains(pos):
                self._on_streamer_mode()
            elif self._lock_rect.contains(pos):
                self._on_toggle()
            elif self._minimize_rect.contains(pos):
                self._on_toggle_minimize()
            elif self._quit_rect.contains(pos):
                self._on_quit()
        elif event.button() == Qt.MouseButton.RightButton:
            self._on_context_menu(event.globalPosition().toPoint())

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.save()
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(self.rect(), Qt.GlobalColor.transparent)
        painter.restore()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        layout = self._layout
        font = QFont(self._font_family, layout.font_pt, QFont.Weight.Bold)
        painter.setFont(font)
        radius = layout.corner_radius
        border_w = layout.border_width
        inset = 1

        def _opaque(color_val: str | QColor) -> QColor:
            c = QColor(color_val)
            c.setAlpha(255)
            return c

        theme = self._theme
        theme_idle_bg = _opaque(theme.surface_bg)
        theme_idle_border = _opaque(theme.accent)
        theme_idle_fg = _opaque(theme.text_primary)
        theme_active_bg = _opaque(theme.accent_strong)
        theme_active_hover_bg = _opaque(
            theme_active_bg.darker(110) if theme.is_light else theme_active_bg.lighter(115)
        )
        theme_active_border = _opaque(theme.accent_soft)
        theme_active_fg = _opaque(theme.text_on_accent)

        # 最小化中: 右上の「最大化」ボタンのみ表示（テーマカラー完全不透過塗りつぶし）
        if self._minimized:
            r_rect = QRectF(self._restore_rect.adjusted(inset, inset, -inset, -inset))
            r_path = QPainterPath()
            r_path.addRoundedRect(r_rect, radius, radius)
            r_hover = self._hovered_part == "restore"
            if r_hover:
                r_bg = theme_active_hover_bg
                r_border = theme_active_border
                r_fg = theme_active_fg
            else:
                r_bg = theme_idle_bg
                r_border = theme_idle_border
                r_fg = theme_idle_fg

            painter.fillPath(r_path, r_bg)
            painter.setPen(QPen(r_border, border_w))
            painter.drawPath(r_path)

            # 最大化アイコン（□）と「最大化」ラベルをまとめて中央揃え描画
            icon_size = max(8.5, layout.height * 0.28)
            icon_gap = max(4.0, layout.height * 0.14)
            text_w = float(QFontMetrics(font).horizontalAdvance("最大化"))
            group_w = icon_size + icon_gap + text_w
            icon_x = max(r_rect.left() + 6.0, r_rect.center().x() - group_w * 0.5)
            icon_y = r_rect.center().y() - icon_size * 0.5
            icon_pen_w = max(1.5, layout.height * 0.048)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(r_fg, icon_pen_w))
            painter.drawRoundedRect(QRectF(icon_x, icon_y, icon_size, icon_size), 1.8, 1.8)
            header_line_y = int(round(icon_y + max(2.0, icon_size * 0.24)))
            painter.drawLine(
                QPoint(int(round(icon_x)), header_line_y),
                QPoint(int(round(icon_x + icon_size)), header_line_y),
            )

            painter.setPen(r_fg)
            painter.drawText(
                QRectF(
                    icon_x + icon_size + icon_gap,
                    r_rect.top(),
                    max(10.0, r_rect.right() - (icon_x + icon_size + icon_gap) - 4.0),
                    r_rect.height(),
                ),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                "最大化",
            )
            painter.end()
            return

        # 1. 左端: 大画面モード切替ボタン（テーマカラー完全不透過塗りつぶし）
        b_rect = QRectF(self._big_screen_rect.adjusted(inset, inset, -inset, -inset))
        b_path = QPainterPath()
        b_path.addRoundedRect(b_rect, radius, radius)
        b_hover = self._hovered_part == "big_screen"
        if self._big_screen:
            b_bg = theme_active_hover_bg if b_hover else theme_active_bg
            b_border = theme_active_border
            b_fg = theme_active_fg
            b_label = "↩ 通常"
        else:
            if b_hover:
                b_bg = theme_active_bg
                b_border = theme_active_border
                b_fg = theme_active_fg
            else:
                b_bg = theme_idle_bg
                b_border = theme_idle_border
                b_fg = theme_idle_fg
            b_label = "🖥 大画面"

        painter.fillPath(b_path, b_bg)
        painter.setPen(QPen(b_border, border_w))
        painter.drawPath(b_path)
        painter.setPen(b_fg)
        painter.drawText(b_rect, Qt.AlignmentFlag.AlignCenter, b_label)

        # 2. 中央左: アプリ限定表示ボタン（OFF時はテーマカラー・ON時は緑／待機時はアンバー、すべて完全不透過）
        s_rect = QRectF(self._streamer_rect.adjusted(inset, inset, -inset, -inset))
        s_path = QPainterPath()
        s_path.addRoundedRect(s_rect, radius, radius)
        s_hover = self._hovered_part == "streamer"
        if self._streamer_enabled:
            if self._streamer_paused:
                s_bg = QColor("#F59E0B") if s_hover else QColor("#D97706")
                s_border = QColor("#FEF3C7") if s_hover else QColor("#FDE68A")
                s_fg = QColor("#FFFFFF")
                s_label = "⏸ 待機中"
            else:
                s_bg = QColor("#10B981") if s_hover else QColor("#059669")
                s_border = QColor("#D1FAE5") if s_hover else QColor("#6EE7B7")
                s_fg = QColor("#FFFFFF")
                s_label = "● 限定ON"
        else:
            if s_hover:
                s_bg = theme_active_bg
                s_border = theme_active_border
                s_fg = theme_active_fg
            else:
                s_bg = theme_idle_bg
                s_border = theme_idle_border
                s_fg = theme_idle_fg
            s_label = "🎯 アプリ限定"

        painter.fillPath(s_path, s_bg)
        painter.setPen(QPen(s_border, border_w))
        painter.drawPath(s_path)
        painter.setPen(s_fg)
        painter.drawText(s_rect, Qt.AlignmentFlag.AlignCenter, s_label)

        # 3. 中央: ロック / 解除切替ボタン（目立つオレンジ／完了グリーン塗りつぶしを維持）
        l_rect = QRectF(self._lock_rect.adjusted(inset, inset, -inset, -inset))
        l_path = QPainterPath()
        l_path.addRoundedRect(l_rect, radius, radius)
        l_hover = self._hovered_part == "lock"

        if self._locked:
            bg = QColor("#F97316") if l_hover else QColor("#EA580C")
            border = QColor("#FFEDD5") if l_hover else QColor("#FDBA74")
            text_color = QColor("#FFFFFF")
            label = "🔓 解除" if l_hover else "🔒 ロック"
        else:
            bg = QColor("#22C55E") if l_hover else QColor("#16A34A")
            border = QColor("#DCFCE7") if l_hover else QColor("#86EFAC")
            text_color = QColor("#FFFFFF")
            label = "🔒 完了"

        painter.fillPath(l_path, bg)
        painter.setPen(QPen(border, border_w))
        painter.drawPath(l_path)
        painter.setPen(text_color)
        painter.drawText(l_rect, Qt.AlignmentFlag.AlignCenter, label)

        # 4. 右寄り: 最小化ボタン（テーマカラー完全不透過塗りつぶし）
        m_rect = QRectF(self._minimize_rect.adjusted(inset, inset, -inset, -inset))
        m_path = QPainterPath()
        m_path.addRoundedRect(m_rect, radius, radius)
        m_hover = self._hovered_part == "minimize"
        if m_hover:
            m_bg = theme_active_bg
            m_border = theme_active_border
            m_fg = theme_active_fg
        else:
            m_bg = theme_idle_bg
            m_border = theme_idle_border
            m_fg = theme_idle_fg

        painter.fillPath(m_path, m_bg)
        painter.setPen(QPen(m_border, border_w))
        painter.drawPath(m_path)

        bar_w = max(10.0, layout.minimize_w * 0.36)
        bar_x = m_rect.center().x() - bar_w * 0.5
        bar_y = m_rect.center().y() + max(2.0, layout.height * 0.08)
        bar_pen_w = max(2.0, layout.height * 0.07)
        painter.setPen(QPen(m_fg, bar_pen_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(
            QPoint(int(round(bar_x)), int(round(bar_y))),
            QPoint(int(round(bar_x + bar_w)), int(round(bar_y))),
        )

        # 5. 一番右上: 終了ボタン（従来の終了ボタンと同じ赤系・完全不透過塗りつぶし）
        q_rect = QRectF(self._quit_rect.adjusted(inset, inset, -inset, -inset))
        q_path = QPainterPath()
        q_path.addRoundedRect(q_rect, radius, radius)
        q_hover = self._hovered_part == "quit"
        q_bg = QColor("#DC2626") if q_hover else QColor("#991B1B")
        q_border = QColor("#FCA5A5") if q_hover else QColor("#F87171")
        q_fg = QColor("#FFFFFF")

        painter.fillPath(q_path, q_bg)
        painter.setPen(QPen(q_border, border_w))
        painter.drawPath(q_path)
        painter.setPen(q_fg)
        painter.drawText(q_rect, Qt.AlignmentFlag.AlignCenter, "✕ 終了")
        painter.end()


class WaitTimerFloatingControls(QWidget):
    """ロック中でもゲームからフォーカスを奪わずクリックを受け取る待機タイマー当たり判定レイヤー。

    ボタン自体の描画はメインの `KeyOverlayWindow` 側でカード本体と同一サーフェスに一括描画し、
    この独立ウィンドウは `alpha=1`（視覚的に完全不可視・Win32 ヒット判定のみ有効）として重ねることで、
    Z オーダー切替や 2 ウィンドウ同期ずれによるボタンのちらつきを完全に防ぐ。
    """

    def __init__(
        self,
        *,
        on_start: Callable[[], None],
        on_stop: Callable[[], None],
        on_hover_changed: Callable[[str | None], None],
        on_context_menu: Callable[[QPoint], None],
    ) -> None:
        super().__init__()
        self._on_start = on_start
        self._on_stop = on_stop
        self._on_hover_changed = on_hover_changed
        self._on_context_menu = on_context_menu
        self._start_rect = QRect(0, 0, 80, 22)
        self._stop_rect = QRect(84, 0, 56, 22)
        self._hovered_btn: str | None = None

        self.setWindowTitle("NGS Key Display Timer Controls")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)

    @property
    def hovered_btn(self) -> str | None:
        return self._hovered_btn

    def set_layout(
        self,
        *,
        global_rect: QRect,
        start_rect: QRect,
        stop_rect: QRect,
    ) -> None:
        geom_changed = self.geometry() != global_rect
        rects_changed = self._start_rect != start_rect or self._stop_rect != stop_rect
        self._start_rect = QRect(start_rect)
        self._stop_rect = QRect(stop_rect)
        if geom_changed:
            self.setGeometry(global_rect)
        if geom_changed or rects_changed:
            self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        apply_floating_button_style(int(self.winId()))

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        if self._hovered_btn is not None:
            self._hovered_btn = None
            self._on_hover_changed(None)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()
        hovered: str | None = None
        if self._start_rect.contains(pos):
            hovered = "timer_start"
        elif self._stop_rect.contains(pos):
            hovered = "timer_stop"
        if hovered != self._hovered_btn:
            self._hovered_btn = hovered
            self.setCursor(
                Qt.CursorShape.PointingHandCursor
                if hovered is not None
                else Qt.CursorShape.ArrowCursor
            )
            self._on_hover_changed(hovered)

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        if self._hovered_btn is not None:
            self._hovered_btn = None
            self._on_hover_changed(None)
        self.unsetCursor()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()
        if event.button() == Qt.MouseButton.LeftButton:
            if self._start_rect.contains(pos):
                self._on_start()
            elif self._stop_rect.contains(pos):
                self._on_stop()
        elif event.button() == Qt.MouseButton.RightButton:
            self._on_context_menu(event.globalPosition().toPoint())

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.save()
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(self.rect(), Qt.GlobalColor.transparent)
        painter.restore()
        painter.setPen(Qt.PenStyle.NoPen)
        # alpha=1 (0.4% 不透明) は目視で完全に透明だが Win32 レイヤードウィンドウのクリック判定を有効にする
        painter.setBrush(QColor(0, 0, 0, 1))
        painter.drawRect(self._start_rect)
        painter.drawRect(self._stop_rect)
        painter.end()


class KeyOverlayWindow(QWidget):
    """最前面・背景透過・クリック透過で格ゲー風キー履歴を描画するウィンドウ。"""

    def __init__(
        self,
        config: OverlayConfig,
        config_path: Path | None = None,
        event_logger: JsonlInputLogger | None = None,
        presets_dir: Path | None = None,
    ) -> None:
        super().__init__()
        self.config = config
        self.config_path = config_path
        self.event_logger = event_logger
        self.config.sync_metrics_to_layout()
        self._theme: ThemePalette = get_theme(self.config.theme)
        self.engine = KeyHistoryEngine(config)
        self.visualizer_state = InputVisualizerState()
        self.wait_timer = WaitTimerState()
        self.timer_hotkeys = TimerHotkeyMatcher(
            start_key=self.config.big_screen_timer_start_key,
            stop_key=self.config.big_screen_timer_stop_key,
        )
        self.preset_manager = PresetManager(presets_dir)
        self._active_preset: ActionPreset | None = self.preset_manager.get(
            self.config.active_preset
        )
        self._sync_preset_to_engine()
        self._event_queue: queue.Queue[InputEvent] = queue.Queue(maxsize=4096)

        self._click_through = config.click_through
        self._minimized = False
        self._applying_big_screen = False
        self._dragging = False
        self._resizing = False
        self._drag_offset = QPoint()
        self._resize_start_pos = QPoint()
        self._resize_start_size = (config.width, config.height)
        self._topmost_tick = 0
        self._streamer_check_tick = 0
        self._streamer_target_active = True
        self._session_started_at = time.monotonic()
        self._last_input_at = self._session_started_at
        self._idle_flush_started_at: float | None = None
        self._last_timer_second = -1
        self._last_wait_timer_tenth = -1
        self._last_info_signature: tuple[str, str, int] = ("", "", -1)
        self.palette_ocr = PaletteOcrTracker(digit_confirm_frames=2)
        self._last_ocr_poll_at: float = 0.0
        self._font_minus_rect = QRect()
        self._font_plus_rect = QRect()
        self._quit_btn_rect = QRect()
        self._preset_select_rect = QRect()
        self._preset_edit_rect = QRect()
        self._theme_select_rect = QRect()
        self._ocr_toggle_rect = QRect()
        self._log_layout_vertical_rect = QRect()
        self._log_layout_horizontal_rect = QRect()
        self._log_layout_both_rect = QRect()
        self._log_layout_reset_rect = QRect()
        self._timer_start_rect = QRect()
        self._timer_stop_rect = QRect()
        self._timer_edit_rect = QRect()
        self._info_edit_rect = QRect()
        self._editing_timer_settings = False
        self._active_capture_dialog: KeyCaptureDialog | None = None
        self._big_panel_rects: dict[str, tuple[int, int, int, int]] = {}
        self._dragging_panel_id: str | None = None
        self._panel_drag_offset = QPoint()
        self._panel_drag_size = (0, 0)
        self._resizing_panel_id: str | None = None
        self._panel_resize_edges: str = ""
        self._panel_resize_start_pos = QPoint()
        self._panel_resize_start_rect: tuple[int, int, int, int] = (0, 0, 0, 0)
        self._hovered_panel_id: str | None = None
        self._active_snap_guides: list[SnapGuide] = []
        self._viz_toggle_rects: dict[str, QRect] = {}
        self._ocr_guide_rect = QRect()
        self._big_dev_actions: dict[str, QAction] = {}
        self._big_log_layout_actions: dict[str, QAction] = {}
        self._theme_actions: dict[str, QAction] = {}
        self._hovered_btn: str | None = None

        self._rebuild_font_cache()
        self._setup_window()
        self._setup_tray()
        self._lock_button = LockToggleOverlayButton(
            font_family=self.config.font_family,
            theme=self._theme,
            on_toggle=self._on_lock_button_clicked,
            on_big_screen_mode=self._on_big_screen_button_clicked,
            on_streamer_mode=self._on_open_streamer_mode_dialog,
            on_toggle_minimize=self._on_minimize_button_clicked,
            on_quit=self._on_quit,
            on_context_menu=self._on_lock_button_context_menu,
        )
        self._timer_controls = WaitTimerFloatingControls(
            on_start=self._on_timer_start_or_restart,
            on_stop=self._on_timer_stop,
            on_hover_changed=self._on_timer_hover_changed,
            on_context_menu=self._on_lock_button_context_menu,
        )
        self._refresh_streamer_target_state(force=True)
        self._sync_floating_controls_state()
        self._setup_timers()

    def _rebuild_font_cache(self) -> None:
        """paintEvent での毎フレーム生成を避けるためフォントとメトリクスをキャッシュする。"""
        fam = self.config.font_family
        fs = self.config.font_size
        self._font_banner = QFont(fam, 9, QFont.Weight.Bold)
        self._font_small_bold = QFont(fam, 8, QFont.Weight.Bold)
        self._font_frame = QFont("Consolas", max(8, fs - 2), QFont.Weight.Bold)
        self._fm_frame = QFontMetrics(self._font_frame)
        self._font_dir = QFont(fam, fs, QFont.Weight.Bold)
        self._font_kw = QFont(fam, max(9, fs - 1), QFont.Weight.DemiBold)
        self._fm_kw = QFontMetrics(self._font_kw)
        self._font_badge = QFont(fam, max(9, fs - 1), QFont.Weight.Bold)
        self._font_now_badge = QFont(fam, max(9, min(13, fs - 2)), QFont.Weight.Bold)
        self._font_timer = QFont("Consolas", 8, QFont.Weight.Bold)
        self._fm_timer = QFontMetrics(self._font_timer)

    def _save_config_safely(self) -> None:
        """設定保存時の I/O エラーでアプリが落ちないよう安全に保存する。"""
        try:
            self.config.save(self.config_path)
        except OSError:
            pass

    def _get_target_screen_geometry(self) -> QRect:
        """現在のオーバーレイが属するモニターの全画面矩形を返す。"""
        center = QPoint(
            self.config.x + self.config.width // 2,
            self.config.y + self.config.height // 2,
        )
        if self.isVisible() and not self.config.big_screen_mode:
            center = self.geometry().center()
        screen = QGuiApplication.screenAt(center) or self.screen() or QGuiApplication.primaryScreen()
        if screen is not None:
            return screen.geometry()
        return QRect(0, 0, 1920, 1080)

    def _clamp_geometry_to_screens(self) -> None:
        """マルチモニター構成変更などでウィンドウが画面外へ消えていた場合、表示領域内へ戻す。"""
        screens = QGuiApplication.screens()
        if not screens:
            return
        win_rect = QRect(self.config.x, self.config.y, self.config.width, self.config.height)
        for screen in screens:
            avail = screen.availableGeometry()
            inter = win_rect.intersected(avail)
            if inter.width() >= 60 and inter.height() >= 60:
                return

        primary = QGuiApplication.primaryScreen() or screens[0]
        avail = primary.availableGeometry()
        new_x = max(avail.left() + 20, min(self.config.x, avail.right() - min(self.config.width, avail.width())))
        new_y = max(avail.top() + 20, min(self.config.y, avail.bottom() - min(self.config.height, avail.height())))
        self.config.x = new_x
        self.config.y = new_y
        self.move(new_x, new_y)

    def enqueue_event(self, event: InputEvent) -> None:
        """バックグラウンドの InputProvider スレッドから安全にイベントを受け取る。"""
        try:
            self._event_queue.put_nowait(event)
        except queue.Full:
            pass

    def _setup_window(self) -> None:
        self.setWindowTitle("NGS Key Display Overlay")
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        # Windows では Win32 API (WS_EX_TRANSPARENT / WS_EX_NOACTIVATE) で動的に切り替える。
        # Qt 側に WindowTransparentForInput を付けると、ロック解除後も Qt 内部の WM_NCHITTEST が
        # HTTRANSPARENT を返し続けてドラッグ・クリックできなくなるため非 Windows のみ使用する。
        if sys.platform != "win32" and self._click_through:
            flags |= Qt.WindowType.WindowTransparentForInput
            flags |= Qt.WindowType.WindowDoesNotAcceptFocus
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAutoFillBackground(False)
        self.setMouseTracking(True)
        self.setMinimumSize(324, 200)
        self._applying_big_screen = True
        try:
            self.setGeometry(self.config.x, self.config.y, self.config.width, self.config.height)
            self._clamp_geometry_to_screens()
            if self.config.big_screen_mode:
                self.setGeometry(self._get_target_screen_geometry())
        finally:
            self._applying_big_screen = False

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._apply_click_through_style()
        QTimer.singleShot(0, self._apply_click_through_style)
        self._sync_layout_metrics()
        self._sync_lock_button(show=True)

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)
        self._sync_lock_button()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if not self.config.big_screen_mode and not self._applying_big_screen:
            self.config.width = self.width()
            self.config.height = self.height()
        self._sync_layout_metrics()
        self._sync_lock_button()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        if not self._minimized:
            self._lock_button.hide()
        self._timer_controls.hide()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._lock_button.close()
        self._timer_controls.close()
        super().closeEvent(event)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isVisible() and not self._minimized:
            # 編集画面中のクリック等でメインウィンドウが前面化しても、右上フローティングバー（縮小化ボタン等）を常に手前に保つ
            self._refresh_topmost_z_order()
            QTimer.singleShot(0, self._refresh_topmost_z_order)

    def _sync_layout_metrics(self) -> None:
        """現在のフォントサイズとウィンドウ縦幅に合わせて行高と最大ログ行数を自動調整する。"""
        self.config.row_height = compute_row_height_for_font(self.config.font_size)
        self.config.max_rows = compute_max_rows_for_height(
            self.height(),
            self.config.row_height,
            show_footer=self.config.show_session_timer,
        )
        self.engine.sync_max_rows()

    def _change_font_size(self, delta: int) -> None:
        new_size = max(FONT_SIZE_MIN, min(FONT_SIZE_MAX, self.config.font_size + delta))
        if new_size == self.config.font_size:
            return
        self.config.font_size = new_size
        self._rebuild_font_cache()
        self._sync_layout_metrics()
        self._save_config_safely()
        self.update()

    def _is_streamer_recording_paused(self) -> bool:
        """配信者モード有効かつ対象アプリ以外がアクティブ（記録一時停止中）かを返す。"""
        return bool(
            self.config.streamer_mode_enabled
            and self.config.streamer_target_exe
            and not self._streamer_target_active
        )

    def _refresh_streamer_target_state(self, *, force: bool = False) -> bool:
        """配信者モードの対象 .exe が最前面かどうかを更新し、状態変化があれば True を返す。"""
        if not self.config.streamer_mode_enabled or not self.config.streamer_target_exe:
            changed = not self._streamer_target_active
            self._streamer_target_active = True
            return changed

        if sys.platform != "win32":
            # 非 Windows のデモ環境ではテスト確認のためアクティブ扱い
            changed = not self._streamer_target_active
            self._streamer_target_active = True
            return changed

        fg_path = get_foreground_executable_path()
        now_active = is_target_exe_active(fg_path, self.config.streamer_target_exe)
        changed = (now_active != self._streamer_target_active) or force
        if self._streamer_target_active and not now_active:
            # 対象アプリから離れた瞬間に押しっぱなし状態を解放してキー張り付きを防ぐ
            self.engine.release_all(time.monotonic())
            self.visualizer_state.release_all()
            self.timer_hotkeys.release_all()
        self._streamer_target_active = now_active
        return changed

    def _sync_floating_controls_state(self) -> None:
        self._lock_button.set_state(
            locked=self._click_through,
            big_screen=self.config.big_screen_mode,
            streamer_enabled=bool(
                self.config.streamer_mode_enabled and self.config.streamer_target_exe
            ),
            streamer_paused=self._is_streamer_recording_paused(),
            minimized=self._minimized,
            theme=self._theme,
        )

    def _resolve_current_big_screen_panel_rects(self) -> dict[str, tuple[int, int, int, int]]:
        if not self.config.big_screen_mode:
            return {}
        return resolve_big_screen_panel_rects(
            self.width(),
            self.height(),
            preferred_log_width=self.config.big_screen_log_width,
            log_layout=self.config.big_screen_log_layout,
            show_keyboard=self.config.big_screen_show_keyboard,
            show_mouse=self.config.big_screen_show_mouse,
            show_gamepad=self.config.big_screen_show_gamepad,
            show_timer=self.config.big_screen_show_timer,
            show_info=self.config.big_screen_show_info,
            edit_mode=(not self._click_through),
            custom_positions=self.config.big_screen_panel_positions,
            custom_sizes=self.config.big_screen_panel_sizes,
        )

    def _refresh_topmost_z_order(self) -> None:
        """フローティング操作ウィンドウを常にメインオーバーレイより手前に保ったまま最前面維持する。"""
        front_hwnds: list[int] = []
        lock_btn = getattr(self, "_lock_button", None)
        if lock_btn is not None and lock_btn.isVisible():
            front_hwnds.append(int(lock_btn.winId()))
        timer_ctrl = getattr(self, "_timer_controls", None)
        if timer_ctrl is not None and timer_ctrl.isVisible():
            front_hwnds.append(int(timer_ctrl.winId()))
        # ロック中・編集中を問わず、メインウィンドウが表示中ならフローティングバーを確実に手前へ配置する
        back_hwnd = (
            int(self.winId())
            if self.isVisible() and not self._minimized
            else None
        )
        if not keep_window_stack_topmost(front_hwnds, back_hwnd):
            if lock_btn is not None and lock_btn.isVisible():
                lock_btn.raise_()
            if timer_ctrl is not None and timer_ctrl.isVisible():
                timer_ctrl.raise_()

    def _sync_timer_controls(self, *, show: bool = False) -> None:
        """大画面ロック中に待機タイマーの当たり判定レイヤーをカード下部へ同期配置する。"""
        panel_rects = self._resolve_current_big_screen_panel_rects()
        timer_tuple = panel_rects.get("timer")
        should_show = bool(
            not self._minimized
            and self._click_through
            and self.config.big_screen_mode
            and self.config.big_screen_show_timer
            and (show or self.isVisible())
            and timer_tuple is not None
        )
        if not should_show or timer_tuple is None:
            if self._timer_controls.isVisible():
                self._timer_controls.hide()
            return

        tx, ty, tw, th = timer_tuple
        start_rect, stop_rect = compute_timer_button_rects(QRect(tx, ty, tw, th))
        union = start_rect.united(stop_rect)
        local_start = start_rect.translated(-union.x(), -union.y())
        local_stop = stop_rect.translated(-union.x(), -union.y())
        global_rect = QRect(
            self.x() + union.x(),
            self.y() + union.y(),
            union.width(),
            union.height(),
        )
        self._timer_controls.set_layout(
            global_rect=global_rect,
            start_rect=local_start,
            stop_rect=local_stop,
        )
        if not self._timer_controls.isVisible():
            self._timer_controls.show()
            self._refresh_topmost_z_order()

    def _on_timer_hover_changed(self, _hovered: str | None) -> None:
        self.update()

    def _on_timer_start_or_restart(self) -> None:
        now = time.monotonic()
        self.wait_timer.start_or_restart(now)
        self._last_wait_timer_tenth = 0
        self.update()

    def _on_timer_stop(self) -> None:
        now = time.monotonic()
        self.wait_timer.stop(now)
        self._last_wait_timer_tenth = -1
        self.update()

    def _set_active_capture_dialog(self, dlg: KeyCaptureDialog | None) -> None:
        self._active_capture_dialog = dlg

    def _on_open_timer_settings_dialog(self) -> None:
        """待機タイマーのスタート／ストップ用ボタン設定ダイアログを開く。"""
        self._editing_timer_settings = True
        self.timer_hotkeys.release_all()
        try:
            dlg = TimerSettingsDialog(
                start_key=self.config.big_screen_timer_start_key,
                stop_key=self.config.big_screen_timer_stop_key,
                on_capture_dialog_changed=self._set_active_capture_dialog,
            )
            if dlg.exec():
                self.config.big_screen_timer_start_key = dlg.start_key
                self.config.big_screen_timer_stop_key = dlg.stop_key
                self.timer_hotkeys.set_bindings(
                    start_key=self.config.big_screen_timer_start_key,
                    stop_key=self.config.big_screen_timer_stop_key,
                )
                self._save_config_safely()
                self.update()
        finally:
            self._active_capture_dialog = None
            self._editing_timer_settings = False
            self.timer_hotkeys.release_all()

    def _on_edit_info_text(self) -> None:
        """情報パネルの自由記入欄を編集するダイアログを開く。"""
        dlg = QInputDialog()
        dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        dlg.setWindowTitle("情報パネル 自由記入欄")
        dlg.setLabelText(
            "交互表示に追加する自由記入テキストを入力してください。\n"
            "（空欄にすると年月日と時分のみをフェード交互表示します）"
        )
        dlg.setTextValue(self.config.big_screen_info_text)
        dlg.resize(440, dlg.sizeHint().height())
        if dlg.exec():
            self.config.big_screen_info_text = dlg.textValue().strip()[:120]
            self._last_info_signature = ("", "", -1)
            self._save_config_safely()
            self.update()

    def _sync_lock_button(self, *, show: bool = False) -> None:
        self._sync_floating_controls_state()
        bar_layout = compute_floating_bar_layout(big_screen=self.config.big_screen_mode)
        btn_x, btn_y, btn_w, btn_h = compute_floating_bar_geometry(
            self.x(),
            self.y(),
            self.width(),
            minimized=self._minimized,
            full_width=bar_layout.full_width,
            minimized_width=bar_layout.restore_w,
            height=bar_layout.height,
            margin=8,
        )
        self._lock_button.set_bar_geometry(btn_x, btn_y, btn_w, btn_h)
        if show or self.isVisible() or self._minimized:
            if not self._lock_button.isVisible():
                self._lock_button.show()
        self._sync_timer_controls(show=show)
        if show or self.isVisible() or self._minimized:
            self._refresh_topmost_z_order()

    def _set_minimized(self, minimized: bool) -> None:
        """ロック中・編集中を問わず全項目を閉じて右上の最大化ボタンだけ残す最小化状態と通常表示を切り替える。"""
        minimized = bool(minimized)
        if minimized == self._minimized:
            return
        self._minimized = minimized
        if hasattr(self, "_act_minimize") and self._act_minimize.isChecked() != minimized:
            self._act_minimize.setChecked(minimized)
        if minimized:
            for menu_attr in ("_tray_menu", "_preset_menu", "_theme_menu"):
                popup = getattr(self, menu_attr, None)
                if popup is not None and popup.isVisible():
                    popup.hide()
            self._dragging = False
            self._resizing = False
            self._dragging_panel_id = None
            self._resizing_panel_id = None
            self._panel_resize_edges = ""
            self._active_snap_guides = []
            self._hovered_btn = None
            self._hovered_panel_id = None
            self.unsetCursor()
            self._timer_controls.hide()
            self.hide()
            self._sync_lock_button(show=True)
        else:
            self.show()
            if not self._click_through:
                self.raise_()
            self._sync_lock_button(show=True)
            self.update()

    def _on_minimize_button_clicked(self) -> None:
        self._set_minimized(not self._minimized)

    def _on_lock_button_clicked(self) -> None:
        next_edit = self._click_through
        self._act_edit_mode.setChecked(next_edit)
        self._on_toggle_edit_mode(next_edit)

    def _on_big_screen_button_clicked(self) -> None:
        next_big = not self.config.big_screen_mode
        self._act_big_screen.setChecked(next_big)
        self._on_toggle_big_screen_mode(next_big)

    def _on_toggle_big_screen_mode(self, enabled: bool) -> None:
        """通常ウィンドウモードと大画面モード（モニターサイズ＋右ログ固定＋下部デバイス可視化）を切り替える。"""
        enabled = bool(enabled)
        if enabled == self.config.big_screen_mode:
            return
        self._dragging = False
        self._resizing = False
        self._dragging_panel_id = None
        self._resizing_panel_id = None
        self._panel_resize_edges = ""
        self._active_snap_guides = []
        self._applying_big_screen = True
        try:
            if enabled:
                # 通常モードの位置・サイズを退避してからモニターサイズへ拡張
                geo = self.geometry()
                self.config.x = geo.x()
                self.config.y = geo.y()
                self.config.width = geo.width()
                self.config.height = geo.height()
                target_geo = self._get_target_screen_geometry()
                self.config.big_screen_mode = True
                self.setGeometry(target_geo)
            else:
                self.config.big_screen_mode = False
                self.setGeometry(
                    self.config.x,
                    self.config.y,
                    self.config.width,
                    self.config.height,
                )
                self._clamp_geometry_to_screens()
        finally:
            self._applying_big_screen = False

        self._sync_layout_metrics()
        self._sync_lock_button()
        self._save_config_safely()
        self.update()

    def _set_big_screen_device_visibility(self, device: str, visible: bool) -> None:
        visible = bool(visible)
        if device == "keyboard":
            self.config.big_screen_show_keyboard = visible
        elif device == "mouse":
            self.config.big_screen_show_mouse = visible
        elif device == "gamepad":
            self.config.big_screen_show_gamepad = visible
        elif device == "timer":
            self.config.big_screen_show_timer = visible
        elif device == "info":
            self.config.big_screen_show_info = visible
        act = self._big_dev_actions.get(device)
        if act is not None and act.isChecked() != visible:
            act.setChecked(visible)
        self._sync_timer_controls()
        self._save_config_safely()
        self.update()

    def _toggle_big_screen_device_visibility(self, device: str) -> None:
        if device == "keyboard":
            self._set_big_screen_device_visibility("keyboard", not self.config.big_screen_show_keyboard)
        elif device == "mouse":
            self._set_big_screen_device_visibility("mouse", not self.config.big_screen_show_mouse)
        elif device == "gamepad":
            self._set_big_screen_device_visibility("gamepad", not self.config.big_screen_show_gamepad)
        elif device == "timer":
            self._set_big_screen_device_visibility("timer", not self.config.big_screen_show_timer)
        elif device == "info":
            self._set_big_screen_device_visibility("info", not self.config.big_screen_show_info)
        elif device == "ocr_palette":
            self._set_ocr_auto_detect_enabled(not self.config.ocr_auto_detect_enabled)

    def _set_ocr_auto_detect_enabled(self, enabled: bool) -> None:
        """OCR（色判定＋武器番号 1〜6 認識）による自動判別の ON/OFF を切り替える。"""
        enabled = bool(enabled)
        if enabled == self.config.ocr_auto_detect_enabled:
            return
        self.config.ocr_auto_detect_enabled = enabled
        if hasattr(self, "_act_ocr_auto_detect") and self._act_ocr_auto_detect.isChecked() != enabled:
            self._act_ocr_auto_detect.setChecked(enabled)
        if not enabled:
            self.palette_ocr.reset()
            self.engine.set_ocr_back_palette_override(None)
        else:
            self._last_ocr_poll_at = 0.0
        self._save_config_safely()
        self.update()

    def _poll_palette_ocr(self, now: float) -> bool:
        """設定された監視エリアのみを画面キャプチャし、裏パレット（オレンジ色）と武器番号（1〜6）を自動判別する。"""
        if not self.config.ocr_auto_detect_enabled:
            return False
        if self._minimized or self._is_streamer_recording_paused():
            return False
        if (now - self._last_ocr_poll_at) < 0.10:
            return False
        self._last_ocr_poll_at = now

        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            return False
        sgeo = screen.geometry()
        rx, ry, rw, rh = resolve_ocr_palette_screen_rect(
            sgeo.width(),
            sgeo.height(),
            custom_positions=self.config.big_screen_panel_positions,
            custom_sizes=self.config.big_screen_panel_sizes,
        )
        if rw < 14 or rh < 10:
            return False

        try:
            pixmap = screen.grabWindow(0, rx, ry, rw, rh)
        except Exception:
            return False
        if pixmap.isNull():
            return False

        img = pixmap.toImage().convertToFormat(QImage.Format.Format_RGB888)
        if img.isNull() or img.width() < 14 or img.height() < 10:
            return False

        prev_back = self.palette_ocr.is_back_palette
        prev_num = self.palette_ocr.weapon_number
        raw_buf = bytes(img.constBits())
        result = self.palette_ocr.analyze_rgb(
            raw_buf,
            img.width(),
            img.height(),
            bytes_per_line=img.bytesPerLine(),
        )

        changed = self.engine.set_ocr_back_palette_override(result.is_back_palette)
        if result.weapon_number is not None and self._active_preset is not None:
            target_idx = resolve_weapon_index_for_number(
                self._active_preset.weapons,
                result.weapon_number,
            )
            if target_idx is not None:
                if self.engine.set_active_weapon_index(target_idx):
                    changed = True

        if result.is_back_palette != prev_back or result.weapon_number != prev_num:
            changed = True
        return changed

    def _set_big_screen_log_layout(self, layout: str) -> None:
        normalized = layout if layout in ("vertical", "horizontal", "both") else "vertical"
        if self.config.big_screen_log_layout == normalized:
            return
        self.config.big_screen_log_layout = normalized
        act = self._big_log_layout_actions.get(normalized)
        if act is not None and not act.isChecked():
            act.setChecked(True)
        self._save_config_safely()
        self.update()

    def _reset_big_screen_panel_positions(self) -> None:
        self._dragging_panel_id = None
        self._resizing_panel_id = None
        self._panel_resize_edges = ""
        self._active_snap_guides = []
        if not self.config.big_screen_panel_positions and not self.config.big_screen_panel_sizes:
            return
        self.config.big_screen_panel_positions.clear()
        self.config.big_screen_panel_sizes.clear()
        self._sync_timer_controls()
        self._save_config_safely()
        self.update()

    def _on_open_streamer_mode_dialog(self) -> None:
        dlg = StreamerModeDialog(
            enabled=self.config.streamer_mode_enabled,
            target_exe=self.config.streamer_target_exe,
        )
        if dlg.exec():
            self.config.streamer_mode_enabled = dlg.streamer_mode_enabled
            self.config.streamer_target_exe = dlg.streamer_target_exe
            self._save_config_safely()
            self._refresh_streamer_target_state(force=True)
            self._sync_floating_controls_state()
            self.update()

    def _on_lock_button_context_menu(self, global_pos: QPoint) -> None:
        self._tray_menu.popup(global_pos)

    def _apply_click_through_style(self) -> None:
        hwnd = int(self.winId())
        applied = apply_overlay_window_style(hwnd, click_through=self._click_through)
        if not applied:
            # 非 Windows 環境向けフォールバック
            self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, self._click_through)
            self.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, self._click_through)
            self.show()
        self._refresh_topmost_z_order()

    def _setup_timers(self) -> None:
        # 60fps で入力キューを消化し、フレーム数カウントを滑らかに再描画
        self._frame_timer = QTimer(self)
        self._frame_timer.setInterval(16)
        self._frame_timer.timeout.connect(self._on_tick)
        self._frame_timer.start()

    def _setup_tray(self) -> None:
        self._tray = QSystemTrayIcon(_create_tray_icon(), self)
        self._tray.setToolTip(f"NGS Key Display Overlay v{__version__} (クリックで配置調整を切替)")

        self._tray_menu = QMenu(self)
        menu = self._tray_menu

        self._act_minimize = QAction("ツールを最小化（右上に最大化ボタンのみ残す）", self)
        self._act_minimize.setCheckable(True)
        self._act_minimize.setChecked(self._minimized)
        self._act_minimize.triggered.connect(self._set_minimized)
        menu.addAction(self._act_minimize)

        self._act_edit_mode = QAction("配置調整モード（ドラッグ移動・リサイズ）", self)
        self._act_edit_mode.setCheckable(True)
        self._act_edit_mode.setChecked(not self._click_through)
        self._act_edit_mode.triggered.connect(self._on_toggle_edit_mode)
        menu.addAction(self._act_edit_mode)

        self._act_big_screen = QAction("大画面モード（モニターサイズ＋下部入力可視化）", self)
        self._act_big_screen.setCheckable(True)
        self._act_big_screen.setChecked(self.config.big_screen_mode)
        self._act_big_screen.triggered.connect(self._on_toggle_big_screen_mode)
        menu.addAction(self._act_big_screen)

        big_dev_menu = menu.addMenu("大画面モード表示デバイス")
        self._big_dev_actions = {}
        for dev_key, dev_label, checked in (
            ("keyboard", "キーボード（75%・Fキー付き）を表示", self.config.big_screen_show_keyboard),
            ("mouse", "マウス（サイドボタン付き）を表示", self.config.big_screen_show_mouse),
            ("gamepad", "ゲームパッド（Xbox配置）を表示", self.config.big_screen_show_gamepad),
            ("timer", "待機タイマーを表示", self.config.big_screen_show_timer),
            ("info", "情報パネル（日付・時刻・自由記入）を表示", self.config.big_screen_show_info),
        ):
            act_dev = QAction(dev_label, self)
            act_dev.setCheckable(True)
            act_dev.setChecked(checked)
            act_dev.triggered.connect(
                lambda c, dk=dev_key: self._set_big_screen_device_visibility(dk, c)
            )
            big_dev_menu.addAction(act_dev)
            self._big_dev_actions[dev_key] = act_dev
        big_dev_menu.addSeparator()
        act_edit_timer_keys = QAction("待機タイマーのボタン設定を編集...", self)
        act_edit_timer_keys.triggered.connect(self._on_open_timer_settings_dialog)
        big_dev_menu.addAction(act_edit_timer_keys)
        act_edit_info_text = QAction("情報パネルの自由記入欄を編集...", self)
        act_edit_info_text.triggered.connect(self._on_edit_info_text)
        big_dev_menu.addAction(act_edit_info_text)

        self._act_ocr_auto_detect = QAction("武器切替＆表裏パレット自動認識機能", self)
        self._act_ocr_auto_detect.setCheckable(True)
        self._act_ocr_auto_detect.setChecked(self.config.ocr_auto_detect_enabled)
        self._act_ocr_auto_detect.triggered.connect(self._set_ocr_auto_detect_enabled)
        menu.addAction(self._act_ocr_auto_detect)

        big_layout_menu = menu.addMenu("大画面ログ配置")
        self._big_log_layout_group = QActionGroup(self)
        self._big_log_layout_group.setExclusive(True)
        self._big_log_layout_actions = {}
        for layout_id, layout_label in (
            ("vertical", "縦読み（右側固定）"),
            ("horizontal", "横読み（下部中央）"),
            ("both", "両方表示（右縦＋下部横）"),
        ):
            act_layout = QAction(layout_label, self)
            act_layout.setCheckable(True)
            act_layout.setChecked(self.config.big_screen_log_layout == layout_id)
            act_layout.triggered.connect(
                lambda _checked, lid=layout_id: self._set_big_screen_log_layout(lid)
            )
            self._big_log_layout_group.addAction(act_layout)
            big_layout_menu.addAction(act_layout)
            self._big_log_layout_actions[layout_id] = act_layout
        big_layout_menu.addSeparator()
        act_reset_panels = QAction("パネル配置・サイズを初期状態に戻す", self)
        act_reset_panels.triggered.connect(self._reset_big_screen_panel_positions)
        big_layout_menu.addAction(act_reset_panels)

        act_streamer = QAction("アプリ限定表示設定（指定アプリ操作中のみ記録）...", self)
        act_streamer.triggered.connect(self._on_open_streamer_mode_dialog)
        menu.addAction(act_streamer)

        menu.addSeparator()

        act_wasd = QAction("WASD を 8方向矢印で表示", self)
        act_wasd.setCheckable(True)
        act_wasd.setChecked(self.config.wasd_as_direction)
        act_wasd.triggered.connect(self._on_toggle_wasd_direction)
        menu.addAction(act_wasd)

        act_dir_only = QAction("移動のみの変化も履歴に記録", self)
        act_dir_only.setCheckable(True)
        act_dir_only.setChecked(self.config.show_direction_only_changes)
        act_dir_only.triggered.connect(self._on_toggle_dir_only)
        menu.addAction(act_dir_only)

        act_newest_top = QAction("新しい入力を上側に表示", self)
        act_newest_top.setCheckable(True)
        act_newest_top.setChecked(self.config.newest_on_top)
        act_newest_top.triggered.connect(self._on_toggle_newest_top)
        menu.addAction(act_newest_top)

        act_pressed_bar = QAction("現在押下中バーを表示", self)
        act_pressed_bar.setCheckable(True)
        act_pressed_bar.setChecked(self.config.show_current_pressed_bar)
        act_pressed_bar.triggered.connect(self._on_toggle_pressed_bar)
        menu.addAction(act_pressed_bar)

        act_frames = QAction("継続時間（フレーム数等）を表示", self)
        act_frames.setCheckable(True)
        act_frames.setChecked(self.config.show_frame_count)
        act_frames.triggered.connect(self._on_toggle_frames)
        menu.addAction(act_frames)

        # 継続時間の単位 / 基準 FPS サブメニュー
        fps_menu = menu.addMenu("基準 FPS / 時間表示")
        self._fps_group = QActionGroup(self)
        self._fps_group.setExclusive(True)
        for fps_val in SUPPORTED_FPS_OPTIONS:
            suffix = "・標準" if fps_val == 60 else ""
            act = QAction(f"フレーム数 ({fps_val}fps{suffix})", self)
            act.setCheckable(True)
            act.setChecked(
                self.config.duration_display_mode == "frames"
                and self.config.fps_base == fps_val
            )
            act.triggered.connect(
                lambda _checked, f=fps_val: self._set_duration_mode("frames", fps=f)
            )
            self._fps_group.addAction(act)
            fps_menu.addAction(act)

        fps_menu.addSeparator()
        for label, mode_val in (
            ("秒数表示 (例: 0.25s)", "seconds"),
            ("ミリ秒表示 (例: 250ms)", "milliseconds"),
        ):
            act = QAction(label, self)
            act.setCheckable(True)
            act.setChecked(self.config.duration_display_mode == mode_val)
            act.triggered.connect(
                lambda _checked, m=mode_val: self._set_duration_mode(m)
            )
            self._fps_group.addAction(act)
            fps_menu.addAction(act)

        act_anim = QAction("グラフィカルアニメーション", self)
        act_anim.setCheckable(True)
        act_anim.setChecked(self.config.enable_animations)
        act_anim.triggered.connect(self._on_toggle_animations)
        menu.addAction(act_anim)

        act_timer = QAction("起動時間（プレイ時間）を下部に表示", self)
        act_timer.setCheckable(True)
        act_timer.setChecked(self.config.show_session_timer)
        act_timer.triggered.connect(self._on_toggle_session_timer)
        menu.addAction(act_timer)

        idle_menu = menu.addMenu("無操作でログ自動クリア")
        self._idle_clear_group = QActionGroup(self)
        self._idle_clear_group.setExclusive(True)
        for sec in IDLE_CLEAR_OPTIONS:
            if sec == 0:
                lbl = "OFF（自動クリアしない）"
            elif sec == 10:
                lbl = f"{sec} 秒（標準）"
            else:
                lbl = f"{sec} 秒"
            act = QAction(lbl, self)
            act.setCheckable(True)
            act.setChecked(self.config.idle_auto_clear_seconds == sec)
            act.triggered.connect(lambda _checked, s=sec: self._set_idle_auto_clear(s))
            self._idle_clear_group.addAction(act)
            idle_menu.addAction(act)

        menu.addSeparator()

        # プリセット（特定キー → アクションキーワード）サブメニュー
        self._preset_menu = menu.addMenu("プリセット")
        self._preset_group: QActionGroup | None = None
        self._rebuild_preset_menu()

        menu.addSeparator()

        # カラーテーマ（英語統一名称 9 種）サブメニュー
        self._theme_menu = menu.addMenu("Theme")
        self._theme_group = QActionGroup(self)
        self._theme_group.setExclusive(True)
        self._theme_actions = {}
        for palette in list_themes():
            act_theme = QAction(_create_theme_swatch_icon(palette.swatch_hex), palette.display_name, self)
            act_theme.setCheckable(True)
            act_theme.setChecked(self._theme.theme_id == palette.theme_id)
            act_theme.triggered.connect(
                lambda _checked, tid=palette.theme_id: self._select_theme(tid)
            )
            self._theme_group.addAction(act_theme)
            self._theme_menu.addAction(act_theme)
            self._theme_actions[palette.theme_id] = act_theme

        # 背景パネルの濃さサブメニュー
        bg_menu = menu.addMenu("背景パネルの透過")
        self._bg_group = QActionGroup(self)
        self._bg_group.setExclusive(True)
        for label, alpha in (
            ("完全透過（文字・バッジのみ）", 0),
            ("うっすら暗背景（視認性アップ）", 90),
            ("濃い暗背景（録画クッキリ）", 160),
        ):
            act = QAction(label, self)
            act.setCheckable(True)
            act.setChecked(self.config.panel_background_alpha == alpha)
            act.triggered.connect(lambda _checked, a=alpha: self._set_bg_alpha(a))
            self._bg_group.addAction(act)
            bg_menu.addAction(act)

        menu.addSeparator()

        act_clear = QAction("履歴をクリア", self)
        act_clear.triggered.connect(self._on_clear_history)
        menu.addAction(act_clear)

        act_quit = QAction("終了", self)
        act_quit.triggered.connect(self._on_quit)
        menu.addAction(act_quit)

        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.show()

    def _rebuild_preset_menu(self) -> None:
        self._preset_menu.clear()
        self._preset_group = QActionGroup(self)
        self._preset_group.setExclusive(True)

        act_none = QAction("なし（キーワード非表示）", self)
        act_none.setCheckable(True)
        act_none.setChecked(not self.config.active_preset)
        act_none.triggered.connect(lambda _checked: self._select_preset(""))
        self._preset_group.addAction(act_none)
        self._preset_menu.addAction(act_none)

        for preset in self.preset_manager.list_presets():
            act = QAction(preset.name, self)
            act.setCheckable(True)
            act.setChecked(self.config.active_preset == preset.preset_id)
            act.triggered.connect(
                lambda _checked, pid=preset.preset_id: self._select_preset(pid)
            )
            self._preset_group.addAction(act)
            self._preset_menu.addAction(act)

        self._preset_menu.addSeparator()

        act_edit = QAction("プリセットを編集...", self)
        act_edit.triggered.connect(self._on_open_preset_editor)
        self._preset_menu.addAction(act_edit)

        act_open_dir = QAction("プリセットフォルダを開く", self)
        act_open_dir.triggered.connect(self._on_open_presets_folder)
        self._preset_menu.addAction(act_open_dir)

        act_reload = QAction("プリセットを再読み込み", self)
        act_reload.triggered.connect(self._on_reload_presets)
        self._preset_menu.addAction(act_reload)

    def _sync_preset_to_engine(self) -> None:
        if self._active_preset is not None:
            self.engine.set_back_palette_config(
                self._active_preset.normalized_switch_codes,
                self._active_preset.back_palette_mode,
            )
            self.engine.set_weapon_palette_config(
                len(self._active_preset.weapons),
                self._active_preset.normalized_weapon_switch_map,
                self._active_preset.normalized_weapon_switch_combos,
            )
        else:
            self.engine.set_back_palette_config(set())
            self.engine.set_weapon_palette_config(1, {}, [])

    def _select_preset(self, preset_id: str) -> None:
        self.config.active_preset = preset_id
        self._active_preset = self.preset_manager.get(preset_id)
        self._sync_preset_to_engine()
        self._save_config_safely()
        self._rebuild_preset_menu()
        self.update()

    def _on_open_preset_editor(self) -> None:
        self.preset_manager.reload()
        dlg = PresetEditorDialog(
            preset_manager=self.preset_manager,
            active_preset_id=self.config.active_preset,
        )
        if dlg.exec():
            self._select_preset(dlg.selected_preset_id)
        else:
            # 削除・新規作成後にキャンセルされた場合も一覧を最新化
            self._active_preset = self.preset_manager.get(self.config.active_preset)
            if self.config.active_preset and self._active_preset is None:
                self.config.active_preset = ""
                self._save_config_safely()
            self._sync_preset_to_engine()
            self._rebuild_preset_menu()
            self.update()

    def _on_open_presets_folder(self) -> None:
        self.preset_manager.presets_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.preset_manager.presets_dir)))

    def _on_reload_presets(self) -> None:
        self.preset_manager.reload()
        self._active_preset = self.preset_manager.get(self.config.active_preset)
        self._sync_preset_to_engine()
        self._rebuild_preset_menu()
        self.update()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            if self._minimized:
                self._set_minimized(False)
                return
            next_edit = self._click_through
            self._act_edit_mode.setChecked(next_edit)
            self._on_toggle_edit_mode(next_edit)

    def _on_toggle_edit_mode(self, edit_mode: bool) -> None:
        if edit_mode and self._minimized:
            self._set_minimized(False)
        self._click_through = not edit_mode
        self.config.click_through = self._click_through
        self._apply_click_through_style()
        if self._click_through:
            self._hovered_btn = None
            self._hovered_panel_id = None
            self._dragging_panel_id = None
            self._resizing_panel_id = None
            self._panel_resize_edges = ""
            self._active_snap_guides = []
            self.unsetCursor()
            self._save_geometry_and_config()
        elif not self._minimized:
            self.raise_()
        self._sync_lock_button()
        if not self._minimized:
            self.repaint()

    def _on_toggle_wasd_direction(self, checked: bool) -> None:
        self.config.wasd_as_direction = checked
        self._save_config_safely()
        self.update()

    def _on_toggle_dir_only(self, checked: bool) -> None:
        self.config.show_direction_only_changes = checked
        self._save_config_safely()
        self.update()

    def _on_toggle_newest_top(self, checked: bool) -> None:
        self.config.newest_on_top = checked
        self._save_config_safely()
        self.update()

    def _on_toggle_pressed_bar(self, checked: bool) -> None:
        self.config.show_current_pressed_bar = checked
        self._save_config_safely()
        self.update()

    def _on_toggle_frames(self, checked: bool) -> None:
        self.config.show_frame_count = checked
        self._save_config_safely()
        self.update()

    def _set_duration_mode(self, mode: str, *, fps: int | None = None) -> None:
        self.config.duration_display_mode = mode
        if fps is not None:
            self.config.fps_base = fps
        self._save_config_safely()
        self.update()

    def _on_toggle_animations(self, checked: bool) -> None:
        self.config.enable_animations = checked
        self._save_config_safely()
        self.update()

    def _on_toggle_session_timer(self, checked: bool) -> None:
        self.config.show_session_timer = checked
        self._sync_layout_metrics()
        self._save_config_safely()
        self.update()

    def _set_idle_auto_clear(self, seconds: int) -> None:
        self.config.idle_auto_clear_seconds = seconds
        self._idle_flush_started_at = None
        self._save_config_safely()
        self.update()

    def _set_bg_alpha(self, alpha: int) -> None:
        self.config.panel_background_alpha = alpha
        self._save_config_safely()
        self.update()

    def _select_theme(self, theme_id: str) -> None:
        palette = get_theme(theme_id)
        self.config.theme = palette.theme_id
        self._theme = palette
        act = self._theme_actions.get(palette.theme_id)
        if act is not None and not act.isChecked():
            act.setChecked(True)
        self._sync_floating_controls_state()
        self._sync_timer_controls()
        self._save_config_safely()
        self.update()

    def _on_clear_history(self) -> None:
        self._idle_flush_started_at = None
        self.engine.clear()
        self.visualizer_state.clear()
        self.update()

    def _on_quit(self) -> None:
        self._save_geometry_and_config()
        self._lock_button.close()
        self._timer_controls.close()
        self._tray.hide()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def _save_geometry_and_config(self) -> None:
        if not self.config.big_screen_mode:
            geo = self.geometry()
            self.config.x = geo.x()
            self.config.y = geo.y()
            self.config.width = geo.width()
            self.config.height = geo.height()
        self._sync_layout_metrics()
        self._save_config_safely()

    def _on_tick(self) -> None:
        changed = False
        now = time.monotonic()

        # 配信者モード有効時は約 100ms ごとに最前面アプリの .exe を確認
        if self.config.streamer_mode_enabled and self.config.streamer_target_exe:
            self._streamer_check_tick += 1
            if self._streamer_check_tick >= 6:
                self._streamer_check_tick = 0
                if self._refresh_streamer_target_state():
                    self._sync_floating_controls_state()
                    changed = True

        recording_paused = self._is_streamer_recording_paused()

        while True:
            try:
                ev = self._event_queue.get_nowait()
            except queue.Empty:
                break
            if (
                self._active_capture_dialog is not None
                and ev.device_type == DeviceType.GAMEPAD
                and ev.action in (InputAction.PRESS, InputAction.RELEASE)
            ):
                gp_token = gamepad_code_to_token(ev.code)
                if gp_token:
                    if ev.action == InputAction.PRESS:
                        self._active_capture_dialog.handle_token_press(gp_token)
                    else:
                        self._active_capture_dialog.handle_token_release(gp_token)
                    continue
            if recording_paused:
                # 対象外アプリがアクティブな間はパスワード・チャット保護のため一切記録しない
                continue
            if not self._editing_timer_settings:
                timer_action = self.timer_hotkeys.process_event(ev)
                if self.config.big_screen_mode and self.config.big_screen_show_timer:
                    if timer_action == "start":
                        self.wait_timer.start_or_restart(now)
                        self._last_wait_timer_tenth = 0
                        changed = True
                    elif timer_action == "stop":
                        self.wait_timer.stop(now)
                        self._last_wait_timer_tenth = -1
                        changed = True
            if self.visualizer_state.process_event(ev):
                changed = True
            if ev.action != InputAction.AXIS:
                self._last_input_at = now
                if self._idle_flush_started_at is not None:
                    # 自動クリア演出中に新規入力が来たら、古いログを即消去して新しい入力を表示
                    self.engine.clear()
                    self._idle_flush_started_at = None
                    changed = True
            if self.engine.process_event(ev):
                changed = True
            if self.event_logger is not None and ev.action != InputAction.AXIS:
                kw = (
                    self._active_preset.resolve_single_code(
                        ev.code,
                        ev.label,
                        is_back_palette=self.engine.is_back_palette_active(),
                        weapon_index=self.engine.active_weapon_index,
                    )
                    if self._active_preset is not None
                    else ""
                )
                self.event_logger.write(ev, keyword=kw)

        entries = self.engine.entries
        has_active_hold = bool(entries and entries[0].ended_at is None)

        # 無操作時の自動フラッシュクリア判定・完了処理
        flush_active = False
        if self._idle_flush_started_at is not None:
            flush_total = 0.44 if self.config.enable_animations else 0.24
            if (now - self._idle_flush_started_at) >= flush_total:
                self.engine.clear()
                self._idle_flush_started_at = None
                entries = self.engine.entries
                changed = True
            else:
                flush_active = True
        elif (
            self.config.idle_auto_clear_seconds > 0
            and entries
            and not has_active_hold
            and not self.engine.get_pressed_badges()
        ):
            last_activity = max(entries[0].ended_at or entries[0].started_at, self._last_input_at)
            if (now - last_activity) >= float(self.config.idle_auto_clear_seconds):
                self._idle_flush_started_at = now
                flush_active = True
                changed = True

        anim_active = bool(
            self.config.enable_animations
            and entries
            and (now - entries[0].started_at) < 0.30
        )
        viz_anim_active = bool(
            self.config.big_screen_mode
            and self.visualizer_state.has_active_animation(now)
        )

        # 起動時間（秒単位）の更新チェック
        timer_ticked = False
        if self.config.show_session_timer:
            elapsed_sec = int(now - self._session_started_at)
            if elapsed_sec != self._last_timer_second:
                self._last_timer_second = elapsed_sec
                timer_ticked = True

        # 待機タイマー（0.1秒単位）の更新チェック
        wait_timer_ticked = False
        if self.config.big_screen_mode and self.wait_timer.running:
            cur_tenth = int(self.wait_timer.elapsed(now) * 10.0)
            if cur_tenth != self._last_wait_timer_tenth:
                self._last_wait_timer_tenth = cur_tenth
                wait_timer_ticked = True

        # 情報パネル（年月日／時分／自由記入）のフェードアニメーションおよび分・日付変化チェック
        info_ticked = False
        if self.config.big_screen_mode and (self.config.big_screen_show_info or not self._click_through):
            info_frame = evaluate_info_ticker_frame(
                now - self._session_started_at,
                now_dt=datetime.now(),
                free_text=self.config.big_screen_info_text,
            )
            info_sig = (info_frame.slide_kind, info_frame.text, int(round(info_frame.alpha * 100)))
            if info_frame.animating or info_sig != self._last_info_signature:
                self._last_info_signature = info_sig
                info_ticked = True

        # OCR 自動判別（監視エリアのみを約 150ms 間隔で解析）
        ocr_ticked = self._poll_palette_ocr(now)

        if not self._minimized and (
            changed
            or has_active_hold
            or anim_active
            or flush_active
            or viz_anim_active
            or timer_ticked
            or wait_timer_ticked
            or info_ticked
            or ocr_ticked
        ):
            self.update()

        # 約 1 秒ごとに最前面属性を前後関係を保ったまま原子的にリフレッシュ（仮想フルスクリーン復帰対策）
        self._topmost_tick += 1
        if self._topmost_tick >= 60:
            self._topmost_tick = 0
            self._refresh_topmost_z_order()

    # --- 配置調整モード時のドラッグ移動・リサイズ・フォントサイズ変更 ---
    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if self._click_through or event.button() != Qt.MouseButton.LeftButton:
            return
        if self.config.big_screen_mode:
            pos = event.position().toPoint()
            hit = self._hit_test_big_screen_panel(pos)
            if hit == "info":
                self._on_edit_info_text()
                return
            if (
                hit == "timer"
                and not self._timer_start_rect.contains(pos)
                and not self._timer_stop_rect.contains(pos)
            ):
                self._on_open_timer_settings_dialog()
                return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._click_through:
            return
        # 編集画面中のクリックでメインウィンドウが最前面化しても、右上フローティングバーを手前に維持
        QTimer.singleShot(0, self._refresh_topmost_z_order)
        if event.button() == Qt.MouseButton.RightButton:
            # 右クリックですぐロックに戻せるようにする
            self._act_edit_mode.setChecked(False)
            self._on_toggle_edit_mode(False)
            return
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            if self._font_minus_rect.contains(pos):
                self._change_font_size(-1)
                return
            if self._font_plus_rect.contains(pos):
                self._change_font_size(1)
                return
            if self._quit_btn_rect.contains(pos):
                self._on_quit()
                return
            if self._preset_select_rect.contains(pos):
                self._rebuild_preset_menu()
                popup_pos = self.mapToGlobal(self._preset_select_rect.bottomLeft())
                self._preset_menu.popup(popup_pos)
                return
            if self._preset_edit_rect.contains(pos):
                self._on_open_preset_editor()
                return
            if self._theme_select_rect.contains(pos):
                popup_pos = self.mapToGlobal(self._theme_select_rect.bottomLeft())
                self._theme_menu.popup(popup_pos)
                return
            if self._ocr_toggle_rect.contains(pos):
                self._set_ocr_auto_detect_enabled(not self.config.ocr_auto_detect_enabled)
                return
            if self._log_layout_vertical_rect.contains(pos):
                self._set_big_screen_log_layout("vertical")
                return
            if self._log_layout_horizontal_rect.contains(pos):
                self._set_big_screen_log_layout("horizontal")
                return
            if self._log_layout_both_rect.contains(pos):
                self._set_big_screen_log_layout("both")
                return
            if self._log_layout_reset_rect.contains(pos):
                self._reset_big_screen_panel_positions()
                return
            for dev_key, btn_rect in self._viz_toggle_rects.items():
                if btn_rect.contains(pos):
                    self._toggle_big_screen_device_visibility(dev_key)
                    return
            if self.config.big_screen_mode and self._timer_edit_rect.contains(pos):
                self._on_open_timer_settings_dialog()
                return
            if self.config.big_screen_mode and self._info_edit_rect.contains(pos):
                self._on_edit_info_text()
                return
            if self.config.big_screen_mode and self.config.big_screen_show_timer:
                if self._timer_start_rect.contains(pos):
                    self._on_timer_start_or_restart()
                    return
                if self._timer_stop_rect.contains(pos):
                    self._on_timer_stop()
                    return
            if self.config.big_screen_mode:
                # 大画面モード編集中: まずパネルの辺・角リサイズ、それ以外は移動ドラッグを開始
                resize_hit = self._hit_test_big_screen_panel_resize(pos)
                if resize_hit is not None:
                    pid, edges = resize_hit
                    self._resizing_panel_id = pid
                    self._panel_resize_edges = edges
                    self._panel_resize_start_pos = pos
                    self._panel_resize_start_rect = self._big_panel_rects[pid]
                    self._active_snap_guides = []
                    self.setCursor(self._cursor_for_resize_edges(edges))
                    self.update()
                    return
                hit_panel = self._hit_test_big_screen_panel(pos)
                if hit_panel is not None:
                    px, py, pw, ph = self._big_panel_rects[hit_panel]
                    self._dragging_panel_id = hit_panel
                    self._panel_drag_offset = pos - QPoint(px, py)
                    self._panel_drag_size = (pw, ph)
                    self._active_snap_guides = []
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)
                    self.update()
                return
            if (
                pos.x() >= self.width() - _RESIZE_HANDLE_SIZE
                and pos.y() >= self.height() - _RESIZE_HANDLE_SIZE
            ):
                self._resizing = True
                self._resize_start_pos = event.globalPosition().toPoint()
                self._resize_start_size = (self.width(), self.height())
            else:
                self._dragging = True
                self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def _hit_test_big_screen_panel(self, pos: QPoint) -> str | None:
        """大画面モードで指定座標に含まれるドラッグ対象パネル ID を前面優先で返す。"""
        if "ocr_palette" in self._big_panel_rects and self._ocr_guide_rect.contains(pos):
            return "ocr_palette"
        for pid in ("ocr_palette", "info", "timer", "keyboard", "mouse", "gamepad", "horizontal_log", "vertical_log"):
            rect_tuple = self._big_panel_rects.get(pid)
            if rect_tuple is None:
                continue
            rx, ry, rw, rh = rect_tuple
            if QRect(rx, ry, rw, rh).contains(pos):
                return pid
        return None

    def _hit_test_big_screen_panel_resize(self, pos: QPoint) -> tuple[str, str] | None:
        """大画面モードで指定座標がパネルの辺／角リサイズ領域内なら `(panel_id, edges)` を返す。"""
        # OCR 説明カード（最前面ドラッグハンドル）上は常に移動ドラッグ扱いとし、背面パネルのリサイズを奪わない
        if "ocr_palette" in self._big_panel_rects and self._ocr_guide_rect.contains(pos):
            return None
        edge_pad = 8
        corner_pad = 16
        for pid in ("ocr_palette", "info", "timer", "keyboard", "mouse", "gamepad", "horizontal_log", "vertical_log"):
            rect_tuple = self._big_panel_rects.get(pid)
            if rect_tuple is None:
                continue
            rx, ry, rw, rh = rect_tuple
            qrect = QRect(rx, ry, rw, rh)
            if not qrect.contains(pos):
                continue
            e_pad_x = min(edge_pad, max(3, rw // 6))
            e_pad_y = min(edge_pad, max(3, rh // 5))
            c_pad_x = min(corner_pad, max(6, rw // 4))
            c_pad_y = min(corner_pad, max(6, rh // 3))
            # 右下グリップは広めにヒットさせて直感的にリサイズしやすくする
            if pos.x() >= rx + rw - c_pad_x and pos.y() >= ry + rh - c_pad_y:
                return (pid, "rb")
            edges = ""
            if pos.x() <= rx + e_pad_x:
                edges += "l"
            elif pos.x() >= rx + rw - e_pad_x:
                edges += "r"
            if pos.y() <= ry + e_pad_y:
                edges += "t"
            elif pos.y() >= ry + rh - e_pad_y:
                edges += "b"
            if edges:
                return (pid, edges)
            # 最前面パネルの内側（非辺領域）に当たったので背面パネルは調べない
            return None
        return None

    @staticmethod
    def _cursor_for_resize_edges(edges: str) -> Qt.CursorShape:
        if edges in ("lt", "rb"):
            return Qt.CursorShape.SizeFDiagCursor
        if edges in ("rt", "lb"):
            return Qt.CursorShape.SizeBDiagCursor
        if "l" in edges or "r" in edges:
            return Qt.CursorShape.SizeHorCursor
        return Qt.CursorShape.SizeVerCursor

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._click_through:
            return
        global_pos = event.globalPosition().toPoint()
        pos = event.position().toPoint()

        if self._resizing_panel_id is not None:
            dx = pos.x() - self._panel_resize_start_pos.x()
            dy = pos.y() - self._panel_resize_start_pos.y()
            other_rects = {
                k: v for k, v in self._big_panel_rects.items() if k != self._resizing_panel_id
            }
            if (
                self.config.big_screen_mode
                and self.config.big_screen_log_layout == "horizontal"
            ):
                other_rects["_edit_panel"] = compute_big_screen_edit_panel_rect(
                    self.width(),
                    self.height(),
                    self.config.big_screen_log_width,
                )
            nx, ny, nw, nh, guides = snap_panel_resize(
                self._panel_resize_start_rect,
                self._panel_resize_edges,
                dx,
                dy,
                panel_id=self._resizing_panel_id,
                screen_w=self.width(),
                screen_h=self.height(),
                other_rects=other_rects,
            )
            sw = max(1, self.width())
            sh = max(1, self.height())
            self.config.big_screen_panel_positions[self._resizing_panel_id] = [
                round(nx / sw, 6),
                round(ny / sh, 6),
            ]
            self.config.big_screen_panel_sizes[self._resizing_panel_id] = [
                round(nw / sw, 6),
                round(nh / sh, 6),
            ]
            self._big_panel_rects[self._resizing_panel_id] = (nx, ny, nw, nh)
            self._active_snap_guides = guides
            self.update()
            return

        if self._dragging_panel_id is not None:
            pw, ph = self._panel_drag_size
            raw_x = pos.x() - self._panel_drag_offset.x()
            raw_y = pos.y() - self._panel_drag_offset.y()
            other_rects = {
                k: v for k, v in self._big_panel_rects.items() if k != self._dragging_panel_id
            }
            if (
                self.config.big_screen_mode
                and self.config.big_screen_log_layout == "horizontal"
            ):
                other_rects["_edit_panel"] = compute_big_screen_edit_panel_rect(
                    self.width(),
                    self.height(),
                    self.config.big_screen_log_width,
                )
            sx, sy, guides = snap_panel_rect(
                raw_x,
                raw_y,
                pw,
                ph,
                screen_w=self.width(),
                screen_h=self.height(),
                other_rects=other_rects,
            )
            sw = max(1, self.width())
            sh = max(1, self.height())
            self.config.big_screen_panel_positions[self._dragging_panel_id] = [
                round(sx / sw, 6),
                round(sy / sh, 6),
            ]
            self._big_panel_rects[self._dragging_panel_id] = (sx, sy, pw, ph)
            self._active_snap_guides = guides
            self.update()
            return

        if self._resizing:
            delta = global_pos - self._resize_start_pos
            new_w = max(260, self._resize_start_size[0] + delta.x())
            new_h = max(200, self._resize_start_size[1] + delta.y())
            self.resize(new_w, new_h)
            return
        if self._dragging:
            self.move(global_pos - self._drag_offset)
            return

        hovered: str | None = None
        hovered_panel: str | None = None
        has_custom_layout = bool(
            self.config.big_screen_panel_positions or self.config.big_screen_panel_sizes
        )
        if self._font_minus_rect.contains(pos):
            hovered = "minus"
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        elif self._font_plus_rect.contains(pos):
            hovered = "plus"
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        elif self._quit_btn_rect.contains(pos):
            hovered = "quit"
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        elif self._preset_select_rect.contains(pos):
            hovered = "preset_select"
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        elif self._preset_edit_rect.contains(pos):
            hovered = "preset_edit"
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        elif self._theme_select_rect.contains(pos):
            hovered = "theme_select"
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        elif self._ocr_toggle_rect.contains(pos):
            hovered = "ocr_toggle"
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        elif self._log_layout_vertical_rect.contains(pos):
            hovered = "layout_vertical"
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        elif self._log_layout_horizontal_rect.contains(pos):
            hovered = "layout_horizontal"
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        elif self._log_layout_both_rect.contains(pos):
            hovered = "layout_both"
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        elif self._log_layout_reset_rect.contains(pos) and has_custom_layout:
            hovered = "layout_reset"
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            for dev_key, btn_rect in self._viz_toggle_rects.items():
                if btn_rect.contains(pos):
                    hovered = f"viz_{dev_key}"
                    self.setCursor(Qt.CursorShape.PointingHandCursor)
                    break
            if hovered is None and self.config.big_screen_mode and self._timer_edit_rect.contains(pos):
                hovered = "timer_edit"
                self.setCursor(Qt.CursorShape.PointingHandCursor)
            if hovered is None and self.config.big_screen_mode and self._info_edit_rect.contains(pos):
                hovered = "info_edit"
                self.setCursor(Qt.CursorShape.PointingHandCursor)
            if hovered is None and self.config.big_screen_mode and self.config.big_screen_show_timer:
                if self._timer_start_rect.contains(pos):
                    hovered = "timer_start"
                    self.setCursor(Qt.CursorShape.PointingHandCursor)
                elif self._timer_stop_rect.contains(pos):
                    hovered = "timer_stop"
                    self.setCursor(Qt.CursorShape.PointingHandCursor)
            if hovered is None:
                if self.config.big_screen_mode:
                    resize_hit = self._hit_test_big_screen_panel_resize(pos)
                    if resize_hit is not None:
                        hovered_panel, edges = resize_hit
                        self.setCursor(self._cursor_for_resize_edges(edges))
                    else:
                        hovered_panel = self._hit_test_big_screen_panel(pos)
                        if hovered_panel is not None:
                            self.setCursor(Qt.CursorShape.OpenHandCursor)
                        else:
                            self.setCursor(Qt.CursorShape.ArrowCursor)
                elif (
                    pos.x() >= self.width() - _RESIZE_HANDLE_SIZE
                    and pos.y() >= self.height() - _RESIZE_HANDLE_SIZE
                ):
                    self.setCursor(Qt.CursorShape.SizeFDiagCursor)
                else:
                    self.setCursor(Qt.CursorShape.OpenHandCursor)

        if hovered != self._hovered_btn or hovered_panel != self._hovered_panel_id:
            self._hovered_btn = hovered
            self._hovered_panel_id = hovered_panel
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        changed = False
        if self._hovered_btn is not None:
            self._hovered_btn = None
            changed = True
        if (
            self._hovered_panel_id is not None
            and self._dragging_panel_id is None
            and self._resizing_panel_id is None
        ):
            self._hovered_panel_id = None
            changed = True
        if changed:
            self.update()
        if (
            not self._dragging
            and not self._resizing
            and self._dragging_panel_id is None
            and self._resizing_panel_id is None
        ):
            self.unsetCursor()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._resizing_panel_id is not None:
            self._resizing_panel_id = None
            self._panel_resize_edges = ""
            self._active_snap_guides = []
            self._save_config_safely()
            pos = event.position().toPoint()
            resize_hit = self._hit_test_big_screen_panel_resize(pos)
            if resize_hit is not None:
                self._hovered_panel_id, edges = resize_hit
                self.setCursor(self._cursor_for_resize_edges(edges))
            else:
                hovered_panel = self._hit_test_big_screen_panel(pos)
                self._hovered_panel_id = hovered_panel
                self.setCursor(
                    Qt.CursorShape.OpenHandCursor
                    if hovered_panel is not None
                    else Qt.CursorShape.ArrowCursor
                )
            self.update()
            return
        if self._dragging_panel_id is not None:
            self._dragging_panel_id = None
            self._active_snap_guides = []
            self._save_config_safely()
            pos = event.position().toPoint()
            hovered_panel = self._hit_test_big_screen_panel(pos)
            self._hovered_panel_id = hovered_panel
            if hovered_panel is not None:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.setCursor(Qt.CursorShape.ArrowCursor)
            self.update()
            return
        if self._dragging or self._resizing:
            self._dragging = False
            self._resizing = False
            self._save_geometry_and_config()

    # --- カスタム描画 (格ゲー風キーディスプレイ) ---
    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        full_rect = self.rect()
        # Windows の WS_EX_LAYERED + WA_TranslucentBackground 環境で前フレームの
        # 編集枠・ツールバー・履歴残像がバッキングストアに残らないよう毎フレーム完全透過で初期化する
        painter.save()
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(full_rect, Qt.GlobalColor.transparent)
        painter.restore()

        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        now = time.monotonic()
        theme = self._theme
        is_big_horizontal = (
            self.config.big_screen_mode and self.config.big_screen_log_layout == "horizontal"
        )
        bar_layout = compute_floating_bar_layout(big_screen=self.config.big_screen_mode)
        btn_reserve = bar_layout.full_width + _LOCK_BTN_GAP
        floating_bar_rect = QRect(
            full_rect.width() - bar_layout.full_width - 8,
            8,
            bar_layout.full_width,
            bar_layout.height,
        )

        panel_rects: dict[str, tuple[int, int, int, int]] = {}
        if self.config.big_screen_mode:
            panel_rects = resolve_big_screen_panel_rects(
                full_rect.width(),
                full_rect.height(),
                preferred_log_width=self.config.big_screen_log_width,
                log_layout=self.config.big_screen_log_layout,
                show_keyboard=self.config.big_screen_show_keyboard,
                show_mouse=self.config.big_screen_show_mouse,
                show_gamepad=self.config.big_screen_show_gamepad,
                show_timer=self.config.big_screen_show_timer,
                show_info=self.config.big_screen_show_info,
                edit_mode=(not self._click_through),
                custom_positions=self.config.big_screen_panel_positions,
                custom_sizes=self.config.big_screen_panel_sizes,
            )
            self._big_panel_rects = dict(panel_rects)
        else:
            self._big_panel_rects = {}

        if is_big_horizontal:
            # --- 大画面モード・横読みログ: 編集中のみ右上の大型ボタンバー直下に編集パネルを表示 ---
            if not self._click_through:
                ex, ey, ew, eh = compute_big_screen_edit_panel_rect(
                    full_rect.width(),
                    full_rect.height(),
                    self.config.big_screen_log_width,
                )
                edit_rect = QRect(ex, ey, ew, eh)
                edit_local = QRect(0, 0, edit_rect.width(), edit_rect.height())
                card_top = max(0, floating_bar_rect.bottom() - edit_rect.top() + 7)
                card_rect = QRect(0, card_top, edit_local.width(), max(120, edit_local.height() - card_top))

                painter.save()
                painter.translate(edit_rect.topLeft())
                r, g, b = theme.panel_bg_rgb
                bg_alpha = max(self.config.panel_background_alpha, 165 if theme.is_light else 155)
                panel_path = QPainterPath()
                panel_path.addRoundedRect(QRectF(card_rect.adjusted(2, 2, -2, -2)), 10, 10)
                painter.fillPath(panel_path, QColor(r, g, b, bg_alpha))

                pen = QPen(QColor(theme.accent), 2.0, Qt.PenStyle.DashLine)
                painter.setPen(pen)
                painter.drawRoundedRect(card_rect.adjusted(2, 2, -2, -2), 10, 10)

                top_y = card_top + 6
                banner_w = max(80, edit_local.width() - 16)
                banner_rect = QRectF(8, top_y, banner_w, _BANNER_HEIGHT)
                banner_path = QPainterPath()
                banner_path.addRoundedRect(banner_rect, 6, 6)
                banner_bg = QColor(theme.accent_strong)
                banner_bg.setAlpha(205)
                painter.fillPath(banner_path, banner_bg)
                painter.setFont(self._font_banner)
                painter.setPen(QColor(theme.text_on_accent))
                banner_text = f"大画面調整中 v{__version__}" if banner_w >= 145 else f"v{__version__}"
                painter.drawText(banner_rect, Qt.AlignmentFlag.AlignCenter, banner_text)
                top_y += _BANNER_HEIGHT + 6

                top_y = self._paint_edit_toolbar(painter, top_y, edit_local.width())
                top_y = self._paint_preset_toolbar(painter, top_y, edit_local.width())
                top_y = self._paint_theme_toolbar(painter, top_y, edit_local.width())
                top_y = self._paint_ocr_toolbar(painter, top_y, edit_local.width())
                self._paint_log_layout_toolbar(painter, top_y, edit_local.width())

                offset = edit_rect.topLeft()
                self._font_minus_rect.translate(offset)
                self._font_plus_rect.translate(offset)
                self._quit_btn_rect.translate(offset)
                self._preset_select_rect.translate(offset)
                self._preset_edit_rect.translate(offset)
                self._theme_select_rect.translate(offset)
                self._ocr_toggle_rect.translate(offset)
                self._log_layout_vertical_rect.translate(offset)
                self._log_layout_horizontal_rect.translate(offset)
                self._log_layout_both_rect.translate(offset)
                self._log_layout_reset_rect.translate(offset)
                painter.restore()
            else:
                self._clear_edit_toolbar_rects()

            # 下部中央（またはドラッグ後のカスタム位置）の横読みログパネルを描画
            if "horizontal_log" in panel_rects:
                hx, hy, hw, hh = panel_rects["horizontal_log"]
                self._paint_horizontal_log_panel(painter, QRect(hx, hy, hw, hh), now)
        else:
            if self.config.big_screen_mode and "vertical_log" in panel_rects:
                lx, ly, lw, lh = panel_rects["vertical_log"]
                log_rect = QRect(lx, ly, lw, lh)
            else:
                log_rect = full_rect

            local_rect = QRect(0, 0, log_rect.width(), log_rect.height())
            overlaps_floating = (not self.config.big_screen_mode) or log_rect.intersects(floating_bar_rect)
            effective_btn_reserve = btn_reserve if (not self.config.big_screen_mode) else 0

            # --- 縦ログパネル（通常モード時はウィンドウ全体）を描画 ---
            painter.save()
            painter.translate(log_rect.topLeft())

            # 背景パネル（完全透過 or 半透明テーマ背景）
            bg_alpha = self.config.panel_background_alpha
            if not self._click_through:
                bg_alpha = max(bg_alpha, 155 if theme.is_light else 135)
            if bg_alpha > 0:
                r, g, b = theme.panel_bg_rgb
                panel_path = QPainterPath()
                panel_path.addRoundedRect(QRectF(local_rect.adjusted(2, 2, -2, -2)), 10, 10)
                painter.fillPath(panel_path, QColor(r, g, b, bg_alpha))

            # 配置調整モードの枠線・ガイド・各種ツールバー（ロック時はすべて非表示）
            # 大画面モードで縦ログを右上ボタンバーと重なる位置へ寄せた場合は、ボタンバー下端の直下から描画する
            top_y = (
                max(8, floating_bar_rect.bottom() - log_rect.top() + 8)
                if (self.config.big_screen_mode and overlaps_floating)
                else 8
            )
            if not self._click_through:
                is_drag_vert = (
                    self._dragging_panel_id == "vertical_log"
                    or self._resizing_panel_id == "vertical_log"
                )
                pen_style = Qt.PenStyle.SolidLine if is_drag_vert else Qt.PenStyle.DashLine
                pen = QPen(QColor(theme.accent), 2.4 if is_drag_vert else 2.0, pen_style)
                painter.setPen(pen)
                painter.drawRoundedRect(local_rect.adjusted(2, 2, -2, -2), 10, 10)

                banner_w = max(80, local_rect.width() - 16 - effective_btn_reserve)
                banner_rect = QRectF(8, top_y, banner_w, _BANNER_HEIGHT)
                banner_path = QPainterPath()
                banner_path.addRoundedRect(banner_rect, 6, 6)
                banner_bg = QColor(theme.accent_strong)
                banner_bg.setAlpha(205)
                painter.fillPath(banner_path, banner_bg)
                painter.setFont(self._font_banner)
                painter.setPen(QColor(theme.text_on_accent))
                if self.config.big_screen_mode:
                    if self.config.big_screen_log_layout == "both":
                        banner_text = f"大画面調整中 v{__version__}（縦＋横）" if banner_w >= 175 else f"v{__version__}"
                    else:
                        banner_text = f"大画面調整中 v{__version__}" if banner_w >= 145 else f"v{__version__}"
                else:
                    banner_text = f"調整中 v{__version__}: ドラッグ/リサイズ" if banner_w >= 175 else f"v{__version__}"
                painter.drawText(banner_rect, Qt.AlignmentFlag.AlignCenter, banner_text)
                top_y += _BANNER_HEIGHT + 6

                # フォントサイズ変更＆終了ツールバー（配置調整中のみ表示）
                top_y = self._paint_edit_toolbar(painter, top_y, local_rect.width())

                # プリセット選択＆編集ツールバー（配置調整中のみ表示）
                top_y = self._paint_preset_toolbar(painter, top_y, local_rect.width())

                # カラーテーマ選択ツールバー（配置調整中のみ表示）
                top_y = self._paint_theme_toolbar(painter, top_y, local_rect.width())

                # OCR 自動判別（武器番号・裏パレット）ON/OFF ツールバー（配置調整中のみ表示）
                top_y = self._paint_ocr_toolbar(painter, top_y, local_rect.width())

                # 大画面モード編集中のみログ配置（縦／横／両方／リセット）切替バーを表示
                if self.config.big_screen_mode:
                    top_y = self._paint_log_layout_toolbar(painter, top_y, local_rect.width())
                else:
                    self._log_layout_vertical_rect = QRect()
                    self._log_layout_horizontal_rect = QRect()
                    self._log_layout_both_rect = QRect()
                    self._log_layout_reset_rect = QRect()

                # ツールバーボタンのヒット領域をウィンドウ実座標へオフセット
                if log_rect.x() != 0 or log_rect.y() != 0:
                    offset = log_rect.topLeft()
                    self._font_minus_rect.translate(offset)
                    self._font_plus_rect.translate(offset)
                    self._quit_btn_rect.translate(offset)
                    self._preset_select_rect.translate(offset)
                    self._preset_edit_rect.translate(offset)
                    self._theme_select_rect.translate(offset)
                    self._ocr_toggle_rect.translate(offset)
                    self._log_layout_vertical_rect.translate(offset)
                    self._log_layout_horizontal_rect.translate(offset)
                    self._log_layout_both_rect.translate(offset)
                    self._log_layout_reset_rect.translate(offset)

                # 右下リサイズハンドル（通常モード・大画面モード共通）
                painter.setPen(QPen(QColor(theme.accent), 2.0))
                w, h = local_rect.width(), local_rect.height()
                painter.drawLine(w - 14, h - 4, w - 4, h - 14)
                painter.drawLine(w - 9, h - 4, w - 4, h - 9)
            else:
                self._clear_edit_toolbar_rects()

            # 現在押下中バー（通常モードロック中でフローティングボタンと重なる位置なら右余白を確保）
            if self.config.show_current_pressed_bar:
                reserve_right = effective_btn_reserve if self._click_through else 0
                top_y = self._paint_current_pressed_bar(
                    painter,
                    top_y,
                    local_rect.width(),
                    reserve_right=reserve_right,
                    now=now,
                )
            elif self._click_through and (not self.config.big_screen_mode) and overlaps_floating:
                # 通常モードで NOW バー非表示時はロックボタンの下から履歴を描画して重なりを防ぐ
                top_y += _BANNER_HEIGHT + 6

            # 格ゲー風キー履歴リスト描画（下部プレイ時間フッター分の余白を確保）
            entries = self.engine.entries
            row_h = self.config.row_height
            footer_h = FOOTER_RESERVED_HEIGHT if self.config.show_session_timer else 0
            available_h = max(0, local_rect.height() - top_y - 8 - footer_h)
            visible_count = min(len(entries), self.config.max_rows, max(1, available_h // row_h))
            visible_entries = entries[:visible_count]

            if not self.config.newest_on_top:
                visible_entries = list(reversed(visible_entries))

            push_offset = 0.0
            if self.config.enable_animations and entries:
                newest_age = max(0.0, now - entries[0].started_at)
                if newest_age < 0.14:
                    p = newest_age / 0.14
                    eased = 1.0 - (1.0 - p) ** 3
                    push_offset = (1.0 - eased) * (row_h * 0.65)

            painter.save()
            painter.setClipRect(QRect(0, top_y - 2, local_rect.width(), max(0, available_h + 4)))

            flush_elapsed: float | None = (
                max(0.0, now - self._idle_flush_started_at)
                if self._idle_flush_started_at is not None
                else None
            )
            flow_dir = 1.0 if self.config.newest_on_top else -1.0
            sweep_distance = max(120.0, float(available_h) * 0.65)

            for idx, entry in enumerate(visible_entries):
                age_index = idx if self.config.newest_on_top else (len(visible_entries) - 1 - idx)
                row_alpha = self.config.opacity
                if self.config.fade_old_rows and visible_count > 1:
                    ratio = age_index / max(1, visible_count - 1)
                    row_alpha = max(0.35, self.config.opacity * (1.0 - 0.50 * ratio))

                is_newest = age_index == 0
                y_pos = float(top_y + idx * row_h)
                if push_offset > 0.0 and not is_newest:
                    y_pos = (y_pos - push_offset) if self.config.newest_on_top else (y_pos + push_offset)

                slide_x_flush = 0.0
                if flush_elapsed is not None:
                    if self.config.enable_animations:
                        # 上から（または下から）連鎖的に加速しながら一気に流れて消える
                        order_idx = idx if self.config.newest_on_top else (len(visible_entries) - 1 - idx)
                        stagger = min(0.16, order_idx * 0.016)
                        row_t = max(0.0, min(1.0, (flush_elapsed - stagger) / 0.26))
                        eased_out = row_t * row_t * row_t
                        y_pos += flow_dir * eased_out * sweep_distance
                        slide_x_flush = -eased_out * 24.0
                        row_alpha *= max(0.0, 1.0 - row_t)
                    else:
                        row_t = max(0.0, min(1.0, flush_elapsed / 0.22))
                        y_pos += flow_dir * (row_t * row_t) * (sweep_distance * 0.5)
                        row_alpha *= max(0.0, 1.0 - row_t)
                    if row_alpha <= 0.01:
                        continue

                painter.save()
                if slide_x_flush != 0.0:
                    painter.translate(slide_x_flush, 0.0)
                self._paint_history_row(
                    painter,
                    entry,
                    int(round(y_pos)),
                    row_h,
                    local_rect.width(),
                    now,
                    row_alpha,
                    is_newest,
                )
                painter.restore()

            # 無操作クリア時のテーマアクセント・スキャンライン演出
            if flush_elapsed is not None and self.config.enable_animations and available_h > 0:
                scan_p = min(1.0, flush_elapsed / 0.34)
                scan_y = (
                    top_y + scan_p * available_h
                    if self.config.newest_on_top
                    else (top_y + available_h) - scan_p * available_h
                )
                scan_alpha = int(145 * (1.0 - scan_p))
                if scan_alpha > 4:
                    scan_rect = QRectF(8, scan_y - 10, max(20, local_rect.width() - 16), 20)
                    scan_grad = QLinearGradient(scan_rect.left(), scan_rect.top(), scan_rect.left(), scan_rect.bottom())
                    scan_base = QColor(theme.accent)
                    c0 = QColor(scan_base)
                    c0.setAlpha(0)
                    c1 = QColor(scan_base)
                    c1.setAlpha(scan_alpha)
                    scan_grad.setColorAt(0.0, c0)
                    scan_grad.setColorAt(0.5, c1)
                    scan_grad.setColorAt(1.0, c0)
                    painter.fillRect(scan_rect, scan_grad)

            painter.restore()

            # 画面下部の起動時間（プレイ時間）フッター描画
            if self.config.show_session_timer:
                self._paint_session_footer(painter, local_rect, now)

            painter.restore()

            # 「両方表示」モード時は横読みログも同時描画
            if (
                self.config.big_screen_mode
                and self.config.big_screen_log_layout == "both"
                and "horizontal_log" in panel_rects
            ):
                hx, hy, hw, hh = panel_rects["horizontal_log"]
                self._paint_horizontal_log_panel(painter, QRect(hx, hy, hw, hh), now)

        # --- 大画面モード時: キーボード・マウス・ゲームパッド可視化カード群を描画 ---
        if self.config.big_screen_mode and any(
            k in panel_rects for k in ("keyboard", "mouse", "gamepad")
        ):
            hovered_viz_dev = (
                self._hovered_btn[4:]
                if self._hovered_btn and self._hovered_btn.startswith("viz_")
                else None
            )
            self._viz_toggle_rects = paint_input_visualizer_dock(
                painter,
                full_rect,
                self.visualizer_state,
                theme=theme,
                show_keyboard=self.config.big_screen_show_keyboard,
                show_mouse=self.config.big_screen_show_mouse,
                show_gamepad=self.config.big_screen_show_gamepad,
                edit_mode=(not self._click_through),
                hovered_toggle_device=hovered_viz_dev,
                hovered_device=self._hovered_panel_id,
                dragging_device=(self._dragging_panel_id or self._resizing_panel_id),
                panel_rects=panel_rects,
                enable_animations=self.config.enable_animations,
                opacity=self.config.opacity,
                font_family=self.config.font_family,
                now=now,
            )
        else:
            self._viz_toggle_rects = {}

        # --- 大画面モード時: 待機タイマーカードを描画 ---
        if self.config.big_screen_mode and "timer" in panel_rects:
            tx, ty, tw, th = panel_rects["timer"]
            timer_card_rect = QRect(tx, ty, tw, th)
            active_timer_hover = (
                self._timer_controls.hovered_btn
                if self._click_through
                else (
                    self._hovered_btn
                    if self._hovered_btn in ("timer_start", "timer_stop")
                    else None
                )
            )
            (
                timer_toggle_rect,
                timer_edit_rect,
                self._timer_start_rect,
                self._timer_stop_rect,
            ) = paint_wait_timer_card(
                painter,
                timer_card_rect,
                self.wait_timer,
                theme=theme,
                is_on=self.config.big_screen_show_timer,
                edit_mode=(not self._click_through),
                hovered_toggle=(self._hovered_btn == "viz_timer"),
                hovered_edit=(self._hovered_btn == "timer_edit"),
                hovered_device=self._hovered_panel_id,
                dragging_device=(self._dragging_panel_id or self._resizing_panel_id),
                hovered_timer_btn=active_timer_hover,
                start_hotkey=self.config.big_screen_timer_start_key,
                stop_hotkey=self.config.big_screen_timer_stop_key,
                paint_buttons=True,
                opacity=self.config.opacity,
                font_family=self.config.font_family,
                now=now,
            )
            if timer_toggle_rect is not None:
                self._viz_toggle_rects["timer"] = timer_toggle_rect
            self._timer_edit_rect = timer_edit_rect if timer_edit_rect is not None else QRect()
        else:
            self._timer_start_rect = QRect()
            self._timer_stop_rect = QRect()
            self._timer_edit_rect = QRect()

        # --- 大画面モード時: 情報パネル（年月日／時分／自由記入フェード交互表示）を描画 ---
        if self.config.big_screen_mode and "info" in panel_rects:
            ix, iy, iw, ih = panel_rects["info"]
            info_frame = evaluate_info_ticker_frame(
                now - self._session_started_at,
                now_dt=datetime.now(),
                free_text=self.config.big_screen_info_text,
            )
            info_toggle_rect, info_edit_rect = paint_info_ticker_card(
                painter,
                QRect(ix, iy, iw, ih),
                info_frame,
                theme=theme,
                is_on=self.config.big_screen_show_info,
                edit_mode=(not self._click_through),
                hovered_toggle=(self._hovered_btn == "viz_info"),
                hovered_edit=(self._hovered_btn == "info_edit"),
                hovered_device=self._hovered_panel_id,
                dragging_device=(self._dragging_panel_id or self._resizing_panel_id),
                opacity=self.config.opacity,
                font_family=self.config.font_family,
            )
            if info_toggle_rect is not None:
                self._viz_toggle_rects["info"] = info_toggle_rect
            self._info_edit_rect = info_edit_rect if info_edit_rect is not None else QRect()
        else:
            self._info_edit_rect = QRect()

        # --- 大画面モード・編集中のみ: OCR 武器パレット監視枠を描画（ロック中は非表示） ---
        if self.config.big_screen_mode and not self._click_through and "ocr_palette" in panel_rects:
            ox, oy, ow, oh = panel_rects["ocr_palette"]
            ocr_toggle_rect, ocr_guide_rect = paint_ocr_palette_roi_card(
                painter,
                QRect(ox, oy, ow, oh),
                theme=theme,
                is_on=self.config.ocr_auto_detect_enabled,
                detected_back_palette=self.palette_ocr.is_back_palette,
                detected_weapon_number=self.palette_ocr.weapon_number,
                hovered_toggle=(self._hovered_btn == "viz_ocr_palette"),
                hovered_device=self._hovered_panel_id,
                dragging_device=(self._dragging_panel_id or self._resizing_panel_id),
                font_family=self.config.font_family,
                viewport_rect=full_rect,
            )
            self._viz_toggle_rects["ocr_palette"] = ocr_toggle_rect
            self._ocr_guide_rect = ocr_guide_rect
        else:
            self._ocr_guide_rect = QRect()

        # ドラッグ・リサイズ中のマグネット吸着ガイド線を最前面に描画
        if (
            not self._click_through
            and (self._dragging_panel_id is not None or self._resizing_panel_id is not None)
            and self._active_snap_guides
        ):
            self._paint_snap_guides(painter, self._active_snap_guides)

        # リサイズ中のパネルサイズ表示ピル（例: 520 × 160）
        if (
            not self._click_through
            and self._resizing_panel_id is not None
            and self._resizing_panel_id in self._big_panel_rects
        ):
            rx, ry, rw, rh = self._big_panel_rects[self._resizing_panel_id]
            self._paint_resize_size_badge(painter, QRect(rx, ry, rw, rh))

        painter.end()

    def _paint_resize_size_badge(self, painter: QPainter, panel_rect: QRect) -> None:
        """リサイズ中のパネルに現在の幅×高さ (px) を小さくオーバーレイ表示する。"""
        theme = self._theme
        text = f"{panel_rect.width()} × {panel_rect.height()}"
        font = QFont("Consolas", 8, QFont.Weight.Bold)
        fm = QFontMetrics(font)
        pill_w = fm.horizontalAdvance(text) + 14
        pill_h = 20
        px = max(4, min(panel_rect.right() - pill_w - 8, panel_rect.center().x() - pill_w // 2))
        py = max(4, panel_rect.bottom() - pill_h - 8)
        rect = QRectF(px, py, pill_w, pill_h)
        path = QPainterPath()
        path.addRoundedRect(rect, 5, 5)
        painter.save()
        bg = QColor(theme.accent_strong)
        bg.setAlpha(235)
        painter.fillPath(path, bg)
        painter.setPen(QPen(QColor(theme.accent_soft), 1.1))
        painter.drawPath(path)
        painter.setFont(font)
        painter.setPen(QColor(theme.text_on_accent))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()

    def _paint_snap_guides(self, painter: QPainter, guides: list[SnapGuide]) -> None:
        """ドラッグ中のパネル同士・画面端へのマグネット吸着ガイド線を描画する。"""
        theme = self._theme
        painter.save()
        glow_col = QColor(theme.accent)
        glow_col.setAlpha(90)
        line_col = QColor(theme.accent_soft if not theme.is_light else theme.accent)
        for guide in guides:
            if guide.orientation == "v":
                painter.setPen(QPen(glow_col, 4.0))
                painter.drawLine(guide.pos, guide.start, guide.pos, guide.end)
                painter.setPen(QPen(line_col, 1.4, Qt.PenStyle.DashLine))
                painter.drawLine(guide.pos, guide.start, guide.pos, guide.end)
            else:
                painter.setPen(QPen(glow_col, 4.0))
                painter.drawLine(guide.start, guide.pos, guide.end, guide.pos)
                painter.setPen(QPen(line_col, 1.4, Qt.PenStyle.DashLine))
                painter.drawLine(guide.start, guide.pos, guide.end, guide.pos)
        painter.restore()

    def _clear_edit_toolbar_rects(self) -> None:
        self._font_minus_rect = QRect()
        self._font_plus_rect = QRect()
        self._quit_btn_rect = QRect()
        self._preset_select_rect = QRect()
        self._preset_edit_rect = QRect()
        self._theme_select_rect = QRect()
        self._ocr_toggle_rect = QRect()
        self._log_layout_vertical_rect = QRect()
        self._log_layout_horizontal_rect = QRect()
        self._log_layout_both_rect = QRect()
        self._log_layout_reset_rect = QRect()
        self._timer_edit_rect = QRect()
        self._info_edit_rect = QRect()
        self._hovered_btn = None
        self._hovered_panel_id = None

    def _paint_session_footer(self, painter: QPainter, rect: QRect, now: float) -> None:
        """画面下部に小さくツール起動時間（プレイ時間）と現在の基準 FPS/単位を描画する。"""
        footer_h = 18
        y = rect.height() - footer_h - 4
        if y < 0:
            return

        theme = self._theme
        painter.save()
        painter.setOpacity(max(0.55, self.config.opacity * 0.92))

        elapsed_text = format_elapsed_hms(now - self._session_started_at)
        label_text = f"PLAY {elapsed_text}"
        painter.setFont(self._font_timer)
        fm = self._fm_timer

        pill_w = fm.horizontalAdvance(label_text) + 22
        left_x = 10
        pill_rect = QRectF(left_x, y, pill_w, footer_h)
        pill_path = QPainterPath()
        pill_path.addRoundedRect(pill_rect, 4, 4)
        painter.fillPath(pill_path, QColor(theme.surface_bg))
        painter.setPen(QPen(QColor(theme.surface_border), 0.9))
        painter.drawPath(pill_path)

        # 稼働インジケーター（配信者モード待機中はアンバー、通常時はテーマアクセント色）
        dot_y = y + (footer_h - 5) / 2.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(
            QColor("#FBBF24") if self._is_streamer_recording_paused() else QColor(theme.accent)
        )
        painter.drawEllipse(QRectF(left_x + 6, dot_y, 5, 5))

        painter.setPen(QColor(theme.text_secondary))
        painter.drawText(
            QRectF(left_x + 14, y, pill_w - 18, footer_h),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            label_text,
        )

        # 右下に現在の基準 FPS / 時間単位を小さく表示（通常モードの配置調整中はリサイズハンドルを避ける）
        right_margin = 22 if (not self._click_through and not self.config.big_screen_mode) else 10
        right_cursor = rect.width() - right_margin

        if self.config.show_frame_count:
            if self.config.duration_display_mode == "seconds":
                unit_text = "SEC"
            elif self.config.duration_display_mode == "milliseconds":
                unit_text = "MS"
            else:
                unit_text = f"{self.config.fps_base}fps"

            unit_w = fm.horizontalAdvance(unit_text) + 12
            unit_x = right_cursor - unit_w
            if unit_x > left_x + pill_w + 8:
                unit_rect = QRectF(unit_x, y, unit_w, footer_h)
                unit_path = QPainterPath()
                unit_path.addRoundedRect(unit_rect, 4, 4)
                painter.fillPath(unit_path, QColor(theme.surface_bg))
                accent_pen = QColor(theme.accent)
                accent_pen.setAlpha(140)
                painter.setPen(QPen(accent_pen, 0.9))
                painter.drawPath(unit_path)
                painter.setPen(QColor(theme.accent_soft))
                painter.drawText(unit_rect, Qt.AlignmentFlag.AlignCenter, unit_text)
                right_cursor = unit_x - 5

        # 配信者モード有効時は対象 EXE 名を中央右寄りに小さく表示
        if self.config.streamer_mode_enabled and self.config.streamer_target_exe:
            exe_name = extract_exe_basename(self.config.streamer_target_exe)
            if exe_name:
                paused = self._is_streamer_recording_paused()
                tag_text = f"⏸ {exe_name}" if paused else f"● {exe_name}"
                avail_mid = right_cursor - (left_x + pill_w + 8)
                if avail_mid >= 56:
                    elided = fm.elidedText(tag_text, Qt.TextElideMode.ElideMiddle, avail_mid - 10)
                    tag_w = min(avail_mid, fm.horizontalAdvance(elided) + 10)
                    tag_x = right_cursor - tag_w
                    tag_rect = QRectF(tag_x, y, tag_w, footer_h)
                    tag_path = QPainterPath()
                    tag_path.addRoundedRect(tag_rect, 4, 4)
                    painter.fillPath(
                        tag_path,
                        QColor(120, 53, 15, 190) if paused else QColor(6, 78, 59, 185),
                    )
                    painter.setPen(
                        QPen(QColor("#FCD34D") if paused else QColor("#34D399"), 0.9)
                    )
                    painter.drawPath(tag_path)
                    painter.setPen(QColor("#FEF3C7") if paused else QColor("#D1FAE5"))
                    painter.drawText(tag_rect, Qt.AlignmentFlag.AlignCenter, elided)

        painter.restore()

    def _paint_edit_toolbar(self, painter: QPainter, top_y: int, width: int) -> int:
        """配置調整モード専用のフォントサイズ調整・最大行数・終了ボタンバーを描画する。"""
        theme = self._theme
        bar_h = 28
        bar_rect = QRectF(8, top_y, width - 16, bar_h)
        bar_path = QPainterPath()
        bar_path.addRoundedRect(bar_rect, 6, 6)
        painter.fillPath(bar_path, QColor(theme.surface_bg))
        painter.setPen(QPen(QColor(theme.accent), 1.0))
        painter.drawPath(bar_path)

        label_font = QFont(self.config.font_family, 9, QFont.Weight.Bold)
        painter.setFont(label_font)
        painter.setPen(QColor(theme.text_secondary))
        x = 14
        painter.drawText(QRect(x, top_y, 32, bar_h), Qt.AlignmentFlag.AlignVCenter, "文字")
        x += 34

        btn_w = 32
        btn_h = 22
        btn_y = top_y + (bar_h - btn_h) // 2

        # A- ボタン
        self._font_minus_rect = QRect(x, btn_y, btn_w, btn_h)
        can_shrink = self.config.font_size > FONT_SIZE_MIN
        self._draw_toolbar_button(
            painter,
            self._font_minus_rect,
            "A-",
            enabled=can_shrink,
            hovered=self._hovered_btn == "minus",
        )
        x += btn_w + 4

        # 現在のフォントサイズ表示
        size_w = 34
        painter.setFont(label_font)
        painter.setPen(QColor(theme.text_primary))
        painter.drawText(
            QRect(x, top_y, size_w, bar_h),
            Qt.AlignmentFlag.AlignCenter,
            f"{self.config.font_size}pt",
        )
        x += size_w + 4

        # A+ ボタン
        self._font_plus_rect = QRect(x, btn_y, btn_w, btn_h)
        can_grow = self.config.font_size < FONT_SIZE_MAX
        self._draw_toolbar_button(
            painter,
            self._font_plus_rect,
            "A+",
            enabled=can_grow,
            hovered=self._hovered_btn == "plus",
        )
        x += btn_w + 6

        # 右端に終了ボタン（配置調整中のみ表示）
        quit_w = 46
        quit_x = int(bar_rect.right()) - quit_w - 4
        self._quit_btn_rect = QRect(quit_x, btn_y, quit_w, btn_h)
        self._draw_toolbar_button(
            painter,
            self._quit_btn_rect,
            "終了",
            enabled=True,
            hovered=self._hovered_btn == "quit",
            danger=True,
        )

        # 中央の余白にリサイズ連動の最大行数を表示
        remain_w = quit_x - x - 6
        if remain_w >= 48:
            info_font = QFont(self.config.font_family, 8, QFont.Weight.Bold)
            painter.setFont(info_font)
            painter.setPen(QColor(theme.accent_soft))
            painter.drawText(
                QRect(x, top_y, remain_w, bar_h),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                f"最大{self.config.max_rows}行",
            )

        return top_y + bar_h + 6

    def _paint_preset_toolbar(self, painter: QPainter, top_y: int, width: int) -> int:
        """配置調整モード専用のプリセット選択＆編集バーを描画する。"""
        theme = self._theme
        bar_h = 28
        bar_rect = QRectF(8, top_y, width - 16, bar_h)
        bar_path = QPainterPath()
        bar_path.addRoundedRect(bar_rect, 6, 6)
        painter.fillPath(bar_path, QColor(theme.surface_bg))
        painter.setPen(QPen(QColor(theme.surface_border), 1.0))
        painter.drawPath(bar_path)

        btn_h = 22
        btn_y = top_y + (bar_h - btn_h) // 2

        label_font = QFont(self.config.font_family, 8, QFont.Weight.Bold)
        painter.setFont(label_font)
        painter.setPen(QColor(theme.text_secondary))
        x = 14
        label_w = 50
        painter.drawText(QRect(x, top_y, label_w, bar_h), Qt.AlignmentFlag.AlignVCenter, "プリセット")
        x += label_w + 4

        # 右端に「編集」ボタン
        edit_w = 46
        edit_x = int(bar_rect.right()) - edit_w - 4
        self._preset_edit_rect = QRect(edit_x, btn_y, edit_w, btn_h)
        self._draw_toolbar_button(
            painter,
            self._preset_edit_rect,
            "編集",
            enabled=True,
            hovered=self._hovered_btn == "preset_edit",
            accent="amber",
        )

        # 中央にプリセット選択ドロップダウン風ボタン
        select_w = max(56, edit_x - x - 6)
        self._preset_select_rect = QRect(x, btn_y, select_w, btn_h)
        select_path = QPainterPath()
        select_path.addRoundedRect(QRectF(self._preset_select_rect), 4, 4)
        is_sel_hover = self._hovered_btn == "preset_select"
        sel_bg = QColor(theme.key_idle_bg)
        if is_sel_hover:
            sel_bg = sel_bg.darker(108) if theme.is_light else sel_bg.lighter(122)
        painter.fillPath(select_path, sel_bg)
        painter.setPen(
            QPen(QColor(theme.accent) if is_sel_hover else QColor(theme.surface_border), 1.1)
        )
        painter.drawPath(select_path)

        preset_name = self._active_preset.name if self._active_preset is not None else "なし"
        sel_font = QFont(self.config.font_family, 8, QFont.Weight.Bold)
        painter.setFont(sel_font)
        fm = QFontMetrics(sel_font)
        elided_name = fm.elidedText(preset_name, Qt.TextElideMode.ElideRight, max(20, select_w - 22))
        painter.setPen(
            QColor(theme.text_primary) if self._active_preset is not None else QColor(theme.text_muted)
        )
        painter.drawText(
            QRect(x + 6, btn_y, max(16, select_w - 20), btn_h),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            elided_name,
        )
        painter.setPen(QColor(theme.accent))
        painter.drawText(
            QRect(x + select_w - 16, btn_y, 14, btn_h),
            Qt.AlignmentFlag.AlignCenter,
            "▾",
        )

        return top_y + bar_h + 6

    def _paint_theme_toolbar(self, painter: QPainter, top_y: int, width: int) -> int:
        """配置調整モード専用のカラーテーマ選択バー（英語統一名称 9 種）を描画する。"""
        theme = self._theme
        bar_h = 28
        bar_rect = QRectF(8, top_y, width - 16, bar_h)
        bar_path = QPainterPath()
        bar_path.addRoundedRect(bar_rect, 6, 6)
        painter.fillPath(bar_path, QColor(theme.surface_bg))
        painter.setPen(QPen(QColor(theme.surface_border), 1.0))
        painter.drawPath(bar_path)

        btn_h = 22
        btn_y = top_y + (bar_h - btn_h) // 2

        label_font = QFont(self.config.font_family, 8, QFont.Weight.Bold)
        painter.setFont(label_font)
        painter.setPen(QColor(theme.text_secondary))
        x = 14
        label_w = 50
        painter.drawText(QRect(x, top_y, label_w, bar_h), Qt.AlignmentFlag.AlignVCenter, "Theme")
        x += label_w + 4

        select_w = max(80, int(bar_rect.right()) - x - 4)
        self._theme_select_rect = QRect(x, btn_y, select_w, btn_h)
        select_path = QPainterPath()
        select_path.addRoundedRect(QRectF(self._theme_select_rect), 4, 4)
        is_sel_hover = self._hovered_btn == "theme_select"
        sel_bg = QColor(theme.key_idle_bg)
        if is_sel_hover:
            sel_bg = sel_bg.darker(108) if theme.is_light else sel_bg.lighter(122)
        painter.fillPath(select_path, sel_bg)
        painter.setPen(
            QPen(QColor(theme.accent) if is_sel_hover else QColor(theme.surface_border), 1.1)
        )
        painter.drawPath(select_path)

        # スウォッチ色チップ
        swatch_rect = QRectF(x + 7, btn_y + 5, 12, 12)
        painter.setBrush(QColor(theme.swatch_hex))
        painter.setPen(QPen(QColor(theme.surface_border), 1.0))
        painter.drawRoundedRect(swatch_rect, 3, 3)

        sel_font = QFont(self.config.font_family, 8, QFont.Weight.Bold)
        painter.setFont(sel_font)
        painter.setPen(QColor(theme.text_primary))
        painter.drawText(
            QRect(x + 24, btn_y, max(16, select_w - 40), btn_h),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            theme.display_name,
        )
        painter.setPen(QColor(theme.accent))
        painter.drawText(
            QRect(x + select_w - 16, btn_y, 14, btn_h),
            Qt.AlignmentFlag.AlignCenter,
            "▾",
        )

        return top_y + bar_h + 6

    def _paint_ocr_toolbar(self, painter: QPainter, top_y: int, width: int) -> int:
        """配置調整モード専用の OCR 自動判別（武器番号・裏パレット）ON/OFF バーを描画する。"""
        theme = self._theme
        bar_h = 28
        bar_rect = QRectF(8, top_y, width - 16, bar_h)
        bar_path = QPainterPath()
        bar_path.addRoundedRect(bar_rect, 6, 6)
        painter.fillPath(bar_path, QColor(theme.surface_bg))
        painter.setPen(QPen(QColor(theme.surface_border), 1.0))
        painter.drawPath(bar_path)

        btn_h = 22
        btn_y = top_y + (bar_h - btn_h) // 2

        label_font = QFont(self.config.font_family, 8, QFont.Weight.Bold)
        painter.setFont(label_font)
        painter.setPen(QColor(theme.text_secondary))
        x = 14
        if width >= 340:
            label_text = "武器＆表裏自動認識"
            label_w = 118
        else:
            label_text = "自動認識"
            label_w = 56
        painter.drawText(QRect(x, top_y, label_w, bar_h), Qt.AlignmentFlag.AlignVCenter, label_text)
        x += label_w + 4

        is_on = self.config.ocr_auto_detect_enabled
        btn_w = max(84, int(bar_rect.right()) - x - 4)
        self._ocr_toggle_rect = QRect(x, btn_y, btn_w, btn_h)
        btn_path = QPainterPath()
        btn_path.addRoundedRect(QRectF(self._ocr_toggle_rect), 4, 4)
        is_hover = self._hovered_btn == "ocr_toggle"
        if is_on:
            bg = QColor(5, 150, 105, 245 if is_hover else 215)
            border = QColor("#6EE7B7")
            fg = QColor("#FFFFFF")
            pal_txt = "裏" if self.palette_ocr.is_back_palette else "表"
            num_txt = f"#{self.palette_ocr.weapon_number}" if self.palette_ocr.weapon_number is not None else "#-"
            btn_label = f"● ON（{pal_txt} / {num_txt}）"
        else:
            bg = QColor(theme.key_idle_bg)
            if is_hover:
                bg = bg.darker(108) if theme.is_light else bg.lighter(122)
            border = QColor(theme.accent) if is_hover else QColor(theme.surface_border)
            fg = QColor(theme.text_primary) if is_hover else QColor(theme.text_secondary)
            btn_label = "OFF（既存キー判別）" if btn_w >= 136 else "OFF（キー判別）"

        painter.fillPath(btn_path, bg)
        painter.setPen(QPen(border, 1.2 if is_on else 1.0))
        painter.drawPath(btn_path)
        painter.setFont(QFont(self.config.font_family, 8, QFont.Weight.Bold))
        painter.setPen(fg)
        painter.drawText(self._ocr_toggle_rect, Qt.AlignmentFlag.AlignCenter, btn_label)

        return top_y + bar_h + 6

    def _paint_log_layout_toolbar(self, painter: QPainter, top_y: int, width: int) -> int:
        """大画面モード編集中のみ表示するログ配置（縦／横／両方）＋配置リセットバーを描画する。"""
        theme = self._theme
        bar_h = 28
        bar_rect = QRectF(8, top_y, width - 16, bar_h)
        bar_path = QPainterPath()
        bar_path.addRoundedRect(bar_rect, 6, 6)
        painter.fillPath(bar_path, QColor(theme.surface_bg))
        painter.setPen(QPen(QColor(theme.surface_border), 1.0))
        painter.drawPath(bar_path)

        btn_h = 22
        btn_y = top_y + (bar_h - btn_h) // 2

        label_font = QFont(self.config.font_family, 8, QFont.Weight.Bold)
        painter.setFont(label_font)
        painter.setPen(QColor(theme.text_secondary))
        x = 14
        label_w = 48
        painter.drawText(QRect(x, top_y, label_w, bar_h), Qt.AlignmentFlag.AlignVCenter, "ログ配置")
        x += label_w + 4

        # 右端に「リセット」ボタン（カスタム配置またはカスタムサイズがあるときのみ有効）
        reset_w = 50
        reset_x = int(bar_rect.right()) - reset_w - 4
        self._log_layout_reset_rect = QRect(reset_x, btn_y, reset_w, btn_h)
        has_custom = bool(
            self.config.big_screen_panel_positions or self.config.big_screen_panel_sizes
        )
        self._draw_toolbar_button(
            painter,
            self._log_layout_reset_rect,
            "リセット",
            enabled=has_custom,
            hovered=(self._hovered_btn == "layout_reset"),
            accent="amber",
        )

        avail_w = max(96, reset_x - x - 6)
        gap = 3
        seg_w = max(30, (avail_w - gap * 2) // 3)
        last_w = max(30, avail_w - gap * 2 - seg_w * 2)

        self._log_layout_vertical_rect = QRect(x, btn_y, seg_w, btn_h)
        self._log_layout_horizontal_rect = QRect(x + seg_w + gap, btn_y, seg_w, btn_h)
        self._log_layout_both_rect = QRect(x + (seg_w + gap) * 2, btn_y, last_w, btn_h)

        cur_layout = self.config.big_screen_log_layout
        for rect, text, is_active, hover_key in (
            (self._log_layout_vertical_rect, "縦 (右)", cur_layout == "vertical", "layout_vertical"),
            (self._log_layout_horizontal_rect, "横 (下)", cur_layout == "horizontal", "layout_horizontal"),
            (self._log_layout_both_rect, "両方", cur_layout == "both", "layout_both"),
        ):
            is_hover = self._hovered_btn == hover_key
            btn_path = QPainterPath()
            btn_path.addRoundedRect(QRectF(rect), 4, 4)
            if is_active:
                bg = QColor(theme.accent_strong)
                border = QColor(theme.accent_soft)
                fg = QColor(theme.text_on_accent)
            else:
                bg = QColor(theme.key_idle_bg)
                if is_hover:
                    bg = bg.darker(108) if theme.is_light else bg.lighter(122)
                border = QColor(theme.accent) if is_hover else QColor(theme.surface_border)
                fg = QColor(theme.text_primary) if is_hover else QColor(theme.text_secondary)

            painter.fillPath(btn_path, bg)
            painter.setPen(QPen(border, 1.2 if is_active else 1.0))
            painter.drawPath(btn_path)
            painter.setFont(QFont(self.config.font_family, 8, QFont.Weight.Bold))
            painter.setPen(fg)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

        return top_y + bar_h + 6

    def _paint_horizontal_log_panel(
        self,
        painter: QPainter,
        panel_rect: QRect,
        now: float,
    ) -> None:
        """大画面モードの横読みログパネル（下部中央・赤枠位置またはカスタム配置）を描画する。"""
        theme = self._theme
        local_rect = QRect(0, 0, panel_rect.width(), panel_rect.height())

        painter.save()
        painter.translate(panel_rect.topLeft())

        # パネル背景（編集中は枠が視認できるよう半透明表示、ロック時はユーザー透過度に従う）
        bg_alpha = self.config.panel_background_alpha
        if not self._click_through:
            bg_alpha = max(bg_alpha, 155 if theme.is_light else 135)
        if bg_alpha > 0:
            r, g, b = theme.panel_bg_rgb
            bg_path = QPainterPath()
            bg_path.addRoundedRect(QRectF(local_rect.adjusted(2, 2, -2, -2)), 10, 10)
            painter.fillPath(bg_path, QColor(r, g, b, bg_alpha))

        if not self._click_through:
            is_drag_h = (
                self._dragging_panel_id == "horizontal_log"
                or self._resizing_panel_id == "horizontal_log"
            )
            pen_style = Qt.PenStyle.SolidLine if is_drag_h else Qt.PenStyle.DashLine
            pen = QPen(QColor(theme.accent), 2.4 if is_drag_h else 2.0, pen_style)
            painter.setPen(pen)
            painter.drawRoundedRect(local_rect.adjusted(2, 2, -2, -2), 10, 10)
            # 右下リサイズグリップ
            painter.setPen(QPen(QColor(theme.accent), 1.8))
            w, h = local_rect.width(), local_rect.height()
            painter.drawLine(w - 13, h - 4, w - 4, h - 13)
            painter.drawLine(w - 8, h - 4, w - 4, h - 8)

        # 上部コンパクトステータスバー（NOW / 武器 / 裏 / プレイ時間）
        # ロック ON/OFF で横読みカード領域の高さやフォントサイズが変わらないよう編集状態に依存させない
        show_top_strip = self.config.show_current_pressed_bar or self.config.show_session_timer
        top_y = 6
        if show_top_strip:
            strip_h = 22
            strip_rect = QRectF(8, top_y, max(40, local_rect.width() - 16), strip_h)
            strip_path = QPainterPath()
            strip_path.addRoundedRect(strip_rect, 5, 5)
            paused = self._is_streamer_recording_paused()
            if paused:
                paused_bg = QColor(254, 243, 199, 235) if theme.is_light else QColor(45, 24, 8, 175)
                paused_bd = QColor(217, 119, 6, 190) if theme.is_light else QColor(251, 191, 36, 130)
                painter.fillPath(strip_path, paused_bg)
                painter.setPen(QPen(paused_bd, 1.0))
            else:
                painter.fillPath(strip_path, QColor(theme.surface_bg))
                painter.setPen(QPen(QColor(theme.surface_border), 1.0))
            painter.drawPath(strip_path)

            right_limit = int(strip_rect.right()) - 6
            # 右端: プレイ時間表示
            if self.config.show_session_timer:
                elapsed_text = format_elapsed_hms(now - self._session_started_at)
                timer_text = f"PLAY {elapsed_text}"
                timer_font = QFont("Consolas", 8, QFont.Weight.Bold)
                timer_fm = QFontMetrics(timer_font)
                timer_w = timer_fm.horizontalAdvance(timer_text) + 8
                timer_rect = QRect(right_limit - timer_w, top_y, timer_w, strip_h)
                painter.setFont(timer_font)
                painter.setPen(QColor(theme.text_muted))
                painter.drawText(
                    timer_rect,
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                    timer_text,
                )
                right_limit = timer_rect.left() - 6

            x = 14
            if self.config.show_current_pressed_bar:
                painter.setFont(self._font_small_bold)
                if paused:
                    painter.setPen(QColor("#B45309") if theme.is_light else QColor("#FCD34D"))
                else:
                    painter.setPen(QColor(theme.text_muted))
                painter.drawText(QRect(x, top_y, 30, strip_h), Qt.AlignmentFlag.AlignVCenter, "NOW")
                x += 32

                if paused:
                    painter.setPen(QColor("#92400E") if theme.is_light else QColor("#FEF3C7"))
                    painter.drawText(
                        QRect(x, top_y, max(10, right_limit - x), strip_h),
                        Qt.AlignmentFlag.AlignVCenter,
                        "⏸ 待機中",
                    )
                else:
                    # 複数武器タブ時のアクティブ武器バッジ
                    if self._active_preset is not None and len(self._active_preset.weapons) > 1:
                        w_name = self._active_preset.get_weapon_name(self.engine.active_weapon_index)
                        w_fm = QFontMetrics(self._font_small_bold)
                        avail_w = max(24, min(88, right_limit - x - 34))
                        elided_w = w_fm.elidedText(w_name, Qt.TextElideMode.ElideRight, max(16, avail_w - 10))
                        pill_w = min(avail_w, w_fm.horizontalAdvance(elided_w) + 10)
                        if x + pill_w < right_limit - 8:
                            w_rect = QRectF(x, top_y + 3, pill_w, strip_h - 6)
                            w_path = QPainterPath()
                            w_path.addRoundedRect(w_rect, 4, 4)
                            painter.fillPath(w_path, QColor(theme.accent_strong))
                            painter.setPen(QPen(QColor(theme.accent_soft), 1.0))
                            painter.drawPath(w_path)
                            painter.setFont(self._font_small_bold)
                            painter.setPen(QColor(theme.text_on_accent))
                            painter.drawText(w_rect, Qt.AlignmentFlag.AlignCenter, elided_w)
                            x += int(pill_w) + 5

                    if self.engine.is_back_palette_active() and x + 24 < right_limit:
                        back_rect = QRectF(x, top_y + 3, 22, strip_h - 6)
                        back_path = QPainterPath()
                        back_path.addRoundedRect(back_rect, 4, 4)
                        painter.fillPath(back_path, QColor(theme.back_kw_active_bg))
                        painter.setPen(QPen(QColor(theme.back_kw_active_border), 1.0))
                        painter.drawPath(back_path)
                        painter.setFont(self._font_small_bold)
                        painter.setPen(QColor(theme.back_kw_active_text))
                        painter.drawText(back_rect, Qt.AlignmentFlag.AlignCenter, "裏")
                        x += 26

                    pressed = self.engine.get_pressed_badges()
                    if not pressed:
                        painter.setFont(self._font_small_bold)
                        painter.setPen(QColor(theme.text_muted))
                        painter.drawText(
                            QRect(x, top_y, max(10, right_limit - x), strip_h),
                            Qt.AlignmentFlag.AlignVCenter,
                            "—",
                        )
                    else:
                        chip_font = QFont(self.config.font_family, 8, QFont.Weight.Bold)
                        for badge in pressed:
                            if x > right_limit - 28:
                                break
                            used_w = self._draw_badge(
                                painter,
                                badge,
                                x,
                                top_y + 2,
                                strip_h - 4,
                                chip_font,
                                is_held=True,
                                alpha=self.config.opacity,
                                now=now,
                            )
                            x += used_w + 4
            elif not self._click_through:
                painter.setFont(self._font_small_bold)
                painter.setPen(QColor(theme.accent))
                painter.drawText(
                    QRect(x, top_y, max(20, right_limit - x), strip_h),
                    Qt.AlignmentFlag.AlignVCenter,
                    "横読みログ表示エリア",
                )

            top_y += strip_h + 5

        # 横読みカード群の描画領域
        cards_y = top_y
        cards_h = max(48, local_rect.height() - cards_y - 6)
        avail_w = max(40, local_rect.width() - 16)
        entries = self.engine.entries

        if not entries:
            if not self._click_through:
                painter.setFont(self._font_small_bold)
                painter.setPen(QColor(theme.text_secondary))
                painter.drawText(
                    QRect(8, cards_y, avail_w, cards_h),
                    Qt.AlignmentFlag.AlignCenter,
                    "横読みログ（入力すると左 → 右に流れます）",
                )
            painter.restore()
            return

        # 横読みカード内で見切れないようフォントサイズを高さに合わせて安全クランプ
        dur_pt = min(max(8, self.config.font_size - 3), max(8, int(cards_h * 0.13)))
        badge_pt = min(self.config.font_size, max(9, int(cards_h * 0.18)))
        kw_pt = min(max(8, self.config.font_size - 2), max(8, int(cards_h * 0.14)))
        dir_pt = min(max(10, self.config.font_size), max(10, int(cards_h * 0.20)))

        font_dur = QFont("Consolas", dur_pt, QFont.Weight.Bold)
        font_badge = QFont(self.config.font_family, badge_pt, QFont.Weight.Bold)
        font_kw = QFont(self.config.font_family, kw_pt, QFont.Weight.Bold)
        font_dir = QFont(self.config.font_family, dir_pt, QFont.Weight.Bold)

        fm_dur = QFontMetrics(font_dur)
        fm_badge = QFontMetrics(font_badge)
        fm_kw = QFontMetrics(font_kw)

        gap = 10
        min_card_w = 56
        max_card_w = min(142, max(84, avail_w))

        # 新しい入力から遡って横幅に収まるカード群を計測し、左→右（古い→新しい）に並べる
        measured: list[tuple[HistoryEntry, int, str, str, bool]] = []
        used_w = 0
        for entry in entries[:24]:
            duration_text = (
                entry.format_duration(
                    now,
                    mode=self.config.duration_display_mode,
                    fps=self.config.fps_base,
                )
                if self.config.show_frame_count
                else ""
            )
            keyword_text, used_back_kw = (
                self._active_preset.resolve_for_badges_detail(
                    entry.badges,
                    is_back_palette=entry.is_back_palette,
                    weapon_index=entry.weapon_index,
                )
                if self._active_preset is not None
                else ("", False)
            )

            dur_w = (fm_dur.horizontalAdvance(duration_text) + 10) if duration_text else 0
            kw_w = min(max_card_w - 12, fm_kw.horizontalAdvance(keyword_text) + 14) if keyword_text else 0

            # バッジ行の必要幅（2 個以下は横並び、3 個以上は 2 段折り返し想定で幅を抑える）
            badge_widths = [max(26, fm_badge.horizontalAdvance(b.label) + 12) for b in entry.badges[:4]]
            has_dir = self.config.wasd_as_direction and bool(entry.direction)
            dir_w = max(24, int(badge_pt * 1.9)) if has_dir else 0
            if len(badge_widths) <= 2:
                row_items_w = sum(badge_widths) + max(0, len(badge_widths) - 1) * 4
                if has_dir:
                    row_items_w += dir_w + (4 if badge_widths else 0)
            else:
                first_row = badge_widths[:2]
                second_row = badge_widths[2:]
                w1 = sum(first_row) + max(0, len(first_row) - 1) * 4 + (dir_w + 4 if has_dir else 0)
                w2 = sum(second_row) + max(0, len(second_row) - 1) * 4
                row_items_w = max(w1, w2)

            card_w = max(min_card_w, min(max_card_w, max(dur_w, kw_w, row_items_w) + 14))
            needed = card_w + (gap if measured else 0)
            if measured and used_w + needed > avail_w:
                break
            if not measured and card_w > avail_w:
                card_w = avail_w
            measured.append((entry, card_w, duration_text, keyword_text, used_back_kw))
            used_w += needed

        ordered = list(reversed(measured))  # 左: 古い → 右: 最新
        count = len(ordered)

        flush_elapsed: float | None = (
            max(0.0, now - self._idle_flush_started_at)
            if self._idle_flush_started_at is not None
            else None
        )
        sweep_distance = max(140.0, float(avail_w) * 0.65)

        painter.save()
        painter.setClipRect(QRect(6, cards_y - 2, avail_w + 4, cards_h + 4))

        cursor_x = 8.0
        for idx, (entry, card_w, duration_text, keyword_text, used_back_kw) in enumerate(ordered):
            age_index = count - 1 - idx  # 0 = 最新（右端）
            is_newest = age_index == 0

            card_alpha = self.config.opacity
            if self.config.fade_old_rows and count > 1:
                ratio = age_index / max(1, count - 1)
                card_alpha = max(0.40, self.config.opacity * (1.0 - 0.48 * ratio))

            draw_x = cursor_x
            draw_y = float(cards_y)

            if flush_elapsed is not None:
                if self.config.enable_animations:
                    stagger = min(0.16, idx * 0.018)
                    card_t = max(0.0, min(1.0, (flush_elapsed - stagger) / 0.26))
                    eased_out = card_t * card_t * card_t
                    draw_x -= eased_out * sweep_distance
                    card_alpha *= max(0.0, 1.0 - card_t)
                else:
                    card_t = max(0.0, min(1.0, flush_elapsed / 0.22))
                    draw_x -= (card_t * card_t) * (sweep_distance * 0.5)
                    card_alpha *= max(0.0, 1.0 - card_t)

            # カード間の方向区切り矢印「›」
            if idx > 0 and card_alpha > 0.05:
                painter.save()
                painter.setOpacity(card_alpha * 0.65)
                painter.setFont(self._font_small_bold)
                painter.setPen(QColor(theme.text_muted))
                painter.drawText(
                    QRectF(draw_x - gap, draw_y, gap, cards_h),
                    Qt.AlignmentFlag.AlignCenter,
                    "›",
                )
                painter.restore()

            if card_alpha > 0.01:
                self._paint_horizontal_entry_card(
                    painter,
                    entry,
                    QRectF(draw_x, draw_y, float(card_w), float(cards_h)),
                    duration_text=duration_text,
                    keyword_text=keyword_text,
                    used_back_kw=used_back_kw,
                    font_dur=font_dur,
                    font_badge=font_badge,
                    font_kw=font_kw,
                    font_dir=font_dir,
                    now=now,
                    alpha=card_alpha,
                    is_newest=is_newest,
                )

            cursor_x += card_w + gap

        # 無操作クリア時の縦スキャンライン演出（左→右）
        if flush_elapsed is not None and self.config.enable_animations and avail_w > 0:
            scan_p = min(1.0, flush_elapsed / 0.34)
            scan_x = 8.0 + scan_p * avail_w
            scan_alpha = int(145 * (1.0 - scan_p))
            if scan_alpha > 4:
                scan_rect = QRectF(scan_x - 10, cards_y, 20, cards_h)
                scan_grad = QLinearGradient(scan_rect.left(), scan_rect.top(), scan_rect.right(), scan_rect.top())
                scan_base = QColor(theme.accent)
                c0 = QColor(scan_base)
                c0.setAlpha(0)
                c1 = QColor(scan_base)
                c1.setAlpha(scan_alpha)
                scan_grad.setColorAt(0.0, c0)
                scan_grad.setColorAt(0.5, c1)
                scan_grad.setColorAt(1.0, c0)
                painter.fillRect(scan_rect, scan_grad)

        painter.restore()
        painter.restore()

    def _paint_horizontal_entry_card(
        self,
        painter: QPainter,
        entry: HistoryEntry,
        card_rect: QRectF,
        *,
        duration_text: str,
        keyword_text: str,
        used_back_kw: bool,
        font_dur: QFont,
        font_badge: QFont,
        font_kw: QFont,
        font_dir: QFont,
        now: float,
        alpha: float,
        is_newest: bool,
    ) -> None:
        """横読みログの 1 エントリーカード（継続時間＋方向/キーバッジ＋アクションキーワード）を描画する。"""
        theme = self._theme
        anim_on = self.config.enable_animations
        entry_age = max(0.0, now - entry.started_at)
        is_holding = is_newest and entry.ended_at is None

        painter.save()
        effective_alpha = alpha
        if anim_on and is_newest and entry_age < 0.16:
            t = entry_age / 0.16
            eased = 1.0 - (1.0 - t) ** 3
            slide_x = 14.0 * (1.0 - eased)
            effective_alpha = alpha * (0.25 + 0.75 * eased)
            painter.translate(slide_x, 0.0)

        painter.setOpacity(effective_alpha)

        # カード背景と枠線
        card_path = QPainterPath()
        card_path.addRoundedRect(card_rect, 7, 7)
        bg = QColor(theme.surface_bg)
        if is_newest:
            bg = bg.darker(104) if theme.is_light else bg.lighter(118)
            bg.setAlpha(min(245, bg.alpha() + 18))
        painter.fillPath(card_path, bg)

        # 新規入力フラッシュ演出
        if anim_on and entry_age < 0.26:
            flash = 1.0 - (entry_age / 0.26)
            flash_eased = flash * flash
            base_sweep = QColor(theme.back_kw_active_border if entry.is_back_palette else theme.accent)
            flash_grad = QLinearGradient(card_rect.left(), card_rect.top(), card_rect.left(), card_rect.bottom())
            c0 = QColor(base_sweep)
            c0.setAlpha(int(105 * flash_eased))
            c1 = QColor(base_sweep)
            c1.setAlpha(0)
            flash_grad.setColorAt(0.0, c0)
            flash_grad.setColorAt(1.0, c1)
            painter.fillPath(card_path, flash_grad)

        accent_hex = theme.back_kw_active_border if entry.is_back_palette else theme.accent
        border_col = QColor(accent_hex if is_holding else theme.surface_border)
        painter.setPen(QPen(border_col, 1.6 if is_holding else 1.0))
        painter.drawPath(card_path)

        # 最新カード上部のアクセントバー
        if is_newest:
            bar_col = QColor(accent_hex if is_holding else theme.text_muted)
            if anim_on and is_holding:
                pulse = 0.55 + 0.45 * math.sin(now * 8.0)
                glow_col = QColor(accent_hex)
                glow_col.setAlpha(int(110 * pulse))
                painter.fillRect(
                    QRectF(card_rect.left() + 6, card_rect.top() + 1, max(8.0, card_rect.width() - 12), 5.0),
                    glow_col,
                )
            painter.fillRect(
                QRectF(card_rect.left() + 8, card_rect.top() + 2, max(6.0, card_rect.width() - 16), 2.6),
                bar_col,
            )

        inner_left = card_rect.left() + 5.0
        inner_w = max(20.0, card_rect.width() - 10.0)
        y_top = card_rect.top() + 6.0
        y_bottom = card_rect.bottom() - 5.0

        # 1. 上段: 継続時間（フレーム数 / 秒 / ms）
        if duration_text:
            dur_h = max(13.0, min(18.0, card_rect.height() * 0.17))
            dur_rect = QRectF(inner_left, y_top, inner_w, dur_h)
            painter.setFont(font_dur)
            painter.setPen(QColor(theme.accent) if entry.ended_at is None else QColor(theme.text_secondary))
            painter.drawText(dur_rect, Qt.AlignmentFlag.AlignCenter, duration_text)
            y_top += dur_h + 2.0

        # 3. 下段（先に確保）: プリセットアクションキーワード
        kw_rect: QRectF | None = None
        if keyword_text:
            kw_h = max(17.0, min(22.0, card_rect.height() * 0.22))
            kw_rect = QRectF(inner_left, y_bottom - kw_h, inner_w, kw_h)
            y_bottom -= kw_h + 3.0

        # 2. 中段: WASD 方向矢印 + キー／マウス／パッドバッジ群
        mid_h = max(20.0, y_bottom - y_top)
        has_dir = self.config.wasd_as_direction and bool(entry.direction)
        badges = list(entry.badges[:4])

        fm_badge = QFontMetrics(font_badge)
        badge_widths = [max(26, fm_badge.horizontalAdvance(b.label) + 12) for b in badges]
        badge_h = max(18, min(30, int(mid_h - 4)))
        dir_w = max(22, min(30, badge_h))

        two_rows = len(badges) >= 3 and mid_h >= 40.0
        if two_rows:
            row_badge_h = max(16, min(24, int((mid_h - 4.0) / 2.0)))
            row1_badges = badges[:2]
            row1_ws = badge_widths[:2]
            row2_badges = badges[2:]
            row2_ws = badge_widths[2:]

            total_rows_h = row_badge_h * 2 + 3
            r1_y = int(round(y_top + max(0.0, (mid_h - total_rows_h) / 2.0)))
            r2_y = r1_y + row_badge_h + 3

            # Row 1
            r1_total_w = sum(row1_ws) + max(0, len(row1_ws) - 1) * 4 + (dir_w + 4 if has_dir else 0)
            rx = int(round(inner_left + max(0.0, (inner_w - r1_total_w) / 2.0)))
            if has_dir:
                self._draw_horizontal_dir_chip(
                    painter, QRectF(rx, r1_y, dir_w, row_badge_h), entry.direction, font_dir
                )
                rx += dir_w + 4
            for b in row1_badges:
                held = is_holding and self.engine.is_pressed(b.code)
                used_w = self._draw_badge(
                    painter, b, rx, r1_y, row_badge_h, font_badge, is_held=held, alpha=1.0, now=now
                )
                rx += used_w + 4

            # Row 2
            r2_total_w = sum(row2_ws) + max(0, len(row2_ws) - 1) * 4
            rx2 = int(round(inner_left + max(0.0, (inner_w - r2_total_w) / 2.0)))
            for b in row2_badges:
                held = is_holding and self.engine.is_pressed(b.code)
                used_w = self._draw_badge(
                    painter, b, rx2, r2_y, row_badge_h, font_badge, is_held=held, alpha=1.0, now=now
                )
                rx2 += used_w + 4
        else:
            row_y = int(round(y_top + max(0.0, (mid_h - badge_h) / 2.0)))
            shown_badges = badges[:2] if len(badges) > 2 else badges
            shown_ws = badge_widths[: len(shown_badges)]
            total_w = sum(shown_ws) + max(0, len(shown_ws) - 1) * 4 + (dir_w + (4 if shown_ws else 0) if has_dir else 0)
            rx = int(round(inner_left + max(0.0, (inner_w - total_w) / 2.0)))
            if has_dir:
                self._draw_horizontal_dir_chip(
                    painter, QRectF(rx, row_y, dir_w, badge_h), entry.direction, font_dir
                )
                rx += dir_w + 4
            for b in shown_badges:
                if rx > inner_left + inner_w - 18:
                    break
                held = is_holding and self.engine.is_pressed(b.code)
                used_w = self._draw_badge(
                    painter, b, rx, row_y, badge_h, font_badge, is_held=held, alpha=1.0, now=now
                )
                rx += used_w + 4

        # 3. 下段キーワードの描画
        if kw_rect is not None and keyword_text:
            kw_fm = QFontMetrics(font_kw)
            kw_elided = kw_fm.elidedText(
                keyword_text, Qt.TextElideMode.ElideRight, max(18, int(kw_rect.width()) - 8)
            )
            kw_path = QPainterPath()
            kw_path.addRoundedRect(kw_rect, 4, 4)
            if used_back_kw:
                bg_c = QColor(theme.back_kw_active_bg if is_holding else theme.back_kw_bg)
                bd_c = QColor(theme.back_kw_active_border if is_holding else theme.back_kw_border)
                fg_c = QColor(theme.back_kw_active_text if is_holding else theme.back_kw_text)
            else:
                bg_c = QColor(theme.kw_active_bg if is_holding else theme.kw_bg)
                bd_c = QColor(theme.kw_active_border if is_holding else theme.kw_border)
                fg_c = QColor(theme.kw_active_text if is_holding else theme.kw_text)

            painter.fillPath(kw_path, bg_c)
            painter.setPen(QPen(bd_c, 1.2 if is_holding else 1.0))
            painter.drawPath(kw_path)
            painter.setFont(font_kw)
            painter.setPen(fg_c)
            painter.drawText(kw_rect, Qt.AlignmentFlag.AlignCenter, kw_elided)

        painter.restore()

    def _draw_horizontal_dir_chip(
        self,
        painter: QPainter,
        rect: QRectF,
        dir_text: str,
        font: QFont,
    ) -> None:
        theme = self._theme
        dir_path = QPainterPath()
        dir_path.addRoundedRect(rect, 5, 5)
        if self.config.enable_animations:
            grad = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.bottom())
            grad.setColorAt(0.0, QColor(theme.dir_bg_top))
            grad.setColorAt(1.0, QColor(theme.dir_bg_bottom))
            painter.fillPath(dir_path, grad)
        else:
            painter.fillPath(dir_path, QColor(theme.dir_bg_top))
        painter.setPen(QPen(QColor(theme.dir_border), 1.1))
        painter.drawPath(dir_path)
        painter.setFont(font)
        painter.setPen(QColor(theme.dir_text))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, dir_text)

    def _draw_toolbar_button(
        self,
        painter: QPainter,
        rect: QRect,
        text: str,
        *,
        enabled: bool,
        hovered: bool,
        danger: bool = False,
        accent: str = "cyan",
    ) -> None:
        theme = self._theme
        path = QPainterPath()
        path.addRoundedRect(QRectF(rect), 4, 4)
        if not enabled:
            bg = QColor(theme.surface_bg_subtle)
            border = QColor(theme.surface_border)
            fg = QColor(theme.text_muted)
        elif danger:
            bg = QColor(220, 38, 38, 240) if hovered else QColor(153, 27, 27, 225)
            border = QColor("#FCA5A5") if hovered else QColor("#F87171")
            fg = QColor("#FFFFFF")
        elif accent == "amber":
            bg = QColor(217, 119, 6, 235) if hovered else QColor(120, 53, 15, 220)
            border = QColor("#FDE68A") if hovered else QColor("#FBBF24")
            fg = QColor("#FFFFFF") if hovered else QColor("#FEF3C7")
        elif hovered:
            bg = QColor(theme.accent_strong)
            border = QColor(theme.accent_soft)
            fg = QColor(theme.text_on_accent)
        else:
            bg = QColor(theme.key_idle_bg)
            border = QColor(theme.accent)
            fg = QColor(theme.text_primary)

        painter.fillPath(path, bg)
        painter.setPen(QPen(border, 1.1))
        painter.drawPath(path)

        btn_font = QFont(self.config.font_family, 9, QFont.Weight.Bold)
        painter.setFont(btn_font)
        painter.setPen(fg)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _paint_current_pressed_bar(
        self,
        painter: QPainter,
        top_y: int,
        width: int,
        *,
        reserve_right: int = 0,
        now: float = 0.0,
    ) -> int:
        theme = self._theme
        bar_h = _NOW_BAR_HEIGHT
        pressed = self.engine.get_pressed_badges()

        bar_w = max(84, width - 16 - reserve_right)
        bar_rect = QRectF(8, top_y, bar_w, bar_h)
        path = QPainterPath()
        path.addRoundedRect(bar_rect, 6, 6)
        paused = self._is_streamer_recording_paused()
        if paused:
            paused_bg = QColor(254, 243, 199, 235) if theme.is_light else QColor(45, 24, 8, 175)
            paused_border = QColor(217, 119, 6, 190) if theme.is_light else QColor(251, 191, 36, 130)
            painter.fillPath(path, paused_bg)
            painter.setPen(QPen(paused_border, 1.0))
        else:
            painter.fillPath(path, QColor(theme.surface_bg))
            painter.setPen(QPen(QColor(theme.surface_border), 1.0))
        painter.drawPath(path)

        max_x = int(bar_rect.right()) - 6
        x = 14
        painter.setFont(self._font_banner)
        if paused:
            painter.setPen(QColor("#B45309") if theme.is_light else QColor("#FCD34D"))
        else:
            painter.setPen(QColor(theme.text_muted))
        painter.drawText(QRect(x, top_y, 34, bar_h), Qt.AlignmentFlag.AlignVCenter, "NOW")
        x += 36

        if paused:
            painter.setFont(self._font_small_bold)
            painter.setPen(QColor("#92400E") if theme.is_light else QColor("#FEF3C7"))
            painter.drawText(
                QRect(x, top_y, max(10, max_x - x), bar_h),
                Qt.AlignmentFlag.AlignVCenter,
                "⏸ 待機中",
            )
            return top_y + bar_h + 6

        # 複数武器タブがある場合は現在アクティブな武器名バッジを表示
        if self._active_preset is not None and len(self._active_preset.weapons) > 1:
            w_name = self._active_preset.get_weapon_name(self.engine.active_weapon_index)
            w_fm = QFontMetrics(self._font_small_bold)
            avail_w = max(24, min(92, max_x - x - 36))
            elided_w = w_fm.elidedText(w_name, Qt.TextElideMode.ElideRight, max(16, avail_w - 10))
            pill_w = min(avail_w, w_fm.horizontalAdvance(elided_w) + 12)
            if x + pill_w < max_x - 8:
                w_rect = QRectF(x, top_y + 4, pill_w, bar_h - 8)
                w_path = QPainterPath()
                w_path.addRoundedRect(w_rect, 4, 4)
                painter.fillPath(w_path, QColor(theme.accent_strong))
                painter.setPen(QPen(QColor(theme.accent_soft), 1.0))
                painter.drawPath(w_path)
                painter.setFont(self._font_small_bold)
                painter.setPen(QColor(theme.text_on_accent))
                painter.drawText(w_rect, Qt.AlignmentFlag.AlignCenter, elided_w)
                x += int(pill_w) + 5

        # 裏パレット有効中は紫系の「裏」インジケーターを表示
        if self.engine.is_back_palette_active():
            back_rect = QRectF(x, top_y + 4, 24, bar_h - 8)
            back_path = QPainterPath()
            back_path.addRoundedRect(back_rect, 4, 4)
            painter.fillPath(back_path, QColor(theme.back_kw_active_bg))
            painter.setPen(QPen(QColor(theme.back_kw_active_border), 1.0))
            painter.drawPath(back_path)
            painter.setFont(self._font_small_bold)
            painter.setPen(QColor(theme.back_kw_active_text))
            painter.drawText(back_rect, Qt.AlignmentFlag.AlignCenter, "裏")
            x += 29

        if not pressed:
            painter.setFont(self._font_banner)
            painter.setPen(QColor(theme.text_muted))
            painter.drawText(QRect(x, top_y, max(10, max_x - x), bar_h), Qt.AlignmentFlag.AlignVCenter, "—")
        else:
            for badge in pressed:
                w_used = self._draw_badge(
                    painter,
                    badge,
                    x,
                    top_y + 3,
                    bar_h - 6,
                    self._font_now_badge,
                    is_held=True,
                    alpha=self.config.opacity,
                    now=now,
                )
                x += w_used + 5
                if x > max_x - 28:
                    break

        return top_y + bar_h + 6

    def _paint_history_row(
        self,
        painter: QPainter,
        entry: HistoryEntry,
        y: int,
        row_h: int,
        width: int,
        now: float,
        alpha: float,
        is_newest: bool,
    ) -> None:
        theme = self._theme
        painter.save()

        anim_on = self.config.enable_animations
        entry_age = max(0.0, now - entry.started_at)
        effective_alpha = alpha

        # グラフィカルアニメーション ON 時: スライドイン・フェードイン・テーマハイライト
        if anim_on:
            if entry_age < 0.18:
                t = entry_age / 0.18
                eased = 1.0 - (1.0 - t) ** 3
                slide_x = -18.0 * (1.0 - eased)
                effective_alpha = alpha * (0.25 + 0.75 * eased)
                painter.translate(slide_x, 0.0)

        painter.setOpacity(effective_alpha)

        if anim_on and entry_age < 0.26:
            flash = 1.0 - (entry_age / 0.26)
            flash_eased = flash * flash
            sweep_rect = QRectF(6, y + 1, max(20, width - 12), row_h - 2)
            sweep_path = QPainterPath()
            sweep_path.addRoundedRect(sweep_rect, 6, 6)
            grad = QLinearGradient(sweep_rect.left(), sweep_rect.top(), sweep_rect.right(), sweep_rect.top())
            base_sweep = QColor(theme.back_kw_active_border if entry.is_back_palette else theme.accent)
            c0 = QColor(base_sweep)
            c0.setAlpha(int((105 if entry.is_back_palette else 95) * flash_eased))
            c1 = QColor(base_sweep)
            c1.setAlpha(int((45 if entry.is_back_palette else 40) * flash_eased))
            c2 = QColor(base_sweep)
            c2.setAlpha(0)
            grad.setColorAt(0.0, c0)
            grad.setColorAt(0.45, c1)
            grad.setColorAt(1.0, c2)
            painter.fillPath(sweep_path, grad)

        x = 10

        # 最新行の左端にアクセントラインを表示
        if is_newest:
            is_holding = entry.ended_at is None
            if anim_on and is_holding:
                pulse = 0.55 + 0.45 * math.sin(now * 8.0)
                glow_color = QColor(
                    theme.back_kw_active_border if entry.is_back_palette else theme.accent
                )
                glow_color.setAlpha(int(115 * pulse))
                painter.fillRect(QRect(2, y + 2, 7, row_h - 4), glow_color)
            accent_color = (
                QColor(theme.back_kw_active_border)
                if (is_holding and entry.is_back_palette)
                else QColor(theme.accent)
            ) if is_holding else QColor(theme.text_muted)
            painter.fillRect(QRect(4, y + 4, 3, row_h - 8), accent_color)

        # 1. フレーム数 / 秒 / ミリ秒表示（設定した FPS・単位・フォントサイズに合わせて幅を自動拡張）
        if self.config.show_frame_count:
            duration_text = entry.format_duration(
                now,
                mode=self.config.duration_display_mode,
                fps=self.config.fps_base,
            )
            painter.setFont(self._font_frame)
            fm = self._fm_frame

            if self.config.duration_display_mode == "milliseconds":
                base_min_w = max(52, int(self.config.font_size * 4.1))
            elif self.config.duration_display_mode == "seconds":
                base_min_w = max(48, int(self.config.font_size * 3.8))
            else:
                base_min_w = max(42, int(self.config.font_size * 3.3))

            frame_w = max(base_min_w, fm.horizontalAdvance(duration_text) + 12)
            frame_rect = QRect(x, y + 3, frame_w, row_h - 6)
            path = QPainterPath()
            path.addRoundedRect(QRectF(frame_rect), 4, 4)
            painter.fillPath(path, QColor(theme.surface_bg))
            if anim_on and entry.ended_at is None:
                active_border = QColor(theme.accent)
                active_border.setAlpha(170)
                painter.setPen(QPen(active_border, 1.0))
                painter.drawPath(path)
            painter.setPen(
                QColor(theme.accent) if entry.ended_at is None else QColor(theme.text_secondary)
            )
            painter.drawText(frame_rect, Qt.AlignmentFlag.AlignCenter, duration_text)
            x += frame_w + 6

        # 2. WASD 8方向矢印カラム（フォントサイズに合わせて幅を自動拡張）
        if self.config.wasd_as_direction:
            dir_text = entry.direction or "・"
            dir_w = max(26, int(self.config.font_size * 2.0))
            dir_rect = QRect(x, y + 3, dir_w, row_h - 6)
            dir_path = QPainterPath()
            dir_path.addRoundedRect(QRectF(dir_rect), 5, 5)
            is_neutral = dir_text == "・"
            if is_neutral:
                painter.fillPath(dir_path, QColor(theme.surface_bg_subtle))
                painter.setPen(QColor(theme.text_muted))
            else:
                if anim_on:
                    dir_grad = QLinearGradient(dir_rect.left(), dir_rect.top(), dir_rect.left(), dir_rect.bottom())
                    dir_grad.setColorAt(0.0, QColor(theme.dir_bg_top))
                    dir_grad.setColorAt(1.0, QColor(theme.dir_bg_bottom))
                    painter.fillPath(dir_path, dir_grad)
                else:
                    painter.fillPath(dir_path, QColor(theme.dir_bg_top))
                painter.setPen(QPen(QColor(theme.dir_border), 1.2))
                painter.drawPath(dir_path)
                painter.setPen(QColor(theme.dir_text))

            painter.setFont(self._font_dir)
            painter.drawText(dir_rect, Qt.AlignmentFlag.AlignCenter, dir_text)
            x += dir_w + 6

        # 3. プリセットのアクションキーワード（ログの一番右側に表示・武器タブ＆表/裏対応）を先に幅計算
        keyword_text, used_back_kw = (
            self._active_preset.resolve_for_badges_detail(
                entry.badges,
                is_back_palette=entry.is_back_palette,
                weapon_index=entry.weapon_index,
            )
            if self._active_preset is not None
            else ("", False)
        )
        badges_right_limit = width - 10
        kw_rect: QRectF | None = None
        kw_elided = ""

        if keyword_text:
            kw_fm = self._fm_kw
            max_kw_w = max(64, int((width - x - 18) * 0.55))
            kw_elided = kw_fm.elidedText(
                keyword_text, Qt.TextElideMode.ElideRight, max(24, max_kw_w - 14)
            )
            kw_box_w = min(max_kw_w, kw_fm.horizontalAdvance(kw_elided) + 14)
            kw_x = width - 10 - kw_box_w
            if kw_x > x + 32:
                kw_rect = QRectF(kw_x, y + 3, kw_box_w, row_h - 6)
                badges_right_limit = int(kw_x) - 6

        # 4. キー・マウスバッジ群
        for badge in entry.badges:
            if x >= badges_right_limit - 24:
                break
            is_held = is_newest and entry.ended_at is None and self.engine.is_pressed(badge.code)
            used_w = self._draw_badge(
                painter,
                badge,
                x,
                y + 3,
                row_h - 6,
                self._font_badge,
                is_held=is_held,
                alpha=1.0,
                now=now,
            )
            x += used_w + 5

        # 5. 右端アクションキーワードの描画（裏パレット専用アクションは紫系で区別）
        if kw_rect is not None and kw_elided:
            is_active_row = is_newest and entry.ended_at is None
            kw_path = QPainterPath()
            kw_path.addRoundedRect(kw_rect, 5, 5)
            if used_back_kw:
                bg_color = QColor(theme.back_kw_active_bg if is_active_row else theme.back_kw_bg)
                border_color = QColor(theme.back_kw_active_border if is_active_row else theme.back_kw_border)
                text_color = QColor(theme.back_kw_active_text if is_active_row else theme.back_kw_text)
            else:
                bg_color = QColor(theme.kw_active_bg if is_active_row else theme.kw_bg)
                border_color = QColor(theme.kw_active_border if is_active_row else theme.kw_border)
                text_color = QColor(theme.kw_active_text if is_active_row else theme.kw_text)

            if anim_on and is_active_row:
                pulse = 0.55 + 0.45 * math.sin(now * 8.0)
                glow_rect = kw_rect.adjusted(-1.2, -1.2, 1.2, 1.2)
                glow_path = QPainterPath()
                glow_path.addRoundedRect(glow_rect, 6, 6)
                glow_pen_color = QColor(border_color)
                glow_pen_color.setAlpha(int(110 * pulse))
                painter.setPen(QPen(glow_pen_color, 2.2))
                painter.drawPath(glow_path)

            if anim_on:
                kw_grad = QLinearGradient(kw_rect.left(), kw_rect.top(), kw_rect.left(), kw_rect.bottom())
                top_c = bg_color.lighter(112)
                bot_c = bg_color.darker(108)
                top_c.setAlpha(bg_color.alpha())
                bot_c.setAlpha(bg_color.alpha())
                kw_grad.setColorAt(0.0, top_c)
                kw_grad.setColorAt(1.0, bot_c)
                painter.fillPath(kw_path, kw_grad)
            else:
                painter.fillPath(kw_path, bg_color)

            painter.setPen(QPen(border_color, 1.3 if is_active_row else 1.0))
            painter.drawPath(kw_path)

            painter.setFont(self._font_kw)
            painter.setPen(text_color)
            painter.drawText(kw_rect, Qt.AlignmentFlag.AlignCenter, kw_elided)

        painter.restore()

    def _draw_badge(
        self,
        painter: QPainter,
        badge: KeyBadge,
        x: int,
        y: int,
        height: int,
        font: QFont,
        *,
        is_held: bool,
        alpha: float,
        now: float = 0.0,
    ) -> int:
        theme = self._theme
        bg_hex, held_bg_hex, border_hex, text_hex = theme.category_colors.get(
            badge.category,
            theme.category_colors[KeyCategory.ACTION],
        )
        painter.setFont(font)
        fm = QFontMetrics(font)
        text_w = fm.horizontalAdvance(badge.label)
        badge_w = max(28, text_w + 14)

        rect = QRectF(x, y, badge_w, height)
        path = QPainterPath()
        path.addRoundedRect(rect, 5, 5)

        bg_color = QColor(held_bg_hex if is_held else bg_hex)
        border_color = QColor(border_hex)
        text_color = QColor(theme.held_badge_text if is_held else text_hex)

        if alpha < 1.0:
            bg_color.setAlphaF(bg_color.alphaF() * alpha)
            border_color.setAlphaF(border_color.alphaF() * alpha)

        if self.config.enable_animations:
            # 押下中のパルス発光ボーダー
            if is_held:
                pulse = 0.5 + 0.5 * math.sin(now * 8.0)
                glow_rect = rect.adjusted(-1.2, -1.2, 1.2, 1.2)
                glow_path = QPainterPath()
                glow_path.addRoundedRect(glow_rect, 6, 6)
                glow_color = QColor(border_color)
                glow_color.setAlpha(int((85 + 90 * pulse) * alpha))
                painter.setPen(QPen(glow_color, 2.4))
                painter.drawPath(glow_path)

            # 立体的なキーキャップ風グラデーション塗り
            grad = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.bottom())
            top_color = bg_color.lighter(118)
            bottom_color = bg_color.darker(112)
            top_color.setAlpha(bg_color.alpha())
            bottom_color.setAlpha(bg_color.alpha())
            grad.setColorAt(0.0, top_color)
            grad.setColorAt(1.0, bottom_color)
            painter.fillPath(path, grad)

            # 上辺ハイライト
            hi_alpha = int((75 if is_held else (36 if theme.is_light else 42)) * alpha)
            painter.setPen(QPen(QColor(255, 255, 255, hi_alpha), 0.9))
            painter.drawLine(
                QPoint(int(rect.left()) + 4, int(rect.top()) + 1),
                QPoint(int(rect.right()) - 4, int(rect.top()) + 1),
            )
        else:
            painter.fillPath(path, bg_color)

        painter.setPen(QPen(border_color, 1.8 if is_held else 1.1))
        painter.drawPath(path)

        painter.setPen(text_color)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, badge.label)
        return int(badge_w)
