#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree


@dataclass(frozen=True)
class Roi:
    x: int
    y: int
    w: int
    h: int

    @staticmethod
    def parse(s: str) -> "Roi":
        # "x,y,w,h"
        parts = [p.strip() for p in s.split(",")]
        if len(parts) != 4:
            raise argparse.ArgumentTypeError("ROI must be 'x,y,w,h'")
        try:
            x, y, w, h = (int(p) for p in parts)
        except ValueError as e:
            raise argparse.ArgumentTypeError("ROI values must be ints") from e
        if w <= 0 or h <= 0:
            raise argparse.ArgumentTypeError("ROI w/h must be > 0")
        return Roi(x=x, y=y, w=w, h=h)


def _mkdir(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)


def _to_gray(bgr: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)


def preprocess_for_blobs(gray_u8: np.ndarray) -> np.ndarray:
    blur = cv2.GaussianBlur(gray_u8, (0, 0), sigmaX=15)
    hp = cv2.addWeighted(gray_u8, 1.5, blur, -1.5, 128)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    return clahe.apply(hp)


def detect_dots_blob(proc_u8: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    params = cv2.SimpleBlobDetector_Params()
    params.filterByColor = True
    params.blobColor = 255
    params.minThreshold = 5
    params.maxThreshold = 255
    params.thresholdStep = 10

    params.filterByArea = True
    params.minArea = 8
    params.maxArea = 400

    params.filterByCircularity = False
    params.filterByInertia = False
    params.filterByConvexity = False

    params.minDistBetweenBlobs = 4

    detector = cv2.SimpleBlobDetector_create(params)
    kps = detector.detect(proc_u8)
    if not kps:
        return np.zeros((0, 2), np.float32), np.zeros((0,), np.float32)

    pts_xy = np.array([[kp.pt[0], kp.pt[1]] for kp in kps], np.float32)
    sizes = np.array([kp.size for kp in kps], np.float32)

    if len(sizes) >= 2:
        score = (sizes - float(sizes.min())) / (float(sizes.ptp()) + 1e-6)
    else:
        score = np.ones((len(sizes),), np.float32)

    return pts_xy, score


def estimate_grid_axis_theta(points_rc: np.ndarray, k: int = 8) -> float:
    if len(points_rc) < 50:
        return 0.0

    pts_xy = np.stack([points_rc[:, 1], points_rc[:, 0]], axis=1).astype(np.float32)
    tree = cKDTree(pts_xy)
    dists, idx = tree.query(pts_xy, k=min(k, len(pts_xy)))

    vecs = pts_xy[idx[:, 1:]] - pts_xy[:, None, :]
    angles = (np.arctan2(vecs[..., 1], vecs[..., 0]) % np.pi).ravel()
    weights = (1.0 / (dists[:, 1:] + 1e-6)).ravel()

    hist, edges = np.histogram(angles, bins=180, range=(0.0, np.pi), weights=weights)
    hist_s = gaussian_filter1d(hist.astype(np.float32), sigma=2.0, mode="wrap")
    centers = (edges[:-1] + edges[1:]) * 0.5

    return float(centers[int(np.argmax(hist_s))])


def rotate_points_xy_to_uv(points_xy: np.ndarray, theta: float) -> np.ndarray:
    c, s = float(np.cos(theta)), float(np.sin(theta))
    R = np.array([[c, s], [-s, c]], dtype=np.float32)
    return (points_xy @ R.T).astype(np.float32)


def _robust_small(vals: np.ndarray) -> float:
    vals = vals[np.isfinite(vals)]
    vals = vals[vals > 1e-3]
    if len(vals) < 10:
        return float(np.median(vals)) if len(vals) else 10.0
    vals = np.sort(vals)
    m = max(10, int(0.2 * len(vals)))
    return float(np.median(vals[:m]))


def estimate_spacings_uv(points_uv: np.ndarray, k: int = 8, angle_tol_deg: float = 15.0) -> tuple[float, float]:
    if len(points_uv) < 50:
        return 10.0, 10.0
    tree = cKDTree(points_uv)
    dists, idx = tree.query(points_uv, k=min(k, len(points_uv)))
    vecs = points_uv[idx[:, 1:]] - points_uv[:, None, :]

    du = vecs[..., 0].ravel()
    dv = vecs[..., 1].ravel()
    ang = (np.arctan2(dv, du) % np.pi)

    tol = np.deg2rad(angle_tol_deg)
    horiz = np.minimum(ang, np.pi - ang) < tol
    vert = np.abs(ang - np.pi / 2) < tol

    du_vals = np.abs(du[horiz])
    dv_vals = np.abs(dv[vert])

    return _robust_small(du_vals), _robust_small(dv_vals)


def cluster_1d(vals: np.ndarray, t_cluster: float) -> np.ndarray:
    vals = np.sort(vals.astype(np.float32))
    if len(vals) == 0:
        return np.array([], np.float32)

    centers: list[float] = []
    cur = [float(vals[0])]
    for v in vals[1:]:
        if abs(v - float(np.mean(cur))) <= t_cluster:
            cur.append(float(v))
        else:
            centers.append(float(np.mean(cur)))
            cur = [float(v)]
    centers.append(float(np.mean(cur)))

    return np.array(centers, np.float32)


def _kmeans2_threshold(diffs: np.ndarray, iters: int = 30) -> float:
    x = diffs.astype(np.float32)
    x = x[np.isfinite(x)]
    x = x[x > 1e-3]
    if len(x) < 10:
        return float(np.median(x))

    c1 = float(np.percentile(x, 25))
    c2 = float(np.percentile(x, 75))
    for _ in range(iters):
        m1 = np.abs(x - c1) <= np.abs(x - c2)
        if np.any(m1):
            c1 = float(np.mean(x[m1]))
        if np.any(~m1):
            c2 = float(np.mean(x[~m1]))
    if c1 > c2:
        c1, c2 = c2, c1
    return 0.5 * (c1 + c2)


def group_dot_rows(V_rows: np.ndarray) -> list[tuple[float, float, float]]:
    V_rows = np.array(V_rows, np.float32)
    if len(V_rows) < 6:
        return []
    diffs = np.diff(V_rows)
    thr = _kmeans2_threshold(diffs)

    best: list[tuple[float, float, float]] = []
    for offset in (0, 1, 2):
        groups: list[tuple[float, float, float]] = []
        i = offset
        while i + 2 < len(V_rows):
            d1 = float(V_rows[i + 1] - V_rows[i])
            d2 = float(V_rows[i + 2] - V_rows[i + 1])
            if d1 < thr and d2 < thr:
                groups.append((float(V_rows[i]), float(V_rows[i + 1]), float(V_rows[i + 2])))
                i += 3
            else:
                i += 1
        if len(groups) > len(best):
            best = groups
    return best


def group_dot_cols(U_cols: np.ndarray) -> list[tuple[float, float]]:
    U_cols = np.array(U_cols, np.float32)
    if len(U_cols) < 4:
        return []
    diffs = np.diff(U_cols)
    thr = _kmeans2_threshold(diffs)

    cols: list[tuple[float, float]] = []
    i = 0
    while i + 1 < len(U_cols):
        d = float(U_cols[i + 1] - U_cols[i])
        if d < thr:
            cols.append((float(U_cols[i]), float(U_cols[i + 1])))
            i += 2
        else:
            i += 1
    return cols


def bits6_to_unicode(bits6: Iterable[int]) -> str:
    masks = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20]
    v = 0
    for b, m in zip(bits6, masks):
        if b:
            v |= m
    return chr(0x2800 + v)


