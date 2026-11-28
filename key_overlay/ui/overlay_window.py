"""PySide6 製の格ゲー風キーディスプレイ透過オーバーレイウィンドウ。

主な機能:
- 最前面・背景完全透過・クリック透過（Win32 拡張スタイル併用）
- 60fps QPainter カスタム描画（低負荷・高視認性バッジ）
- システムトレイ常駐メニューからの設定切替・配置調整モード（ドラッグ移動＆リサイズ）
"""

from __future__ import annotations

from pathlib import Path
import queue
import sys
import time
from typing import Callable

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from ..config import (
    FONT_SIZE_MAX,
    FONT_SIZE_MIN,
    OverlayConfig,
    compute_max_rows_for_height,
    compute_row_height_for_font,
)
from ..history import KeyHistoryEngine
from ..logger import JsonlInputLogger
from ..models import HistoryEntry, InputEvent, KeyBadge, KeyCategory
from ..presets import ActionPreset, PresetManager
from ..win32_window import (
    apply_floating_button_style,
    apply_overlay_window_style,
    keep_window_topmost,
)
from .preset_dialog import PresetEditorDialog

# カテゴリ別カラーパレット: (通常背景, 押下中背景, 枠線色, 文字色)
_CATEGORY_COLORS: dict[KeyCategory, tuple[str, str, str, str]] = {
    KeyCategory.MOVEMENT: ("#D90C2438", "#F00EA5E9", "#38BDF8", "#E0F2FE"),
    KeyCategory.MOUSE: ("#D93B1F06", "#F0D97706", "#F59E0B", "#FEF3C7"),
    KeyCategory.WHEEL: ("#D9063326", "#F010B981", "#34D399", "#D1FAE5"),
    KeyCategory.MODIFIER: ("#D9261645", "#F07C3AED", "#A78BFA", "#EDE9FE"),
    KeyCategory.ACTION: ("#D9182030", "#F0475569", "#94A3B8", "#F8FAFC"),
    KeyCategory.GAMEPAD: ("#D93F1025", "#F0E11D48", "#FB7185", "#FFE4E6"),
}

_RESIZE_HANDLE_SIZE = 18
_LOCK_BTN_WIDTH = 76
_LOCK_BTN_HEIGHT = 28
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


