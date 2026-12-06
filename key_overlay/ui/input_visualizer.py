"""大画面モード下部ドックの入力ビジュアライザ描画モジュール（QPainter ベクター描画）。

外部画像アセットや商標ロゴを一切使わず、以下の 3 デバイスをオリジナル描画する:
- 70%（71キー）キーボード（メイン＋ナビゲーション＋独立矢印キー、ファンクション行・テンキーなし）
- サイドボタン付きゲーミングマウス（LMB / RMB / MMB / Wheel↑↓ / MB5・MB4 サイドボタン）
- Xbox 互換配置ゲームパッド（非対称アナログスティック / 十字キー / A・B・X・Y / LB・RB / LT・RT、中央は汎用インジケーター）
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)

from ..models import KeyCategory
from ..visualizer_state import (
    KEYBOARD_70_LAYOUT,
    KEYBOARD_GRID_HEIGHT_U,
    KEYBOARD_GRID_WIDTH_U,
    InputVisualizerState,
    KeycapDef,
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
    font_family: str,
    accent: QColor,
    active_dot: bool = False,
    edit_mode: bool = False,
) -> QRectF:
    """各デバイスカード共通の半透明ダークガラス枠を描画し、内側コンテンツ領域を返す。"""
    path = QPainterPath()
    path.addRoundedRect(rect, 10, 10)

    grad = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.bottom())
    grad.setColorAt(0.0, QColor(14, 21, 36, 198))
    grad.setColorAt(1.0, QColor(8, 12, 22, 208))
    painter.fillPath(path, grad)

    border_col = QColor(accent)
    border_col.setAlpha(95)
    painter.setPen(QPen(border_col, 1.1))
    painter.drawPath(path)

    header_h = max(17.0, min(20.0, rect.height() * 0.13)) if edit_mode else max(13.0, min(16.0, rect.height() * 0.10))
    header_font = QFont(font_family, max(6, int(round(min(16.0, header_h) * 0.48))), QFont.Weight.Bold)
    painter.setFont(header_font)

    text_x = rect.left() + 9.0
    if active_dot:
        dot_r = 3.0
        dot_y = rect.top() + 3.5 + (header_h - dot_r * 2.0) * 0.5
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#34D399"))
        painter.drawEllipse(QRectF(text_x, dot_y, dot_r * 2.0, dot_r * 2.0))
        text_x += 9.0

    title_right_reserve = 52.0 if edit_mode else 18.0
    painter.setPen(QColor(148, 163, 184, 215))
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
    font_family: str,
) -> None:
    """ロック解除中に OFF にされたカードへグレーアウト＋大きな「非表示」オーバーレイを描画する。"""
    path = QPainterPath()
    path.addRoundedRect(card_rect, 10, 10)

    # カード全体をグレーアウトする半透明マット層
    painter.fillPath(path, QColor(30, 36, 48, 195))
    painter.setPen(QPen(QColor(148, 163, 184, 175), 1.4, Qt.PenStyle.DashLine))
    painter.drawPath(path)

    # 左上タイトルは読める状態で再描画
    header_h = max(17.0, min(20.0, card_rect.height() * 0.13))
    header_font = QFont(font_family, max(6, int(round(min(16.0, header_h) * 0.48))), QFont.Weight.Bold)
    painter.setFont(header_font)
    painter.setPen(QColor(148, 163, 184, 215))
    painter.drawText(
        QRectF(card_rect.left() + 9.0, card_rect.top() + 2.5, max(20.0, card_rect.width() - 56.0), header_h),
        Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
        title,
    )

    # カード中央に大きく「非表示」を表示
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

    # 文字の視認性を高めるドロップシャドウ + 高コントラスト文字
    painter.setPen(QColor(10, 14, 24, 220))
    painter.drawText(body_rect.translated(1.5, 1.5), Qt.AlignmentFlag.AlignCenter, "非表示")
    painter.setPen(QColor(226, 232, 240, 235))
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
    show_keyboard: bool = True,
    show_mouse: bool = True,
    show_gamepad: bool = True,
    edit_mode: bool = False,
    hovered_toggle_device: str | None = None,
    enable_animations: bool = True,
    opacity: float = 0.92,
    font_family: str = "Segoe UI",
    now: float = 0.0,
) -> dict[str, QRect]:
    """大画面モードの画面左下に入力ビジュアライザ群を描画する。

    `edit_mode=True`（ロック解除中）は 3 デバイスすべてを表示して右上に ON/OFF ボタンを配置し、
    OFF のデバイスはグレーアウト＋「非表示」表示にする。戻り値は各 ON/OFF ボタンのヒット矩形辞書。
    """
    raw_rects = compute_visualizer_dock_rects(
        area_rect.width(),
        area_rect.height(),
        show_keyboard=show_keyboard,
        show_mouse=show_mouse,
        show_gamepad=show_gamepad,
        include_hidden=edit_mode,
    )
    if not raw_rects:
        return {}

    visibility_map = {
        "keyboard": show_keyboard,
        "mouse": show_mouse,
        "gamepad": show_gamepad,
    }
    title_map = {
        "keyboard": "KEYBOARD (70%)",
        "mouse": "MOUSE",
        "gamepad": "GAMEPAD",
    }

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    base_opacity = max(0.35, min(1.0, float(opacity)))

    toggle_rects: dict[str, QRect] = {}
    for key, (rx, ry, rw, rh) in raw_rects.items():
        qrect = QRect(area_rect.x() + rx, area_rect.y() + ry, rw, rh)
        is_on = visibility_map.get(key, True)

        painter.save()
        painter.setOpacity(base_opacity if is_on else base_opacity * 0.34)
        if key == "keyboard":
            _paint_keyboard_card(
                painter,
                QRectF(qrect),
                state,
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
                    font_family=font_family,
                )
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
    enable_animations: bool,
    font_family: str,
    now: float,
    edit_mode: bool = False,
) -> None:
    content = _draw_card_frame(
        painter,
        card_rect,
        "KEYBOARD (70%)",
        font_family=font_family,
        accent=QColor("#38BDF8"),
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

    for keycap in KEYBOARD_70_LAYOUT:
        _paint_keycap(
            painter,
            keycap,
            origin_x=origin_x,
            origin_y=origin_y,
            unit=unit,
            gap=gap,
            state=state,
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
        idle_bg = QColor(14, 38, 58, 225)
        active_bg = QColor(14, 165, 233, 250)
        idle_border = QColor(56, 189, 248, 145)
        active_border = QColor("#E0F2FE")
        idle_fg = QColor("#BAE6FD")
    elif keycap.category == KeyCategory.MODIFIER:
        idle_bg = QColor(31, 22, 54, 220)
        active_bg = QColor(124, 58, 237, 250)
        idle_border = QColor(167, 139, 250, 125)
        active_border = QColor("#EDE9FE")
        idle_fg = QColor("#DDD6FE")
    else:
        idle_bg = QColor(22, 31, 48, 220)
        active_bg = QColor(2, 132, 199, 248)
        idle_border = QColor(100, 116, 139, 130)
        active_border = QColor("#7DD3FC")
        idle_fg = QColor("#CBD5E1")

    bg = _blend_color(idle_bg, active_bg, glow)
    border = _blend_color(idle_border, active_border, glow)
    fg = _blend_color(idle_fg, QColor("#FFFFFF"), glow)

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
    grad.setColorAt(0.0, bg.lighter(115 if glow > 0.1 else 108))
    grad.setColorAt(1.0, bg.darker(110))
    painter.fillPath(path, grad)

    painter.setPen(QPen(border, 1.35 if glow > 0.3 else 0.9))
    painter.drawPath(path)

    # ラベル文字サイズをキー幅・文字数に合わせて自動調整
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
    enable_animations: bool,
    font_family: str,
    now: float,
    edit_mode: bool = False,
) -> None:
    content = _draw_card_frame(
        painter,
        card_rect,
        "MOUSE",
        font_family=font_family,
        accent=QColor("#F59E0B"),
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

    # 左側サイドボタンのスペースを確保した上でマウス本体を中央やや右に配置
    body_h = content.height() * 0.94
    body_w = min(content.width() * 0.66, body_h * 0.64)
    side_reserve = max(14.0, body_w * 0.24)
    total_w = body_w + side_reserve
    start_x = content.left() + (content.width() - total_w) * 0.5
    body_x = start_x + side_reserve
    body_y = content.top() + (content.height() - body_h) * 0.5
    body_rect = QRectF(body_x, body_y, body_w, body_h)

    # マウス本体シルエット（丸みのあるゲーミングマウス形状）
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

    # 本体ベース塗り
    body_grad = QLinearGradient(cx, top_y, cx, bot_y)
    body_grad.setColorAt(0.0, QColor(30, 41, 59, 235))
    body_grad.setColorAt(1.0, QColor(15, 23, 42, 240))
    painter.fillPath(body_path, body_grad)

    # 左右ボタン（本体シルエットにクリップして描画）
    amber = QColor(245, 158, 11, 248)
    idle_btn = QColor(36, 48, 70, 220)

    painter.save()
    painter.setClipPath(body_path)

    lmb_rect = QRectF(left_x - 4, top_y - 2, (cx - left_x) + 3.5, (split_y - top_y) + 2)
    painter.fillRect(lmb_rect, _blend_color(idle_btn, amber, g_lmb))

    rmb_rect = QRectF(cx + 0.5, top_y - 2, (right_x - cx) + 4.0, (split_y - top_y) + 2)
    painter.fillRect(rmb_rect, _blend_color(idle_btn, amber, g_rmb))

    # 左右ボタンの分割線
    painter.setPen(QPen(QColor(15, 23, 42, 230), 1.8))
    painter.drawLine(QPointF(cx, top_y), QPointF(cx, split_y))
    painter.drawLine(QPointF(left_x - 2, split_y), QPointF(right_x + 2, split_y))
    painter.restore()

    # マウス本体外枠
    painter.setPen(QPen(QColor(148, 163, 184, 155), 1.3))
    painter.drawPath(body_path)

    # L / R ラベル
    btn_font = QFont(font_family, max(7, int(round(body_w * 0.14))), QFont.Weight.Bold)
    painter.setFont(btn_font)
    painter.setPen(_blend_color(QColor("#CBD5E1"), QColor("#FFFFFF"), g_lmb))
    painter.drawText(
        QRectF(left_x + 2, top_y + body_h * 0.13, body_w * 0.42, body_h * 0.22),
        Qt.AlignmentFlag.AlignCenter,
        "L",
    )
    painter.setPen(_blend_color(QColor("#CBD5E1"), QColor("#FFFFFF"), g_rmb))
    painter.drawText(
        QRectF(cx + body_w * 0.06, top_y + body_h * 0.13, body_w * 0.42, body_h * 0.22),
        Qt.AlignmentFlag.AlignCenter,
        "R",
    )

    # スクロールホイール（中央クリック + 上下スクロール発光）
    wh_w = max(8.0, body_w * 0.19)
    wh_h = max(18.0, body_h * 0.24)
    wh_rect = QRectF(cx - wh_w * 0.5, top_y + body_h * 0.11, wh_w, wh_h)
    wh_path = QPainterPath()
    wh_path.addRoundedRect(wh_rect, wh_w * 0.45, wh_w * 0.45)

    emerald = QColor(52, 211, 153, 250)
    wh_base = QColor(15, 23, 42, 245)
    wh_col = _blend_color(wh_base, amber, g_mmb)
    if max(g_wh_up, g_wh_dn) > g_mmb:
        wh_col = _blend_color(wh_col, emerald, max(g_wh_up, g_wh_dn) * 0.85)
    painter.fillPath(wh_path, wh_col)
    painter.setPen(
        QPen(
            _blend_color(QColor("#94A3B8"), QColor("#FEF3C7"), max(g_mmb, g_wh_up, g_wh_dn)),
            1.2,
        )
    )
    painter.drawPath(wh_path)

    # ホイール上下方向インジケーター（▲ / ▼）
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
    painter.setBrush(_blend_color(QColor(100, 116, 139, 175), QColor("#A7F3D0"), g_wh_up))
    painter.drawPolygon(up_poly)

    dn_poly = QPolygonF(
        [
            QPointF(cx, dn_center_y + tri_r),
            QPointF(cx - tri_r, dn_center_y - tri_r * 0.7),
            QPointF(cx + tri_r, dn_center_y - tri_r * 0.7),
        ]
    )
    painter.setBrush(_blend_color(QColor(100, 116, 139, 175), QColor("#A7F3D0"), g_wh_dn))
    painter.drawPolygon(dn_poly)

    # 左側面サイドボタン（上: MB5 前進 / 下: MB4 戻る）
    side_w = max(8.5, body_w * 0.17)
    side_h = max(16.0, body_h * 0.19)
    side_x = left_x - side_w + 2.0
    mb5_rect = QRectF(side_x, top_y + body_h * 0.34, side_w, side_h)
    mb4_rect = QRectF(side_x, mb5_rect.bottom() + max(3.5, body_h * 0.035), side_w, side_h)

    side_font = QFont(font_family, max(6, int(round(body_w * 0.115))), QFont.Weight.Bold)
    for s_rect, s_glow, s_label in (
        (mb5_rect, g_mb5, "5"),
        (mb4_rect, g_mb4, "4"),
    ):
        s_path = QPainterPath()
        s_path.addRoundedRect(s_rect, 3.5, 3.5)
        if enable_animations and s_glow > 0.05:
            halo = QColor(251, 146, 60, int(140 * s_glow))
            painter.setPen(QPen(halo, 2.2))
            painter.drawPath(s_path)
        s_bg = _blend_color(QColor(30, 41, 59, 235), QColor(249, 115, 22, 252), s_glow)
        s_border = _blend_color(QColor("#F59E0B"), QColor("#FEF3C7"), s_glow)
        painter.fillPath(s_path, s_bg)
        painter.setPen(QPen(s_border, 1.35 if s_glow > 0.2 else 1.0))
        painter.drawPath(s_path)

        painter.setFont(side_font)
        painter.setPen(_blend_color(QColor("#FDE68A"), QColor("#FFFFFF"), s_glow))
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
        enable_animations=enable_animations,
    )


def _paint_mouse_motion_axes(
    painter: QPainter,
    *,
    center: QPointF,
    radius: float,
    mx: float,
    my: float,
    enable_animations: bool,
) -> None:
    """マウス本体パーム部に X 軸・Y 軸の移動／加速方向矢印と合成ベクトル矢印を描画する。"""
    mag = min(1.0, math.hypot(mx, my))

    # 背景センサー円
    painter.setBrush(QColor(10, 16, 28, 220))
    ring_col = _blend_color(QColor(71, 85, 105, 130), QColor(56, 189, 248, 220), mag)
    painter.setPen(QPen(ring_col, 1.2 if mag > 0.05 else 0.95))
    painter.drawEllipse(center, radius, radius)

    # 基準 X 軸（水平） / Y 軸（垂直）のガイドライン
    axis_span = radius * 0.68
    painter.setPen(QPen(QColor(71, 85, 105, 105), 0.9))
    painter.drawLine(
        QPointF(center.x() - axis_span, center.y()),
        QPointF(center.x() + axis_span, center.y()),
    )
    painter.drawLine(
        QPointF(center.x(), center.y() - axis_span),
        QPointF(center.x(), center.y() + axis_span),
    )

    # X 軸・Y 軸それぞれの移動成分バー（X = シアン系、Y = エメラルド系）
    x_pos = max(0.0, mx)
    x_neg = max(0.0, -mx)
    y_pos = max(0.0, my)  # 下方向
    y_neg = max(0.0, -my)  # 上方向

    if x_pos > 0.04:
        painter.setPen(QPen(QColor(56, 189, 248, int(110 + 145 * x_pos)), 2.1))
        painter.drawLine(center, QPointF(center.x() + axis_span * x_pos, center.y()))
    elif x_neg > 0.04:
        painter.setPen(QPen(QColor(56, 189, 248, int(110 + 145 * x_neg)), 2.1))
        painter.drawLine(center, QPointF(center.x() - axis_span * x_neg, center.y()))

    if y_pos > 0.04:
        painter.setPen(QPen(QColor(52, 211, 153, int(110 + 145 * y_pos)), 2.1))
        painter.drawLine(center, QPointF(center.x(), center.y() + axis_span * y_pos))
    elif y_neg > 0.04:
        painter.setPen(QPen(QColor(52, 211, 153, int(110 + 145 * y_neg)), 2.1))
        painter.drawLine(center, QPointF(center.x(), center.y() - axis_span * y_neg))

    # 4 方向軸チップ矢印（左/右 = X 軸、上/下 = Y 軸）
    tip_offset = radius * 0.86
    head_len = max(3.2, radius * 0.24)
    head_w = max(2.4, radius * 0.19)
    idle_arrow = QColor(71, 85, 105, 165)
    x_active = QColor(125, 211, 252, 252)
    y_active = QColor(110, 231, 183, 252)
    painter.setPen(Qt.PenStyle.NoPen)

    # 右 (+X)
    painter.setBrush(_blend_color(idle_arrow, x_active, x_pos))
    painter.drawPolygon(
        QPolygonF(
            [
                QPointF(center.x() + tip_offset, center.y()),
                QPointF(center.x() + tip_offset - head_len, center.y() - head_w),
                QPointF(center.x() + tip_offset - head_len, center.y() + head_w),
            ]
        )
    )
    # 左 (-X)
    painter.setBrush(_blend_color(idle_arrow, x_active, x_neg))
    painter.drawPolygon(
        QPolygonF(
            [
                QPointF(center.x() - tip_offset, center.y()),
                QPointF(center.x() - tip_offset + head_len, center.y() - head_w),
                QPointF(center.x() - tip_offset + head_len, center.y() + head_w),
            ]
        )
    )
    # 上 (-Y)
    painter.setBrush(_blend_color(idle_arrow, y_active, y_neg))
    painter.drawPolygon(
        QPolygonF(
            [
                QPointF(center.x(), center.y() - tip_offset),
                QPointF(center.x() - head_w, center.y() - tip_offset + head_len),
                QPointF(center.x() + head_w, center.y() - tip_offset + head_len),
            ]
        )
    )
    # 下 (+Y)
    painter.setBrush(_blend_color(idle_arrow, y_active, y_pos))
    painter.drawPolygon(
        QPolygonF(
            [
                QPointF(center.x(), center.y() + tip_offset),
                QPointF(center.x() - head_w, center.y() + tip_offset - head_len),
                QPointF(center.x() + head_w, center.y() + tip_offset - head_len),
            ]
        )
    )

    # 2D 合成加速ベクトル矢印（斜め移動も一目で分かるアンバー発光矢印）
    if mag > 0.05:
        angle = math.atan2(my, mx)
        vec_len = radius * (0.28 + 0.56 * mag)
        tip = QPointF(
            center.x() + math.cos(angle) * vec_len,
            center.y() + math.sin(angle) * vec_len,
        )
        if enable_animations:
            glow_pen = QPen(QColor(251, 191, 36, int(110 * mag)), 4.0)
            glow_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(glow_pen)
            painter.drawLine(center, tip)

        vec_pen = QPen(QColor(254, 243, 199, int(170 + 85 * mag)), 1.9)
        vec_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(vec_pen)
        painter.drawLine(center, tip)

        # ベクトル先端の三角形矢じり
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
        painter.setBrush(QColor("#FEF3C7"))
        painter.drawPolygon(QPolygonF([tip, p1, p2]))

    # 中央原点ドット
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#FBBF24") if mag > 0.05 else QColor(148, 163, 184, 150))
    painter.drawEllipse(center, 2.0, 2.0)


def _paint_gamepad_card(
    painter: QPainter,
    card_rect: QRectF,
    state: InputVisualizerState,
    *,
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
        font_family=font_family,
        accent=QColor("#FB7185"),
        active_dot=state.gamepad_seen,
        edit_mode=edit_mode,
    )

    # 正規化キャンバス（幅:高さ = 1.56:1）を content 内に中央フィット
    pad_w = min(content.width(), content.height() * 1.56)
    pad_h = pad_w / 1.56
    ox = content.left() + (content.width() - pad_w) * 0.5
    oy = content.top() + (content.height() - pad_h) * 0.5

    def pt(nx: float, ny: float) -> QPointF:
        return QPointF(ox + nx * pad_w, oy + ny * pad_h)

    fade = 0.20 if enable_animations else 0.08
    rose = QColor(244, 63, 94, 248)
    cyan = QColor(56, 189, 248, 248)
    idle_ctrl = QColor(30, 41, 59, 235)
    idle_border = QColor(100, 116, 139, 170)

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
        painter.fillPath(t_path, QColor(15, 23, 42, 225))
        if trig_val > 0.02:
            painter.save()
            painter.setClipPath(t_path)
            fill_h = th * min(1.0, trig_val)
            painter.fillRect(
                QRectF(tx, ty + th - fill_h, tw, fill_h),
                _blend_color(QColor(225, 29, 72, 210), QColor(251, 113, 133, 250), trig_val),
            )
            painter.restore()
        painter.setPen(QPen(_blend_color(idle_border, QColor("#FDA4AF"), trig_val), 1.1))
        painter.drawPath(t_path)
        painter.setFont(trig_font)
        painter.setPen(_blend_color(QColor("#CBD5E1"), QColor("#FFFFFF"), trig_val))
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
        painter.fillPath(b_path, _blend_color(idle_ctrl, rose, glow_v))
        painter.setPen(QPen(_blend_color(idle_border, QColor("#FFE4E6"), glow_v), 1.2))
        painter.drawPath(b_path)
        painter.setFont(trig_font)
        painter.setPen(_blend_color(QColor("#CBD5E1"), QColor("#FFFFFF"), glow_v))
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
    shell_grad.setColorAt(0.0, QColor(34, 45, 66, 238))
    shell_grad.setColorAt(1.0, QColor(15, 23, 42, 245))
    painter.fillPath(shell, shell_grad)
    painter.setPen(QPen(QColor(148, 163, 184, 150), 1.35))
    painter.drawPath(shell)

    # 4. 中央汎用ガイドリング（商標ロゴは描かず汎用インジケーターのみ）
    guide_c = pt(0.50, 0.34)
    guide_r = pad_h * 0.055
    painter.setBrush(QColor(15, 23, 42, 235))
    painter.setPen(
        QPen(
            QColor("#34D399") if state.gamepad_seen else QColor(148, 163, 184, 130),
            1.4,
        )
    )
    painter.drawEllipse(guide_c, guide_r, guide_r)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(
        QColor("#6EE7B7") if state.gamepad_seen else QColor(100, 116, 139, 150)
    )
    painter.drawEllipse(guide_c, guide_r * 0.36, guide_r * 0.36)

    # View (Back) / Menu (Start) ボタン
    g_back = state.glow_for("GP_BACK", now, fade_sec=fade)
    g_start = state.glow_for("GP_START", now, fade_sec=fade)
    mini_r = pad_h * 0.040
    for center_pt, g_val, sym in ((pt(0.415, 0.44), g_back, "⧉"), (pt(0.585, 0.44), g_start, "≡")):
        painter.setBrush(_blend_color(QColor(22, 31, 48, 240), cyan, g_val))
        painter.setPen(QPen(_blend_color(idle_border, QColor("#E0F2FE"), g_val), 1.1))
        painter.drawEllipse(center_pt, mini_r, mini_r)
        mini_font = QFont(font_family, max(5, int(round(pad_h * 0.062))), QFont.Weight.Bold)
        painter.setFont(mini_font)
        painter.setPen(_blend_color(QColor("#CBD5E1"), QColor("#FFFFFF"), g_val))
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
    )

    # 7. 右上 A / B / X / Y ダイヤモンドフェイスボタン（Xbox 定番カラー）
    face_center = pt(0.765, 0.44)
    face_spread = pad_h * 0.115
    face_r = pad_h * 0.058
    face_font = QFont(font_family, max(6, int(round(pad_h * 0.075))), QFont.Weight.Bold)
    face_buttons = (
        ("GP_Y", "Y", QPointF(0.0, -face_spread), QColor("#FACC15")),
        ("GP_X", "X", QPointF(-face_spread, 0.0), QColor("#38BDF8")),
        ("GP_B", "B", QPointF(face_spread, 0.0), QColor("#F87171")),
        ("GP_A", "A", QPointF(0.0, face_spread), QColor("#4ADE80")),
    )
    for code, label, offset, accent_col in face_buttons:
        g_btn = state.glow_for(code, now, fade_sec=fade)
        bc = QPointF(face_center.x() + offset.x(), face_center.y() + offset.y())
        if enable_animations and g_btn > 0.05:
            halo_col = QColor(accent_col)
            halo_col.setAlpha(int(145 * g_btn))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo_col)
            painter.drawEllipse(bc, face_r + 2.4, face_r + 2.4)

        fill_col = _blend_color(QColor(15, 23, 42, 240), accent_col, g_btn)
        painter.setBrush(fill_col)
        painter.setPen(QPen(accent_col, 1.5 if g_btn > 0.2 else 1.15))
        painter.drawEllipse(bc, face_r, face_r)

        painter.setFont(face_font)
        text_col = QColor("#0F172A") if g_btn > 0.55 else accent_col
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
    font_family: str,
) -> None:
    # 外周ソケット
    painter.setBrush(QColor(11, 17, 30, 235))
    painter.setPen(QPen(QColor(100, 116, 139, 135), 1.1))
    painter.drawEllipse(center, radius, radius)

    # 薄い十字ガイド
    painter.setPen(QPen(QColor(71, 85, 105, 90), 0.8))
    painter.drawLine(
        QPointF(center.x() - radius * 0.72, center.y()),
        QPointF(center.x() + radius * 0.72, center.y()),
    )
    painter.drawLine(
        QPointF(center.x(), center.y() - radius * 0.72),
        QPointF(center.x(), center.y() + radius * 0.72),
    )

    # スティック傾き（XInput は上方向が +Y なので描画では符号反転）
    travel = radius * 0.48
    knob_c = QPointF(center.x() + ax * travel, center.y() - ay * travel)
    tilt_mag = min(1.0, (ax * ax + ay * ay) ** 0.5)

    if tilt_mag > 0.05:
        painter.setPen(QPen(QColor(56, 189, 248, int(190 * tilt_mag)), 1.6))
        painter.drawLine(center, knob_c)

    knob_r = radius * 0.56
    knob_fill = _blend_color(QColor(38, 50, 72, 245), QColor(244, 63, 94, 248), click_glow)
    if tilt_mag > 0.05 and click_glow < 0.2:
        knob_fill = _blend_color(knob_fill, QColor(14, 165, 233, 240), tilt_mag * 0.65)
    knob_border = _blend_color(
        QColor("#94A3B8"),
        QColor("#7DD3FC") if click_glow < 0.2 else QColor("#FFE4E6"),
        max(tilt_mag, click_glow),
    )
    painter.setBrush(knob_fill)
    painter.setPen(QPen(knob_border, 1.35))
    painter.drawEllipse(knob_c, knob_r, knob_r)

    font = QFont(font_family, max(5, int(round(radius * 0.45))), QFont.Weight.Bold)
    painter.setFont(font)
    painter.setPen(QColor("#E2E8F0") if max(tilt_mag, click_glow) > 0.2 else QColor("#94A3B8"))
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
) -> None:
    half_t = arm_thick * 0.5
    idle_col = QColor(22, 31, 48, 240)
    active_col = QColor(56, 189, 248, 250)
    border_idle = QColor(100, 116, 139, 150)

    # 中央コア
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
        painter.setPen(QPen(_blend_color(border_idle, QColor("#E0F2FE"), g_val), 1.0))
        painter.drawPath(p)
