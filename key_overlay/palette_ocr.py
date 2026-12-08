"""PSO2:NGS 武器パレット領域（ROI）のリアルタイム色判定＆武器番号（1〜6）認識モジュール。

外部 OCR ライブラリに依存しない純粋 Python 実装で、以下を高速（1ms 級）に判定する:
1. 裏パレット判定: ROI 内のオレンジ系統ピクセル比率（HSV 色空間 + ヒステリシス）
2. 武器番号認識: ROI 左上ヘッダ領域の白色数字（1〜6）を連結成分抽出＋正規化テンプレート照合で識別
"""

from __future__ import annotations

import colorsys
from collections import deque
from dataclasses import dataclass
from typing import Sequence

# 10x14 正規化グリッド用の標準サンセリフ数字テンプレート（1〜6、複数字体バリエーション）
# '#' = 白文字前景, '.' = 背景
_DIGIT_TEMPLATES_RAW: dict[int, tuple[tuple[str, ...], ...]] = {
    1: (
        (
            "....##....",
            "...###....",
            "..####....",
            "....##....",
            "....##....",
            "....##....",
            "....##....",
            "....##....",
            "....##....",
            "....##....",
            "....##....",
            "....##....",
            "..######..",
            "..######..",
        ),
        (
            "....##....",
            "...###....",
            "....##....",
            "....##....",
            "....##....",
            "....##....",
            "....##....",
            "....##....",
            "....##....",
            "....##....",
            "....##....",
            "....##....",
            "....##....",
            "....##....",
        ),
        (
            ".....###..",
            "...#####..",
            "......##..",
            "......##..",
            "......##..",
            "......##..",
            "......##..",
            "......##..",
            "......##..",
            "......##..",
            "......##..",
            "......##..",
            "......##..",
            "......##..",
        ),
        (
            ".....##...",
            "...####...",
            "...####...",
            ".....##...",
            ".....##...",
            ".....##...",
            ".....##...",
            ".....##...",
            ".....##...",
            ".....##...",
            ".....##...",
            ".....##...",
            ".....##...",
            ".....##...",
        ),
    ),
    2: (
        (
            "..######..",
            ".########.",
            "##......##",
            "........##",
            "........##",
            ".......##.",
            "......##..",
            ".....##...",
            "....##....",
            "...##.....",
            "..##......",
            ".##.......",
            "##########",
            "##########",
        ),
        (
            ".#######..",
            "#########.",
            "##.....###",
            ".......##.",
            "......##..",
            ".....##...",
            "....##....",
            "...##.....",
            "..##......",
            ".##.......",
            "##........",
            "##........",
            "##########",
            "##########",
        ),
    ),
    3: (
        (
            "..######..",
            ".########.",
            "##......##",
            "........##",
            ".......##.",
            "....####..",
            "....####..",
            ".......##.",
            "........##",
            "........##",
            "##......##",
            "##......##",
            ".########.",
            "..######..",
        ),
        (
            ".########.",
            "#########.",
            ".......##.",
            "......##..",
            ".....##...",
            "...#####..",
            "....#####.",
            ".......###",
            "........##",
            "........##",
            "##......##",
            "###....###",
            ".########.",
            "..######..",
        ),
        (
            "..######..",
            ".########.",
            "........##",
            "........##",
            ".......##.",
            "....####..",
            ".......##.",
            "........##",
            "........##",
            "........##",
            ".......##.",
            "##.....##.",
            ".########.",
            "..######..",
        ),
    ),
    4: (
        (
            "......##..",
            ".....###..",
            "....####..",
            "...##.##..",
            "..##..##..",
            ".##...##..",
            "##....##..",
            "##....##..",
            "##########",
            "##########",
            "......##..",
            "......##..",
            "......##..",
            "......##..",
        ),
        (
            ".....##...",
            "....###...",
            "...####...",
            "..##.##...",
            ".##..##...",
            "##...##...",
            "##...##...",
            "##########",
            "##########",
            ".....##...",
            ".....##...",
            ".....##...",
            ".....##...",
            ".....##...",
        ),
    ),
    5: (
        (
            "##########",
            "##########",
            "##........",
            "##........",
            "##........",
            "########..",
            "#########.",
            ".......###",
            "........##",
            "........##",
            "##......##",
            "##......##",
            ".########.",
            "..######..",
        ),
        (
            "#########.",
            "#########.",
            "##........",
            "##........",
            "#######...",
            "########..",
            ".......##.",
            "........##",
            "........##",
            "........##",
            "##......##",
            "##.....##.",
            ".#######..",
            "..#####...",
        ),
    ),
    6: (
        (
            "...#####..",
            "..#######.",
            ".##.....##",
            "##........",
            "##........",
            "########..",
            "#########.",
            "##......##",
            "##......##",
            "##......##",
            "##......##",
            "##......##",
            ".########.",
            "..######..",
        ),
        (
            "....####..",
            "...##.....",
            "..##......",
            ".##.......",
            "##........",
            "########..",
            "#########.",
            "##......##",
            "##......##",
            "##......##",
            "##......##",
            "##......##",
            ".########.",
            "..######..",
        ),
    ),
}