class LockToggleOverlayButton(QWidget):
    """ロック中でも常時クリック可能な独立フローティング切替ボタン。

    メインのオーバーレイ本体は `WS_EX_TRANSPARENT` でゲームへクリック貫通させつつ、
    右上に追従するこの小さなウィンドウだけはクリックを受け取れるようにする。
    """

    def __init__(
        self,
        *,
        font_family: str,
        on_toggle: Callable[[], None],
        on_context_menu: Callable[[QPoint], None],
    ) -> None:
        super().__init__()
        self._font_family = font_family
        self._on_toggle = on_toggle
        self._on_context_menu = on_context_menu
        self._locked = True
        self._hovered = False

        self.setWindowTitle("NGS Key Display Lock Toggle")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(_LOCK_BTN_WIDTH, _LOCK_BTN_HEIGHT)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("左クリック: ロック / 解除切替\n右クリック: 設定メニュー")

    def set_locked(self, locked: bool) -> None:
        self._locked = locked
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        apply_floating_button_style(int(self.winId()))

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self._hovered = True
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        self._hovered = False
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_toggle()
        elif event.button() == Qt.MouseButton.RightButton:
            self._on_context_menu(event.globalPosition().toPoint())

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        path = QPainterPath()
        path.addRoundedRect(rect, 6, 6)

        if self._locked:
            if self._hovered:
                bg = QColor(14, 116, 144, 235)
                border = QColor("#38BDF8")
                text_color = QColor("#FFFFFF")
                label = "🔓 解除"
            else:
                bg = QColor(15, 23, 42, 130)
                border = QColor(148, 163, 184, 120)
                text_color = QColor(203, 213, 225, 190)
                label = "🔒 ロック"
        else:
            bg = QColor(2, 132, 199, 245 if self._hovered else 220)
            border = QColor("#7DD3FC")
            text_color = QColor("#FFFFFF")
            label = "🔒 完了"

        painter.fillPath(path, bg)
        painter.setPen(QPen(border, 1.3))
        painter.drawPath(path)

        font = QFont(self._font_family, 9, QFont.Weight.Bold)
        painter.setFont(font)
        painter.setPen(text_color)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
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
        self.engine = KeyHistoryEngine(config)
        self.preset_manager = PresetManager(presets_dir)
        self._active_preset: ActionPreset | None = self.preset_manager.get(
            self.config.active_preset
        )
        self._sync_preset_to_engine()
        self._event_queue: queue.Queue[InputEvent] = queue.Queue()

        self._click_through = config.click_through
        self._dragging = False
        self._resizing = False
        self._drag_offset = QPoint()
        self._resize_start_pos = QPoint()
        self._resize_start_size = (config.width, config.height)
        self._topmost_tick = 0
        self._font_minus_rect = QRect()
        self._font_plus_rect = QRect()
        self._quit_btn_rect = QRect()
        self._preset_select_rect = QRect()
        self._preset_edit_rect = QRect()
        self._hovered_btn: str | None = None

        self._setup_window()
        self._setup_tray()
        self._lock_button = LockToggleOverlayButton(
            font_family=self.config.font_family,
            on_toggle=self._on_lock_button_clicked,
            on_context_menu=self._on_lock_button_context_menu,
        )
        self._lock_button.set_locked(self._click_through)
        self._setup_timers()

    def enqueue_event(self, event: InputEvent) -> None:
        """バックグラウンドの InputProvider スレッドから安全にイベントを受け取る。"""
        self._event_queue.put_nowait(event)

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
        self.setMouseTracking(True)
        self.setGeometry(self.config.x, self.config.y, self.config.width, self.config.height)
        self.setMinimumSize(220, 160)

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
        self.config.width = self.width()
        self.config.height = self.height()
        self._sync_layout_metrics()
        self._sync_lock_button()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._lock_button.hide()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._lock_button.close()
        super().closeEvent(event)

    def _sync_layout_metrics(self) -> None:
        """現在のフォントサイズとウィンドウ縦幅に合わせて行高と最大ログ行数を自動調整する。"""
        self.config.row_height = compute_row_height_for_font(self.config.font_size)
        self.config.max_rows = compute_max_rows_for_height(self.height(), self.config.row_height)
        self.engine.sync_max_rows()

    def _change_font_size(self, delta: int) -> None:
        new_size = max(FONT_SIZE_MIN, min(FONT_SIZE_MAX, self.config.font_size + delta))
        if new_size == self.config.font_size:
            return
        self.config.font_size = new_size
        self._sync_layout_metrics()
        self.config.save(self.config_path)
        self.update()

    def _sync_lock_button(self, *, show: bool = False) -> None:
        btn_x = self.x() + self.width() - _LOCK_BTN_WIDTH - 8
        btn_y = self.y() + 8
        self._lock_button.move(btn_x, btn_y)
        self._lock_button.set_locked(self._click_through)
        if show or self.isVisible():
            if not self._lock_button.isVisible():
                self._lock_button.show()
            keep_window_topmost(int(self._lock_button.winId()))

    def _on_lock_button_clicked(self) -> None:
        next_edit = self._click_through
        self._act_edit_mode.setChecked(next_edit)
        self._on_toggle_edit_mode(next_edit)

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

    def _setup_timers(self) -> None:
        # 60fps で入力キューを消化し、フレーム数カウントを滑らかに再描画
        self._frame_timer = QTimer(self)
        self._frame_timer.setInterval(16)
        self._frame_timer.timeout.connect(self._on_tick)
        self._frame_timer.start()

    def _setup_tray(self) -> None:
        self._tray = QSystemTrayIcon(_create_tray_icon(), self)
        self._tray.setToolTip("NGS Key Display Overlay (クリックで配置調整を切替)")

        self._tray_menu = QMenu(self)
        menu = self._tray_menu

        self._act_edit_mode = QAction("配置調整モード（ドラッグ移動・リサイズ）", self)
        self._act_edit_mode.setCheckable(True)
        self._act_edit_mode.setChecked(not self._click_through)
        self._act_edit_mode.triggered.connect(self._on_toggle_edit_mode)
        menu.addAction(self._act_edit_mode)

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

        act_frames = QAction("継続フレーム数 (60fps) を表示", self)
        act_frames.setCheckable(True)
        act_frames.setChecked(self.config.show_frame_count)
        act_frames.triggered.connect(self._on_toggle_frames)
        menu.addAction(act_frames)

        # プリセット（特定キー → アクションキーワード）サブメニュー
        self._preset_menu = menu.addMenu("プリセット")
        self._preset_group: QActionGroup | None = None
        self._rebuild_preset_menu()

        menu.addSeparator()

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
        else:
            self.engine.set_back_palette_config(set())

    def _select_preset(self, preset_id: str) -> None:
        self.config.active_preset = preset_id
        self._active_preset = self.preset_manager.get(preset_id)
        self._sync_preset_to_engine()
        self.config.save(self.config_path)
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
                self.config.save(self.config_path)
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
            next_edit = self._click_through
            self._act_edit_mode.setChecked(next_edit)
            self._on_toggle_edit_mode(next_edit)

    def _on_toggle_edit_mode(self, edit_mode: bool) -> None:
        self._click_through = not edit_mode
        self.config.click_through = self._click_through
        self._apply_click_through_style()
        if self._click_through:
            self._hovered_btn = None
            self.unsetCursor()
            self._save_geometry_and_config()
        else:
            self.raise_()
        self._sync_lock_button()
        self.update()

    def _on_toggle_wasd_direction(self, checked: bool) -> None:
        self.config.wasd_as_direction = checked
        self.config.save(self.config_path)
        self.update()

    def _on_toggle_dir_only(self, checked: bool) -> None:
        self.config.show_direction_only_changes = checked
        self.config.save(self.config_path)
        self.update()

    def _on_toggle_newest_top(self, checked: bool) -> None:
        self.config.newest_on_top = checked
        self.config.save(self.config_path)
        self.update()

    def _on_toggle_pressed_bar(self, checked: bool) -> None:
        self.config.show_current_pressed_bar = checked
        self.config.save(self.config_path)
        self.update()

    def _on_toggle_frames(self, checked: bool) -> None:
        self.config.show_frame_count = checked
        self.config.save(self.config_path)
        self.update()

    def _set_bg_alpha(self, alpha: int) -> None:
        self.config.panel_background_alpha = alpha
        self.config.save(self.config_path)
        self.update()

    def _on_clear_history(self) -> None:
        self.engine.clear()
        self.update()

    def _on_quit(self) -> None:
        self._save_geometry_and_config()
        self._lock_button.close()
        self._tray.hide()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def _save_geometry_and_config(self) -> None:
        geo = self.geometry()
        self.config.x = geo.x()
        self.config.y = geo.y()
        self.config.width = geo.width()
        self.config.height = geo.height()
        self._sync_layout_metrics()
        self.config.save(self.config_path)

    def _on_tick(self) -> None:
        changed = False
        while True:
            try:
                ev = self._event_queue.get_nowait()
            except queue.Empty:
                break
            if self.engine.process_event(ev):
                changed = True
            if self.event_logger is not None:
                kw = (
                    self._active_preset.resolve_single_code(
                        ev.code,
                        ev.label,
                        is_back_palette=self.engine.is_back_palette_active(),
                    )
                    if self._active_preset is not None
                    else ""
                )
                self.event_logger.write(ev, keyword=kw)

        # 現在進行中（ホールド中）の行がある場合はフレーム数カウントを毎フレーム更新
        entries = self.engine.entries
        has_active_hold = bool(entries and entries[0].ended_at is None)
        if changed or has_active_hold:
            self.update()

        # 約 1 秒ごとに最前面属性を軽くリフレッシュ（仮想フルスクリーン復帰対策）
        self._topmost_tick += 1
        if self._topmost_tick >= 60:
            self._topmost_tick = 0
            if self._click_through:
                keep_window_topmost(int(self.winId()))
            if self._lock_button.isVisible():
                keep_window_topmost(int(self._lock_button.winId()))

    # --- 配置調整モード時のドラッグ移動・リサイズ・フォントサイズ変更 ---
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._click_through:
            return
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

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._click_through:
            return
        global_pos = event.globalPosition().toPoint()
        if self._resizing:
            delta = global_pos - self._resize_start_pos
            new_w = max(220, self._resize_start_size[0] + delta.x())
            new_h = max(160, self._resize_start_size[1] + delta.y())
            self.resize(new_w, new_h)
            return
        if self._dragging:
            self.move(global_pos - self._drag_offset)
            return

        pos = event.position().toPoint()
        hovered: str | None = None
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
        elif (
            pos.x() >= self.width() - _RESIZE_HANDLE_SIZE
            and pos.y() >= self.height() - _RESIZE_HANDLE_SIZE
        ):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        else:
            self.setCursor(Qt.CursorShape.OpenHandCursor)

        if hovered != self._hovered_btn:
            self._hovered_btn = hovered
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        if self._hovered_btn is not None:
            self._hovered_btn = None
            self.update()
        if not self._dragging and not self._resizing:
            self.unsetCursor()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._dragging or self._resizing:
            self._dragging = False
            self._resizing = False
            self._save_geometry_and_config()

    # --- カスタム描画 (格ゲー風キーディスプレイ) ---
    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        rect = self.rect()
        now = time.monotonic()

        # 背景パネル（完全透過 or 半透明暗背景）
        bg_alpha = self.config.panel_background_alpha
        if not self._click_through:
            bg_alpha = max(bg_alpha, 130)
        if bg_alpha > 0:
            panel_path = QPainterPath()
            panel_path.addRoundedRect(QRectF(rect.adjusted(2, 2, -2, -2)), 10, 10)
            painter.fillPath(panel_path, QColor(10, 14, 24, bg_alpha))

        # 配置調整モードの枠線・ガイド・各種ツールバー（ロック時はすべて非表示）
        top_y = 8
        btn_reserve = _LOCK_BTN_WIDTH + _LOCK_BTN_GAP
        if not self._click_through:
            pen = QPen(QColor("#38BDF8"), 2.0, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 10, 10)

            banner_w = max(80, rect.width() - 16 - btn_reserve)
            banner_rect = QRectF(8, top_y, banner_w, _LOCK_BTN_HEIGHT)
            banner_path = QPainterPath()
            banner_path.addRoundedRect(banner_rect, 6, 6)
            painter.fillPath(banner_path, QColor(14, 165, 233, 195))
            banner_font = QFont(self.config.font_family, 9, QFont.Weight.Bold)
            painter.setFont(banner_font)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(
                banner_rect,
                Qt.AlignmentFlag.AlignCenter,
                "調整中: ドラッグ / 右下リサイズ",
            )
            top_y += _LOCK_BTN_HEIGHT + 6

            # フォントサイズ変更＆終了ツールバー（配置調整中のみ表示）
            top_y = self._paint_edit_toolbar(painter, top_y, rect.width())

            # プリセット選択＆編集ツールバー（配置調整中のみ表示）
            top_y = self._paint_preset_toolbar(painter, top_y, rect.width())

            # 右下リサイズハンドル
            painter.setPen(QPen(QColor("#38BDF8"), 2.0))
            w, h = rect.width(), rect.height()
            painter.drawLine(w - 14, h - 4, w - 4, h - 14)
            painter.drawLine(w - 9, h - 4, w - 4, h - 9)
        else:
            self._font_minus_rect = QRect()
            self._font_plus_rect = QRect()
            self._quit_btn_rect = QRect()
            self._preset_select_rect = QRect()
            self._preset_edit_rect = QRect()
            self._hovered_btn = None

        # 現在押下中バー（ロック中は右上のフローティングボタンと横並びにする）
        if self.config.show_current_pressed_bar:
            reserve_right = btn_reserve if self._click_through else 0
            top_y = self._paint_current_pressed_bar(
                painter,
                top_y,
                rect.width(),
                reserve_right=reserve_right,
            )
        elif self._click_through:
            # NOW バー非表示時はロックボタンの下から履歴を描画して重なりを防ぐ
            top_y += _LOCK_BTN_HEIGHT + 6

        # 格ゲー風キー履歴リスト描画
        entries = self.engine.entries
        row_h = self.config.row_height
        available_h = max(0, rect.height() - top_y - 8)
        visible_count = min(len(entries), self.config.max_rows, max(1, available_h // row_h))
        visible_entries = entries[:visible_count]

        if not self.config.newest_on_top:
            visible_entries = list(reversed(visible_entries))

        for idx, entry in enumerate(visible_entries):
            age_index = idx if self.config.newest_on_top else (len(visible_entries) - 1 - idx)
            row_alpha = self.config.opacity
            if self.config.fade_old_rows and visible_count > 1:
                ratio = age_index / max(1, visible_count - 1)
                row_alpha = max(0.35, self.config.opacity * (1.0 - 0.50 * ratio))

            y = top_y + idx * row_h
            is_newest = age_index == 0
            self._paint_history_row(painter, entry, y, row_h, rect.width(), now, row_alpha, is_newest)

        painter.end()

    def _paint_edit_toolbar(self, painter: QPainter, top_y: int, width: int) -> int:
        """配置調整モード専用のフォントサイズ調整・最大行数・終了ボタンバーを描画する。"""
        bar_h = 28
        bar_rect = QRectF(8, top_y, width - 16, bar_h)
        bar_path = QPainterPath()
        bar_path.addRoundedRect(bar_rect, 6, 6)
        painter.fillPath(bar_path, QColor(15, 23, 42, 215))
        painter.setPen(QPen(QColor(56, 189, 248, 150), 1.0))
        painter.drawPath(bar_path)

        label_font = QFont(self.config.font_family, 9, QFont.Weight.Bold)
        painter.setFont(label_font)
        painter.setPen(QColor("#CBD5E1"))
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
        painter.setPen(QColor("#F8FAFC"))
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
            painter.setPen(QColor("#7DD3FC"))
            painter.drawText(
                QRect(x, top_y, remain_w, bar_h),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                f"最大{self.config.max_rows}行",
            )

        return top_y + bar_h + 6

    def _paint_preset_toolbar(self, painter: QPainter, top_y: int, width: int) -> int:
        """配置調整モード専用のプリセット選択＆編集バーを描画する。"""
        bar_h = 28
        bar_rect = QRectF(8, top_y, width - 16, bar_h)
        bar_path = QPainterPath()
        bar_path.addRoundedRect(bar_rect, 6, 6)
        painter.fillPath(bar_path, QColor(15, 23, 42, 215))
        painter.setPen(QPen(QColor(251, 191, 36, 150), 1.0))
        painter.drawPath(bar_path)

        btn_h = 22
        btn_y = top_y + (bar_h - btn_h) // 2

        label_font = QFont(self.config.font_family, 8, QFont.Weight.Bold)
        painter.setFont(label_font)
        painter.setPen(QColor("#FDE68A"))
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
        painter.fillPath(
            select_path,
            QColor(51, 65, 85, 235) if is_sel_hover else QColor(30, 41, 59, 230),
        )
        painter.setPen(
            QPen(QColor("#FCD34D") if is_sel_hover else QColor(251, 191, 36, 160), 1.1)
        )
        painter.drawPath(select_path)

        preset_name = self._active_preset.name if self._active_preset is not None else "なし"
        sel_font = QFont(self.config.font_family, 8, QFont.Weight.Bold)
        painter.setFont(sel_font)
        fm = QFontMetrics(sel_font)
        elided_name = fm.elidedText(preset_name, Qt.TextElideMode.ElideRight, max(20, select_w - 22))
        painter.setPen(QColor("#FEF3C7") if self._active_preset is not None else QColor("#94A3B8"))
        painter.drawText(
            QRect(x + 6, btn_y, max(16, select_w - 20), btn_h),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            elided_name,
        )
        painter.setPen(QColor("#FBBF24"))
        painter.drawText(
            QRect(x + select_w - 16, btn_y, 14, btn_h),
            Qt.AlignmentFlag.AlignCenter,
            "▾",
        )

        return top_y + bar_h + 6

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
        path = QPainterPath()
        path.addRoundedRect(QRectF(rect), 4, 4)
        if not enabled:
            bg = QColor(30, 41, 59, 120)
            border = QColor(71, 85, 105, 120)
            fg = QColor("#475569")
        elif danger:
            bg = QColor(220, 38, 38, 240) if hovered else QColor(127, 29, 29, 225)
            border = QColor("#FCA5A5") if hovered else QColor("#F87171")
            fg = QColor("#FFFFFF")
        elif accent == "amber":
            bg = QColor(217, 119, 6, 235) if hovered else QColor(69, 42, 8, 225)
            border = QColor("#FDE68A") if hovered else QColor("#FBBF24")
            fg = QColor("#FFFFFF") if hovered else QColor("#FEF3C7")
        elif hovered:
            bg = QColor(14, 165, 233, 230)
            border = QColor("#7DD3FC")
            fg = QColor("#FFFFFF")
        else:
            bg = QColor(30, 41, 59, 230)
            border = QColor("#38BDF8")
            fg = QColor("#E0F2FE")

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
    ) -> int:
        bar_h = _LOCK_BTN_HEIGHT
        pressed = self.engine.get_pressed_badges()

        bar_w = max(100, width - 16 - reserve_right)
        bar_rect = QRectF(8, top_y, bar_w, bar_h)
        path = QPainterPath()
        path.addRoundedRect(bar_rect, 6, 6)
        painter.fillPath(path, QColor(15, 23, 42, 165))
        painter.setPen(QPen(QColor(148, 163, 184, 90), 1.0))
        painter.drawPath(path)

        max_x = int(bar_rect.right()) - 6
        x = 14
        label_font = QFont(self.config.font_family, 9, QFont.Weight.Bold)
        painter.setFont(label_font)
        painter.setPen(QColor("#94A3B8"))
        painter.drawText(QRect(x, top_y, 34, bar_h), Qt.AlignmentFlag.AlignVCenter, "NOW")
        x += 36

        # 裏パレット有効中は紫色の「裏」インジケーターを表示
        if self.engine.is_back_palette_active():
            back_rect = QRectF(x, top_y + 4, 24, bar_h - 8)
            back_path = QPainterPath()
            back_path.addRoundedRect(back_rect, 4, 4)
            painter.fillPath(back_path, QColor(126, 34, 206, 235))
            painter.setPen(QPen(QColor("#D8B4FE"), 1.0))
            painter.drawPath(back_path)
            back_font = QFont(self.config.font_family, 8, QFont.Weight.Bold)
            painter.setFont(back_font)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(back_rect, Qt.AlignmentFlag.AlignCenter, "裏")
            x += 29

        if not pressed:
            painter.setFont(label_font)
            painter.setPen(QColor("#64748B"))
            painter.drawText(QRect(x, top_y, max(10, max_x - x), bar_h), Qt.AlignmentFlag.AlignVCenter, "—")
        else:
            badge_font = QFont(
                self.config.font_family,
                max(9, min(13, self.config.font_size - 2)),
                QFont.Weight.Bold,
            )
            for badge in pressed:
                w_used = self._draw_badge(
                    painter,
                    badge,
                    x,
                    top_y + 3,
                    bar_h - 6,
                    badge_font,
                    is_held=True,
                    alpha=self.config.opacity,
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
        painter.save()
        painter.setOpacity(alpha)

        x = 10

        # 最新行の左端にアクセントラインを表示
        if is_newest:
            accent_color = QColor("#38BDF8") if entry.ended_at is None else QColor("#64748B")
            painter.fillRect(QRect(4, y + 4, 3, row_h - 8), accent_color)

        # 1. フレーム数（60fps 基準・フォントサイズに合わせて幅を自動拡張）
        if self.config.show_frame_count:
            frames = entry.duration_frames(now, fps=self.config.fps_base)
            frame_text = f"{frames:>3}f"
            frame_font = QFont("Consolas", max(8, self.config.font_size - 2), QFont.Weight.Bold)
            painter.setFont(frame_font)

            frame_w = max(40, int(self.config.font_size * 3.2))
            frame_rect = QRect(x, y + 3, frame_w, row_h - 6)
            path = QPainterPath()
            path.addRoundedRect(QRectF(frame_rect), 4, 4)
            painter.fillPath(path, QColor(15, 23, 42, 185))
            painter.setPen(QColor("#38BDF8") if entry.ended_at is None else QColor("#CBD5E1"))
            painter.drawText(frame_rect, Qt.AlignmentFlag.AlignCenter, frame_text)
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
                painter.fillPath(dir_path, QColor(15, 23, 42, 110))
                painter.setPen(QColor("#475569"))
            else:
                painter.fillPath(dir_path, QColor(12, 36, 56, 220))
                painter.setPen(QPen(QColor("#38BDF8"), 1.2))
                painter.drawPath(dir_path)
                painter.setPen(QColor("#7DD3FC"))

            dir_font = QFont(self.config.font_family, self.config.font_size, QFont.Weight.Bold)
            painter.setFont(dir_font)
            painter.drawText(dir_rect, Qt.AlignmentFlag.AlignCenter, dir_text)
            x += dir_w + 6

        # 3. プリセットのアクションキーワード（ログの一番右側に表示・表/裏対応）を先に幅計算
        keyword_text, used_back_kw = (
            self._active_preset.resolve_for_badges_detail(
                entry.badges,
                is_back_palette=entry.is_back_palette,
            )
            if self._active_preset is not None
            else ("", False)
        )
        badges_right_limit = width - 10
        kw_rect: QRectF | None = None
        kw_elided = ""
        kw_font = QFont(
            self.config.font_family,
            max(9, self.config.font_size - 1),
            QFont.Weight.DemiBold,
        )

        if keyword_text:
            kw_fm = QFontMetrics(kw_font)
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
        badge_font = QFont(self.config.font_family, max(9, self.config.font_size - 1), QFont.Weight.Bold)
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
                badge_font,
                is_held=is_held,
                alpha=1.0,
            )
            x += used_w + 5

        # 5. 右端アクションキーワードの描画（裏パレット専用アクションは紫系で区別）
        if kw_rect is not None and kw_elided:
            is_active_row = is_newest and entry.ended_at is None
            kw_path = QPainterPath()
            kw_path.addRoundedRect(kw_rect, 5, 5)
            if used_back_kw:
                bg_color = QColor(88, 28, 135, 230) if is_active_row else QColor(46, 16, 75, 210)
                border_color = QColor("#E879F9") if is_active_row else QColor(192, 132, 252, 175)
                text_color = QColor("#FFFFFF") if is_active_row else QColor("#F3E8FF")
            else:
                bg_color = QColor(42, 28, 6, 225) if is_active_row else QColor(15, 23, 42, 200)
                border_color = QColor("#FBBF24") if is_active_row else QColor(251, 191, 36, 130)
                text_color = QColor("#FFFFFF") if is_active_row else QColor("#FEF3C7")

            painter.fillPath(kw_path, bg_color)
            painter.setPen(QPen(border_color, 1.3 if is_active_row else 1.0))
            painter.drawPath(kw_path)

            painter.setFont(kw_font)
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
    ) -> int:
        bg_hex, held_bg_hex, border_hex, text_hex = _CATEGORY_COLORS.get(
            badge.category,
            _CATEGORY_COLORS[KeyCategory.ACTION],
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
        text_color = QColor("#FFFFFF" if is_held else text_hex)

        if alpha < 1.0:
            bg_color.setAlphaF(bg_color.alphaF() * alpha)
            border_color.setAlphaF(border_color.alphaF() * alpha)

        painter.fillPath(path, bg_color)
        painter.setPen(QPen(border_color, 1.8 if is_held else 1.1))
        painter.drawPath(path)

        painter.setPen(text_color)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, badge.label)
        return int(badge_w)
