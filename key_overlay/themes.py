"""オーバーレイおよび入力ビジュアライザ共通のカラーテーマ定義（9テーマ・英語統一名称）。

GUI フレームワーク（PySide6）に依存しない純粋 Python モジュールとして設計し、
黒・白・青・赤・緑・水色・ピンク・ベージュ・ブラウンの各基調テーマを
高コントラストかつ統一感のある配色トークンで管理する。
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import KeyCategory

DEFAULT_THEME_ID = "black"

# テーマの表示順序（英語統一名称）
THEME_ORDER: tuple[str, ...] = (
    "black",
    "white",
    "blue",
    "red",
    "green",
    "light_blue",
    "pink",
    "beige",
    "brown",
)


@dataclass(frozen=True)
class ThemePalette:
    """1 つのカラーテーマを構成する UI / バッジ / ビジュアライザ配色セット。"""

    theme_id: str
    display_name: str
    is_light: bool

    # オーバーレイ基本クローム
    panel_bg_rgb: tuple[int, int, int]
    surface_bg: str
    surface_bg_subtle: str
    surface_border: str
    accent: str
    accent_soft: str
    accent_strong: str
    text_primary: str
    text_secondary: str
    text_muted: str
    text_on_accent: str
    held_badge_text: str

    # 履歴バッジ（カテゴリ別: 通常背景, 押下中背景, 枠線色, 通常文字色）
    category_colors: dict[KeyCategory, tuple[str, str, str, str]]

    # 方向矢印 (WASD) ボックス
    dir_bg_top: str
    dir_bg_bottom: str
    dir_border: str
    dir_text: str

    # アクションキーワード（表・裏パレット）
    kw_bg: str
    kw_active_bg: str
    kw_border: str
    kw_active_border: str
    kw_text: str
    kw_active_text: str
    back_kw_bg: str
    back_kw_active_bg: str
    back_kw_border: str
    back_kw_active_border: str
    back_kw_text: str
    back_kw_active_text: str

    # 大画面ビジュアライザ（カード・キーボード・マウス・ゲームパッド）
    card_bg_top: str
    card_bg_bottom: str
    card_border: str
    card_title: str

    key_idle_bg: str
    key_idle_border: str
    key_idle_fg: str
    key_move_idle_bg: str
    key_move_idle_border: str
    key_move_idle_fg: str
    key_mod_idle_bg: str
    key_mod_idle_border: str
    key_mod_idle_fg: str
    key_active_bg: str
    key_active_border: str
    key_active_fg: str
    key_move_active_bg: str
    key_mod_active_bg: str

    device_body_top: str
    device_body_bottom: str
    device_body_border: str
    device_split_line: str
    mouse_btn_idle: str
    mouse_btn_active: str
    mouse_side_idle: str
    mouse_side_active: str
    mouse_wheel_idle: str
    mouse_wheel_active: str

    radar_bg: str
    radar_ring: str
    radar_axis_idle: str
    radar_x_active: str
    radar_y_active: str
    radar_vec_active: str

    pad_ctrl_idle: str
    pad_ctrl_active: str
    pad_stick_well: str
    pad_stick_knob: str

    hidden_overlay_bg: str
    hidden_overlay_border: str
    hidden_overlay_text: str

    # テーマ見本スウォッチ色（メニュー・UI プレビュー用）
    swatch_hex: str


def _make_dark_theme(
    *,
    theme_id: str,
    display_name: str,
    panel_bg_rgb: tuple[int, int, int],
    surface_bg: str,
    surface_bg_subtle: str,
    surface_border: str,
    accent: str,
    accent_soft: str,
    accent_strong: str,
    card_bg_top: str,
    card_bg_bottom: str,
    key_idle_bg: str,
    key_idle_border: str,
    key_move_idle_bg: str,
    key_mod_idle_bg: str,
    key_active_bg: str,
    key_move_active_bg: str,
    key_mod_active_bg: str,
    device_body_top: str,
    device_body_bottom: str,
    mouse_btn_idle: str,
    mouse_btn_active: str,
    mouse_side_active: str,
    pad_ctrl_active: str,
    radar_x_active: str,
    radar_y_active: str,
    radar_vec_active: str,
    swatch_hex: str,
    action_badge_bg: str,
    action_badge_held: str,
    action_badge_border: str,
    move_badge_bg: str,
    move_badge_held: str,
    move_badge_border: str,
) -> ThemePalette:
    return ThemePalette(
        theme_id=theme_id,
        display_name=display_name,
        is_light=False,
        panel_bg_rgb=panel_bg_rgb,
        surface_bg=surface_bg,
        surface_bg_subtle=surface_bg_subtle,
        surface_border=surface_border,
        accent=accent,
        accent_soft=accent_soft,
        accent_strong=accent_strong,
        text_primary="#F8FAFC",
        text_secondary="#CBD5E1",
        text_muted="#94A3B8",
        text_on_accent="#FFFFFF",
        held_badge_text="#FFFFFF",
        category_colors={
            KeyCategory.MOVEMENT: (move_badge_bg, move_badge_held, move_badge_border, "#E0F2FE"),
            KeyCategory.MOUSE: ("#D93B1F06", "#F0D97706", "#F59E0B", "#FEF3C7"),
            KeyCategory.WHEEL: ("#D9063326", "#F010B981", "#34D399", "#D1FAE5"),
            KeyCategory.MODIFIER: ("#D9261645", "#F07C3AED", "#A78BFA", "#EDE9FE"),
            KeyCategory.ACTION: (action_badge_bg, action_badge_held, action_badge_border, "#F8FAFC"),
            KeyCategory.GAMEPAD: ("#D93F1025", "#F0E11D48", "#FB7185", "#FFE4E6"),
        },
        dir_bg_top=key_move_idle_bg,
        dir_bg_bottom=device_body_bottom,
        dir_border=accent,
        dir_text=accent_soft,
        kw_bg=surface_bg,
        kw_active_bg="#E12A1C06",
        kw_border=surface_border,
        kw_active_border="#FBBF24",
        kw_text="#FEF3C7",
        kw_active_text="#FFFFFF",
        back_kw_bg="#D22E104B",
        back_kw_active_bg="#E6581C87",
        back_kw_border="#B0C084FC",
        back_kw_active_border="#E879F9",
        back_kw_text="#F3E8FF",
        back_kw_active_text="#FFFFFF",
        card_bg_top=card_bg_top,
        card_bg_bottom=card_bg_bottom,
        card_border=surface_border,
        card_title="#CBD5E1",
        key_idle_bg=key_idle_bg,
        key_idle_border=key_idle_border,
        key_idle_fg="#E2E8F0",
        key_move_idle_bg=key_move_idle_bg,
        key_move_idle_border=accent,
        key_move_idle_fg=accent_soft,
        key_mod_idle_bg=key_mod_idle_bg,
        key_mod_idle_border="#A78BFA",
        key_mod_idle_fg="#EDE9FE",
        key_active_bg=key_active_bg,
        key_active_border="#FFFFFF",
        key_active_fg="#FFFFFF",
        key_move_active_bg=key_move_active_bg,
        key_mod_active_bg=key_mod_active_bg,
        device_body_top=device_body_top,
        device_body_bottom=device_body_bottom,
        device_body_border=surface_border,
        device_split_line="#E60A0E18",
        mouse_btn_idle=mouse_btn_idle,
        mouse_btn_active=mouse_btn_active,
        mouse_side_idle=key_idle_bg,
        mouse_side_active=mouse_side_active,
        mouse_wheel_idle=device_body_bottom,
        mouse_wheel_active="#FA34D399",
        radar_bg="#DC0A101C",
        radar_ring=surface_border,
        radar_axis_idle="#A564748B",
        radar_x_active=radar_x_active,
        radar_y_active=radar_y_active,
        radar_vec_active=radar_vec_active,
        pad_ctrl_idle=mouse_btn_idle,
        pad_ctrl_active=pad_ctrl_active,
        pad_stick_well="#EB0B111E",
        pad_stick_knob=key_idle_bg,
        hidden_overlay_bg="#C31E2430",
        hidden_overlay_border="#AF94A3B8",
        hidden_overlay_text="#E2E8F0",
        swatch_hex=swatch_hex,
    )


def _make_light_theme(
    *,
    theme_id: str,
    display_name: str,
    panel_bg_rgb: tuple[int, int, int],
    surface_bg: str,
    surface_bg_subtle: str,
    surface_border: str,
    accent: str,
    accent_soft: str,
    accent_strong: str,
    text_primary: str,
    text_secondary: str,
    text_muted: str,
    card_bg_top: str,
    card_bg_bottom: str,
    key_idle_bg: str,
    key_idle_border: str,
    key_move_idle_bg: str,
    key_mod_idle_bg: str,
    device_body_top: str,
    device_body_bottom: str,
    mouse_btn_idle: str,
    radar_bg: str,
    swatch_hex: str,
) -> ThemePalette:
    return ThemePalette(
        theme_id=theme_id,
        display_name=display_name,
        is_light=True,
        panel_bg_rgb=panel_bg_rgb,
        surface_bg=surface_bg,
        surface_bg_subtle=surface_bg_subtle,
        surface_border=surface_border,
        accent=accent,
        accent_soft=accent_soft,
        accent_strong=accent_strong,
        text_primary=text_primary,
        text_secondary=text_secondary,
        text_muted=text_muted,
        text_on_accent="#FFFFFF",
        held_badge_text="#FFFFFF",
        category_colors={
            KeyCategory.MOVEMENT: ("#E6E0F2FE", "#F50284C7", "#0284C7", "#0C4A6E"),
            KeyCategory.MOUSE: ("#E6FEF3C7", "#F5D97706", "#D97706", "#78350F"),
            KeyCategory.WHEEL: ("#E6D1FAE5", "#F5059669", "#059669", "#064E3B"),
            KeyCategory.MODIFIER: ("#E6EDE9FE", "#F57C3AED", "#7C3AED", "#4C1D95"),
            KeyCategory.ACTION: (key_idle_bg, accent_strong, surface_border, text_primary),
            KeyCategory.GAMEPAD: ("#E6FFE4E6", "#F5E11D48", "#E11D48", "#881337"),
        },
        dir_bg_top=key_move_idle_bg,
        dir_bg_bottom=card_bg_bottom,
        dir_border=accent,
        dir_text=accent_strong,
        kw_bg=surface_bg,
        kw_active_bg="#F0D97706",
        kw_border=surface_border,
        kw_active_border="#B45309",
        kw_text=text_primary,
        kw_active_text="#FFFFFF",
        back_kw_bg="#E6F3E8FF",
        back_kw_active_bg="#F07E22CE",
        back_kw_border="#A855F7",
        back_kw_active_border="#6B21A8",
        back_kw_text="#581C87",
        back_kw_active_text="#FFFFFF",
        card_bg_top=card_bg_top,
        card_bg_bottom=card_bg_bottom,
        card_border=surface_border,
        card_title=text_secondary,
        key_idle_bg=key_idle_bg,
        key_idle_border=key_idle_border,
        key_idle_fg=text_primary,
        key_move_idle_bg=key_move_idle_bg,
        key_move_idle_border=accent,
        key_move_idle_fg=accent_strong,
        key_mod_idle_bg=key_mod_idle_bg,
        key_mod_idle_border="#8B5CF6",
        key_mod_idle_fg="#4C1D95",
        key_active_bg=accent_strong,
        key_active_border=accent,
        key_active_fg="#FFFFFF",
        key_move_active_bg="#F50284C7",
        key_mod_active_bg="#F57C3AED",
        device_body_top=device_body_top,
        device_body_bottom=device_body_bottom,
        device_body_border=surface_border,
        device_split_line=surface_border,
        mouse_btn_idle=mouse_btn_idle,
        mouse_btn_active="#F5D97706",
        mouse_side_idle=key_idle_bg,
        mouse_side_active="#F5EA580C",
        mouse_wheel_idle=device_body_bottom,
        mouse_wheel_active="#F5059669",
        radar_bg=radar_bg,
        radar_ring=surface_border,
        radar_axis_idle="#9064748B",
        radar_x_active="#FF0284C7",
        radar_y_active="#FF059669",
        radar_vec_active="#FFD97706",
        pad_ctrl_idle=mouse_btn_idle,
        pad_ctrl_active="#F5E11D48",
        pad_stick_well=radar_bg,
        pad_stick_knob=device_body_top,
        hidden_overlay_bg="#D4CBD5E1",
        hidden_overlay_border="#B064748B",
        hidden_overlay_text="#1E293B",
        swatch_hex=swatch_hex,
    )


THEMES: dict[str, ThemePalette] = {
    # 1. 黒基調
    "black": _make_dark_theme(
        theme_id="black",
        display_name="Black",
        panel_bg_rgb=(10, 14, 24),
        surface_bg="#BE0F172A",
        surface_bg_subtle="#880F172A",
        surface_border="#8C94A3B8",
        accent="#38BDF8",
        accent_soft="#7DD3FC",
        accent_strong="#F00284C7",
        card_bg_top="#C60E1524",
        card_bg_bottom="#D0080C16",
        key_idle_bg="#DC161F30",
        key_idle_border="#8264748B",
        key_move_idle_bg="#E10E263A",
        key_mod_idle_bg="#DC1F1636",
        key_active_bg="#F80284C7",
        key_move_active_bg="#FA0EA5E9",
        key_mod_active_bg="#FA7C3AED",
        device_body_top="#EB1E293B",
        device_body_bottom="#F00F172A",
        mouse_btn_idle="#DC243046",
        mouse_btn_active="#F8F59E0B",
        mouse_side_active="#FCF97316",
        pad_ctrl_active="#F8F43F5E",
        radar_x_active="#FC7DD3FC",
        radar_y_active="#FC6EE7B7",
        radar_vec_active="#FFFEF3C7",
        swatch_hex="#0F172A",
        action_badge_bg="#D9182030",
        action_badge_held="#F0475569",
        action_badge_border="#94A3B8",
        move_badge_bg="#D90C2438",
        move_badge_held="#F00EA5E9",
        move_badge_border="#38BDF8",
    ),
    # 2. 白基調
    "white": _make_light_theme(
        theme_id="white",
        display_name="White",
        panel_bg_rgb=(248, 250, 252),
        surface_bg="#E6F8FAFC",
        surface_bg_subtle="#CCE2E8F0",
        surface_border="#B894A3B8",
        accent="#0284C7",
        accent_soft="#0369A1",
        accent_strong="#F00284C7",
        text_primary="#0F172A",
        text_secondary="#334155",
        text_muted="#64748B",
        card_bg_top="#E8FFFFFF",
        card_bg_bottom="#E8E2E8F0",
        key_idle_bg="#F0F1F5F9",
        key_idle_border="#B094A3B8",
        key_move_idle_bg="#ECE0F2FE",
        key_mod_idle_bg="#ECEDE9FE",
        device_body_top="#F5FFFFFF",
        device_body_bottom="#F5CBD5E1",
        mouse_btn_idle="#F0E2E8F0",
        radar_bg="#E6E2E8F0",
        swatch_hex="#F8FAFC",
    ),
    # 3. 青基調
    "blue": _make_dark_theme(
        theme_id="blue",
        display_name="Blue",
        panel_bg_rgb=(10, 24, 58),
        surface_bg="#C80E204D",
        surface_bg_subtle="#960E204D",
        surface_border="#A660A5FA",
        accent="#3B82F6",
        accent_soft="#93C5FD",
        accent_strong="#F02563EB",
        card_bg_top="#CC102559",
        card_bg_bottom="#D60A183B",
        key_idle_bg="#E0173069",
        key_idle_border="#9660A5FA",
        key_move_idle_bg="#E61D4ED8",
        key_mod_idle_bg="#DC2E1F6B",
        key_active_bg="#FA2563EB",
        key_move_active_bg="#FA3B82F6",
        key_mod_active_bg="#FA6366F1",
        device_body_top="#EB1B3875",
        device_body_bottom="#F00C1E47",
        mouse_btn_idle="#DC20428A",
        mouse_btn_active="#F838BDF8",
        mouse_side_active="#FC60A5FA",
        pad_ctrl_active="#F83B82F6",
        radar_x_active="#FC93C5FD",
        radar_y_active="#FC67E8F9",
        radar_vec_active="#FFFEF08A",
        swatch_hex="#2563EB",
        action_badge_bg="#D9122757",
        action_badge_held="#F02563EB",
        action_badge_border="#60A5FA",
        move_badge_bg="#D916387A",
        move_badge_held="#F03B82F6",
        move_badge_border="#93C5FD",
    ),
    # 4. 赤基調
    "red": _make_dark_theme(
        theme_id="red",
        display_name="Red",
        panel_bg_rgb=(44, 10, 16),
        surface_bg="#C8380D16",
        surface_bg_subtle="#96380D16",
        surface_border="#A6F87171",
        accent="#EF4444",
        accent_soft="#FCA5A5",
        accent_strong="#F0DC2626",
        card_bg_top="#CC42101A",
        card_bg_bottom="#D626080E",
        key_idle_bg="#E0521622",
        key_idle_border="#96F87171",
        key_move_idle_bg="#E67F1D1D",
        key_mod_idle_bg="#DC4C1D4B",
        key_active_bg="#FADC2626",
        key_move_active_bg="#FAEF4444",
        key_mod_active_bg="#FAF43F5E",
        device_body_top="#EB5A1826",
        device_body_bottom="#F02B0A11",
        mouse_btn_idle="#DC6E1D2D",
        mouse_btn_active="#F8EF4444",
        mouse_side_active="#FCFB7185",
        pad_ctrl_active="#F8EF4444",
        radar_x_active="#FCFCA5A5",
        radar_y_active="#FCFDE047",
        radar_vec_active="#FFFFFFFF",
        swatch_hex="#DC2626",
        action_badge_bg="#D945111B",
        action_badge_held="#F0DC2626",
        action_badge_border="#F87171",
        move_badge_bg="#D9661722",
        move_badge_held="#F0EF4444",
        move_badge_border="#FCA5A5",
    ),
    # 5. 緑基調
    "green": _make_dark_theme(
        theme_id="green",
        display_name="Green",
        panel_bg_rgb=(8, 36, 24),
        surface_bg="#C80C3322",
        surface_bg_subtle="#960C3322",
        surface_border="#A634D399",
        accent="#10B981",
        accent_soft="#6EE7B7",
        accent_strong="#F0059669",
        card_bg_top="#CC0E3D29",
        card_bg_bottom="#D6072417",
        key_idle_bg="#E0134A32",
        key_idle_border="#9634D399",
        key_move_idle_bg="#E6065F46",
        key_mod_idle_bg="#DC1B3B4B",
        key_active_bg="#FA059669",
        key_move_active_bg="#FA10B981",
        key_mod_active_bg="#FA14B8A6",
        device_body_top="#EB145238",
        device_body_bottom="#F0082619",
        mouse_btn_idle="#DC186344",
        mouse_btn_active="#F810B981",
        mouse_side_active="#FC34D399",
        pad_ctrl_active="#F810B981",
        radar_x_active="#FC6EE7B7",
        radar_y_active="#FCA7F3D0",
        radar_vec_active="#FFFEF08A",
        swatch_hex="#10B981",
        action_badge_bg="#D90E3B28",
        action_badge_held="#F0059669",
        action_badge_border="#34D399",
        move_badge_bg="#D90B4F38",
        move_badge_held="#F010B981",
        move_badge_border="#6EE7B7",
    ),
    # 6. 水色基調
    "light_blue": _make_dark_theme(
        theme_id="light_blue",
        display_name="Light Blue",
        panel_bg_rgb=(12, 46, 66),
        surface_bg="#C810405C",
        surface_bg_subtle="#9610405C",
        surface_border="#B07DD3FC",
        accent="#38BDF8",
        accent_soft="#BAE6FD",
        accent_strong="#F00EA5E9",
        card_bg_top="#CC134B6B",
        card_bg_bottom="#D60B2F45",
        key_idle_bg="#E016587D",
        key_idle_border="#A67DD3FC",
        key_move_idle_bg="#E60369A1",
        key_mod_idle_bg="#DC23457A",
        key_active_bg="#FA0EA5E9",
        key_move_active_bg="#FA38BDF8",
        key_mod_active_bg="#FA22D3EE",
        device_body_top="#EB185E85",
        device_body_bottom="#F00C334A",
        mouse_btn_idle="#DC1E719E",
        mouse_btn_active="#F838BDF8",
        mouse_side_active="#FC7DD3FC",
        pad_ctrl_active="#F838BDF8",
        radar_x_active="#FCBAE6FD",
        radar_y_active="#FC67E8F9",
        radar_vec_active="#FFFEF3C7",
        swatch_hex="#38BDF8",
        action_badge_bg="#D9124663",
        action_badge_held="#F00EA5E9",
        action_badge_border="#7DD3FC",
        move_badge_bg="#D90E5B85",
        move_badge_held="#F038BDF8",
        move_badge_border="#BAE6FD",
    ),
    # 7. ピンク基調
    "pink": _make_dark_theme(
        theme_id="pink",
        display_name="Pink",
        panel_bg_rgb=(50, 14, 38),
        surface_bg="#C8451434",
        surface_bg_subtle="#96451434",
        surface_border="#B0F472B6",
        accent="#F472B6",
        accent_soft="#FBCFE8",
        accent_strong="#F0DB2777",
        card_bg_top="#CC52183E",
        card_bg_bottom="#D6300C24",
        key_idle_bg="#E0631D4B",
        key_idle_border="#A6F472B6",
        key_move_idle_bg="#E6831843",
        key_mod_idle_bg="#DC581C6E",
        key_active_bg="#FADB2777",
        key_move_active_bg="#FAEC4899",
        key_mod_active_bg="#FAD946EF",
        device_body_top="#EB6B2051",
        device_body_bottom="#F0360E28",
        mouse_btn_idle="#DC7D265F",
        mouse_btn_active="#F8F472B6",
        mouse_side_active="#FCFB7185",
        pad_ctrl_active="#F8EC4899",
        radar_x_active="#FCFBCFE8",
        radar_y_active="#FCF472B6",
        radar_vec_active="#FFFEF08A",
        swatch_hex="#F472B6",
        action_badge_bg="#D952183E",
        action_badge_held="#F0DB2777",
        action_badge_border="#F472B6",
        move_badge_bg="#D9731D52",
        move_badge_held="#F0EC4899",
        move_badge_border="#FBCFE8",
    ),
    # 8. ベージュ基調
    "beige": _make_light_theme(
        theme_id="beige",
        display_name="Beige",
        panel_bg_rgb=(245, 237, 222),
        surface_bg="#EAF5EDDE",
        surface_bg_subtle="#D4E8DAC0",
        surface_border="#C0B89C74",
        accent="#B45309",
        accent_soft="#92400E",
        accent_strong="#F0B45309",
        text_primary="#3B2A1A",
        text_secondary="#5C452E",
        text_muted="#856B4E",
        card_bg_top="#ECFAF4E8",
        card_bg_bottom="#ECE9DBC2",
        key_idle_bg="#F2F2E6D2",
        key_idle_border="#B8B89C74",
        key_move_idle_bg="#ECFDE6B8",
        key_mod_idle_bg="#ECE9DCF0",
        device_body_top="#F5FAF3E6",
        device_body_bottom="#F5DFCEB0",
        mouse_btn_idle="#F0EADBC2",
        radar_bg="#E6E6D5B8",
        swatch_hex="#E6D3B3",
    ),
    # 9. ブラウン基調
    "brown": _make_dark_theme(
        theme_id="brown",
        display_name="Brown",
        panel_bg_rgb=(38, 24, 16),
        surface_bg="#C8332015",
        surface_bg_subtle="#96332015",
        surface_border="#A6C28E5C",
        accent="#D97706",
        accent_soft="#FCD34D",
        accent_strong="#F0B45309",
        card_bg_top="#CC3E271A",
        card_bg_bottom="#D624160E",
        key_idle_bg="#E04D3222",
        key_idle_border="#A0C28E5C",
        key_move_idle_bg="#E6693B19",
        key_mod_idle_bg="#DC4A2635",
        key_active_bg="#FAB45309",
        key_move_active_bg="#FAD97706",
        key_mod_active_bg="#FAEA580C",
        device_body_top="#EB543624",
        device_body_bottom="#F0291910",
        mouse_btn_idle="#DC63402B",
        mouse_btn_active="#F8D97706",
        mouse_side_active="#FCF59E0B",
        pad_ctrl_active="#F8D97706",
        radar_x_active="#FCFCD34D",
        radar_y_active="#FCFB923C",
        radar_vec_active="#FFFFFBEB",
        swatch_hex="#784421",
        action_badge_bg="#D9452C1D",
        action_badge_held="#F0B45309",
        action_badge_border="#C28E5C",
        move_badge_bg="#D9613819",
        move_badge_held="#F0D97706",
        move_badge_border="#FCD34D",
    ),
}


def normalize_theme_id(theme_id: str | None) -> str:
    """指定されたテーマ ID を正規化する。不正値は既定テーマ `"black"` に戻す。"""
    if not theme_id:
        return DEFAULT_THEME_ID
    cleaned = str(theme_id).strip().lower().replace("-", "_").replace(" ", "_")
    if cleaned in THEMES:
        return cleaned
    return DEFAULT_THEME_ID


def get_theme(theme_id: str | None) -> ThemePalette:
    """テーマ ID に対応する `ThemePalette` を返す。"""
    return THEMES[normalize_theme_id(theme_id)]


def list_themes() -> list[ThemePalette]:
    """定義順（英語表示名）で全テーマ一覧を返す。"""
    return [THEMES[tid] for tid in THEME_ORDER]