def build_unicode_grid(
    cell_rows: list[tuple[float, float, float]],
    cell_cols: list[tuple[float, float]],
    dots_uv: np.ndarray,
    r_match: float,
) -> list[list[str]]:
    if len(dots_uv) == 0:
        return []
    tree = cKDTree(dots_uv)

    grid: list[list[str]] = []
    for (vT, vM, vB) in cell_rows:
        out_row: list[str] = []
        for (uL, uR) in cell_cols:
            targets = [
                (uL, vT),
                (uL, vM),
                (uL, vB),
                (uR, vT),
                (uR, vM),
                (uR, vB),
            ]
            bits = []
            for (u, v) in targets:
                idxs = tree.query_ball_point([u, v], r_match)
                bits.append(1 if idxs else 0)
            out_row.append(bits6_to_unicode(bits))
        grid.append(out_row)
    return grid


def trim_grid(grid: list[list[str]]) -> list[list[str]]:
    if not grid or not grid[0]:
        return grid
    masks = np.array([[ord(ch) - 0x2800 for ch in row] for row in grid], np.int32)
    nonblank = masks != 0
    row_any = nonblank.any(axis=1)
    col_any = nonblank.any(axis=0)
    if not row_any.any() or not col_any.any():
        return grid
    r0, r1 = int(np.where(row_any)[0][0]), int(np.where(row_any)[0][-1])
    c0, c1 = int(np.where(col_any)[0][0]), int(np.where(col_any)[0][-1])
    return [row[c0 : c1 + 1] for row in grid[r0 : r1 + 1]]


def draw_points(bgr: np.ndarray, points_xy: np.ndarray, color: tuple[int, int, int]) -> np.ndarray:
    out = bgr.copy()
    for x, y in points_xy:
        cv2.circle(out, (int(round(x)), int(round(y))), 2, color, -1)
    return out


