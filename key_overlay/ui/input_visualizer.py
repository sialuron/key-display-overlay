"""大画面モード下部ドックの入力ビジュアライザ描画モジュール（QPainter ベクター描画）。

外部画像アセットや商標ロゴを一切使わず、以下の 3 デバイスを選択テーマ配色でオリジナル描画する:
- 70%（71キー）キーボード（メイン＋ナビゲーション＋独立矢印キー、ファンクション行・テンキーなし）
- サイドボタン＆X/Y加速方向矢印付きゲーミングマウス（LMB / RMB / MMB / Wheel↑↓ / MB5・MB4 / X・Y 移動矢印）
- Xbox 互換配置ゲームパッド（非対称アナログスティック / 十字キー / A・B・X・Y / LB・RB / LT・RT、中央は汎用インジケーター）
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)

from ..models import KeyCategory
from ..themes import ThemePalette, get_theme
from ..visualizer_state import (
    KEYBOARD_75_LAYOUT,
    KEYBOARD_GRID_HEIGHT_U,
    KEYBOARD_GRID_WIDTH_U,
    InfoTickerFrame,
    InputVisualizerState,
    KeycapDef,
    WaitTimerState,
    compute_visualizer_dock_rects,
)


def _blend_color(base: QColor, target: QColor, t: float) -> QColor:
    t_clamped = max(0.0, min(1.0, float(t)))
    r = int(round(base.red() + (target.red() - base.red()) * t_clamped))
    g = int(round(base.green() + (target.green() - base.green()) * t_clamped))
    b = int(round(base.blue() + (target.blue() - base.blue()) * t_clamped))
    a = int(round(base.alpha() + (target.alpha() - base.alpha()) * t_clamped))
    return QColor(r, g, b, a)


def _draw_card_frame(
    painter: QPainter,
    rect: QRectF,
    title: str,
    *,
    theme: ThemePalette,
    font_family: str,
    active_dot: bool = False,
    edit_mode: bool = False,
) -> QRectF:
    """各デバイスカード共通のテーマ対応ガラス枠を描画し、内側コンテンツ領域を返す。"""
    path = QPainterPath()
    path.addRoundedRect(rect, 10, 10)

    grad = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.bottom())
    grad.setColorAt(0.0, QColor(theme.card_bg_top))
    grad.setColorAt(1.0, QColor(theme.card_bg_bottom))
    painter.fillPath(path, grad)

    painter.setPen(QPen(QColor(theme.card_border), 1.15))
    painter.drawPath(path)

    # ロック ON/OFF でカード内レイアウトや文字サイズが変わらないよう、ヘッダー高を常に一定に保つ
    header_h = max(17.0, min(20.0, rect.height() * 0.13))
    header_font = QFont(font_family, max(6, int(round(min(16.0, header_h) * 0.48))), QFont.Weight.Bold)
    painter.setFont(header_font)

    text_x = rect.left() + 9.0
    if active_dot:
        dot_r = 3.0
        dot_y = rect.top() + 3.5 + (header_h - dot_r * 2.0) * 0.5
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#10B981") if theme.is_light else QColor("#34D399"))
        painter.drawEllipse(QRectF(text_x, dot_y, dot_r * 2.0, dot_r * 2.0))
        text_x += 9.0

    title_right_reserve = 52.0 if edit_mode else 18.0
    painter.setPen(QColor(theme.card_title))
    painter.drawText(
        QRectF(text_x, rect.top() + 2.5, max(20.0, rect.width() - title_right_reserve), header_h),
        Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
        title,
    )

    pad_x = max(6.5, min(9.5, rect.width() * 0.03))
    pad_top = header_h + 4.5
    pad_bottom = max(6.0, min(8.5, rect.height() * 0.045))
    return QRectF(
        rect.left() + pad_x,
        rect.top() + pad_top,
        max(10.0, rect.width() - pad_x * 2.0),
        max(10.0, rect.height() - pad_top - pad_bottom),
    )


def _paint_hidden_card_overlay(
    painter: QPainter,
    card_rect: QRectF,
    title: str,
    *,
    theme: ThemePalette,
    font_family: str,
) -> None:
    """ロック解除中に OFF にされたカードへグレーアウト＋大きな「非表示」オーバーレイを描画する。"""
    path = QPainterPath()
    path.addRoundedRect(card_rect, 10, 10)

    painter.fillPath(path, QColor(theme.hidden_overlay_bg))
    painter.setPen(QPen(QColor(theme.hidden_overlay_border), 1.4, Qt.PenStyle.DashLine))
    painter.drawPath(path)

    header_h = max(17.0, min(20.0, card_rect.height() * 0.13))
    header_font = QFont(font_family, max(6, int(round(min(16.0, header_h) * 0.48))), QFont.Weight.Bold)
    painter.setFont(header_font)
    painter.setPen(QColor(theme.card_title))
    painter.drawText(
        QRectF(card_rect.left() + 9.0, card_rect.top() + 2.5, max(20.0, card_rect.width() - 56.0), header_h),
        Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
        title,
    )

    body_rect = QRectF(
        card_rect.left() + 6.0,
        card_rect.top() + header_h + 4.0,
        max(20.0, card_rect.width() - 12.0),
        max(20.0, card_rect.height() - header_h - 10.0),
    )
    font_pt = max(12.0, min(28.0, min(body_rect.width() * 0.21, body_rect.height() * 0.28)))
    big_font = QFont(font_family)
    big_font.setPointSizeF(font_pt)
    big_font.setWeight(QFont.Weight.ExtraBold)
    painter.setFont(big_font)

    shadow_col = QColor(255, 255, 255, 160) if theme.is_light else QColor(10, 14, 24, 220)
    painter.setPen(shadow_col)
    painter.drawText(body_rect.translated(1.5, 1.5), Qt.AlignmentFlag.AlignCenter, "非表示")
    painter.setPen(QColor(theme.hidden_overlay_text))
    painter.drawText(body_rect, Qt.AlignmentFlag.AlignCenter, "非表示")


def _paint_card_toggle_button(
    painter: QPainter,
    card_rect: QRect,
    *,
    is_on: bool,
    hovered: bool,
    font_family: str,
) -> QRect:
    """ロック解除中に各デバイスカードの右上に表示する ON / OFF 切替ボタンを描画し、ヒット矩形を返す。"""
    btn_w = int(round(min(44.0, max(32.0, card_rect.width() * 0.36))))
    btn_h = 18
    btn_rect = QRect(
        card_rect.right() - btn_w - 5,
        card_rect.top() + 3,
        btn_w,
        btn_h,
    )
    rf = QRectF(btn_rect)
    path = QPainterPath()
    path.addRoundedRect(rf, 5, 5)

    if is_on:
        bg = QColor(16, 185, 129, 245) if hovered else QColor(5, 150, 105, 230)
        border = QColor("#A7F3D0") if hovered else QColor("#6EE7B7")
        fg = QColor("#FFFFFF")
        label = "ON"
    else:
        bg = QColor(71, 85, 105, 245) if hovered else QColor(51, 65, 85, 230)
        border = QColor("#7DD3FC") if hovered else QColor("#94A3B8")
        fg = QColor("#FFFFFF") if hovered else QColor("#CBD5E1")
        label = "OFF"

    painter.fillPath(path, bg)
    painter.setPen(QPen(border, 1.2))
    painter.drawPath(path)

    btn_font = QFont(font_family, 8, QFont.Weight.Bold)
    painter.setFont(btn_font)
    painter.setPen(fg)
    painter.drawText(rf, Qt.AlignmentFlag.AlignCenter, label)
    return btn_rect


def paint_input_visualizer_dock(
    painter: QPainter,
    area_rect: QRect,
    state: InputVisualizerState,
    *,
    theme: ThemePalette | None = None,
    show_keyboard: bool = True,
    show_mouse: bool = True,
    show_gamepad: bool = True,
    edit_mode: bool = False,
    hovered_toggle_device: str | None = None,
    hovered_device: str | None = None,
    dragging_device: str | None = None,
    panel_rects: dict[str, tuple[int, int, int, int]] | None = None,
    enable_animations: bool = True,
    opacity: float = 0.92,
    font_family: str = "Segoe UI",
    now: float = 0.0,
) -> dict[str, QRect]:
    """大画面モードの入力ビジュアライザ群を描画する。

    `panel_rects` が渡された場合はそのウィンドウ座標矩形をそのまま使用し（ドラッグ配置対応）、
    未指定時は `area_rect` 内の既定左下位置を計算して描画する。
    `edit_mode=True`（ロック解除中）は 3 デバイスすべてを表示して右上に ON/OFF ボタンを配置し、
    OFF のデバイスはグレーアウト＋「非表示」表示にする。戻り値は各 ON/OFF ボタンのヒット矩形辞書。
    """
    active_theme = theme or get_theme(None)
    if panel_rects is not None:
        raw_rects = {
            k: v for k, v in panel_rects.items() if k in ("keyboard", "mouse", "gamepad")
        }
        origin_x, origin_y = 0, 0
    else:
        raw_rects = compute_visualizer_dock_rects(
            area_rect.width(),
            area_rect.height(),
            show_keyboard=show_keyboard,
            show_mouse=show_mouse,
            show_gamepad=show_gamepad,
            include_hidden=edit_mode,
        )
        origin_x, origin_y = area_rect.x(), area_rect.y()
    if not raw_rects:
        return {}

    visibility_map = {
        "keyboard": show_keyboard,
        "mouse": show_mouse,
        "gamepad": show_gamepad,
    }
    title_map = {
        "keyboard": "KEYBOARD (75%)",
        "mouse": "MOUSE",
        "gamepad": "GAMEPAD",
    }

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    base_opacity = max(0.35, min(1.0, float(opacity)))

    toggle_rects: dict[str, QRect] = {}
    for key, (rx, ry, rw, rh) in raw_rects.items():
        qrect = QRect(origin_x + rx, origin_y + ry, rw, rh)
        is_on = visibility_map.get(key, True)

        painter.save()
        painter.setOpacity(base_opacity if is_on else base_opacity * 0.34)
        if key == "keyboard":
            _paint_keyboard_card(
                painter,
                QRectF(qrect),
                state,
                theme=active_theme,
                enable_animations=enable_animations,
                font_family=font_family,
                now=now,
                edit_mode=edit_mode,
            )
        elif key == "mouse":
            _paint_mouse_card(
                painter,
                QRectF(qrect),
                state,
                theme=active_theme,
                enable_animations=enable_animations,
                font_family=font_family,
                now=now,
                edit_mode=edit_mode,
            )
        elif key == "gamepad":
            _paint_gamepad_card(
                painter,
                QRectF(qrect),
                state,
                theme=active_theme,
                enable_animations=enable_animations,
                font_family=font_family,
                now=now,
                edit_mode=edit_mode,
            )
        painter.restore()

        if edit_mode:
            if not is_on:
                painter.save()
                painter.setOpacity(max(0.85, base_opacity))
                _paint_hidden_card_overlay(
                    painter,
                    QRectF(qrect),
                    title_map.get(key, key.upper()),
                    theme=active_theme,
                    font_family=font_family,
                )
                painter.restore()

            # ドラッグ中またはホバー中のカード枠をハイライトして移動・リサイズ可能であることを明示
            if dragging_device == key or hovered_device == key:
                painter.save()
                painter.setOpacity(1.0)
                hl_path = QPainterPath()
                hl_path.addRoundedRect(QRectF(qrect).adjusted(1.0, 1.0, -1.0, -1.0), 10, 10)
                pen_style = Qt.PenStyle.SolidLine if dragging_device == key else Qt.PenStyle.DashLine
                pen_w = 2.2 if dragging_device == key else 1.5
                painter.setPen(QPen(QColor(active_theme.accent), pen_w, pen_style))
                painter.drawPath(hl_path)
                painter.restore()

            # 右下リサイズグリップ（編集中のみ）
            painter.save()
            painter.setOpacity(0.95)
            grip_col = QColor(active_theme.accent)
            painter.setPen(QPen(grip_col, 1.8))
            rx2 = qrect.right() - 3
            ry2 = qrect.bottom() - 3
            painter.drawLine(rx2 - 9, ry2, rx2, ry2 - 9)
            painter.drawLine(rx2 - 4, ry2, rx2, ry2 - 4)
            painter.restore()

            painter.save()
            painter.setOpacity(1.0)
            toggle_rects[key] = _paint_card_toggle_button(
                painter,
                qrect,
                is_on=is_on,
                hovered=(hovered_toggle_device == key),
                font_family=font_family,
            )
            painter.restore()

    painter.restore()
    return toggle_rects


def _paint_keyboard_card(
    painter: QPainter,
    card_rect: QRectF,
    state: InputVisualizerState,
    *,
    theme: ThemePalette,
    enable_animations: bool,
    font_family: str,
    now: float,
    edit_mode: bool = False,
) -> None:
    content = _draw_card_frame(
        painter,
        card_rect,
        "KEYBOARD (75%)",
        theme=theme,
        font_family=font_family,
        edit_mode=edit_mode,
    )

    unit = min(
        content.width() / KEYBOARD_GRID_WIDTH_U,
        content.height() / KEYBOARD_GRID_HEIGHT_U,
    )
    grid_w = unit * KEYBOARD_GRID_WIDTH_U
    grid_h = unit * KEYBOARD_GRID_HEIGHT_U
    origin_x = content.left() + (content.width() - grid_w) * 0.5
    origin_y = content.top() + (content.height() - grid_h) * 0.5
    gap = max(1.5, unit * 0.08)

    for keycap in KEYBOARD_75_LAYOUT:
        _paint_keycap(
            painter,
            keycap,
            origin_x=origin_x,
            origin_y=origin_y,
            unit=unit,
            gap=gap,
            state=state,
            theme=theme,
            enable_animations=enable_animations,
            font_family=font_family,
            now=now,
        )


def _paint_keycap(
    painter: QPainter,
    keycap: KeycapDef,
    *,
    origin_x: float,
    origin_y: float,
    unit: float,
    gap: float,
    state: InputVisualizerState,
    theme: ThemePalette,
    enable_animations: bool,
    font_family: str,
    now: float,
) -> None:
    pressed = state.is_pressed(keycap.code, alt_codes=keycap.alt_codes)
    glow = state.glow_for(
        keycap.code,
        now,
        alt_codes=keycap.alt_codes,
        fade_sec=0.20 if enable_animations else 0.08,
    )

    x = origin_x + keycap.x_u * unit + gap * 0.5
    y = origin_y + keycap.y_u * unit + gap * 0.5 + (0.7 if pressed else 0.0)
    w = max(5.0, keycap.w_u * unit - gap)
    h = max(5.0, keycap.h_u * unit - gap)
    rect = QRectF(x, y, w, h)

    if keycap.category == KeyCategory.MOVEMENT:
        idle_bg = QColor(theme.key_move_idle_bg)
        active_bg = QColor(theme.key_move_active_bg)
        idle_border = QColor(theme.key_move_idle_border)
        active_border = QColor(theme.key_active_border)
        idle_fg = QColor(theme.key_move_idle_fg)
    elif keycap.category == KeyCategory.MODIFIER:
        idle_bg = QColor(theme.key_mod_idle_bg)
        active_bg = QColor(theme.key_mod_active_bg)
        idle_border = QColor(theme.key_mod_idle_border)
        active_border = QColor(theme.key_active_border)
        idle_fg = QColor(theme.key_mod_idle_fg)
    else:
        idle_bg = QColor(theme.key_idle_bg)
        active_bg = QColor(theme.key_active_bg)
        idle_border = QColor(theme.key_idle_border)
        active_border = QColor(theme.key_active_border)
        idle_fg = QColor(theme.key_idle_fg)

    bg = _blend_color(idle_bg, active_bg, glow)
    border = _blend_color(idle_border, active_border, glow)
    fg = _blend_color(idle_fg, QColor(theme.key_active_fg), glow)

    radius = max(2.4, unit * 0.13)
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)

    if enable_animations and glow > 0.05:
        halo_color = QColor(active_bg)
        halo_color.setAlpha(int(120 * glow))
        halo_path = QPainterPath()
        halo_path.addRoundedRect(rect.adjusted(-1.0, -1.0, 1.0, 1.0), radius + 0.8, radius + 0.8)
        painter.setPen(QPen(halo_color, 1.8))
        painter.drawPath(halo_path)

    grad = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.bottom())
    grad.setColorAt(0.0, bg.lighter(110 if glow > 0.1 else 104))
    grad.setColorAt(1.0, bg.darker(108))
    painter.fillPath(path, grad)

    painter.setPen(QPen(border, 1.35 if glow > 0.3 else 0.9))
    painter.drawPath(path)

    base_pt = max(5.2, min(9.5, unit * 0.33))
    lbl_len = len(keycap.label)
    if keycap.w_u <= 1.05:
        if lbl_len >= 3:
            base_pt *= 0.68
        elif lbl_len == 2:
            base_pt *= 0.80
    elif lbl_len >= 4:
        base_pt *= 0.80
    font = QFont(font_family)
    font.setPointSizeF(max(4.8, base_pt))
    font.setWeight(QFont.Weight.Bold)
    painter.setFont(font)
    painter.setPen(fg)
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, keycap.label)


def _paint_mouse_card(
    painter: QPainter,
    card_rect: QRectF,
    state: InputVisualizerState,
    *,
    theme: ThemePalette,
    enable_animations: bool,
    font_family: str,
    now: float,
    edit_mode: bool = False,
) -> None:
    content = _draw_card_frame(
        painter,
        card_rect,
        "MOUSE",
        theme=theme,
        font_family=font_family,
        edit_mode=edit_mode,
    )

    fade = 0.20 if enable_animations else 0.08
    g_lmb = state.glow_for("MOUSE_LMB", now, fade_sec=fade)
    g_rmb = state.glow_for("MOUSE_RMB", now, fade_sec=fade)
    g_mmb = state.glow_for("MOUSE_MMB", now, fade_sec=fade)
    g_wh_up = state.glow_for("MOUSE_WHEEL_UP", now, fade_sec=0.26 if enable_animations else 0.14)
    g_wh_dn = state.glow_for("MOUSE_WHEEL_DOWN", now, fade_sec=0.26 if enable_animations else 0.14)
    g_mb5 = state.glow_for("MOUSE_MB5", now, fade_sec=fade)
    g_mb4 = state.glow_for("MOUSE_MB4", now, fade_sec=fade)

    body_h = content.height() * 0.94
    body_w = min(content.width() * 0.66, body_h * 0.64)
    side_reserve = max(14.0, body_w * 0.24)
    total_w = body_w + side_reserve
    start_x = content.left() + (content.width() - total_w) * 0.5
    body_x = start_x + side_reserve
    body_y = content.top() + (content.height() - body_h) * 0.5
    body_rect = QRectF(body_x, body_y, body_w, body_h)

    cx = body_rect.center().x()
    top_y = body_rect.top()
    bot_y = body_rect.bottom()
    left_x = body_rect.left()
    right_x = body_rect.right()
    split_y = top_y + body_h * 0.43

    body_path = QPainterPath()
    body_path.moveTo(cx, top_y)
    body_path.cubicTo(
        right_x - body_w * 0.06,
        top_y,
        right_x,
        top_y + body_h * 0.14,
        right_x,
        top_y + body_h * 0.34,
    )
    body_path.cubicTo(
        right_x + body_w * 0.02,
        top_y + body_h * 0.68,
        right_x - body_w * 0.04,
        bot_y,
        cx,
        bot_y,
    )
    body_path.cubicTo(
        left_x + body_w * 0.04,
        bot_y,
        left_x - body_w * 0.02,
        top_y + body_h * 0.68,
        left_x,
        top_y + body_h * 0.34,
    )
    body_path.cubicTo(
        left_x,
        top_y + body_h * 0.14,
        left_x + body_w * 0.06,
        top_y,
        cx,
        top_y,
    )
    body_path.closeSubpath()

    body_grad = QLinearGradient(cx, top_y, cx, bot_y)
    body_grad.setColorAt(0.0, QColor(theme.device_body_top))
    body_grad.setColorAt(1.0, QColor(theme.device_body_bottom))
    painter.fillPath(body_path, body_grad)

    active_btn = QColor(theme.mouse_btn_active)
    idle_btn = QColor(theme.mouse_btn_idle)

    painter.save()
    painter.setClipPath(body_path)

    lmb_rect = QRectF(left_x - 4, top_y - 2, (cx - left_x) + 3.5, (split_y - top_y) + 2)
    painter.fillRect(lmb_rect, _blend_color(idle_btn, active_btn, g_lmb))

    rmb_rect = QRectF(cx + 0.5, top_y - 2, (right_x - cx) + 4.0, (split_y - top_y) + 2)
    painter.fillRect(rmb_rect, _blend_color(idle_btn, active_btn, g_rmb))

    painter.setPen(QPen(QColor(theme.device_split_line), 1.6))
    painter.drawLine(QPointF(cx, top_y), QPointF(cx, split_y))
    painter.drawLine(QPointF(left_x - 2, split_y), QPointF(right_x + 2, split_y))
    painter.restore()

    painter.setPen(QPen(QColor(theme.device_body_border), 1.3))
    painter.drawPath(body_path)

    btn_font = QFont(font_family, max(7, int(round(body_w * 0.14))), QFont.Weight.Bold)
    painter.setFont(btn_font)
    painter.setPen(_blend_color(QColor(theme.text_secondary), QColor(theme.text_on_accent), g_lmb))
    painter.drawText(
        QRectF(left_x + 2, top_y + body_h * 0.13, body_w * 0.42, body_h * 0.22),
        Qt.AlignmentFlag.AlignCenter,
        "L",
    )
    painter.setPen(_blend_color(QColor(theme.text_secondary), QColor(theme.text_on_accent), g_rmb))
    painter.drawText(
        QRectF(cx + body_w * 0.06, top_y + body_h * 0.13, body_w * 0.42, body_h * 0.22),
        Qt.AlignmentFlag.AlignCenter,
        "R",
    )

    wh_w = max(8.0, body_w * 0.19)
    wh_h = max(18.0, body_h * 0.24)
    wh_rect = QRectF(cx - wh_w * 0.5, top_y + body_h * 0.11, wh_w, wh_h)
    wh_path = QPainterPath()
    wh_path.addRoundedRect(wh_rect, wh_w * 0.45, wh_w * 0.45)

    wheel_active = QColor(theme.mouse_wheel_active)
    wh_base = QColor(theme.mouse_wheel_idle)
    wh_col = _blend_color(wh_base, active_btn, g_mmb)
    if max(g_wh_up, g_wh_dn) > g_mmb:
        wh_col = _blend_color(wh_col, wheel_active, max(g_wh_up, g_wh_dn) * 0.85)
    painter.fillPath(wh_path, wh_col)
    painter.setPen(
        QPen(
            _blend_color(QColor(theme.device_body_border), QColor(theme.text_on_accent), max(g_mmb, g_wh_up, g_wh_dn)),
            1.2,
        )
    )
    painter.drawPath(wh_path)

    tri_r = max(2.4, wh_w * 0.28)
    up_center_y = wh_rect.top() + wh_h * 0.24
    dn_center_y = wh_rect.bottom() - wh_h * 0.24
    painter.setPen(Qt.PenStyle.NoPen)

    up_poly = QPolygonF(
        [
            QPointF(cx, up_center_y - tri_r),
            QPointF(cx - tri_r, up_center_y + tri_r * 0.7),
            QPointF(cx + tri_r, up_center_y + tri_r * 0.7),
        ]
    )
    painter.setBrush(_blend_color(QColor(theme.text_muted), wheel_active, g_wh_up))
    painter.drawPolygon(up_poly)

    dn_poly = QPolygonF(
        [
            QPointF(cx, dn_center_y + tri_r),
            QPointF(cx - tri_r, dn_center_y - tri_r * 0.7),
            QPointF(cx + tri_r, dn_center_y - tri_r * 0.7),
        ]
    )
    painter.setBrush(_blend_color(QColor(theme.text_muted), wheel_active, g_wh_dn))
    painter.drawPolygon(dn_poly)

    # 左側面サイドボタン（上: MB5 / 下: MB4）
    side_w = max(8.5, body_w * 0.17)
    side_h = max(16.0, body_h * 0.19)
    side_x = left_x - side_w + 2.0
    mb5_rect = QRectF(side_x, top_y + body_h * 0.34, side_w, side_h)
    mb4_rect = QRectF(side_x, mb5_rect.bottom() + max(3.5, body_h * 0.035), side_w, side_h)

    side_idle = QColor(theme.mouse_side_idle)
    side_active = QColor(theme.mouse_side_active)
    side_font = QFont(font_family, max(6, int(round(body_w * 0.115))), QFont.Weight.Bold)
    for s_rect, s_glow, s_label in (
        (mb5_rect, g_mb5, "5"),
        (mb4_rect, g_mb4, "4"),
    ):
        s_path = QPainterPath()
        s_path.addRoundedRect(s_rect, 3.5, 3.5)
        if enable_animations and s_glow > 0.05:
            halo = QColor(side_active)
            halo.setAlpha(int(140 * s_glow))
            painter.setPen(QPen(halo, 2.2))
            painter.drawPath(s_path)
        s_bg = _blend_color(side_idle, side_active, s_glow)
        s_border = _blend_color(QColor(theme.accent), QColor(theme.text_on_accent), s_glow)
        painter.fillPath(s_path, s_bg)
        painter.setPen(QPen(s_border, 1.35 if s_glow > 0.2 else 1.0))
        painter.drawPath(s_path)

        painter.setFont(side_font)
        painter.setPen(_blend_color(QColor(theme.text_primary), QColor(theme.text_on_accent), s_glow))
        painter.drawText(s_rect, Qt.AlignmentFlag.AlignCenter, s_label)

    # 下部パームエリア: X 軸・Y 軸の移動／加速方向インジケーター（4方向矢印＋合成ベクトル矢印）
    mx, my = state.mouse_motion_vector(now)
    palm_h = bot_y - split_y
    palm_center = QPointF(cx, split_y + palm_h * 0.50)
    radar_r = max(12.0, min(body_w * 0.38, palm_h * 0.38))
    _paint_mouse_motion_axes(
        painter,
        center=palm_center,
        radius=radar_r,
        mx=mx,
        my=my,
        theme=theme,
        enable_animations=enable_animations,
    )


def _paint_mouse_motion_axes(
    painter: QPainter,
    *,
    center: QPointF,
    radius: float,
    mx: float,
    my: float,
    theme: ThemePalette,
    enable_animations: bool,
) -> None:
    """マウス本体パーム部に X 軸・Y 軸の移動／加速方向矢印と合成ベクトル矢印を描画する。"""
    mag = min(1.0, math.hypot(mx, my))

    painter.setBrush(QColor(theme.radar_bg))
    ring_col = _blend_color(QColor(theme.radar_ring), QColor(theme.accent), mag)
    painter.setPen(QPen(ring_col, 1.2 if mag > 0.05 else 0.95))
    painter.drawEllipse(center, radius, radius)

    axis_span = radius * 0.68
    painter.setPen(QPen(QColor(theme.radar_axis_idle), 0.9))
    painter.drawLine(
        QPointF(center.x() - axis_span, center.y()),
        QPointF(center.x() + axis_span, center.y()),
    )
    painter.drawLine(
        QPointF(center.x(), center.y() - axis_span),
        QPointF(center.x(), center.y() + axis_span),
    )

    x_pos = max(0.0, mx)
    x_neg = max(0.0, -mx)
    y_pos = max(0.0, my)
    y_neg = max(0.0, -my)

    x_col = QColor(theme.radar_x_active)
    y_col = QColor(theme.radar_y_active)
    vec_col = QColor(theme.radar_vec_active)

    if x_pos > 0.04:
        c = QColor(x_col)
        c.setAlpha(int(110 + 145 * x_pos))
        painter.setPen(QPen(c, 2.1))
        painter.drawLine(center, QPointF(center.x() + axis_span * x_pos, center.y()))
    elif x_neg > 0.04:
        c = QColor(x_col)
        c.setAlpha(int(110 + 145 * x_neg))
        painter.setPen(QPen(c, 2.1))
        painter.drawLine(center, QPointF(center.x() - axis_span * x_neg, center.y()))

    if y_pos > 0.04:
        c = QColor(y_col)
        c.setAlpha(int(110 + 145 * y_pos))
        painter.setPen(QPen(c, 2.1))
        painter.drawLine(center, QPointF(center.x(), center.y() + axis_span * y_pos))
    elif y_neg > 0.04:
        c = QColor(y_col)
        c.setAlpha(int(110 + 145 * y_neg))
        painter.setPen(QPen(c, 2.1))
        painter.drawLine(center, QPointF(center.x(), center.y() - axis_span * y_neg))

    tip_offset = radius * 0.86
    head_len = max(3.2, radius * 0.24)
    head_w = max(2.4, radius * 0.19)
    idle_arrow = QColor(theme.radar_axis_idle)
    painter.setPen(Qt.PenStyle.NoPen)

    painter.setBrush(_blend_color(idle_arrow, x_col, x_pos))
    painter.drawPolygon(
        QPolygonF(
            [
                QPointF(center.x() + tip_offset, center.y()),
                QPointF(center.x() + tip_offset - head_len, center.y() - head_w),
                QPointF(center.x() + tip_offset - head_len, center.y() + head_w),
            ]
        )
    )
    painter.setBrush(_blend_color(idle_arrow, x_col, x_neg))
    painter.drawPolygon(
        QPolygonF(
            [
                QPointF(center.x() - tip_offset, center.y()),
                QPointF(center.x() - tip_offset + head_len, center.y() - head_w),
                QPointF(center.x() - tip_offset + head_len, center.y() + head_w),
            ]
        )
    )
    painter.setBrush(_blend_color(idle_arrow, y_col, y_neg))
    painter.drawPolygon(
        QPolygonF(
            [
                QPointF(center.x(), center.y() - tip_offset),
                QPointF(center.x() - head_w, center.y() - tip_offset + head_len),
                QPointF(center.x() + head_w, center.y() - tip_offset + head_len),
            ]
        )
    )
    painter.setBrush(_blend_color(idle_arrow, y_col, y_pos))
    painter.drawPolygon(
        QPolygonF(
            [
                QPointF(center.x(), center.y() + tip_offset),
                QPointF(center.x() - head_w, center.y() + tip_offset - head_len),
                QPointF(center.x() + head_w, center.y() + tip_offset - head_len),
            ]
        )
    )

    if mag > 0.05:
        angle = math.atan2(my, mx)
        vec_len = radius * (0.28 + 0.56 * mag)
        tip = QPointF(
            center.x() + math.cos(angle) * vec_len,
            center.y() + math.sin(angle) * vec_len,
        )
        if enable_animations:
            glow_c = QColor(theme.accent)
            glow_c.setAlpha(int(115 * mag))
            glow_pen = QPen(glow_c, 4.0)
            glow_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(glow_pen)
            painter.drawLine(center, tip)

        vec_c = QColor(vec_col)
        vec_c.setAlpha(int(180 + 75 * mag))
        vec_pen = QPen(vec_c, 1.9)
        vec_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(vec_pen)
        painter.drawLine(center, tip)

        v_head = max(3.6, radius * 0.25)
        v_wing = 0.52
        p1 = QPointF(
            tip.x() - math.cos(angle - v_wing) * v_head,
            tip.y() - math.sin(angle - v_wing) * v_head,
        )
        p2 = QPointF(
            tip.x() - math.cos(angle + v_wing) * v_head,
            tip.y() - math.sin(angle + v_wing) * v_head,
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(vec_col)
        painter.drawPolygon(QPolygonF([tip, p1, p2]))

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(theme.accent) if mag > 0.05 else QColor(theme.text_muted))
    painter.drawEllipse(center, 2.0, 2.0)


def _paint_gamepad_card(
    painter: QPainter,
    card_rect: QRectF,
    state: InputVisualizerState,
    *,
    theme: ThemePalette,
    enable_animations: bool,
    font_family: str,
    now: float,
    edit_mode: bool = False,
) -> None:
    """Xbox 互換レイアウト（非対称スティック＋A/B/X/Y）のオリジナルベクター描画。"""
    content = _draw_card_frame(
        painter,
        card_rect,
        "GAMEPAD",
        theme=theme,
        font_family=font_family,
        active_dot=state.gamepad_seen,
        edit_mode=edit_mode,
    )

    pad_w = min(content.width(), content.height() * 1.56)
    pad_h = pad_w / 1.56
    ox = content.left() + (content.width() - pad_w) * 0.5
    oy = content.top() + (content.height() - pad_h) * 0.5

    def pt(nx: float, ny: float) -> QPointF:
        return QPointF(ox + nx * pad_w, oy + ny * pad_h)

    fade = 0.20 if enable_animations else 0.08
    active_pad = QColor(theme.pad_ctrl_active)
    accent_col_theme = QColor(theme.accent)
    idle_ctrl = QColor(theme.pad_ctrl_idle)
    idle_border = QColor(theme.device_body_border)

    # 1. 上部アナログトリガー (LT / RT)
    lt_val = max(
        state.axis_value("GP_AXIS_LT"),
        state.glow_for("GP_LT", now, fade_sec=fade),
    )
    rt_val = max(
        state.axis_value("GP_AXIS_RT"),
        state.glow_for("GP_RT", now, fade_sec=fade),
    )
    trig_font = QFont(font_family, max(6, int(round(pad_h * 0.072))), QFont.Weight.Bold)
    for is_left, trig_val, label in ((True, lt_val, "LT"), (False, rt_val, "RT")):
        tx = ox + (0.13 if is_left else 0.69) * pad_w
        ty = oy + 0.01 * pad_h
        tw = 0.18 * pad_w
        th = 0.11 * pad_h
        t_rect = QRectF(tx, ty, tw, th)
        t_path = QPainterPath()
        t_path.addRoundedRect(t_rect, 4, 4)
        painter.fillPath(t_path, QColor(theme.device_body_bottom))
        if trig_val > 0.02:
            painter.save()
            painter.setClipPath(t_path)
            fill_h = th * min(1.0, trig_val)
            painter.fillRect(QRectF(tx, ty + th - fill_h, tw, fill_h), active_pad)
            painter.restore()
        painter.setPen(QPen(_blend_color(idle_border, active_pad, trig_val), 1.1))
        painter.drawPath(t_path)
        painter.setFont(trig_font)
        painter.setPen(_blend_color(QColor(theme.text_secondary), QColor(theme.text_on_accent), trig_val))
        painter.drawText(t_rect, Qt.AlignmentFlag.AlignCenter, label)

    # 2. ショルダーバンパー (LB / RB)
    g_lb = state.glow_for("GP_LB", now, fade_sec=fade)
    g_rb = state.glow_for("GP_RB", now, fade_sec=fade)
    for is_left, glow_v, label in ((True, g_lb, "LB"), (False, g_rb, "RB")):
        bx = ox + (0.11 if is_left else 0.67) * pad_w
        by = oy + 0.145 * pad_h
        bw = 0.22 * pad_w
        bh = 0.105 * pad_h
        b_rect = QRectF(bx, by, bw, bh)
        b_path = QPainterPath()
        b_path.addRoundedRect(b_rect, 5, 5)
        painter.fillPath(b_path, _blend_color(idle_ctrl, active_pad, glow_v))
        painter.setPen(QPen(_blend_color(idle_border, QColor(theme.text_on_accent), glow_v), 1.2))
        painter.drawPath(b_path)
        painter.setFont(trig_font)
        painter.setPen(_blend_color(QColor(theme.text_secondary), QColor(theme.text_on_accent), glow_v))
        painter.drawText(b_rect, Qt.AlignmentFlag.AlignCenter, label)

    # 3. コントローラー本体シルエット（ツイングリップ形状）
    shell = QPainterPath()
    shell.moveTo(pt(0.24, 0.24))
    shell.cubicTo(pt(0.38, 0.21), pt(0.62, 0.21), pt(0.76, 0.24))
    shell.cubicTo(pt(0.88, 0.26), pt(0.94, 0.40), pt(0.95, 0.62))
    shell.cubicTo(pt(0.96, 0.84), pt(0.89, 0.96), pt(0.80, 0.96))
    shell.cubicTo(pt(0.72, 0.96), pt(0.67, 0.81), pt(0.62, 0.74))
    shell.cubicTo(pt(0.56, 0.71), pt(0.44, 0.71), pt(0.38, 0.74))
    shell.cubicTo(pt(0.33, 0.81), pt(0.28, 0.96), pt(0.20, 0.96))
    shell.cubicTo(pt(0.11, 0.96), pt(0.04, 0.84), pt(0.05, 0.62))
    shell.cubicTo(pt(0.06, 0.40), pt(0.12, 0.26), pt(0.24, 0.24))
    shell.closeSubpath()

    shell_grad = QLinearGradient(pt(0.5, 0.22), pt(0.5, 0.96))
    shell_grad.setColorAt(0.0, QColor(theme.device_body_top))
    shell_grad.setColorAt(1.0, QColor(theme.device_body_bottom))
    painter.fillPath(shell, shell_grad)
    painter.setPen(QPen(idle_border, 1.35))
    painter.drawPath(shell)

    # 4. 中央汎用ガイドリング（商標ロゴは描かず汎用インジケーターのみ）
    guide_c = pt(0.50, 0.34)
    guide_r = pad_h * 0.055
    painter.setBrush(QColor(theme.pad_stick_well))
    painter.setPen(
        QPen(
            QColor("#10B981") if state.gamepad_seen else idle_border,
            1.4,
        )
    )
    painter.drawEllipse(guide_c, guide_r, guide_r)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(
        QColor("#34D399") if state.gamepad_seen else QColor(theme.text_muted)
    )
    painter.drawEllipse(guide_c, guide_r * 0.36, guide_r * 0.36)

    # View (Back) / Menu (Start) ボタン
    g_back = state.glow_for("GP_BACK", now, fade_sec=fade)
    g_start = state.glow_for("GP_START", now, fade_sec=fade)
    mini_r = pad_h * 0.040
    for center_pt, g_val, sym in ((pt(0.415, 0.44), g_back, "⧉"), (pt(0.585, 0.44), g_start, "≡")):
        painter.setBrush(_blend_color(idle_ctrl, accent_col_theme, g_val))
        painter.setPen(QPen(_blend_color(idle_border, QColor(theme.text_on_accent), g_val), 1.1))
        painter.drawEllipse(center_pt, mini_r, mini_r)
        mini_font = QFont(font_family, max(5, int(round(pad_h * 0.062))), QFont.Weight.Bold)
        painter.setFont(mini_font)
        painter.setPen(_blend_color(QColor(theme.text_secondary), QColor(theme.text_on_accent), g_val))
        painter.drawText(
            QRectF(center_pt.x() - mini_r, center_pt.y() - mini_r, mini_r * 2, mini_r * 2),
            Qt.AlignmentFlag.AlignCenter,
            sym,
        )

    # 5. 左アナログスティック（左上配置）& 右アナログスティック（右下配置）
    _paint_analog_stick(
        painter,
        center=pt(0.245, 0.44),
        radius=pad_h * 0.125,
        ax=state.axis_value("GP_AXIS_LX"),
        ay=state.axis_value("GP_AXIS_LY"),
        click_glow=state.glow_for("GP_LS", now, fade_sec=fade),
        label="L",
        theme=theme,
        font_family=font_family,
    )
    _paint_analog_stick(
        painter,
        center=pt(0.635, 0.625),
        radius=pad_h * 0.125,
        ax=state.axis_value("GP_AXIS_RX"),
        ay=state.axis_value("GP_AXIS_RY"),
        click_glow=state.glow_for("GP_RS", now, fade_sec=fade),
        label="R",
        theme=theme,
        font_family=font_family,
    )

    # 6. 十字キー（左下配置）
    _paint_dpad(
        painter,
        center=pt(0.365, 0.625),
        arm_len=pad_h * 0.115,
        arm_thick=pad_h * 0.068,
        g_up=state.glow_for("GP_DPAD_UP", now, fade_sec=fade),
        g_down=state.glow_for("GP_DPAD_DOWN", now, fade_sec=fade),
        g_left=state.glow_for("GP_DPAD_LEFT", now, fade_sec=fade),
        g_right=state.glow_for("GP_DPAD_RIGHT", now, fade_sec=fade),
        theme=theme,
    )

    # 7. 右上 A / B / X / Y ダイヤモンドフェイスボタン（Xbox 定番カラー）
    face_center = pt(0.765, 0.44)
    face_spread = pad_h * 0.115
    face_r = pad_h * 0.058
    face_font = QFont(font_family, max(6, int(round(pad_h * 0.075))), QFont.Weight.Bold)
    face_buttons = (
        ("GP_Y", "Y", QPointF(0.0, -face_spread), QColor("#CA8A04" if theme.is_light else "#FACC15")),
        ("GP_X", "X", QPointF(-face_spread, 0.0), QColor("#0284C7" if theme.is_light else "#38BDF8")),
        ("GP_B", "B", QPointF(face_spread, 0.0), QColor("#DC2626" if theme.is_light else "#F87171")),
        ("GP_A", "A", QPointF(0.0, face_spread), QColor("#16A34A" if theme.is_light else "#4ADE80")),
    )
    face_idle_fill = QColor(theme.pad_stick_well)
    for code, label, offset, btn_accent in face_buttons:
        g_btn = state.glow_for(code, now, fade_sec=fade)
        bc = QPointF(face_center.x() + offset.x(), face_center.y() + offset.y())
        if enable_animations and g_btn > 0.05:
            halo_col = QColor(btn_accent)
            halo_col.setAlpha(int(145 * g_btn))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo_col)
            painter.drawEllipse(bc, face_r + 2.4, face_r + 2.4)

        fill_col = _blend_color(face_idle_fill, btn_accent, g_btn)
        painter.setBrush(fill_col)
        painter.setPen(QPen(btn_accent, 1.5 if g_btn > 0.2 else 1.15))
        painter.drawEllipse(bc, face_r, face_r)

        painter.setFont(face_font)
        active_letter = QColor("#FFFFFF") if theme.is_light else QColor("#0F172A")
        text_col = active_letter if g_btn > 0.55 else btn_accent
        painter.setPen(text_col)
        painter.drawText(
            QRectF(bc.x() - face_r, bc.y() - face_r, face_r * 2, face_r * 2),
            Qt.AlignmentFlag.AlignCenter,
            label,
        )


def _paint_analog_stick(
    painter: QPainter,
    *,
    center: QPointF,
    radius: float,
    ax: float,
    ay: float,
    click_glow: float,
    label: str,
    theme: ThemePalette,
    font_family: str,
) -> None:
    painter.setBrush(QColor(theme.pad_stick_well))
    painter.setPen(QPen(QColor(theme.device_body_border), 1.1))
    painter.drawEllipse(center, radius, radius)

    painter.setPen(QPen(QColor(theme.radar_axis_idle), 0.8))
    painter.drawLine(
        QPointF(center.x() - radius * 0.72, center.y()),
        QPointF(center.x() + radius * 0.72, center.y()),
    )
    painter.drawLine(
        QPointF(center.x(), center.y() - radius * 0.72),
        QPointF(center.x(), center.y() + radius * 0.72),
    )

    travel = radius * 0.48
    knob_c = QPointF(center.x() + ax * travel, center.y() - ay * travel)
    tilt_mag = min(1.0, (ax * ax + ay * ay) ** 0.5)

    accent_c = QColor(theme.accent)
    if tilt_mag > 0.05:
        line_c = QColor(accent_c)
        line_c.setAlpha(int(195 * tilt_mag))
        painter.setPen(QPen(line_c, 1.6))
        painter.drawLine(center, knob_c)

    knob_r = radius * 0.56
    knob_fill = _blend_color(QColor(theme.pad_stick_knob), QColor(theme.pad_ctrl_active), click_glow)
    if tilt_mag > 0.05 and click_glow < 0.2:
        knob_fill = _blend_color(knob_fill, accent_c, tilt_mag * 0.65)
    knob_border = _blend_color(
        QColor(theme.device_body_border),
        accent_c if click_glow < 0.2 else QColor(theme.text_on_accent),
        max(tilt_mag, click_glow),
    )
    painter.setBrush(knob_fill)
    painter.setPen(QPen(knob_border, 1.35))
    painter.drawEllipse(knob_c, knob_r, knob_r)

    font = QFont(font_family, max(5, int(round(radius * 0.45))), QFont.Weight.Bold)
    painter.setFont(font)
    painter.setPen(
        QColor(theme.text_on_accent)
        if max(tilt_mag, click_glow) > 0.25
        else QColor(theme.text_secondary)
    )
    painter.drawText(
        QRectF(knob_c.x() - knob_r, knob_c.y() - knob_r, knob_r * 2, knob_r * 2),
        Qt.AlignmentFlag.AlignCenter,
        label,
    )


def _paint_dpad(
    painter: QPainter,
    *,
    center: QPointF,
    arm_len: float,
    arm_thick: float,
    g_up: float,
    g_down: float,
    g_left: float,
    g_right: float,
    theme: ThemePalette,
) -> None:
    half_t = arm_thick * 0.5
    idle_col = QColor(theme.pad_ctrl_idle)
    active_col = QColor(theme.accent)
    border_idle = QColor(theme.device_body_border)

    core_rect = QRectF(center.x() - half_t, center.y() - half_t, arm_thick, arm_thick)
    painter.fillRect(core_rect, idle_col)

    arms = (
        (QRectF(center.x() - half_t, center.y() - arm_len, arm_thick, arm_len - half_t + 1.0), g_up),
        (QRectF(center.x() - half_t, center.y() + half_t - 1.0, arm_thick, arm_len - half_t + 1.0), g_down),
        (QRectF(center.x() - arm_len, center.y() - half_t, arm_len - half_t + 1.0, arm_thick), g_left),
        (QRectF(center.x() + half_t - 1.0, center.y() - half_t, arm_len - half_t + 1.0, arm_thick), g_right),
    )
    for rect, g_val in arms:
        p = QPainterPath()
        p.addRoundedRect(rect, 2.2, 2.2)
        painter.fillPath(p, _blend_color(idle_col, active_col, g_val))
        painter.setPen(QPen(_blend_color(border_idle, QColor(theme.text_on_accent), g_val), 1.0))
        painter.drawPath(p)


def compute_timer_button_rects(card_rect: QRect) -> tuple[QRect, QRect]:
    """待機タイマーカード下部の［スタート/0再開］［ストップ］ボタン矩形を返す。"""
    pad_x = max(5, min(9, int(round(card_rect.width() * 0.032))))
    pad_bottom = max(4, min(7, int(round(card_rect.height() * 0.065))))
    btn_h = max(18, min(30, int(round(card_rect.height() * 0.30))))
    gap = 4 if card_rect.width() < 200 else 5

    inner_w = max(40, card_rect.width() - pad_x * 2)
    start_w = max(20, int(round((inner_w - gap) * 0.58)))
    stop_w = max(18, inner_w - gap - start_w)

    btn_y = card_rect.y() + card_rect.height() - pad_bottom - btn_h
    start_x = card_rect.x() + pad_x
    stop_x = start_x + start_w + gap
    return (
        QRect(start_x, btn_y, start_w, btn_h),
        QRect(stop_x, btn_y, stop_w, btn_h),
    )


def _pick_fitting_button_label(font: QFont, max_width: float, candidates: tuple[str, ...]) -> str:
    """ボタン幅に収まる最も情報量の多いラベル候補を返す。"""
    fm = QFontMetricsF(font)
    for text in candidates:
        if fm.horizontalAdvance(text) <= max_width:
            return text
    return candidates[-1]


def paint_timer_buttons(
    painter: QPainter,
    start_rect: QRect,
    stop_rect: QRect,
    *,
    theme: ThemePalette,
    running: bool,
    hovered_btn: str | None = None,
    start_hotkey: str = "",
    stop_hotkey: str = "",
    font_family: str = "Segoe UI",
    opacity: float = 0.92,
) -> None:
    """待機タイマーの［スタート/0から再開］と［ストップ］ボタンを描画する。"""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.setOpacity(max(0.35, min(1.0, float(opacity))))

    btn_font = QFont(font_family)
    btn_font.setPointSizeF(max(7.0, min(10.5, start_rect.height() * 0.37)))
    btn_font.setWeight(QFont.Weight.Bold)
    painter.setFont(btn_font)

    # 1. スタート / 0から再開ボタン
    s_rf = QRectF(start_rect).adjusted(0.5, 0.5, -0.5, -0.5)
    s_path = QPainterPath()
    s_path.addRoundedRect(s_rf, 5.0, 5.0)
    s_hover = hovered_btn == "timer_start"
    s_bg = QColor(theme.accent_strong)
    if s_hover:
        s_bg = s_bg.darker(110) if theme.is_light else s_bg.lighter(116)
    s_border = QColor(theme.accent_soft if not theme.is_light else theme.accent)
    s_fg = QColor(theme.text_on_accent)
    s_hk = start_hotkey.strip()
    s_avail = max(16.0, float(start_rect.width()) - 6.0)
    if running:
        s_cands: tuple[str, ...] = (
            (f"↻ 0から再開 [{s_hk}]", f"↻ 0再開 [{s_hk}]", f"↻ [{s_hk}]", "↻ 0から再開", "↻ 0再開")
            if s_hk
            else ("↻ 0から再開", "↻ 0再開")
        )
    else:
        s_cands = (
            (f"▶ スタート [{s_hk}]", f"▶ 開始 [{s_hk}]", f"▶ [{s_hk}]", "▶ スタート", "▶ 開始")
            if s_hk
            else ("▶ スタート", "▶ 開始")
        )
    s_label = _pick_fitting_button_label(btn_font, s_avail, s_cands)

    painter.fillPath(s_path, s_bg)
    painter.setPen(QPen(s_border, 1.25 if s_hover else 1.05))
    painter.drawPath(s_path)
    painter.setPen(s_fg)
    painter.drawText(s_rf, Qt.AlignmentFlag.AlignCenter, s_label)

    # 2. ストップボタン
    p_rf = QRectF(stop_rect).adjusted(0.5, 0.5, -0.5, -0.5)
    p_path = QPainterPath()
    p_path.addRoundedRect(p_rf, 5.0, 5.0)
    p_hover = hovered_btn == "timer_stop"
    if running:
        p_bg = QColor(239, 68, 68, 240) if p_hover else QColor(220, 38, 38, 218)
        p_border = QColor("#FCA5A5")
        p_fg = QColor("#FFFFFF")
    else:
        p_bg = QColor(theme.key_idle_bg)
        if p_hover:
            p_bg = p_bg.darker(108) if theme.is_light else p_bg.lighter(120)
        p_border = QColor(theme.accent) if p_hover else QColor(theme.surface_border)
        p_fg = QColor(theme.text_secondary if p_hover else theme.text_muted)
    p_hk = stop_hotkey.strip()
    p_avail = max(14.0, float(stop_rect.width()) - 6.0)
    p_cands: tuple[str, ...] = (
        (f"■ ストップ [{p_hk}]", f"■ 停止 [{p_hk}]", f"■ [{p_hk}]", "■ ストップ", "■ 停止")
        if p_hk
        else ("■ ストップ", "■ 停止")
    )
    p_label = _pick_fitting_button_label(btn_font, p_avail, p_cands)

    painter.fillPath(p_path, p_bg)
    painter.setPen(QPen(p_border, 1.2 if p_hover else 1.0))
    painter.drawPath(p_path)
    painter.setPen(p_fg)
    painter.drawText(p_rf, Qt.AlignmentFlag.AlignCenter, p_label)

    painter.restore()


def paint_wait_timer_card(
    painter: QPainter,
    card_rect: QRect,
    timer_state: WaitTimerState,
    *,
    theme: ThemePalette | None = None,
    is_on: bool = True,
    edit_mode: bool = False,
    hovered_toggle: bool = False,
    hovered_edit: bool = False,
    hovered_device: str | None = None,
    dragging_device: str | None = None,
    hovered_timer_btn: str | None = None,
    start_hotkey: str = "",
    stop_hotkey: str = "",
    paint_buttons: bool = True,
    opacity: float = 0.92,
    font_family: str = "Segoe UI",
    now: float = 0.0,
) -> tuple[QRect | None, QRect | None, QRect, QRect]:
    """大画面モードの待機タイマーカードを描画し、`(toggle_rect, edit_btn_rect, start_rect, stop_rect)` を返す。"""
    active_theme = theme or get_theme(None)
    base_opacity = max(0.35, min(1.0, float(opacity)))
    start_rect, stop_rect = compute_timer_button_rects(card_rect)

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

    # カード本体（非表示設定の編集時は半透明化）
    painter.save()
    painter.setOpacity(base_opacity if is_on else base_opacity * 0.34)

    rf = QRectF(card_rect)
    path = QPainterPath()
    path.addRoundedRect(rf, 10, 10)

    grad = QLinearGradient(rf.left(), rf.top(), rf.left(), rf.bottom())
    grad.setColorAt(0.0, QColor(active_theme.card_bg_top))
    grad.setColorAt(1.0, QColor(active_theme.card_bg_bottom))
    painter.fillPath(path, grad)

    border_col = (
        _blend_color(QColor(active_theme.card_border), QColor(active_theme.accent), 0.55)
        if timer_state.running
        else QColor(active_theme.card_border)
    )
    painter.setPen(QPen(border_col, 1.25 if timer_state.running else 1.15))
    painter.drawPath(path)

    # ヘッダー（ロック ON/OFF で高さ・フォントサイズが変わらないよう edit_mode に依存させない）
    header_h = max(14.0, min(19.0, rf.height() * 0.21))
    header_font = QFont(font_family, max(6, int(round(min(16.0, header_h) * 0.48))), QFont.Weight.Bold)
    painter.setFont(header_font)

    text_x = rf.left() + 8.0
    if timer_state.running:
        dot_r = 2.8
        dot_y = rf.top() + 2.5 + (header_h - dot_r * 2.0) * 0.5
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#10B981") if active_theme.is_light else QColor("#34D399"))
        painter.drawEllipse(QRectF(text_x, dot_y, dot_r * 2.0, dot_r * 2.0))
        text_x += 8.5

    painter.setPen(QColor(active_theme.card_title))
    painter.drawText(
        QRectF(text_x, rf.top() + 2.0, max(20.0, rf.width() - 52.0), header_h),
        Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
        "TIMER",
    )

    # 経過時間デジタル表示（中央揃え・Consolas 太字）
    time_text = timer_state.format_time(now)
    elapsed_val = timer_state.elapsed(now)
    readout_top = rf.top() + header_h + 1.0
    readout_bottom = float(start_rect.y()) - 2.0
    readout_h = max(14.0, readout_bottom - readout_top)
    readout_pad_x = max(5.0, min(9.0, rf.width() * 0.032))
    readout_w = max(24.0, rf.width() - readout_pad_x * 2.0)
    readout_rect = QRectF(rf.left() + readout_pad_x, readout_top, readout_w, readout_h)

    pt_from_h = readout_h * 0.56
    pt_from_w = readout_w / (max(7, len(time_text)) * 0.86)
    readout_pt = max(9.0, min(38.0, pt_from_h, pt_from_w))
    readout_font = QFont("Consolas")
    readout_font.setPointSizeF(readout_pt)
    readout_font.setWeight(QFont.Weight.Bold)
    painter.setFont(readout_font)

    if timer_state.running:
        time_col = QColor(active_theme.accent_soft if not active_theme.is_light else active_theme.accent_strong)
    elif elapsed_val > 0.0:
        time_col = QColor(active_theme.text_primary)
    else:
        time_col = QColor(active_theme.text_secondary)
    painter.setPen(time_col)
    painter.drawText(readout_rect, Qt.AlignmentFlag.AlignCenter, time_text)

    painter.restore()

    # 下部［スタート/0再開］［ストップ］ボタン
    if paint_buttons:
        paint_timer_buttons(
            painter,
            start_rect,
            stop_rect,
            theme=active_theme,
            running=timer_state.running,
            hovered_btn=hovered_timer_btn if is_on else None,
            start_hotkey=start_hotkey,
            stop_hotkey=stop_hotkey,
            font_family=font_family,
            opacity=base_opacity if is_on else base_opacity * 0.34,
        )

    toggle_rect: QRect | None = None
    edit_btn_rect: QRect | None = None
    if edit_mode:
        if not is_on:
            painter.save()
            painter.setOpacity(max(0.85, base_opacity))
            _paint_hidden_card_overlay(
                painter,
                rf,
                "TIMER",
                theme=active_theme,
                font_family=font_family,
            )
            painter.restore()

        if dragging_device == "timer" or hovered_device == "timer":
            painter.save()
            painter.setOpacity(1.0)
            hl_path = QPainterPath()
            hl_path.addRoundedRect(rf.adjusted(1.0, 1.0, -1.0, -1.0), 10, 10)
            pen_style = Qt.PenStyle.SolidLine if dragging_device == "timer" else Qt.PenStyle.DashLine
            pen_w = 2.2 if dragging_device == "timer" else 1.5
            painter.setPen(QPen(QColor(active_theme.accent), pen_w, pen_style))
            painter.drawPath(hl_path)
            painter.restore()

        # 右下リサイズグリップ（編集中のみ）
        painter.save()
        painter.setOpacity(0.95)
        painter.setPen(QPen(QColor(active_theme.accent), 1.8))
        rx2 = card_rect.right() - 3
        ry2 = card_rect.bottom() - 3
        painter.drawLine(rx2 - 9, ry2, rx2, ry2 - 9)
        painter.drawLine(rx2 - 4, ry2, rx2, ry2 - 4)
        painter.restore()

        painter.save()
        painter.setOpacity(1.0)
        toggle_rect = _paint_card_toggle_button(
            painter,
            card_rect,
            is_on=is_on,
            hovered=hovered_toggle,
            font_family=font_family,
        )

        # ON/OFF ボタンの左隣にタイマーボタン設定の［✎ 編集］ボタンを配置
        edit_label = "✎ 編集" if card_rect.width() >= 146 else "✎"
        edit_w = 44 if card_rect.width() >= 146 else 24
        edit_h = 18
        edit_x = toggle_rect.left() - edit_w - 4
        if edit_x >= card_rect.left() + 40:
            edit_btn_rect = QRect(edit_x, card_rect.top() + 3, edit_w, edit_h)
            e_rf = QRectF(edit_btn_rect)
            e_path = QPainterPath()
            e_path.addRoundedRect(e_rf, 5, 5)
            e_bg = QColor(217, 119, 6, 245) if hovered_edit else QColor(180, 83, 9, 225)
            e_border = QColor("#FDE68A") if hovered_edit else QColor("#FCD34D")
            painter.fillPath(e_path, e_bg)
            painter.setPen(QPen(e_border, 1.2))
            painter.drawPath(e_path)
            e_font = QFont(font_family, 8, QFont.Weight.Bold)
            painter.setFont(e_font)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(e_rf, Qt.AlignmentFlag.AlignCenter, edit_label)
        painter.restore()

    painter.restore()
    return (toggle_rect, edit_btn_rect, start_rect, stop_rect)


def _fit_single_line_font(
    family: str,
    text: str,
    *,
    max_width: float,
    start_pt: float,
    min_pt: float,
) -> tuple[QFont, bool]:
    """指定幅に収まる単一行太字フォントを返す。下限でも収まらない場合は `(font, False)`。"""
    pt = max(min_pt, start_pt)
    font = QFont(family)
    font.setWeight(QFont.Weight.Bold)
    font.setPointSizeF(pt)
    if not text:
        return (font, True)
    fm = QFontMetricsF(font)
    adv = fm.horizontalAdvance(text)
    if adv <= max_width or adv <= 0.0:
        return (font, True)
    scaled = pt * (max_width / adv) * 0.96
    if scaled >= min_pt:
        font.setPointSizeF(scaled)
        return (font, True)
    font.setPointSizeF(min_pt)
    return (font, False)


def paint_info_ticker_card(
    painter: QPainter,
    card_rect: QRect,
    frame: InfoTickerFrame,
    *,
    theme: ThemePalette | None = None,
    is_on: bool = True,
    edit_mode: bool = False,
    hovered_toggle: bool = False,
    hovered_edit: bool = False,
    hovered_device: str | None = None,
    dragging_device: str | None = None,
    opacity: float = 0.92,
    font_family: str = "Segoe UI",
) -> tuple[QRect | None, QRect | None]:
    """大画面モードの情報パネル（年月日／時分／自由記入欄のフェード交互表示）を描画する。

    戻り値は `(toggle_rect, edit_btn_rect)`（編集中のみボタン矩形を返す）。
    """
    active_theme = theme or get_theme(None)
    base_opacity = max(0.35, min(1.0, float(opacity)))
    card_opacity = base_opacity if is_on else base_opacity * 0.34
    fade_alpha = max(0.0, min(1.0, float(frame.alpha)))

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

    # カード外枠（背景・ボーダー）
    painter.save()
    painter.setOpacity(card_opacity)

    rf = QRectF(card_rect)
    path = QPainterPath()
    path.addRoundedRect(rf, 10, 10)

    grad = QLinearGradient(rf.left(), rf.top(), rf.left(), rf.bottom())
    grad.setColorAt(0.0, QColor(active_theme.card_bg_top))
    grad.setColorAt(1.0, QColor(active_theme.card_bg_bottom))
    painter.fillPath(path, grad)

    painter.setPen(QPen(QColor(active_theme.card_border), 1.15))
    painter.drawPath(path)

    # ヘッダー（ロック ON/OFF で高さが変わらないよう edit_mode に依存させない）
    header_h = max(14.0, min(19.0, rf.height() * 0.21))
    header_font = QFont(font_family, max(6, int(round(min(16.0, header_h) * 0.48))), QFont.Weight.Bold)
    painter.setFont(header_font)

    dot_r = 2.6
    dot_x = rf.left() + 8.0
    dot_y = rf.top() + 2.5 + (header_h - dot_r * 2.0) * 0.5
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(active_theme.accent))
    painter.drawEllipse(QRectF(dot_x, dot_y, dot_r * 2.0, dot_r * 2.0))

    # フェード連動のセクション見出し（DATE / TIME / MEMO）
    if fade_alpha > 0.01:
        painter.save()
        painter.setOpacity(card_opacity * fade_alpha)
        painter.setPen(QColor(active_theme.card_title))
        painter.drawText(
            QRectF(dot_x + 8.0, rf.top() + 2.0, max(24.0, rf.width() - 60.0), header_h),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            frame.title,
        )
        painter.restore()

    # メインテキスト領域（フェードアウト → フェードインで切り替え）
    body_pad_x = max(6.0, min(10.0, rf.width() * 0.045))
    body_top = rf.top() + header_h + 1.0
    body_bottom = rf.bottom() - 11.0
    body_h = max(16.0, body_bottom - body_top)
    body_w = max(24.0, rf.width() - body_pad_x * 2.0)
    body_rect = QRectF(rf.left() + body_pad_x, body_top, body_w, body_h)

    if fade_alpha > 0.01 and frame.text:
        painter.save()
        painter.setOpacity(card_opacity * fade_alpha)
        if frame.slide_kind == "time":
            t_font, _ = _fit_single_line_font(
                "Consolas",
                frame.text,
                max_width=body_w,
                start_pt=max(11.0, min(42.0, body_h * 0.64)),
                min_pt=9.0,
            )
            painter.setFont(t_font)
            painter.setPen(
                QColor(active_theme.accent_soft if not active_theme.is_light else active_theme.accent_strong)
            )
            painter.drawText(body_rect, Qt.AlignmentFlag.AlignCenter, frame.text)
        elif frame.slide_kind == "date":
            d_font, _ = _fit_single_line_font(
                "Consolas",
                frame.text,
                max_width=body_w,
                start_pt=max(9.0, min(28.0, body_h * 0.44)),
                min_pt=7.5,
            )
            painter.setFont(d_font)
            painter.setPen(QColor(active_theme.text_primary))
            painter.drawText(body_rect, Qt.AlignmentFlag.AlignCenter, frame.text)
        else:
            m_font, fits_single = _fit_single_line_font(
                font_family,
                frame.text,
                max_width=body_w,
                start_pt=max(9.0, min(26.0, body_h * 0.44)),
                min_pt=9.0,
            )
            painter.setPen(QColor(active_theme.text_primary))
            if fits_single:
                painter.setFont(m_font)
                painter.drawText(body_rect, Qt.AlignmentFlag.AlignCenter, frame.text)
            else:
                wrap_font = QFont(font_family)
                wrap_font.setWeight(QFont.Weight.Bold)
                wrap_font.setPointSizeF(max(7.5, min(14.0, body_h * 0.30)))
                painter.setFont(wrap_font)
                painter.drawText(
                    body_rect,
                    Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                    frame.text,
                )
        painter.restore()

    # 下部スライドインジケータードット（2 項目または 3 項目）
    dot_count = max(1, int(frame.slide_count))
    dot_spacing = 8.5
    ind_r = 2.0
    total_dots_w = (dot_count - 1) * dot_spacing
    start_dot_x = rf.center().x() - total_dots_w * 0.5
    ind_y = rf.bottom() - 5.5
    painter.setPen(Qt.PenStyle.NoPen)
    for i in range(dot_count):
        cx = start_dot_x + i * dot_spacing
        is_cur = i == frame.slide_index
        painter.setBrush(
            QColor(active_theme.accent) if is_cur else QColor(active_theme.surface_border)
        )
        r = ind_r * (1.15 if is_cur else 0.85)
        painter.drawEllipse(QPointF(cx, ind_y), r, r)

    painter.restore()

    toggle_rect: QRect | None = None
    edit_btn_rect: QRect | None = None
    if edit_mode:
        if not is_on:
            painter.save()
            painter.setOpacity(max(0.85, base_opacity))
            _paint_hidden_card_overlay(
                painter,
                rf,
                "INFO",
                theme=active_theme,
                font_family=font_family,
            )
            painter.restore()

        if dragging_device == "info" or hovered_device == "info":
            painter.save()
            painter.setOpacity(1.0)
            hl_path = QPainterPath()
            hl_path.addRoundedRect(rf.adjusted(1.0, 1.0, -1.0, -1.0), 10, 10)
            pen_style = Qt.PenStyle.SolidLine if dragging_device == "info" else Qt.PenStyle.DashLine
            pen_w = 2.2 if dragging_device == "info" else 1.5
            painter.setPen(QPen(QColor(active_theme.accent), pen_w, pen_style))
            painter.drawPath(hl_path)
            painter.restore()

        # 右下リサイズグリップ（編集中のみ）
        painter.save()
        painter.setOpacity(0.95)
        painter.setPen(QPen(QColor(active_theme.accent), 1.8))
        rx2 = card_rect.right() - 3
        ry2 = card_rect.bottom() - 3
        painter.drawLine(rx2 - 9, ry2, rx2, ry2 - 9)
        painter.drawLine(rx2 - 4, ry2, rx2, ry2 - 4)
        painter.restore()

        painter.save()
        painter.setOpacity(1.0)
        toggle_rect = _paint_card_toggle_button(
            painter,
            card_rect,
            is_on=is_on,
            hovered=hovered_toggle,
            font_family=font_family,
        )

        # ON/OFF ボタンの左隣に自由記入欄の［✎ 編集］ボタンを配置
        edit_label = "✎ 編集" if card_rect.width() >= 156 else "✎"
        edit_w = 46 if card_rect.width() >= 156 else 22
        edit_h = 18
        edit_x = toggle_rect.left() - edit_w - 4
        if edit_x >= card_rect.left() + 36:
            edit_btn_rect = QRect(edit_x, card_rect.top() + 3, edit_w, edit_h)
            e_rf = QRectF(edit_btn_rect)
            e_path = QPainterPath()
            e_path.addRoundedRect(e_rf, 5, 5)
            e_bg = QColor(217, 119, 6, 245) if hovered_edit else QColor(180, 83, 9, 225)
            e_border = QColor("#FDE68A") if hovered_edit else QColor("#FCD34D")
            painter.fillPath(e_path, e_bg)
            painter.setPen(QPen(e_border, 1.2))
            painter.drawPath(e_path)
            e_font = QFont(font_family, 8, QFont.Weight.Bold)
            painter.setFont(e_font)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(e_rf, Qt.AlignmentFlag.AlignCenter, edit_label)
        painter.restore()

    painter.restore()
    return (toggle_rect, edit_btn_rect)


def paint_ocr_palette_roi_card(
    painter: QPainter,
    card_rect: QRect,
    *,
    theme: ThemePalette | None = None,
    is_on: bool = False,
    detected_back_palette: bool = False,
    detected_weapon_number: int | None = None,
    hovered_toggle: bool = False,
    hovered_device: str | None = None,
    dragging_device: str | None = None,
    font_family: str = "Segoe UI",
    viewport_rect: QRect | None = None,
) -> tuple[QRect, QRect]:
    """ロック解除中（編集画面）のみ描画する OCR 武器番号＋周囲色監視枠を描画し、`(ON/OFF ボタン矩形, 説明カード矩形)` を返す。

    - 監視枠（赤枠）の内側は着色せず（クリック判定用の極微 alpha=1 のみ）完全に透過させ、
      編集中に OCR の色判定（表：紺／裏：オレンジ）へ自ウィンドウの色が混ざるのを防ぐ。
    - 赤枠のすぐ右上に「OCR ON / OFF」切替ボタンと現在状態ピルを配置する。
    - 横読みログと重ならないよう、赤枠の右側（画面右端付近では左側）に説明カードを配置し、
      説明カード自体もドラッグして赤枠ごと移動できるようにする。
    """
    active_theme = theme if theme is not None else get_theme(None)
    rf = QRectF(card_rect)
    vp = viewport_rect if viewport_rect is not None else painter.viewport()
    vp_left = vp.left() + 4
    vp_right = vp.right() - 4
    vp_top = vp.top() + 4
    vp_bottom = vp.bottom() - 4

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

    # 内側は着色せず alpha=1（視覚上 100% 透明・色変化ゼロ、かつ Win32 ドラッグ判定のみ有効）
    box_path = QPainterPath()
    box_path.addRoundedRect(rf.adjusted(0.8, 0.8, -0.8, -0.8), 3, 3)
    painter.fillPath(box_path, QColor(0, 0, 0, 1))

    if is_on:
        border_col = QColor("#F97316") if detected_back_palette else QColor("#EF4444")
    else:
        border_col = QColor(239, 68, 68, 195)

    is_active_drag = dragging_device == "ocr_palette"
    is_hover = hovered_device == "ocr_palette"
    pen_style = Qt.PenStyle.SolidLine if (is_active_drag or is_on) else Qt.PenStyle.DashLine
    pen_w = 2.4 if is_active_drag else (2.0 if (is_on or is_hover) else 1.7)
    painter.setPen(QPen(border_col, pen_w, pen_style))
    painter.drawPath(box_path)

    # 右下リサイズグリップ（極小・外周角のみ）
    painter.setPen(QPen(QColor(active_theme.accent) if is_on else QColor("#FCA5A5"), 1.6))
    rx2 = card_rect.right() - 1
    ry2 = card_rect.bottom() - 1
    painter.drawLine(rx2 - 6, ry2, rx2, ry2 - 6)
    painter.drawLine(rx2 - 3, ry2, rx2, ry2 - 3)

    # --- 赤枠のすぐ右上: 「OCR ON / OFF」ボタン ＋ ステータス表示ピル ---
    bar_h = 20
    bar_gap = 4
    place_above = (card_rect.top() - bar_h - bar_gap) >= vp_top
    bar_y = (card_rect.top() - bar_h - bar_gap) if place_above else (card_rect.bottom() + bar_gap)

    btn_font = QFont(font_family, 7, QFont.Weight.Bold)
    painter.setFont(btn_font)
    btn_fm = QFontMetrics(btn_font)
    btn_txt = "自動認識 ON" if is_on else "自動認識 OFF"
    btn_w = max(72, btn_fm.horizontalAdvance(btn_txt) + 14)

    # 赤枠の右上に揃えて配置（画面外にはみ出さないようクランプ）
    toggle_x = card_rect.right() - btn_w + 1
    if toggle_x + btn_w > vp_right:
        toggle_x = vp_right - btn_w
    if toggle_x < vp_left:
        toggle_x = vp_left
    toggle_rect = QRect(int(toggle_x), int(bar_y), int(btn_w), bar_h)

    btn_path = QPainterPath()
    btn_path.addRoundedRect(QRectF(toggle_rect), 4, 4)
    if is_on:
        bg = QColor(5, 150, 105, 248 if hovered_toggle else 225)
        bdr = QColor("#6EE7B7")
        fg = QColor("#FFFFFF")
    else:
        bg = QColor(51, 65, 85, 245 if hovered_toggle else 215)
        bdr = QColor("#FCA5A5") if hovered_toggle else QColor("#94A3B8")
        fg = QColor("#F1F5F9")
    painter.fillPath(btn_path, bg)
    painter.setPen(QPen(bdr, 1.2 if (is_on or hovered_toggle) else 1.0))
    painter.drawPath(btn_path)
    painter.setPen(fg)
    painter.drawText(toggle_rect, Qt.AlignmentFlag.AlignCenter, btn_txt)

    # ボタン左隣に現在の認識結果ピルを表示
    if is_on:
        pal_txt = "裏(橙)" if detected_back_palette else "表(紺)"
        num_txt = f"#{detected_weapon_number}" if detected_weapon_number is not None else "#-"
        status_txt = f"{pal_txt} {num_txt}"
        pill_fg = QColor("#FDE68A") if detected_back_palette else QColor("#E0F2FE")
    else:
        status_txt = "停止中"
        pill_fg = QColor("#CBD5E1")

    st_w = btn_fm.horizontalAdvance(status_txt) + 12
    st_x = toggle_rect.left() - 4 - st_w
    if st_x >= vp_left:
        st_rect = QRectF(st_x, bar_y, st_w, bar_h)
        st_path = QPainterPath()
        st_path.addRoundedRect(st_rect, 4, 4)
        painter.fillPath(st_path, QColor(15, 23, 42, 225))
        painter.setPen(QPen(border_col, 1.0))
        painter.drawPath(st_path)
        painter.setPen(pill_fg)
        painter.drawText(st_rect, Qt.AlignmentFlag.AlignCenter, status_txt)

    # --- 説明カード（横読みログと被らないよう赤枠の右側へ配置・ドラッグ移動対応） ---
    title_font = QFont(font_family, 8, QFont.Weight.Bold)
    body_font = QFont(font_family, 7)
    title_fm = QFontMetrics(title_font)
    body_fm = QFontMetrics(body_font)

    title_text = "■ 武器切替＆表裏パレット自動認識機能（ドラッグ移動可）"
    body_lines = (
        "赤枠で「武器番号(1〜6)」と「周囲の色」だけを囲んでください",
        "・枠内の白数字(1〜6) → 対応する武器タブへ自動切替",
        "・枠内の周囲の色(紺⇔橙) → 表／裏パレットを自動切替",
    )

    pad_x = 10
    pad_y = 6
    title_h = max(15, title_fm.height())
    line_h = max(13, body_fm.height() + 1)
    content_w = max(
        title_fm.horizontalAdvance(title_text),
        *(body_fm.horizontalAdvance(line) for line in body_lines),
    )
    guide_w = content_w + pad_x * 2
    guide_h = pad_y * 2 + title_h + 3 + line_h * len(body_lines)

    # 横位置: 基本は赤枠の右側へ配置（右端余白が足りなければ左側へ自動退避）
    side_gap = 6
    right_x = card_rect.right() + side_gap
    left_x = card_rect.left() - guide_w - side_gap
    if right_x + guide_w <= vp_right:
        guide_x = right_x
    elif left_x >= vp_left:
        guide_x = left_x
    else:
        guide_x = max(vp_left, vp_right - guide_w)

    # 縦位置: 赤枠の上端に揃えて配置し、画面上下端からはみ出さないようクランプ
    guide_y = card_rect.top() - 2
    if guide_y + guide_h > vp_bottom:
        guide_y = vp_bottom - guide_h
    if guide_y < vp_top:
        guide_y = vp_top

    guide_rect = QRect(int(guide_x), int(guide_y), int(guide_w), int(guide_h))
    guide_path = QPainterPath()
    guide_path.addRoundedRect(QRectF(guide_rect), 6, 6)
    painter.fillPath(guide_path, QColor(15, 23, 42, 240 if (is_hover or is_active_drag) else 230))
    guide_pen_w = 1.8 if (is_hover or is_active_drag) else 1.2
    painter.setPen(QPen(border_col, guide_pen_w))
    painter.drawPath(guide_path)

    cur_y = guide_y + pad_y
    painter.setFont(title_font)
    painter.setPen(QColor("#FDE68A") if (is_on and detected_back_palette) else QColor("#FCA5A5"))
    painter.drawText(
        QRectF(guide_x + pad_x, cur_y, content_w, title_h),
        Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
        title_text,
    )
    cur_y += title_h + 3

    painter.setFont(body_font)
    for idx, line in enumerate(body_lines):
        painter.setPen(QColor("#F8FAFC") if idx == 0 else QColor("#CBD5E1"))
        painter.drawText(
            QRectF(guide_x + pad_x, cur_y, content_w, line_h),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            line,
        )
        cur_y += line_h

    painter.restore()
    return (toggle_rect, guide_rect)




