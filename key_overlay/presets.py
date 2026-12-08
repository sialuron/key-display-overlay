"""特定キー／同時押しにアクションキーワードを対応付けるプリセット管理モジュール。

JSON ファイル（`presets/*.json`）で複数プリセットを管理し、
単体キー（bindings）および同時押しコンボ（combos）から表示キーワードを解決する。
PSO2:NGS の裏パレット切替ボタン（switch_keys + back_bindings / back_combos）にも対応する。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
from typing import Iterable

from .models import KeyBadge
from .paths import ensure_bundled_presets_copied, get_default_presets_dir

DEFAULT_PRESETS_DIR = get_default_presets_dir()

BACK_PALETTE_MODE_HOLD = "hold"
BACK_PALETTE_MODE_TOGGLE = "toggle"
VALID_BACK_PALETTE_MODES = (BACK_PALETTE_MODE_HOLD, BACK_PALETTE_MODE_TOGGLE)
MAX_WEAPONS = 6

# ユーザーが JSON や GUI に人間向けの短縮名（"LMB", "Shift" 等）を書いても
# 内部コード（"MOUSE_LMB", "KEY_LSHIFT" 等）へ正規化するための別名テーブル
_HUMAN_KEY_ALIASES: dict[str, str] = {
    # マウス
    "LMB": "MOUSE_LMB",
    "LEFTCLICK": "MOUSE_LMB",
    "LEFT": "MOUSE_LMB",
    "RMB": "MOUSE_RMB",
    "RIGHTCLICK": "MOUSE_RMB",
    "RIGHT": "MOUSE_RMB",
    "MMB": "MOUSE_MMB",
    "MIDDLECLICK": "MOUSE_MMB",
    "MB4": "MOUSE_MB4",
    "X1": "MOUSE_MB4",
    "SIDE1": "MOUSE_MB4",
    "MB5": "MOUSE_MB5",
    "X2": "MOUSE_MB5",
    "SIDE2": "MOUSE_MB5",
    "WHEELUP": "MOUSE_WHEEL_UP",
    "WHEEL↑": "MOUSE_WHEEL_UP",
    "WHEELDOWN": "MOUSE_WHEEL_DOWN",
    "WHEEL↓": "MOUSE_WHEEL_DOWN",
    # 修飾キー・主要特殊キー
    "SHIFT": "KEY_LSHIFT",
    "LSHIFT": "KEY_LSHIFT",
    "RSHIFT": "KEY_RSHIFT",
    "CTRL": "KEY_LCTRL",
    "CONTROL": "KEY_LCTRL",
    "LCTRL": "KEY_LCTRL",
    "RCTRL": "KEY_RCTRL",
    "ALT": "KEY_LALT",
    "LALT": "KEY_LALT",
    "RALT": "KEY_RALT",
    "SPACE": "KEY_SPACE",
    "TAB": "KEY_TAB",
    "ENTER": "KEY_ENTER",
    "RETURN": "KEY_ENTER",
    "ESC": "KEY_ESC",
    "ESCAPE": "KEY_ESC",
    "BS": "KEY_BACKSPACE",
    "BACKSPACE": "KEY_BACKSPACE",
    "DEL": "KEY_DEL",
    "DELETE": "KEY_DEL",
    "INS": "KEY_INS",
    "HOME": "KEY_HOME",
    "END": "KEY_END",
    "PGUP": "KEY_PGUP",
    "PAGEUP": "KEY_PGUP",
    "PGDN": "KEY_PGDN",
    "PAGEDOWN": "KEY_PGDN",
    "PRTSC": "KEY_PRTSC",
    "PRINTSCREEN": "KEY_PRTSC",
    "PAUSE": "KEY_PAUSE",
    "↑": "KEY_UP",
    "↓": "KEY_DOWN",
    "←": "KEY_LEFT",
    "→": "KEY_RIGHT",
    "UP": "KEY_UP",
    "DOWN": "KEY_DOWN",
    "NUM*": "KEY_NUM_MUL",
    "NUM+": "KEY_NUM_ADD",
    "NUM-": "KEY_NUM_SUB",
    "NUM.": "KEY_NUM_DOT",
    "NUM/": "KEY_NUM_DIV",
    "NUMENTER": "KEY_NUMENTER",
    "NUMLK": "KEY_NUMLOCK",
    "CAPS": "KEY_CAPSLOCK",
    "CAPSLOCK": "KEY_CAPSLOCK",
    "WIN": "KEY_LWIN",
    "LWIN": "KEY_LWIN",
    "RWIN": "KEY_RWIN",
    # ゲームパッド（XInput）
    "PADA": "GP_A",
    "PADB": "GP_B",
    "PADX": "GP_X",
    "PADY": "GP_Y",
    "LB": "GP_LB",
    "RB": "GP_RB",
    "LT": "GP_LT",
    "RT": "GP_RT",
    "L3": "GP_LS",
    "R3": "GP_RS",
    "VIEW": "GP_BACK",
    "MENU": "GP_START",
    "D↑": "GP_DPAD_UP",
    "D↓": "GP_DPAD_DOWN",
    "D←": "GP_DPAD_LEFT",
    "D→": "GP_DPAD_RIGHT",
}

_GAMEPAD_CODE_TO_HUMAN: dict[str, str] = {
    "GP_A": "PadA",
    "GP_B": "PadB",
    "GP_X": "PadX",
    "GP_Y": "PadY",
    "GP_LB": "LB",
    "GP_RB": "RB",
    "GP_LT": "LT",
    "GP_RT": "RT",
    "GP_LS": "L3",
    "GP_RS": "R3",
    "GP_BACK": "View",
    "GP_START": "Menu",
    "GP_DPAD_UP": "D↑",
    "GP_DPAD_DOWN": "D↓",
    "GP_DPAD_LEFT": "D←",
    "GP_DPAD_RIGHT": "D→",
}


def gamepad_code_to_token(code: str) -> str:
    """XInput ゲームパッドの内部コード (`GP_A` 等) を人間向け入力トークン (`PadA` 等) へ変換する。"""
    return _GAMEPAD_CODE_TO_HUMAN.get(code.strip().upper(), "")


def normalize_key_token(token: str) -> str:
    """プリセット定義のキー表記を正規化トークンへ変換する。

    - `"MOUSE_LMB"` / `"KEY_E"` のような内部コードはそのまま大文字化
    - `"LMB"`, `"Shift"`, `"Space"`, `"E"`, `"F1"`, `"1"` のような表記も内部コードへ揃える
    """
    cleaned = token.strip()
    if not cleaned:
        return ""
    upper = cleaned.upper().replace(" ", "")
    if upper.startswith(("KEY_", "MOUSE_", "GP_")):
        return upper
    if upper in _HUMAN_KEY_ALIASES:
        return _HUMAN_KEY_ALIASES[upper]
    # 英字 1 文字 / 数字 1 文字 / F1-F24 / Num0-Num9
    if len(upper) == 1 and upper.isalnum():
        return f"KEY_{upper}"
    if re.fullmatch(r"F([1-9]|1[0-9]|2[0-4])", upper):
        return f"KEY_{upper}"
    if re.fullmatch(r"NUM[0-9]", upper):
        return f"KEY_{upper}"
    return upper


def normalize_combo_key(combo_expr: str) -> frozenset[str]:
    """`"Shift+LMB"` のような同時押し表現を正規化トークンの集合へ変換する。"""
    parts = [normalize_key_token(p) for p in combo_expr.split("+")]
    return frozenset(p for p in parts if p)


def normalize_switch_expr(expr: str) -> str:
    """単体キーまたは同時押しキー表現を比較用の正規化キー文字列へ変換する。"""
    cleaned = expr.strip()
    if not cleaned:
        return ""
    if "+" in cleaned:
        tokens = sorted(normalize_combo_key(cleaned))
        return "+".join(tokens) if tokens else ""
    return normalize_key_token(cleaned)


def sanitize_preset_id(name: str) -> str:
    """ファイル名として安全なプリセット ID を生成する。"""
    base = re.sub(r"[^a-zA-Z0-9_\-]+", "_", name.strip()).strip("_").lower()
    return base or "custom_preset"


_FULLWIDTH_DIGIT_TRANS = str.maketrans("１２３４５６", "123456")


FIXED_WEAPON_TAB_NAMES: tuple[str, ...] = tuple(str(i) for i in range(1, MAX_WEAPONS + 1))


def parse_weapon_tab_number(name: str) -> int | None:
    """武器タブ名（`"1"`〜`"6"`、または互換形式 `"武器1"`〜`"武器6"`）からスロット番号 (1〜6) を取得する。"""
    cleaned = str(name or "").strip().translate(_FULLWIDTH_DIGIT_TRANS)
    if re.fullmatch(r"[1-6]", cleaned):
        return int(cleaned)
    m = re.fullmatch(r"武器\s*([1-6])", cleaned)
    if m:
        return int(m.group(1))
    return None


def next_available_weapon_number(existing_names: Iterable[str]) -> int | None:
    """既存の武器タブ名一覧から、未使用の最小スロット番号（1〜6）を返す。空きがなければ None。"""
    used: set[int] = set()
    for name in existing_names:
        num = parse_weapon_tab_number(name)
        if num is not None:
            used.add(num)
    for candidate in range(1, MAX_WEAPONS + 1):
        if candidate not in used:
            return candidate
    return None


def resolve_weapon_index_for_number(
    weapons: Iterable["WeaponPalette"],
    weapon_number: int,
) -> int | None:
    """OCR 等で読み取った武器番号（1〜6）に対応する `weapons` インデックスを返す。

    1. タブ名が `"1"`〜`"6"`（または `"武器1"`〜`"武器6"`）として一致するタブを最優先で返す。
    2. 既存カスタム名プリセットとの互換のため、該当名が無ければ 1 始まりの位置 (`weapon_number - 1`) を返す。
    """
    if not (1 <= int(weapon_number) <= MAX_WEAPONS):
        return None
    weapon_list = list(weapons)
    target = int(weapon_number)
    for idx, wp in enumerate(weapon_list):
        if parse_weapon_tab_number(wp.name) == target:
            return idx
    if target - 1 < len(weapon_list):
        return target - 1
    return None


def normalize_fixed_weapon_tabs(
    weapons: Iterable["WeaponPalette"],
    *,
    fallback_bindings: dict[str, str] | None = None,
    fallback_back_bindings: dict[str, str] | None = None,
    fallback_combos: dict[str, str] | None = None,
    fallback_back_combos: dict[str, str] | None = None,
) -> list["WeaponPalette"]:
    """武器タブ一覧を常に 1〜6 の固定 6 タブ（名前 `"1"`〜`"6"`）へ正規化する。

    - `"武器1"`〜`"武器6"` や `"1"`〜`"6"` は対応スロットへ配置し、タブ名を `"1"`〜`"6"` に統一する。
    - 6 タブ未満の旧プリセットは空きスロットを空の `WeaponPalette` で補完する。
    - `weapons` が空の場合はスロット `"1"` にトップレベル定義を引き継ぎ、`"2"`〜`"6"` を空で作成する。
    """
    weapon_list = list(weapons)[:MAX_WEAPONS]
    slots: list[WeaponPalette | None] = [None] * MAX_WEAPONS

    if not weapon_list:
        slots[0] = WeaponPalette(
            name="1",
            bindings=dict(fallback_bindings or {}),
            back_bindings=dict(fallback_back_bindings or {}),
            combos=dict(fallback_combos or {}),
            back_combos=dict(fallback_back_combos or {}),
        )
    else:
        unassigned: list[WeaponPalette] = []
        for wp in weapon_list:
            num = parse_weapon_tab_number(wp.name)
            if num is not None and slots[num - 1] is None:
                slots[num - 1] = WeaponPalette(
                    name=str(num),
                    bindings=dict(wp.bindings),
                    back_bindings=dict(wp.back_bindings),
                    combos=dict(wp.combos),
                    back_combos=dict(wp.back_combos),
                    switch_keys=list(wp.switch_keys),
                )
            else:
                unassigned.append(wp)

        u_idx = 0
        for s_idx in range(MAX_WEAPONS):
            if slots[s_idx] is None and u_idx < len(unassigned):
                wp = unassigned[u_idx]
                u_idx += 1
                slots[s_idx] = WeaponPalette(
                    name=str(s_idx + 1),
                    bindings=dict(wp.bindings),
                    back_bindings=dict(wp.back_bindings),
                    combos=dict(wp.combos),
                    back_combos=dict(wp.back_combos),
                    switch_keys=list(wp.switch_keys),
                )

    result: list[WeaponPalette] = []
    for s_idx in range(MAX_WEAPONS):
        slot_wp = slots[s_idx]
        if slot_wp is None:
            result.append(WeaponPalette(name=str(s_idx + 1)))
        else:
            slot_wp.name = str(s_idx + 1)
            result.append(slot_wp)
    return result


@dataclass
class WeaponPalette:
    """1 つの武器タブに対応するキー・同時押しとアクションキーワードの定義。"""

    name: str
    bindings: dict[str, str] = field(default_factory=dict)
    back_bindings: dict[str, str] = field(default_factory=dict)
    combos: dict[str, str] = field(default_factory=dict)
    back_combos: dict[str, str] = field(default_factory=dict)
    switch_keys: list[str] = field(default_factory=list)

    _norm_bindings: dict[str, str] = field(default_factory=dict, init=False, repr=False)
    _norm_back_bindings: dict[str, str] = field(default_factory=dict, init=False, repr=False)
    _norm_combos: list[tuple[frozenset[str], str]] = field(
        default_factory=list, init=False, repr=False
    )
    _norm_back_combos: list[tuple[frozenset[str], str]] = field(
        default_factory=list, init=False, repr=False
    )
    _norm_switch_keys: set[str] = field(default_factory=set, init=False, repr=False)
    _norm_switch_combos: list[frozenset[str]] = field(default_factory=list, init=False, repr=False)

    def __post_init__(self) -> None:
        self.name = str(self.name or "").strip() or "武器"
        self.rebuild_index()

    def rebuild_index(self) -> None:
        self._norm_bindings = ActionPreset._build_binding_index(self.bindings)
        self._norm_back_bindings = ActionPreset._build_binding_index(self.back_bindings)
        self._norm_combos = ActionPreset._build_combo_index(self.combos)
        self._norm_back_combos = ActionPreset._build_combo_index(self.back_combos)
        self._norm_switch_keys = set()
        self._norm_switch_combos = []
        for raw_k in self.switch_keys:
            if "+" in raw_k:
                cset = normalize_combo_key(raw_k)
                if len(cset) >= 2 and cset not in self._norm_switch_combos:
                    self._norm_switch_combos.append(cset)
            else:
                nk = normalize_key_token(raw_k)
                if nk:
                    self._norm_switch_keys.add(nk)

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "switch_keys": list(self.switch_keys),
            "bindings": dict(self.bindings),
            "back_bindings": dict(self.back_bindings),
            "combos": dict(self.combos),
            "back_combos": dict(self.back_combos),
        }

    @classmethod
    def from_dict(cls, data: dict[str, object], default_name: str = "1") -> "WeaponPalette":
        def _parse_str_dict(val: object) -> dict[str, str]:
            if not isinstance(val, dict):
                return {}
            return {str(k): str(v) for k, v in val.items()}

        raw_switches = data.get("switch_keys")
        switch_keys = (
            [str(k) for k in raw_switches if str(k).strip()]
            if isinstance(raw_switches, list)
            else []
        )
        return cls(
            name=str(data.get("name") or default_name),
            bindings=_parse_str_dict(data.get("bindings")),
            back_bindings=_parse_str_dict(data.get("back_bindings")),
            combos=_parse_str_dict(data.get("combos")),
            back_combos=_parse_str_dict(data.get("back_combos")),
            switch_keys=switch_keys,
        )


@dataclass
class ActionPreset:
    """キー・同時押しとアクションキーワードの対応プリセット（1〜6 固定武器タブ・表／裏パレット対応）。"""

    preset_id: str
    name: str
    description: str = ""
    bindings: dict[str, str] = field(default_factory=dict)
    back_bindings: dict[str, str] = field(default_factory=dict)
    combos: dict[str, str] = field(default_factory=dict)
    back_combos: dict[str, str] = field(default_factory=dict)
    switch_keys: list[str] = field(default_factory=list)
    back_palette_mode: str = BACK_PALETTE_MODE_HOLD
    weapons: list[WeaponPalette] = field(default_factory=list)

    # 検索高速化用の正規化インデックス（保存時は出力しない）
    _norm_switch_keys: set[str] = field(default_factory=set, init=False, repr=False)
    _norm_weapon_switch_map: dict[str, int] = field(default_factory=dict, init=False, repr=False)
    _norm_weapon_switch_combos: list[tuple[frozenset[str], int]] = field(
        default_factory=list, init=False, repr=False
    )

    def __post_init__(self) -> None:
        if self.back_palette_mode not in VALID_BACK_PALETTE_MODES:
            self.back_palette_mode = BACK_PALETTE_MODE_HOLD
        self.weapons = normalize_fixed_weapon_tabs(
            self.weapons,
            fallback_bindings=self.bindings,
            fallback_back_bindings=self.back_bindings,
            fallback_combos=self.combos,
            fallback_back_combos=self.back_combos,
        )
        self.rebuild_index()

    @property
    def normalized_switch_codes(self) -> set[str]:
        """裏パレット切替ボタンとして登録されている正規化コード集合を返す。"""
        return set(self._norm_switch_keys)

    @property
    def normalized_weapon_switch_map(self) -> dict[str, int]:
        """単体キーの武器切替（正規化コード）→ 切替先武器タブ番号 (0..5) の対応辞書を返す。"""
        return dict(self._norm_weapon_switch_map)

    @property
    def normalized_weapon_switch_combos(self) -> list[tuple[frozenset[str], int]]:
        """同時押しコンボの武器切替（正規化コード集合, 切替先武器タブ番号）一覧を返す。"""
        return list(self._norm_weapon_switch_combos)

    @property
    def normalized_weapon_switch_expr_map(self) -> dict[str, int]:
        """単体・同時押し両対応の正規化表現文字列 → 切替先武器タブ番号の辞書を返す。"""
        expr_map: dict[str, int] = dict(self._norm_weapon_switch_map)
        for cset, idx in self._norm_weapon_switch_combos:
            expr_map["+".join(sorted(cset))] = idx
        return expr_map

    def get_weapon(self, weapon_index: int = 0) -> WeaponPalette:
        """指定インデックスの武器パレットを安全に返す（範囲外は先頭へ丸める）。"""
        if len(self.weapons) != MAX_WEAPONS:
            self.weapons = normalize_fixed_weapon_tabs(
                self.weapons,
                fallback_bindings=self.bindings,
                fallback_back_bindings=self.back_bindings,
                fallback_combos=self.combos,
                fallback_back_combos=self.back_combos,
            )
        if 0 <= weapon_index < len(self.weapons):
            return self.weapons[weapon_index]
        return self.weapons[0]

    def get_weapon_name(self, weapon_index: int = 0) -> str:
        return self.get_weapon(weapon_index).name

    def is_switch_key(self, code: str, label: str = "") -> bool:
        """指定キーが裏パレット切替ボタンかどうかを返す。"""
        if normalize_key_token(code) in self._norm_switch_keys:
            return True
        if label and normalize_key_token(label) in self._norm_switch_keys:
            return True
        return False

    def rebuild_index(self) -> None:
        """検索用の正規化テーブルを再構築する。"""
        if self.back_palette_mode not in VALID_BACK_PALETTE_MODES:
            self.back_palette_mode = BACK_PALETTE_MODE_HOLD

        self.weapons = normalize_fixed_weapon_tabs(
            self.weapons,
            fallback_bindings=self.bindings,
            fallback_back_bindings=self.back_bindings,
            fallback_combos=self.combos,
            fallback_back_combos=self.back_combos,
        )

        self._norm_weapon_switch_map = {}
        self._norm_weapon_switch_combos = []
        for idx, weapon in enumerate(self.weapons):
            weapon.rebuild_index()
            for norm_k in weapon._norm_switch_keys:
                self._norm_weapon_switch_map[norm_k] = idx
            for cset in weapon._norm_switch_combos:
                self._norm_weapon_switch_combos.append((cset, idx))
        self._norm_weapon_switch_combos.sort(key=lambda item: len(item[0]), reverse=True)

        # 後方互換性のため先頭武器の定義をトップレベル属性にも同期
        first = self.weapons[0]
        self.bindings = dict(first.bindings)
        self.back_bindings = dict(first.back_bindings)
        self.combos = dict(first.combos)
        self.back_combos = dict(first.back_combos)

        self._norm_switch_keys = {
            normalize_key_token(k) for k in self.switch_keys if normalize_key_token(k)
        }

    @staticmethod
    def _build_binding_index(source: dict[str, str]) -> dict[str, str]:
        index: dict[str, str] = {}
        for raw_key, kw in source.items():
            keyword = kw.strip()
            if not keyword:
                continue
            norm = normalize_key_token(raw_key)
            if norm:
                index[norm] = keyword
            raw_upper = raw_key.strip().upper()
            if raw_upper and raw_upper not in index:
                index[raw_upper] = keyword
        return index

    @staticmethod
    def _build_combo_index(source: dict[str, str]) -> list[tuple[frozenset[str], str]]:
        combos_list: list[tuple[frozenset[str], str]] = []
        for raw_combo, kw in source.items():
            keyword = kw.strip()
            if not keyword:
                continue
            token_set = normalize_combo_key(raw_combo)
            if len(token_set) >= 2:
                combos_list.append((token_set, keyword))
        combos_list.sort(key=lambda item: len(item[0]), reverse=True)
        return combos_list

    def resolve_for_badges(
        self,
        badges: Iterable[KeyBadge],
        *,
        is_back_palette: bool = False,
        weapon_index: int = 0,
    ) -> str:
        """履歴行のバッジ列から右端に表示するアクションキーワード文字列を解決する。"""
        text, _used_back = self.resolve_for_badges_detail(
            badges,
            is_back_palette=is_back_palette,
            weapon_index=weapon_index,
        )
        return text

    def resolve_for_badges_detail(
        self,
        badges: Iterable[KeyBadge],
        *,
        is_back_palette: bool = False,
        weapon_index: int = 0,
    ) -> tuple[str, bool]:
        """キーワード文字列と、裏パレット専用定義が使われたかのフラグを返す。"""
        badge_list = list(badges)
        if not badge_list:
            return ("", False)

        weapon = self.get_weapon(weapon_index)

        # 裏パレット有効時に切替ボタンと他アクションが同一行にある場合は、
        # 切替ボタン自身のラベルではなく裏アクション名をすっきり表示する
        effective_badges = badge_list
        if is_back_palette and self._norm_switch_keys:
            non_switch = [
                b for b in badge_list if not self.is_switch_key(b.code, b.label)
            ]
            if non_switch:
                effective_badges = non_switch

        tokens: list[str] = []
        token_set: set[str] = set()
        for badge in effective_badges:
            norm_code = normalize_key_token(badge.code)
            tokens.append(norm_code)
            token_set.add(norm_code)
            norm_label = normalize_key_token(badge.label)
            if norm_label:
                token_set.add(norm_label)

        matched_keywords: list[str] = []
        consumed_tokens: set[str] = set()
        used_back_definition = False

        # 1. 同時押しコンボを優先解決（裏パレット時は back_combos -> combos の順）
        combo_sources: list[tuple[list[tuple[frozenset[str], str]], bool]] = []
        if is_back_palette:
            combo_sources.append((weapon._norm_back_combos, True))
        combo_sources.append((weapon._norm_combos, False))

        for combo_table, is_back_table in combo_sources:
            for combo_tokens, keyword in combo_table:
                if combo_tokens.issubset(token_set) and not (combo_tokens & consumed_tokens):
                    if keyword not in matched_keywords:
                        matched_keywords.append(keyword)
                    if is_back_table:
                        used_back_definition = True
                    consumed_tokens.update(combo_tokens)

        # 同時押し武器切替コンボに明示キーワードが無い場合は自動で「武器切替: 武器名」を表示
        for combo_tokens, target_idx in self._norm_weapon_switch_combos:
            if combo_tokens.issubset(token_set) and not (combo_tokens & consumed_tokens):
                auto_kw = f"武器切替: {self.get_weapon_name(target_idx)}"
                if auto_kw not in matched_keywords:
                    matched_keywords.append(auto_kw)
                consumed_tokens.update(combo_tokens)

        # 2. 残りの単体キーを解決（裏パレット時は back_bindings -> bindings にフォールバック）
        for badge, norm_code in zip(effective_badges, tokens):
            if norm_code in consumed_tokens:
                continue
            kw: str | None = None
            from_back = False
            if is_back_palette:
                kw = self._lookup_binding(weapon._norm_back_bindings, norm_code, badge.label)
                if kw is not None:
                    from_back = True
            if kw is None:
                kw = self._lookup_binding(weapon._norm_bindings, norm_code, badge.label)
            if kw is None and norm_code in self._norm_weapon_switch_map:
                # 武器切替キーに明示キーワードが無い場合は自動で「武器切替: 武器名」を表示
                target_idx = self._norm_weapon_switch_map[norm_code]
                kw = f"武器切替: {self.get_weapon_name(target_idx)}"
            if kw and kw not in matched_keywords:
                matched_keywords.append(kw)
                if from_back:
                    used_back_definition = True

        return (" / ".join(matched_keywords), used_back_definition)

    @staticmethod
    def _lookup_binding(
        table: dict[str, str],
        norm_code: str,
        label: str,
    ) -> str | None:
        kw = table.get(norm_code)
        if kw is None and label:
            kw = table.get(normalize_key_token(label))
        if kw is None and label:
            kw = table.get(label.strip().upper())
        return kw

    def resolve_single_code(
        self,
        code: str,
        label: str = "",
        *,
        is_back_palette: bool = False,
        weapon_index: int = 0,
    ) -> str:
        """単一の入力コード（ログ出力用など）からキーワードを解決する。"""
        weapon = self.get_weapon(weapon_index)
        norm_code = normalize_key_token(code)
        if is_back_palette and not self.is_switch_key(code, label):
            back_kw = self._lookup_binding(weapon._norm_back_bindings, norm_code, label)
            if back_kw:
                return back_kw
        kw = self._lookup_binding(weapon._norm_bindings, norm_code, label)
        if kw:
            return kw
        if norm_code in self._norm_weapon_switch_map:
            return f"武器切替: {self.get_weapon_name(self._norm_weapon_switch_map[norm_code])}"
        return ""

    def to_dict(self) -> dict[str, object]:
        first = self.get_weapon(0)
        data: dict[str, object] = {
            "name": self.name,
            "description": self.description,
            "back_palette_mode": self.back_palette_mode,
            "switch_keys": list(self.switch_keys),
            "weapons": [w.to_dict() for w in self.weapons[:MAX_WEAPONS]],
            # 旧バージョンとの互換性のために先頭武器の定義も保持
            "bindings": dict(first.bindings),
            "back_bindings": dict(first.back_bindings),
            "combos": dict(first.combos),
            "back_combos": dict(first.back_combos),
        }
        return data

    @classmethod
    def from_dict(cls, preset_id: str, data: dict[str, object]) -> "ActionPreset":
        name = str(data.get("name") or preset_id)
        description = str(data.get("description") or "")
        mode = str(data.get("back_palette_mode") or BACK_PALETTE_MODE_HOLD)
        if mode not in VALID_BACK_PALETTE_MODES:
            mode = BACK_PALETTE_MODE_HOLD

        def _parse_str_dict(val: object) -> dict[str, str]:
            if not isinstance(val, dict):
                return {}
            return {str(k): str(v) for k, v in val.items()}

        raw_switches = data.get("switch_keys")
        switch_keys = (
            [str(k) for k in raw_switches if str(k).strip()]
            if isinstance(raw_switches, list)
            else []
        )

        weapons: list[WeaponPalette] = []
        raw_weapons = data.get("weapons")
        if isinstance(raw_weapons, list):
            for idx, item in enumerate(raw_weapons[:MAX_WEAPONS]):
                if isinstance(item, dict):
                    weapons.append(WeaponPalette.from_dict(item, default_name=str(idx + 1)))

        return cls(
            preset_id=preset_id,
            name=name,
            description=description,
            bindings=_parse_str_dict(data.get("bindings")),
            back_bindings=_parse_str_dict(data.get("back_bindings")),
            combos=_parse_str_dict(data.get("combos")),
            back_combos=_parse_str_dict(data.get("back_combos")),
            switch_keys=switch_keys,
            back_palette_mode=mode,
            weapons=weapons,
        )


class PresetManager:
    """`presets/*.json` を読み書き・切替管理するマネージャ。"""

    def __init__(self, presets_dir: Path | str | None = None) -> None:
        if presets_dir is None:
            self.presets_dir = ensure_bundled_presets_copied(get_default_presets_dir())
        else:
            self.presets_dir = Path(presets_dir)
        self._presets: dict[str, ActionPreset] = {}
        self.reload()

    def reload(self) -> None:
        """プリセットフォルダ内の全 JSON を再読み込みする。"""
        self._presets.clear()
        if not self.presets_dir.exists():
            return
        for path in sorted(self.presets_dir.glob("*.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    continue
                preset = ActionPreset.from_dict(path.stem, raw)
                self._presets[preset.preset_id] = preset
            except (OSError, json.JSONDecodeError):
                continue

    def list_presets(self) -> list[ActionPreset]:
        return list(self._presets.values())

    def get(self, preset_id: str | None) -> ActionPreset | None:
        if not preset_id:
            return None
        return self._presets.get(preset_id)

    def save_preset(self, preset: ActionPreset) -> Path:
        """プリセットを JSON ファイルとして安全（アトミック）に保存し、メモリ上のキャッシュも更新する。"""
        preset.rebuild_index()
        self.presets_dir.mkdir(parents=True, exist_ok=True)
        path = self.presets_dir / f"{preset.preset_id}.json"
        payload = json.dumps(preset.to_dict(), ensure_ascii=False, indent=2) + "\n"
        tmp_path = path.with_suffix(path.suffix + ".tmp")
        tmp_path.write_text(payload, encoding="utf-8")
        os.replace(tmp_path, path)
        self._presets[preset.preset_id] = preset
        return path

    def delete_preset(self, preset_id: str) -> bool:
        """指定プリセットを削除する。"""
        self._presets.pop(preset_id, None)
        path = self.presets_dir / f"{preset_id}.json"
        if path.exists():
            path.unlink()
            return True
        return False