def draw_grid_targets(
    bgr: np.ndarray,
    theta: float,
    cell_rows: list[tuple[float, float, float]],
    cell_cols: list[tuple[float, float]],
    radius: int = 2,
) -> np.ndarray:
    out = bgr.copy()
    c, s = float(np.cos(theta)), float(np.sin(theta))
    Rinv = np.array([[c, -s], [s, c]], np.float32)

    for (vT, vM, vB) in cell_rows:
        for (uL, uR) in cell_cols:
            for (u, v) in ((uL, vT), (uL, vM), (uL, vB), (uR, vT), (uR, vM), (uR, vB)):
                xy = np.array([u, v], np.float32) @ Rinv.T
                x, y = float(xy[0]), float(xy[1])
                cv2.circle(out, (int(round(x)), int(round(y))), radius, (0, 255, 0), -1)
    return out


def run_lou_translate_backward(table: str, unicode_braille_text: str) -> tuple[int, str, str]:
    cmd = ["lou_translate", "--display-table", "unicode.dis", "--backward", table]
    try:
        p = subprocess.run(cmd, input=unicode_braille_text.encode("utf-8"), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError:
        return 127, "", "lou_translate not found. Install liblouis and ensure `lou_translate` is in PATH."
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def find_liblouis_tables_dir() -> Optional[Path]:
    candidates = [
        Path("/opt/homebrew/share/liblouis/tables"),
        Path("/usr/local/share/liblouis/tables"),
        Path("/usr/share/liblouis/tables"),
    ]
    for p in candidates:
        if p.is_dir():
            return p
    return None


def build_zhcn_g2_pair_to_pinyin_map() -> Optional[dict[tuple[int, int], str]]:
    try:
        from pypinyin import Style, pinyin  # type: ignore
    except Exception:
        return None

    tables_dir = find_liblouis_tables_dir()
    if tables_dir is None:
        return None
    table_path = tables_dir / "zhcn-g2.ctb"
    if not table_path.is_file():
        return None

    pat = re.compile(r"^sign\\s+\\\\x([0-9A-Fa-f]{4,6})\\s+([0-9\\-]+)\\s*$")

    def dots_to_mask(dots: str) -> int:
        v = 0
        for ch in dots:
            if ch.isdigit():
                d = int(ch)
                if 1 <= d <= 8:
                    v |= 1 << (d - 1)
        return v

    chars: list[str] = []
    pairs: list[tuple[int, int]] = []

    with open(table_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            m = pat.match(line.strip())
            if not m:
                continue
            cp = int(m.group(1), 16)
            if not (0x4E00 <= cp <= 0x9FFF):
                continue
            seq = m.group(2).split("-")
            if len(seq) != 2:
                continue
            chars.append(chr(cp))
            pairs.append((dots_to_mask(seq[0]), dots_to_mask(seq[1])))

    pys = pinyin(chars, style=Style.TONE3, heteronym=False, errors="default")
    pair_stats: dict[tuple[int, int], Counter[str]] = defaultdict(Counter)
    for pair, py in zip(pairs, pys):
        if not py:
            continue
        pair_stats[pair][py[0]] += 1
    return {pair: cnt.most_common(1)[0][0] for pair, cnt in pair_stats.items()}


def decode_g2_pinyin_from_unicode_grid(grid: list[list[str]], pair_to_py: dict[tuple[int, int], str]) -> tuple[list[str], float]:
    BLANK = 0
    total_pairs = 0
    known_pairs = 0

    lines_out: list[str] = []
    for row in grid:
        masks = [ord(ch) - 0x2800 for ch in row]
        # Split by blank cell, pair within segments.
        out_parts: list[str] = []
        seg: list[int] = []
        for m in masks:
            if m == BLANK:
                if seg:
                    if len(seg) % 2 == 1:
                        seg = seg[:-1]
                    seg_pys = []
                    for i in range(0, len(seg), 2):
                        pair = (seg[i], seg[i + 1])
                        total_pairs += 1
                        py = pair_to_py.get(pair)
                        if py is None:
                            seg_pys.append("??")
                        else:
                            known_pairs += 1
                            seg_pys.append(py)
                    out_parts.append(" ".join(seg_pys))
                    seg = []
            else:
                seg.append(m)
        if seg:
            if len(seg) % 2 == 1:
                seg = seg[:-1]
            seg_pys = []
            for i in range(0, len(seg), 2):
                pair = (seg[i], seg[i + 1])
                total_pairs += 1
                py = pair_to_py.get(pair)
                if py is None:
                    seg_pys.append("??")
                else:
                    known_pairs += 1
                    seg_pys.append(py)
            out_parts.append(" ".join(seg_pys))

        line = " ".join([p for p in out_parts if p]).strip()
        if line:
            lines_out.append(line)

    known_ratio = known_pairs / (total_pairs + 1e-6)
    return lines_out, known_ratio


def main() -> int:
    parser = argparse.ArgumentParser(description="Prototype: photo -> braille dot grid -> Unicode braille patterns.")
    parser.add_argument("--image", required=True, help="Input image path")
    parser.add_argument("--out", default="/tmp/braille_demo", help="Output directory (default: /tmp/braille_demo)")
    parser.add_argument("--roi", type=Roi.parse, default=None, help="ROI as 'x,y,w,h' (optional)")
    parser.add_argument(
        "--tables",
        default="zhcn-g2.ctb,zhcn-cbs.ctb,zh-chn.ctb",
        help="Comma-separated liblouis tables to try for backward translation",
    )
    parser.add_argument("--no-trim", action="store_true", help="Do not trim empty border rows/cols in output grid")
    parser.add_argument("--pinyin-g2", action="store_true", help="Decode pinyin using zhcn-g2 patterns (needs pypinyin)")
    args = parser.parse_args()

    out_dir = Path(args.out)
    _mkdir(out_dir)

    bgr = cv2.imread(args.image)
    if bgr is None:
        raise SystemExit(f"Failed to read image: {args.image}")

    if args.roi is not None:
        x, y, w, h = args.roi.x, args.roi.y, args.roi.w, args.roi.h
        roi_bgr = bgr[y : y + h, x : x + w].copy()
    else:
        roi_bgr = bgr.copy()

    gray = _to_gray(roi_bgr)
    proc = preprocess_for_blobs(gray)
    dots_xy, dot_score = detect_dots_blob(proc)

    meta: dict[str, object] = {
        "image": args.image,
        "roi": None if args.roi is None else {"x": args.roi.x, "y": args.roi.y, "w": args.roi.w, "h": args.roi.h},
        "n_dots": int(len(dots_xy)),
    }

    # Debug dots overlay
    cv2.imwrite(str(out_dir / "debug_dots_overlay.png"), draw_points(roi_bgr, dots_xy, (0, 0, 255)))
    cv2.imwrite(str(out_dir / "debug_preproc.png"), proc)

    if len(dots_xy) < 120:
        meta["error"] = "too_few_dots"
        (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return 2

    theta = estimate_grid_axis_theta(np.stack([dots_xy[:, 1], dots_xy[:, 0]], axis=1))
    dots_uv = rotate_points_xy_to_uv(dots_xy, theta)
    du, dv = estimate_spacings_uv(dots_uv)

    U_cols = cluster_1d(dots_uv[:, 0], t_cluster=0.35 * du)
    V_rows = cluster_1d(dots_uv[:, 1], t_cluster=0.35 * dv)

    cell_rows = group_dot_rows(V_rows)
    cell_cols = group_dot_cols(U_cols)

    meta.update(
        {
            "theta_deg": float(theta * 180.0 / np.pi),
            "du": float(du),
            "dv": float(dv),
            "n_dot_cols": int(len(U_cols)),
            "n_dot_rows": int(len(V_rows)),
            "n_cell_rows": int(len(cell_rows)),
            "n_cell_cols": int(len(cell_cols)),
        }
    )

    r_match = 0.4 * du
    grid = build_unicode_grid(cell_rows, cell_cols, dots_uv, r_match=r_match)
    if not args.no_trim:
        grid = trim_grid(grid)
    unicode_lines = ["".join(row) for row in grid]

    (out_dir / "unicode_braille.txt").write_text("\n".join(unicode_lines) + "\n", encoding="utf-8")

    # Debug grid target overlay
    if cell_rows and cell_cols:
        cv2.imwrite(str(out_dir / "debug_grid_targets_overlay.png"), draw_grid_targets(roi_bgr, theta, cell_rows, cell_cols))

    # Try liblouis back-translation
    unicode_text = "\n".join(unicode_lines)
    translations: dict[str, dict[str, object]] = {}
    for table in [t.strip() for t in str(args.tables).split(",") if t.strip()]:
        rc, out, err = run_lou_translate_backward(table, unicode_text)
        translations[table] = {"returncode": rc, "stderr": err, "text_path": f"translation.{table}.txt"}
        (out_dir / f"translation.{table}.txt").write_text(out, encoding="utf-8", errors="replace")
    meta["translations"] = translations

    # Optional: pinyin for g2
    if args.pinyin_g2:
        pair_to_py = build_zhcn_g2_pair_to_pinyin_map()
        if pair_to_py is None:
            meta["pinyin_g2_error"] = "missing_pypinyin_or_tables"
        else:
            pinyin_lines, known_ratio = decode_g2_pinyin_from_unicode_grid(grid, pair_to_py)
            meta["pinyin_g2_known_ratio"] = float(known_ratio)
            (out_dir / "pinyin_g2.txt").write_text("\n".join(pinyin_lines) + "\n", encoding="utf-8")

    (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
