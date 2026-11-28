"""特定キー／同時押しにアクションキーワードを対応付けるプリセット管理モジュール。

JSON ファイル（`presets/*.json`）で複数プリセットを管理し、
単体キー（bindings）および同時押しコンボ（combos）から表示キーワードを解決する。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import Iterable

from .models import KeyBadge

DEFAULT_PRESETS_DIR = Path(__file__).resolve().parent.parent / "presets"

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
    "CAPS": "KEY_CAPSLOCK",
    "CAPSLOCK": "KEY_CAPSLOCK",
    "WIN": "KEY_LWIN",
    "LWIN": "KEY_LWIN",
    "RWIN": "KEY_RWIN",
}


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


def sanitize_preset_id(name: str) -> str:
    """ファイル名として安全なプリセット ID を生成する。"""
    base = re.sub(r"[^a-zA-Z0-9_\-]+", "_", name.strip()).strip("_").lower()
    return base or "custom_preset"


@dataclass
class ActionPreset:
    """キー・同時押しとアクションキーワードの対応プリセット。"""

    preset_id: str
    name: str
    description: str = ""
    bindings: dict[str, str] = field(default_factory=dict)
    combos: dict[str, str] = field(default_factory=dict)

    # 検索高速化用の正規化インデックス（保存時は出力しない）
    _norm_bindings: dict[str, str] = field(default_factory=dict, init=False, repr=False)
    _norm_combos: list[tuple[frozenset[str], str]] = field(
        default_factory=list, init=False, repr=False
    )

    def __post_init__(self) -> None:
        self.rebuild_index()

    def rebuild_index(self) -> None:
        """検索用の正規化テーブルを再構築する。"""
        self._norm_bindings = {}
        for raw_key, kw in self.bindings.items():
            keyword = kw.strip()
            if not keyword:
                continue
            norm = normalize_key_token(raw_key)
            if norm:
                self._norm_bindings[norm] = keyword
            # ラベル直接一致（記号キー等）もフォールバック登録
            raw_upper = raw_key.strip().upper()
            if raw_upper and raw_upper not in self._norm_bindings:
                self._norm_bindings[raw_upper] = keyword

        combos_list: list[tuple[frozenset[str], str]] = []
        for raw_combo, kw in self.combos.items():
            keyword = kw.strip()
            if not keyword:
                continue
            token_set = normalize_combo_key(raw_combo)
            if len(token_set) >= 2:
                combos_list.append((token_set, keyword))
        # キー数が多い（より具体的な）コンボを優先マッチさせる
        combos_list.sort(key=lambda item: len(item[0]), reverse=True)
        self._norm_combos = combos_list

    def resolve_for_badges(self, badges: Iterable[KeyBadge]) -> str:
        """履歴行のバッジ列から右端に表示するアクションキーワード文字列を解決する。"""
        badge_list = list(badges)
        if not badge_list:
            return ""

        tokens: list[str] = []
        token_set: set[str] = set()
        for badge in badge_list:
            norm_code = normalize_key_token(badge.code)
            tokens.append(norm_code)
            token_set.add(norm_code)
            # カスタム別名・デフォルトラベルもコンボ補助候補に含める
            norm_label = normalize_key_token(badge.label)
            if norm_label:
                token_set.add(norm_label)

        matched_keywords: list[str] = []
        consumed_tokens: set[str] = set()

        # 1. 同時押しコンボ（例: Shift + LMB -> ステップアタック）を優先解決
        for combo_tokens, keyword in self._norm_combos:
            if combo_tokens.issubset(token_set) and not (combo_tokens & consumed_tokens):
                if keyword not in matched_keywords:
                    matched_keywords.append(keyword)
                consumed_tokens.update(combo_tokens)

        # 2. 残りの単体キーを順番に解決
        for badge, norm_code in zip(badge_list, tokens):
            if norm_code in consumed_tokens:
                continue
            kw = self._norm_bindings.get(norm_code)
            if kw is None:
                kw = self._norm_bindings.get(normalize_key_token(badge.label))
            if kw is None:
                kw = self._norm_bindings.get(badge.label.strip().upper())
            if kw and kw not in matched_keywords:
                matched_keywords.append(kw)

        return " / ".join(matched_keywords)

    def resolve_single_code(self, code: str, label: str = "") -> str:
        """単一の入力コード（ログ出力用など）からキーワードを解決する。"""
        norm_code = normalize_key_token(code)
        kw = self._norm_bindings.get(norm_code)
        if kw is None and label:
            kw = self._norm_bindings.get(normalize_key_token(label))
        if kw is None and label:
            kw = self._norm_bindings.get(label.strip().upper())
        return kw or ""

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "description": self.description,
            "bindings": dict(self.bindings),
            "combos": dict(self.combos),
        }

    @classmethod
    def from_dict(cls, preset_id: str, data: dict[str, object]) -> "ActionPreset":
        name = str(data.get("name") or preset_id)
        description = str(data.get("description") or "")
        raw_bindings = data.get("bindings")
        raw_combos = data.get("combos")
        bindings = (
            {str(k): str(v) for k, v in raw_bindings.items()}
            if isinstance(raw_bindings, dict)
            else {}
        )
        combos = (
            {str(k): str(v) for k, v in raw_combos.items()}
            if isinstance(raw_combos, dict)
            else {}
        )
        return cls(
            preset_id=preset_id,
            name=name,
            description=description,
            bindings=bindings,
            combos=combos,
        )


class PresetManager:
    """`presets/*.json` を読み書き・切替管理するマネージャ。"""

    def __init__(self, presets_dir: Path | str | None = None) -> None:
        self.presets_dir = Path(presets_dir) if presets_dir else DEFAULT_PRESETS_DIR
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
        """プリセットを JSON ファイルとして保存し、メモリ上のキャッシュも更新する。"""
        preset.rebuild_index()
        self.presets_dir.mkdir(parents=True, exist_ok=True)
        path = self.presets_dir / f"{preset.preset_id}.json"
        path.write_text(
            json.dumps(preset.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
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