_GRID_W = 10
_GRID_H = 14


def _compile_templates() -> dict[int, tuple[tuple[float, ...], ...]]:
    compiled: dict[int, tuple[tuple[float, ...], ...]] = {}
    for digit, variants in _DIGIT_TEMPLATES_RAW.items():
        vecs: list[tuple[float, ...]] = []
        for rows in variants:
            flat = tuple(1.0 if ch == "#" else -1.0 for row in rows for ch in row)
            vecs.append(flat)
        compiled[digit] = tuple(vecs)
    return compiled


_DIGIT_TEMPLATES = _compile_templates()


@dataclass(frozen=True)
class PaletteOcrResult:
    """1 フレーム分の武器パレット ROI 解析結果。"""

    is_back_palette: bool
    orange_ratio: float
    weapon_number: int | None
    digit_confidence: float


def detect_back_palette_orange(
    rgb_bytes: bytes | bytearray | memoryview,
    width: int,
    height: int,
    *,
    bytes_per_line: int | None = None,
    currently_back: bool = False,
    enter_threshold: float = 0.34,
    exit_threshold: float = 0.22,
) -> tuple[bool, float]:
    """ROI 内のオレンジ系統 vs 表パレット系統（紺・スレート青灰）から裏パレット状態（True=裏 / False=表）を判定する。

    中央の PA アイコン自体が赤・オレンジ系統であっても、パレット背景枠（上部ヘッダ・下部操作帯・外周枠）が
    表パレット特有の紺・スレート青灰系統であれば確実に表パレットへ戻ったと判定する。
    """
    if width <= 4 or height <= 4:
        return (currently_back, 0.0)
    stride = bytes_per_line if bytes_per_line is not None else width * 3
    if len(rgb_bytes) < stride * (height - 1) + width * 3:
        return (currently_back, 0.0)

    # 外周 4% を除いてサンプリング（枠線や背景の滲みを避ける）
    mx = max(1, int(width * 0.04))
    my = max(1, int(height * 0.04))
    x0, x1 = mx, max(mx + 1, width - mx)
    y0, y1 = my, max(my + 1, height - my)

    # 大きな ROI でも 1ms 未満で処理できるよう間引きステップを自動調整
    step_x = max(1, (x1 - x0) // 64)
    step_y = max(1, (y1 - y0) // 36)

    # パレット枠領域（上部ヘッダ 25%・下部操作帯 26%・左右外枠 12%）は PA アイコン色に影響されにくい
    frame_top_y = y0 + int((y1 - y0) * 0.25)
    frame_bot_y = y0 + int((y1 - y0) * 0.74)
    frame_left_x = x0 + int((x1 - x0) * 0.12)
    frame_right_x = x0 + int((x1 - x0) * 0.88)

    orange = 0
    cool = 0
    total = 0
    frame_orange = 0
    frame_cool = 0
    frame_total = 0

    for y in range(y0, y1, step_y):
        row_off = y * stride
        y_in_frame = (y < frame_top_y) or (y >= frame_bot_y)
        for x in range(x0, x1, step_x):
            off = row_off + x * 3
            r = rgb_bytes[off]
            g = rgb_bytes[off + 1]
            b = rgb_bytes[off + 2]
            in_frame = y_in_frame or (x < frame_left_x) or (x >= frame_right_x)
            total += 1
            if in_frame:
                frame_total += 1

            is_orange = False
            is_cool = False

            # オレンジ / アンバー系統（裏パレット背景・枠）
            if r >= 55 and r > g and (r - b) >= 20:
                hh, ss, vv = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
                deg = hh * 360.0
                if 10.0 <= deg <= 48.0 and ss >= 0.22 and vv >= 0.20:
                    is_orange = True
            # 紺・スレート青灰系統（表パレット背景・枠: B が R より高く暗〜中輝度、または青〜シアン色相）
            elif b >= r + 4 and max(r, g, b) <= 185:
                is_cool = True
            elif b > r:
                hh, ss, vv = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
                deg = hh * 360.0
                if 175.0 <= deg <= 250.0 and ss >= 0.12 and vv <= 0.78:
                    is_cool = True

            if is_orange:
                orange += 1
                if in_frame:
                    frame_orange += 1
            elif is_cool:
                cool += 1
                if in_frame:
                    frame_cool += 1

    if total == 0:
        return (currently_back, 0.0)

    full_orange = orange / total
    full_cool = cool / total
    f_orange = (frame_orange / frame_total) if frame_total > 0 else full_orange
    f_cool = (frame_cool / frame_total) if frame_total > 0 else full_cool

    # パレット背景枠の比重を高めた総合スコア（中央の赤/橙 PA アイコンによる誤維持を防止）
    orange_score = 0.45 * full_orange + 0.55 * f_orange
    cool_score = 0.45 * full_cool + 0.55 * f_cool

    # 表パレット特有の紺・青灰系統が明確に優勢な場合は即座に表パレットへ戻す
    if cool_score >= 0.35 and cool_score > orange_score * 1.10:
        return (False, orange_score)

    if currently_back:
        is_back = orange_score >= exit_threshold and orange_score >= cool_score * 0.90
    else:
        is_back = orange_score >= enter_threshold and orange_score > cool_score
    return (is_back, orange_score)


def _extract_top_left_digit_mask(
    rgb_bytes: bytes | bytearray | memoryview,
    width: int,
    height: int,
    stride: int,
) -> tuple[list[list[int]], list[list[float]], int, int]:
    """ROI 左上（幅 40% × 高さ 34%）から白文字候補の 2 値マスクと輝度マップを抽出する。"""
    mx = max(1, int(width * 0.03))
    my = max(1, int(height * 0.03))
    cw = max(8, min(width - mx, int(width * 0.40)))
    ch = max(8, min(height - my, int(height * 0.34)))

    lums: list[list[float]] = []
    sats: list[list[float]] = []
    all_lums: list[float] = []

    for dy in range(ch):
        row_off = (my + dy) * stride
        lum_row: list[float] = []
        sat_row: list[float] = []
        for dx in range(cw):
            off = row_off + (mx + dx) * 3
            r = rgb_bytes[off]
            g = rgb_bytes[off + 1]
            b = rgb_bytes[off + 2]
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            cmax = max(r, g, b)
            cmin = min(r, g, b)
            sat = (cmax - cmin) / cmax if cmax > 0 else 0.0
            lum_row.append(lum)
            sat_row.append(sat)
            all_lums.append(lum)
        lums.append(lum_row)
        sats.append(sat_row)

    if not all_lums:
        return ([], [], 0, 0)

    sorted_lums = sorted(all_lums)
    bg_lum = sorted_lums[len(sorted_lums) // 2]
    bright_thresh = max(112.0, min(210.0, bg_lum + 42.0))

    mask: list[list[int]] = [
        [
            1 if (lums[y][x] >= bright_thresh and sats[y][x] <= 0.42) else 0
            for x in range(cw)
        ]
        for y in range(ch)
    ]
    return (mask, lums, cw, ch)


def _find_best_digit_bbox(mask: list[list[int]], cw: int, ch: int) -> tuple[int, int, int, int] | None:
    """2 値マスクから武器番号（1〜6）に最もふさわしい連結成分のバウンディングボックスを返す。"""
    if cw <= 0 or ch <= 0:
        return None
    visited = [[False] * cw for _ in range(ch)]
    candidates: list[tuple[float, int, int, int, int]] = []

    for y in range(ch):
        for x in range(cw):
            if not mask[y][x] or visited[y][x]:
                continue
            q: deque[tuple[int, int]] = deque([(x, y)])
            visited[y][x] = True
            min_x = max_x = x
            min_y = max_y = y
            area = 0
            while q:
                cx, cy = q.popleft()
                area += 1
                if cx < min_x:
                    min_x = cx
                if cx > max_x:
                    max_x = cx
                if cy < min_y:
                    min_y = cy
                if cy > max_y:
                    max_y = cy
                for ny in range(max(0, cy - 1), min(ch, cy + 2)):
                    for nx in range(max(0, cx - 1), min(cw, cx + 2)):
                        if mask[ny][nx] and not visited[ny][nx]:
                            visited[ny][nx] = True
                            q.append((nx, ny))

            bw = max_x - min_x + 1
            bh = max_y - min_y + 1
            # ノイズ（極小点）や下側の武器アイコン枠（巨大領域）を除外
            # 細身の数字「1」は低解像度で幅 1px・高さ 4px になり得るため bw>=1, bh>=4, area>=4 を許容
            if bh < 4 or bw < 1 or area < 4:
                continue
            if bh > int(ch * 0.88) or bw > int(cw * 0.55):
                continue
            aspect = bw / bh
            if not (0.10 <= aspect <= 1.35):
                continue
            # 下端にくっついている成分は武器アイコン本体の上端ノイズである可能性が高い
            if max_y >= ch - 1 and min_y > ch * 0.45:
                continue
            # 左上に位置し、十分な文字高（bh）と面積を持つ成分を高評価（細身の「1」が不利にならないよう補正）
            x_center_ratio = (min_x + max_x) * 0.5 / max(1, cw)
            y_center_ratio = (min_y + max_y) * 0.5 / max(1, ch)
            score = (bh * (area ** 0.5)) * (1.30 - 0.45 * y_center_ratio - 0.25 * x_center_ratio)
            candidates.append((score, min_x, min_y, max_x, max_y))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    _, x0, y0, x1, y1 = candidates[0]
    return (x0, y0, x1, y1)


def _resample_lums_to_grid(
    lums: list[list[float]],
    bbox: tuple[int, int, int, int],
) -> tuple[float, ...]:
    """切り出した数字領域の連続輝度値を `10x14` へバイリニア補間リサンプルする。"""
    x0, y0, x1, y1 = bbox
    bw = x1 - x0 + 1
    bh = y1 - y0 + 1
    ch = len(lums)
    cw = len(lums[0]) if ch > 0 else 0

    # 領域外周 1px を含めた最小輝度（背景基準）を取得（極細「1」のように bbox 内が全て白でも背景輝度を正しく拾う）
    bx0 = max(0, x0 - 1)
    by0 = max(0, y0 - 1)
    bx1 = min(cw - 1, x1 + 1)
    by1 = min(ch - 1, y1 + 1)
    bg_val = min(lums[y][x] for y in range(by0, by1 + 1) for x in range(bx0, bx1 + 1))

    # 細長い「1」が横に引き伸ばされないよう、極端に細い場合は左右に背景余白を補う
    pad_x = 0.0
    if bw / bh < 0.42:
        target_w = max(float(bw), bh * 0.65)
        pad_x = (target_w - bw) * 0.5
        eff_w = bw + pad_x * 2.0
    else:
        eff_w = float(bw)

    def _sample(fx: float, fy: float) -> float:
        ix0 = max(0, min(cw - 1, int(fx)))
        iy0 = max(0, min(ch - 1, int(fy)))
        ix1 = max(0, min(cw - 1, ix0 + 1))
        iy1 = max(0, min(ch - 1, iy0 + 1))
        tx = max(0.0, min(1.0, fx - ix0))
        ty = max(0.0, min(1.0, fy - iy0))
        v00 = lums[iy0][ix0]
        v10 = lums[iy0][ix1]
        v01 = lums[iy1][ix0]
        v11 = lums[iy1][ix1]
        return (
            v00 * (1.0 - tx) * (1.0 - ty)
            + v10 * tx * (1.0 - ty)
            + v01 * (1.0 - tx) * ty
            + v11 * tx * ty
        )

    vec: list[float] = []
    for gy in range(_GRID_H):
        fy = y0 + (gy + 0.5) * bh / _GRID_H - 0.5
        for gx in range(_GRID_W):
            fx_local = (gx + 0.5) * eff_w / _GRID_W - pad_x - 0.5
            if -0.5 <= fx_local <= bw - 0.5:
                val = _sample(x0 + max(0.0, min(bw - 1.0, fx_local)), max(float(y0), min(float(y1), fy)))
            else:
                val = bg_val
            vec.append(val)
    return tuple(vec)


def _zncc(vec: Sequence[float], tpl: Sequence[float]) -> float:
    """2 ベクトル間の零平均正規化相互相関 (ZNCC: -1.0〜+1.0) を計算する。"""
    n = len(vec)
    if n == 0 or n != len(tpl):
        return -1.0
    mean_v = sum(vec) / n
    mean_t = sum(tpl) / n
    num = 0.0
    den_v = 0.0
    den_t = 0.0
    for a, b in zip(vec, tpl):
        da = a - mean_v
        db = b - mean_t
        num += da * db
        den_v += da * da
        den_t += db * db
    if den_v <= 1e-9 or den_t <= 1e-9:
        return 0.0
    return num / ((den_v * den_t) ** 0.5)


def recognize_weapon_digit(
    rgb_bytes: bytes | bytearray | memoryview,
    width: int,
    height: int,
    *,
    bytes_per_line: int | None = None,
    min_confidence: float = 0.30,
) -> tuple[int | None, float]:
    """ROI 左上ヘッダ領域の白色数字（1〜6）を識別する。"""
    if width < 24 or height < 18:
        return (None, 0.0)
    stride = bytes_per_line if bytes_per_line is not None else width * 3
    if len(rgb_bytes) < stride * (height - 1) + width * 3:
        return (None, 0.0)

    mask, lums, cw, ch = _extract_top_left_digit_mask(rgb_bytes, width, height, stride)
    bbox = _find_best_digit_bbox(mask, cw, ch)
    if bbox is None:
        return (None, 0.0)

    x0, y0, x1, y1 = bbox
    bw = x1 - x0 + 1
    bh = y1 - y0 + 1
    aspect = bw / bh

    vec = _resample_lums_to_grid(lums, bbox)

    best_digit: int | None = None
    best_score = -1.0
    for digit, variants in _DIGIT_TEMPLATES.items():
        # 極端に細い縦棒は「1」に優遇、幅広の数字は「1」から減点
        aspect_bias = 0.0
        if digit == 1:
            if aspect < 0.45:
                aspect_bias = 0.14
            elif aspect > 0.62:
                aspect_bias = -0.15
        for tpl in variants:
            score = _zncc(vec, tpl) + aspect_bias
            if score > best_score:
                best_score = score
                best_digit = digit

    if best_digit is None or best_score < min_confidence:
        return (None, max(0.0, best_score))
    return (best_digit, min(1.0, max(0.0, best_score)))


class PaletteOcrTracker:
    """複数フレームの揺らぎを抑えながら裏パレット状態と武器番号（1〜6）を追跡する状態管理クラス。"""

    def __init__(self, *, digit_confirm_frames: int = 2) -> None:
        self._digit_confirm_frames = max(1, int(digit_confirm_frames))
        self.is_back_palette: bool = False
        self.last_orange_ratio: float = 0.0
        self.weapon_number: int | None = None
        self.last_digit_confidence: float = 0.0
        self._pending_digit: int | None = None
        self._pending_count: int = 0

    def reset(self) -> None:
        self.is_back_palette = False
        self.last_orange_ratio = 0.0
        self.weapon_number = None
        self.last_digit_confidence = 0.0
        self._pending_digit = None
        self._pending_count = 0

    def analyze_rgb(
        self,
        rgb_bytes: bytes | bytearray | memoryview,
        width: int,
        height: int,
        *,
        bytes_per_line: int | None = None,
    ) -> PaletteOcrResult:
        is_back, ratio = detect_back_palette_orange(
            rgb_bytes,
            width,
            height,
            bytes_per_line=bytes_per_line,
            currently_back=self.is_back_palette,
        )
        self.is_back_palette = is_back
        self.last_orange_ratio = ratio

        raw_digit, conf = recognize_weapon_digit(
            rgb_bytes,
            width,
            height,
            bytes_per_line=bytes_per_line,
        )
        self.last_digit_confidence = conf

        if raw_digit is not None:
            if raw_digit == self.weapon_number:
                self._pending_digit = None
                self._pending_count = 0
            elif raw_digit == self._pending_digit:
                self._pending_count += 1
                if self._pending_count >= self._digit_confirm_frames:
                    self.weapon_number = raw_digit
                    self._pending_digit = None
                    self._pending_count = 0
            else:
                self._pending_digit = raw_digit
                self._pending_count = 1
                if self._digit_confirm_frames <= 1:
                    self.weapon_number = raw_digit
                    self._pending_digit = None
                    self._pending_count = 0

        return PaletteOcrResult(
            is_back_palette=self.is_back_palette,
            orange_ratio=self.last_orange_ratio,
            weapon_number=self.weapon_number,
            digit_confidence=self.last_digit_confidence,
        )
