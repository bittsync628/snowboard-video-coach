#!/usr/bin/env python3
"""Render an annotated frame-by-frame snowboarding technical breakdown video.

Features:
- Smart highlight clipping (default max 20s): if the raw video is longer than
  20s (e.g., a 1-minute run with 2-3 key moments), automatically trims and
  stitches only the relevant turn windows around each annotated moment with
  smooth dip transitions, keeping the final rendered video within <= 20s.
- Auto-detects mobile HDR (HLG / PQ / BT.2020) and tonemaps to BT.709 SDR
  (preventing grey washed-out snow) with subtle brightness/contrast/sharpen lift.
- Persistent top technical HUD timeline (Douyin/TikTok safe zone) with title,
  live source timecode (MM:SS.cc), clipped progress bar, and color-coded anchor
  dots (Green = progress/good, Red/Orange = P0 primary, Yellow = P1 secondary).
- Timeline freeze-frame stops with smooth zoom (1.25x-1.5x) toward the rider,
  radial spotlight vignetting, pulsing target reticle, biomechanical vector
  overlays (line, polyline, dashed_line, arrow), leader connector polyline, and
  high-contrast dark analysis card showing Diagnosis + Fix + Drill + Acceptance
  Criteria + Cue.
- Outro numbered action checklist card (1-3 next-run focus items).
- Synchronized audio: slices exact kept riding segments with wind-rumble
  highpass + snow-carving presence EQ, synthesizes crisp lock-on pings via
  NumPy (zero external SFX files), and mixes optional continuous BGM.

Dependencies: ffmpeg/ffprobe, opencv-python (cv2), pillow (PIL), numpy.

Example:
    python3 scripts/render_analysis_video.py riding.mp4 \
        --config assets/annotation-example.json \
        --out breakdown.mp4 \
        --max-duration 20 \
        --bgm bgm.mp3
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

PRIORITY_COLORS = {
    "progress": (34, 197, 94),
    "positive": (34, 197, 94),
    "p0": (255, 77, 79),
    "primary": (255, 77, 79),
    "p1": (250, 204, 21),
    "secondary": (250, 204, 21),
}

PRIORITY_DEFAULT_LABELS = {
    "progress": "进步 / 达标",
    "positive": "进步 / 达标",
    "p0": "P0 核心瓶颈",
    "primary": "P0 核心瓶颈",
    "p1": "P1 连带问题",
    "secondary": "P1 连带问题",
}

NAMED_COLORS = {
    "green": (34, 197, 94),
    "red": (255, 77, 79),
    "orange": (255, 138, 61),
    "yellow": (250, 204, 21),
    "cyan": (56, 189, 248),
    "white": (248, 250, 252),
}


def parse_color(val: Any, fallback: tuple[int, int, int] = (56, 189, 248)) -> tuple[int, int, int]:
    if isinstance(val, (list, tuple)) and len(val) >= 3:
        return (int(val[0]), int(val[1]), int(val[2]))
    if isinstance(val, str):
        s = val.strip().lower()
        if s in NAMED_COLORS:
            return NAMED_COLORS[s]
        if s.startswith("#") and len(s) == 7:
            return (int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16))
    return fallback


def find_cjk_font(preferred: str | None = None) -> str | None:
    candidates = []
    if preferred:
        candidates.append(preferred)
    candidates.extend(
        [
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/STHeiti Medium.ttc",
            "/System/Library/Fonts/Hiragino Sans GB.ttc",
            "C:/Windows/Fonts/msyhbd.ttc",
            "C:/Windows/Fonts/msyh.ttc",
            "C:/Windows/Fonts/simhei.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
    )
    for path in candidates:
        if path and Path(path).exists():
            return path
    return None


def load_font(font_path: str | None, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if font_path:
        try:
            return ImageFont.truetype(font_path, size)
        except Exception:
            pass
    return ImageFont.load_default()


def check_tools() -> tuple[str, str]:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        print("Error: ffmpeg and ffprobe must be installed and on PATH.", file=sys.stderr)
        sys.exit(1)
    return ffmpeg, ffprobe


def probe_video(ffprobe: str, video_path: Path) -> dict[str, Any]:
    cmd = [
        ffprobe,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(res.stdout)
    vstream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    astream = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    fmt = data.get("format", {})

    r_fps = vstream.get("r_frame_rate", "30/1")
    num, den = (r_fps.split("/") + ["1"])[:2]
    fps = float(num) / max(float(den), 1.0)
    if fps <= 0 or fps > 120:
        fps = 30.0

    transfer = (vstream.get("color_transfer") or "").lower()
    primaries = (vstream.get("color_primaries") or "").lower()
    pix_fmt = (vstream.get("pix_fmt") or "").lower()
    is_hdr = (
        transfer in {"arib-std-b67", "smpte2084"}
        or "2020" in primaries
        or "10le" in pix_fmt
    )

    return {
        "duration": float(fmt.get("duration", 0) or 0),
        "fps": fps,
        "width": int(vstream.get("width", 0) or 0),
        "height": int(vstream.get("height", 0) or 0),
        "is_hdr": is_hdr,
        "has_audio": astream is not None,
    }


def preprocess_video_to_sdr(
    ffmpeg: str,
    src_video: Path,
    dst_video: Path,
    is_hdr: bool,
    enhance: bool = True,
) -> None:
    enhance_chain = (
        "eq=brightness=0.025:contrast=1.05:saturation=1.06,"
        "unsharp=5:5:0.45:5:5:0.0"
        if enhance
        else ""
    )

    if is_hdr:
        hdr_zscale = (
            "zscale=t=linear:npl=100,format=gbrpf32le,"
            "zscale=p=bt709,tonemap=hable:desat=0,"
            "zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
        )
        vf = f"{hdr_zscale},{enhance_chain}" if enhance_chain else hdr_zscale
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(src_video), "-vf", vf,
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-pix_fmt", "yuv420p", "-an", str(dst_video),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0 and dst_video.exists():
            return
        print("Notice: zscale unavailable; falling back to standard BT.709 conversion.", file=sys.stderr)

    vf_parts = ["format=yuv420p"]
    if enhance_chain:
        vf_parts.insert(0, enhance_chain)
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src_video), "-vf", ",".join(vf_parts),
        "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        "-pix_fmt", "yuv420p", "-an", str(dst_video),
    ]
    subprocess.run(cmd, check=True)


def plan_clip_windows(
    total_src_dur: float,
    annotations: list[dict[str, Any]],
    outro_dur: float,
    max_output_dur: float | None,
    explicit_windows: list[list[float]] | None = None,
    full_video: bool = False,
) -> tuple[list[tuple[float, float]], list[float], float]:
    """Compute kept riding windows [(start, end), ...], adjusted freeze durations, and outro duration.

    When raw video > max_output_dur (default 20s) or full render exceeds max_output_dur,
    automatically trims around key annotated timestamps so total output stays <= max_output_dur.
    """
    freeze_durs = [float(a.get("duration", 2.8)) for a in annotations]

    if full_video or not max_output_dur or max_output_dur <= 0:
        if explicit_windows:
            wins = _merge_windows(explicit_windows, total_src_dur)
            return wins, freeze_durs, outro_dur
        return [(0.0, total_src_dur)], freeze_durs, outro_dur

    raw_total = total_src_dur + sum(freeze_durs) + outro_dur
    if not explicit_windows and total_src_dur <= max_output_dur and raw_total <= max_output_dur + 1.5:
        return [(0.0, total_src_dur)], freeze_durs, outro_dur

    # Budget freeze + outro so at least ~36% of max_output_dur remains for smooth riding footage
    adj_outro = min(outro_dur, 3.0) if outro_dur > 0 else 0.0
    max_non_play = max(4.0, max_output_dur * 0.64)
    if sum(freeze_durs) + adj_outro > max_non_play and (sum(freeze_durs) + adj_outro) > 0:
        avail_freeze = max(2.0, max_non_play - adj_outro)
        scale = avail_freeze / max(sum(freeze_durs), 0.1)
        freeze_durs = [max(2.0, round(d * scale, 2)) for d in freeze_durs]
        if sum(freeze_durs) + adj_outro > max_output_dur - 4.0 and adj_outro > 2.2:
            adj_outro = 2.2

    play_budget = max(4.0, max_output_dur - sum(freeze_durs) - adj_outro)

    if explicit_windows:
        wins = _merge_windows(explicit_windows, total_src_dur)
        return wins, freeze_durs, adj_outro

    if not annotations:
        return [(0.0, min(total_src_dur, play_budget))], freeze_durs, adj_outro

    per_ann_play = max(1.6, min(3.4, play_budget / len(annotations)))
    lead = per_ann_play * 0.62
    tail = per_ann_play * 0.38
    raw_wins = []
    for ann in annotations:
        ts = max(0.0, min(total_src_dur, float(ann.get("timestamp", 0.0))))
        s = max(0.0, ts - lead)
        e = min(total_src_dur, ts + tail)
        raw_wins.append([s, e])

    wins = _merge_windows(raw_wins, total_src_dur, merge_gap=0.75)

    # If merged play duration still exceeds play_budget, trim symmetrically around each window
    total_play = sum(e - s for s, e in wins)
    if total_play > play_budget and total_play > 0:
        ratio = play_budget / total_play
        trimmed: list[tuple[float, float]] = []
        for s, e in wins:
            # Keep every annotation inside this window safely covered
            ann_ts = [float(a["timestamp"]) for a in annotations if s <= float(a["timestamp"]) <= e]
            center = sum(ann_ts) / len(ann_ts) if ann_ts else (s + e) / 2.0
            half = max(0.8, ((e - s) * ratio) / 2.0)
            ns = max(0.0, min(min(ann_ts) - 0.35 if ann_ts else center, center - half))
            ne = min(total_src_dur, max(max(ann_ts) + 0.35 if ann_ts else center, center + half))
            trimmed.append((ns, ne))
        wins = _merge_windows([[a, b] for a, b in trimmed], total_src_dur, merge_gap=0.3)

    return wins, freeze_durs, adj_outro


def _merge_windows(
    raw_windows: list[list[float]],
    total_dur: float,
    merge_gap: float = 0.5,
) -> list[tuple[float, float]]:
    cleaned = sorted(
        (max(0.0, float(w[0])), min(total_dur, float(w[1])))
        for w in raw_windows
        if float(w[1]) > float(w[0])
    )
    if not cleaned:
        return [(0.0, total_dur)]
    merged: list[tuple[float, float]] = [cleaned[0]]
    for s, e in cleaned[1:]:
        ps, pe = merged[-1]
        if s <= pe + merge_gap:
            merged[-1] = (ps, max(pe, e))
        else:
            merged.append((s, e))
    return merged


def src_time_to_clip_ratio(src_t: float, clip_windows: list[tuple[float, float]]) -> float:
    total_kept = sum(e - s for s, e in clip_windows)
    if total_kept <= 0.01:
        return 0.0
    elapsed = 0.0
    for s, e in clip_windows:
        if src_t < s:
            break
        if src_t <= e:
            elapsed += src_t - s
            return max(0.0, min(1.0, elapsed / total_kept))
        elapsed += e - s
    return max(0.0, min(1.0, elapsed / total_kept))


def format_timecode(sec: float) -> str:
    sec = max(0.0, sec)
    mins = int(sec // 60)
    rem = sec - mins * 60
    return f"{mins:02d}:{rem:05.2f}"


def ease_in_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 4 * t * t * t if t < 0.5 else 1 - pow(-2 * t + 2, 3) / 2


def zoom_and_spotlight(
    frame_bgr: np.ndarray,
    focus_xy: tuple[float, float],
    zoom: float,
    spotlight_strength: float,
) -> tuple[np.ndarray, tuple[float, float, float, float]]:
    h, w = frame_bgr.shape[:2]
    zoom = max(1.0, zoom)
    crop_w = w / zoom
    crop_h = h / zoom

    cx = max(crop_w / 2.0, min(w - crop_w / 2.0, focus_xy[0]))
    cy = max(crop_h / 2.0, min(h - crop_h / 2.0, focus_xy[1]))
    x0 = cx - crop_w / 2.0
    y0 = cy - crop_h / 2.0

    x0_i = max(0, min(w - 2, int(round(x0))))
    y0_i = max(0, min(h - 2, int(round(y0))))
    x1_i = max(x0_i + 2, min(w, int(round(x0 + crop_w))))
    y1_i = max(y0_i + 2, min(h, int(round(y0 + crop_h))))

    cropped = frame_bgr[y0_i:y1_i, x0_i:x1_i]
    zoomed = cv2.resize(cropped, (w, h), interpolation=cv2.INTER_LINEAR)

    scale_x = w / float(x1_i - x0_i)
    scale_y = h / float(y1_i - y0_i)

    if spotlight_strength > 0.01:
        fx_z = (focus_xy[0] - x0_i) * scale_x
        fy_z = (focus_xy[1] - y0_i) * scale_y
        yy, xx = np.ogrid[:h, :w]
        radius = 0.36 * min(w, h)
        dist = np.sqrt((xx - fx_z) ** 2 + (yy - fy_z) ** 2)
        mask = np.clip((dist - radius * 0.55) / max(radius * 1.15, 1.0), 0.0, 1.0)
        dim = 1.0 - (spotlight_strength * 0.38) * mask
        zoomed = np.clip(zoomed.astype(np.float32) * dim[:, :, None], 0, 255).astype(np.uint8)

    return zoomed, (float(x0_i), float(y0_i), scale_x, scale_y)


def map_point(pt: tuple[float, float], transform: tuple[float, float, float, float]) -> tuple[float, float]:
    x0, y0, sx, sy = transform
    return ((pt[0] - x0) * sx, (pt[1] - y0) * sy)


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font: Any, max_width: int) -> list[str]:
    if not text:
        return []
    lines: list[str] = []
    for paragraph in text.split("\n"):
        buf = ""
        for ch in paragraph:
            test = buf + ch
            bbox = draw.textbbox((0, 0), test, font=font)
            if (bbox[2] - bbox[0]) <= max_width or not buf:
                buf = test
            else:
                lines.append(buf)
                buf = ch
        if buf:
            lines.append(buf)
    return lines


def draw_dashed_line(
    draw: ImageDraw.ImageDraw,
    p1: tuple[float, float],
    p2: tuple[float, float],
    color: tuple[int, int, int, int],
    width: int = 3,
    dash_len: int = 12,
    gap_len: int = 8,
) -> None:
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    length = math.hypot(dx, dy)
    if length < 1:
        return
    ux, uy = dx / length, dy / length
    dist = 0.0
    while dist < length:
        seg_end = min(length, dist + dash_len)
        s = (p1[0] + ux * dist, p1[1] + uy * dist)
        e = (p1[0] + ux * seg_end, p1[1] + uy * seg_end)
        draw.line([s, e], fill=color, width=width)
        dist += dash_len + gap_len


def draw_arrow(
    draw: ImageDraw.ImageDraw,
    p1: tuple[float, float],
    p2: tuple[float, float],
    color: tuple[int, int, int, int],
    width: int = 4,
    head_len: float = 16.0,
) -> None:
    draw.line([p1, p2], fill=color, width=width)
    angle = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
    left = (
        p2[0] - head_len * math.cos(angle - math.pi / 6),
        p2[1] - head_len * math.sin(angle - math.pi / 6),
    )
    right = (
        p2[0] - head_len * math.cos(angle + math.pi / 6),
        p2[1] - head_len * math.sin(angle + math.pi / 6),
    )
    draw.polygon([p2, left, right], fill=color)


def draw_hud(
    overlay: Image.Image,
    title: str,
    src_time: float,
    total_src_duration: float,
    clip_windows: list[tuple[float, float]],
    annotations: list[dict[str, Any]],
    font_path: str | None,
) -> None:
    w, h = overlay.size
    draw = ImageDraw.Draw(overlay)
    is_vertical = h > w

    pad_x = int(w * 0.045)
    top_y = int(h * (0.048 if is_vertical else 0.032))
    hud_h = int(max(66, h * (0.072 if is_vertical else 0.095)))
    hud_w = w - pad_x * 2

    draw.rounded_rectangle(
        [pad_x, top_y, pad_x + hud_w, top_y + hud_h],
        radius=14,
        fill=(12, 16, 26, 198),
        outline=(255, 255, 255, 48),
        width=1,
    )

    title_size = max(16, int(hud_h * 0.27))
    tc_size = max(15, int(hud_h * 0.25))
    f_title = load_font(font_path, title_size)
    f_tc = load_font(font_path, tc_size)

    inner_x = pad_x + 16
    inner_r = pad_x + hud_w - 16
    row1_y = top_y + int(hud_h * 0.14)

    draw.text((inner_x, row1_y), title, fill=(248, 250, 252, 255), font=f_title)

    tc_str = f"{format_timecode(src_time)} / {format_timecode(total_src_duration)}"
    tc_box = draw.textbbox((0, 0), tc_str, font=f_tc)
    tc_w = tc_box[2] - tc_box[0]
    draw.text((inner_r - tc_w, row1_y + 1), tc_str, fill=(56, 189, 248, 255), font=f_tc)

    bar_y = top_y + int(hud_h * 0.68)
    bar_h = max(6, int(hud_h * 0.09))
    bar_w = inner_r - inner_x
    draw.rounded_rectangle(
        [inner_x, bar_y, inner_r, bar_y + bar_h],
        radius=bar_h // 2,
        fill=(255, 255, 255, 55),
    )

    progress = src_time_to_clip_ratio(src_time, clip_windows)
    fill_w = max(bar_h, int(bar_w * progress))
    draw.rounded_rectangle(
        [inner_x, bar_y, inner_x + fill_w, bar_y + bar_h],
        radius=bar_h // 2,
        fill=(56, 189, 248, 235),
    )

    dot_r = max(5, int(bar_h * 0.95))
    for ann in annotations:
        ts = float(ann.get("timestamp", 0.0))
        ratio = src_time_to_clip_ratio(ts, clip_windows)
        dx = inner_x + int(bar_w * ratio)
        dy = bar_y + bar_h // 2
        prio = str(ann.get("priority", "p0")).lower()
        rgb = PRIORITY_COLORS.get(prio, (255, 77, 79))
        draw.ellipse(
            [dx - dot_r - 1, dy - dot_r - 1, dx + dot_r + 1, dy + dot_r + 1],
            fill=(12, 16, 26, 255),
        )
        draw.ellipse([dx - dot_r, dy - dot_r, dx + dot_r, dy + dot_r], fill=(*rgb, 255))


def draw_freeze_annotation(
    overlay: Image.Image,
    ann: dict[str, Any],
    transform: tuple[float, float, float, float],
    local_t: float,
    freeze_dur: float,
    font_path: str | None,
) -> None:
    """Draw pulsing reticle, biomechanical vectors, connector polyline, and full coaching card."""
    w, h = overlay.size
    draw = ImageDraw.Draw(overlay)
    is_vertical = h > w

    prio = str(ann.get("priority", "p0")).lower()
    rgb = PRIORITY_COLORS.get(prio, (255, 77, 79))
    badge_text = ann.get("badge") or PRIORITY_DEFAULT_LABELS.get(prio, "技术标注")

    anchor_raw = ann.get("anchor", [w / 2, h / 2])
    ax, ay = map_point((float(anchor_raw[0]), float(anchor_raw[1])), transform)

    alpha_k = min(1.0, local_t / 0.22) * min(1.0, max(0.0, (freeze_dur - local_t) / 0.22))
    if alpha_k <= 0.02:
        return

    # 1. Biomechanical vector overlays
    vec_font = load_font(font_path, max(14, int(min(w, h) * 0.022)))
    for vec in ann.get("vectors", []):
        vtype = str(vec.get("type", "line")).lower()
        pts_raw = vec.get("points", [])
        if len(pts_raw) < 2:
            continue
        pts = [map_point((float(p[0]), float(p[1])), transform) for p in pts_raw]
        vcol = parse_color(vec.get("color"), fallback=rgb)
        vrgba = (*vcol, int(235 * alpha_k))
        vwidth = int(vec.get("width", 4))

        if vtype == "dashed_line":
            for i in range(len(pts) - 1):
                draw_dashed_line(draw, pts[i], pts[i + 1], vrgba, width=vwidth)
        elif vtype == "arrow":
            for i in range(len(pts) - 1):
                draw_arrow(draw, pts[i], pts[i + 1], vrgba, width=vwidth, head_len=16)
        else:
            draw.line(pts, fill=vrgba, width=vwidth, joint="curve")
            for p in pts:
                draw.ellipse([p[0] - 4, p[1] - 4, p[0] + 4, p[1] + 4], fill=vrgba)

        vlabel = vec.get("label")
        if vlabel:
            mid = pts[len(pts) // 2]
            lb = draw.textbbox((0, 0), vlabel, font=vec_font)
            lw, lh = lb[2] - lb[0], lb[3] - lb[1]
            lx, ly = mid[0] + 8, mid[1] - lh - 8
            draw.rounded_rectangle(
                [lx - 6, ly - 4, lx + lw + 6, ly + lh + 4],
                radius=6,
                fill=(12, 16, 26, int(200 * alpha_k)),
            )
            draw.text((lx, ly), vlabel, fill=(*vcol, int(255 * alpha_k)), font=vec_font)

    # 2. Pulsing target reticle
    pulse = 0.5 + 0.5 * math.sin(local_t * 6.5)
    outer_r = int(14 + pulse * 10)
    draw.ellipse(
        [ax - outer_r, ay - outer_r, ax + outer_r, ay + outer_r],
        outline=(*rgb, int((200 - pulse * 90) * alpha_k)),
        width=3,
    )
    draw.ellipse(
        [ax - 9, ay - 9, ax + 9, ay + 9],
        fill=(12, 16, 26, int(230 * alpha_k)),
        outline=(*rgb, int(255 * alpha_k)),
        width=3,
    )
    draw.ellipse([ax - 4, ay - 4, ax + 4, ay + 4], fill=(*rgb, int(255 * alpha_k)))

    # 3. High-contrast coaching card (Diagnosis + Fix + Drill + Acceptance + Cue)
    card_w = int(w * (0.84 if is_vertical else 0.45))
    margin_x = int(w * 0.045)
    safe_top = int(h * (0.14 if is_vertical else 0.155))
    safe_bottom = int(h * (0.80 if is_vertical else 0.92))

    has_rich_fields = any(str(ann.get(k, "")).strip() for k in ("fix", "drill", "acceptance"))
    base_scale = 0.90 if has_rich_fields else 1.0

    f_badge = load_font(font_path, max(13, int(min(w, h) * 0.022 * base_scale)))
    f_title = load_font(font_path, max(16, int(min(w, h) * 0.028 * base_scale)))
    f_body = load_font(font_path, max(13, int(min(w, h) * 0.023 * base_scale)))
    f_cue = load_font(font_path, max(13, int(min(w, h) * 0.023 * base_scale)))

    inner_w = card_w - 36
    title_lines = wrap_text(draw, str(ann.get("title", "")), f_title, inner_w)

    detail_blocks: list[tuple[str, list[str], tuple[int, int, int]]] = []
    diag_txt = str(ann.get("diagnosis", "")).strip()
    if diag_txt:
        detail_blocks.append(("诊断", wrap_text(draw, f"诊断：{diag_txt}", f_body, inner_w), (203, 213, 225)))
    fix_txt = str(ann.get("fix", "")).strip()
    if fix_txt:
        detail_blocks.append(("改进", wrap_text(draw, f"改进：{fix_txt}", f_body, inner_w), (125, 211, 252)))
    drill_txt = str(ann.get("drill", "")).strip()
    if drill_txt:
        detail_blocks.append(("练习", wrap_text(draw, f"练习：{drill_txt}", f_body, inner_w), (226, 232, 240)))
    acc_txt = str(ann.get("acceptance", "")).strip()
    if acc_txt:
        detail_blocks.append(("验收", wrap_text(draw, f"验收：{acc_txt}", f_body, inner_w), (134, 239, 172)))

    cue_raw = str(ann.get("cue", "")).strip()
    cue_lines = wrap_text(draw, f"口令：{cue_raw}", f_cue, inner_w - 16) if cue_raw else []

    line_h_t = int(max(21, min(w, h) * 0.035 * base_scale))
    line_h_b = int(max(18, min(w, h) * 0.030 * base_scale))
    details_h = sum(len(lines) * line_h_b + 4 for _, lines, _ in detail_blocks)

    card_h = (
        14
        + 28
        + len(title_lines) * line_h_t
        + 6
        + details_h
        + (12 + len(cue_lines) * line_h_b + 10 if cue_lines else 0)
        + 14
    )

    pref_pos = str(ann.get("card_position", "auto")).lower()
    if is_vertical:
        cx0 = margin_x
        if pref_pos == "top" or (pref_pos == "auto" and ay > h * 0.50):
            cy0 = safe_top
        else:
            cy0 = max(safe_top, safe_bottom - card_h)
    else:
        if pref_pos == "left" or (pref_pos == "auto" and ax > w * 0.50):
            cx0 = margin_x
        else:
            cx0 = w - margin_x - card_w
        cy0 = max(safe_top, min(safe_bottom - card_h, int(ay - card_h / 2)))

    cx1, cy1 = cx0 + card_w, cy0 + card_h

    if ay < cy0:
        target_pt = (max(cx0 + 24, min(cx1 - 24, ax)), cy0)
        elbow_pt = (ax, (ay + cy0) / 2.0)
    elif ay > cy1:
        target_pt = (max(cx0 + 24, min(cx1 - 24, ax)), cy1)
        elbow_pt = (ax, (ay + cy1) / 2.0)
    elif ax < cx0:
        target_pt = (cx0, max(cy0 + 24, min(cy1 - 24, ay)))
        elbow_pt = ((ax + cx0) / 2.0, ay)
    else:
        target_pt = (cx1, max(cy0 + 24, min(cy1 - 24, ay)))
        elbow_pt = ((ax + cx1) / 2.0, ay)

    draw.line([(ax, ay), elbow_pt, target_pt], fill=(*rgb, int(230 * alpha_k)), width=3)
    draw.ellipse([target_pt[0] - 4, target_pt[1] - 4, target_pt[0] + 4, target_pt[1] + 4], fill=(*rgb, int(255 * alpha_k)))

    draw.rounded_rectangle(
        [cx0, cy0, cx1, cy1],
        radius=14,
        fill=(14, 18, 28, int(232 * alpha_k)),
        outline=(*rgb, int(190 * alpha_k)),
        width=2,
    )
    draw.rounded_rectangle([cx0, cy0, cx0 + 7, cy1], radius=4, fill=(*rgb, int(255 * alpha_k)))

    tx = cx0 + 18
    ty = cy0 + 12

    bb = draw.textbbox((0, 0), badge_text, font=f_badge)
    bw, bh = bb[2] - bb[0], bb[3] - bb[1]
    draw.rounded_rectangle([tx, ty, tx + bw + 16, ty + bh + 8], radius=7, fill=(*rgb, int(245 * alpha_k)))
    badge_fg = (12, 16, 26, int(255 * alpha_k)) if prio in {"p1", "secondary", "progress", "positive"} else (255, 255, 255, int(255 * alpha_k))
    draw.text((tx + 8, ty + 3), badge_text, fill=badge_fg, font=f_badge)

    ts_label = f"@ {format_timecode(float(ann.get('timestamp', 0.0)))}"
    draw.text((tx + bw + 24, ty + 3), ts_label, fill=(148, 163, 184, int(255 * alpha_k)), font=f_badge)

    ty += bh + 15
    for line in title_lines:
        draw.text((tx, ty), line, fill=(248, 250, 252, int(255 * alpha_k)), font=f_title)
        ty += line_h_t

    ty += 4
    for _, lines, col in detail_blocks:
        for line in lines:
            draw.text((tx, ty), line, fill=(*col, int(255 * alpha_k)), font=f_body)
            ty += line_h_b
        ty += 4

    if cue_lines:
        ty += 4
        cue_box_h = len(cue_lines) * line_h_b + 10
        draw.rounded_rectangle(
            [tx, ty, cx1 - 14, ty + cue_box_h],
            radius=8,
            fill=(rgb[0], rgb[1], rgb[2], int(40 * alpha_k)),
            outline=(*rgb, int(130 * alpha_k)),
            width=1,
        )
        cty = ty + 5
        for line in cue_lines:
            draw.text((tx + 8, cty), line, fill=(255, 255, 255, int(255 * alpha_k)), font=f_cue)
            cty += line_h_b


def render_outro_frame(
    base_bgr: np.ndarray,
    outro_cfg: dict[str, Any],
    alpha_k: float,
    font_path: str | None,
) -> np.ndarray:
    h, w = base_bgr.shape[:2]
    is_vertical = h > w

    pil_bg = Image.fromarray(cv2.cvtColor(base_bgr, cv2.COLOR_BGR2RGB)).filter(
        ImageFilter.GaussianBlur(radius=10)
    )
    overlay = Image.new("RGBA", (w, h), (10, 14, 24, int(165 * alpha_k)))
    draw = ImageDraw.Draw(overlay)

    card_w = int(w * (0.86 if is_vertical else 0.68))
    cx0 = (w - card_w) // 2
    title_text = str(outro_cfg.get("title", "下一趟上雪聚焦清单"))
    subtitle_text = str(outro_cfg.get("subtitle", "一次只攻克一个核心问题，按降阶顺序练习并逐项验收"))
    items = outro_cfg.get("items", [])[:3]

    f_title = load_font(font_path, max(24, int(min(w, h) * 0.040)))
    f_sub = load_font(font_path, max(15, int(min(w, h) * 0.024)))
    f_num = load_font(font_path, max(19, int(min(w, h) * 0.030)))
    f_item_t = load_font(font_path, max(17, int(min(w, h) * 0.027)))
    f_item_d = load_font(font_path, max(14, int(min(w, h) * 0.023)))

    inner_w = card_w - 80
    item_blocks = []
    total_items_h = 0
    for idx, item in enumerate(items, start=1):
        if isinstance(item, str):
            it_title, it_detail = item, ""
        else:
            it_title = str(item.get("title", ""))
            it_detail = str(item.get("detail", ""))
        t_lines = wrap_text(draw, it_title, f_item_t, inner_w - 52)
        d_lines = wrap_text(draw, it_detail, f_item_d, inner_w - 52) if it_detail else []
        lh_t = int(max(22, min(w, h) * 0.036))
        lh_d = int(max(19, min(w, h) * 0.030))
        bh = max(54, 18 + len(t_lines) * lh_t + len(d_lines) * lh_d + (6 if d_lines else 0))
        item_blocks.append((idx, t_lines, d_lines, lh_t, lh_d, bh))
        total_items_h += bh + 14

    card_h = 110 + total_items_h + 22
    cy0 = max(int(h * 0.10), (h - card_h) // 2)
    cx1, cy1 = cx0 + card_w, cy0 + card_h

    draw.rounded_rectangle(
        [cx0, cy0, cx1, cy1],
        radius=20,
        fill=(15, 21, 34, int(238 * alpha_k)),
        outline=(56, 189, 248, int(190 * alpha_k)),
        width=2,
    )

    ty = cy0 + 26
    draw.text((cx0 + 30, ty), title_text, fill=(248, 250, 252, int(255 * alpha_k)), font=f_title)
    ty += int(max(34, min(w, h) * 0.052))
    draw.text((cx0 + 30, ty), subtitle_text, fill=(148, 163, 184, int(255 * alpha_k)), font=f_sub)
    ty += int(max(28, min(w, h) * 0.042))

    badge_colors = [(255, 77, 79), (56, 189, 248), (34, 197, 94)]
    for idx, t_lines, d_lines, lh_t, lh_d, bh in item_blocks:
        col = badge_colors[(idx - 1) % len(badge_colors)]
        bx0, bx1 = cx0 + 26, cx1 - 26
        draw.rounded_rectangle(
            [bx0, ty, bx1, ty + bh],
            radius=12,
            fill=(26, 34, 52, int(230 * alpha_k)),
            outline=(*col, int(140 * alpha_k)),
            width=1,
        )
        cr = 17
        ccx, ccy = bx0 + 28, ty + bh // 2
        draw.ellipse([ccx - cr, ccy - cr, ccx + cr, ccy + cr], fill=(*col, int(245 * alpha_k)))
        nb = draw.textbbox((0, 0), str(idx), font=f_num)
        draw.text(
            (ccx - (nb[2] - nb[0]) / 2, ccy - (nb[3] - nb[1]) / 2 - 2),
            str(idx),
            fill=(12, 16, 26, int(255 * alpha_k)),
            font=f_num,
        )
        ity = ty + 9
        itx = bx0 + 58
        for line in t_lines:
            draw.text((itx, ity), line, fill=(248, 250, 252, int(255 * alpha_k)), font=f_item_t)
            ity += lh_t
        if d_lines:
            ity += 4
            for line in d_lines:
                draw.text((itx, ity), line, fill=(203, 213, 225, int(255 * alpha_k)), font=f_item_d)
                ity += lh_d
        ty += bh + 14

    composed = Image.alpha_composite(pil_bg.convert("RGBA"), overlay).convert("RGB")
    return cv2.cvtColor(np.array(composed), cv2.COLOR_RGB2BGR)


def generate_lock_ping(sr: int = 48000, duration: float = 0.16) -> np.ndarray:
    n = int(sr * duration)
    t = np.linspace(0.0, duration, n, endpoint=False)
    env = np.exp(-t * 28.0) * np.minimum(1.0, t / 0.004)
    sig = 0.55 * np.sin(2.0 * np.pi * 1180.0 * t) + 0.30 * np.sin(2.0 * np.pi * 1770.0 * t)
    mono = (sig * env * 0.38).astype(np.float32)
    return np.stack([mono, mono], axis=1)


def read_wav_stereo_f32(wav_path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        raw = wf.readframes(wf.getnframes())
    if sw != 2:
        raise ValueError(f"Expected 16-bit PCM WAV, got {sw * 8}-bit")
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch == 1:
        arr = np.stack([arr, arr], axis=1)
    else:
        arr = arr.reshape(-1, ch)[:, :2]
    return arr, sr


def write_wav_stereo_f32(wav_path: Path, audio: np.ndarray, sr: int = 48000) -> None:
    clipped = np.clip(audio, -0.98, 0.98)
    pcm = (clipped * 32767.0).astype(np.int16)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def build_synchronized_audio(
    ffmpeg: str,
    src_video: Path,
    has_audio: bool,
    segments: list[dict[str, Any]],
    total_out_sec: float,
    bgm_path: Path | None,
    bgm_volume: float,
    out_wav: Path,
    tmp_dir: Path,
    sr: int = 48000,
) -> None:
    total_samples = int(math.ceil(total_out_sec * sr))
    mix = np.zeros((total_samples, 2), dtype=np.float32)

    src_audio = None
    if has_audio:
        filtered_wav = tmp_dir / "src_filtered.wav"
        af = "highpass=f=220,equalizer=f=2800:width_type=o:width=1.5:g=4,volume=1.1"
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(src_video), "-vn", "-af", af,
            "-ar", str(sr), "-ac", "2", "-c:a", "pcm_s16le", str(filtered_wav),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0 and filtered_wav.exists():
            src_audio, _ = read_wav_stereo_f32(filtered_wav)

    ping = generate_lock_ping(sr=sr)
    ping_len = len(ping)

    for seg in segments:
        out_s = int(round(seg["out_start"] * sr))
        out_e = min(total_samples, int(round(seg["out_end"] * sr)))
        if out_e <= out_s:
            continue

        if seg["type"] == "play" and src_audio is not None:
            src_s = int(round(seg["src_start"] * sr))
            length = min(out_e - out_s, len(src_audio) - src_s)
            if length > 0 and src_s >= 0:
                chunk = src_audio[src_s : src_s + length].copy()
                fade = min(int(0.02 * sr), length // 2)
                if fade > 0:
                    ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)[:, None]
                    chunk[:fade] *= ramp
                    chunk[-fade:] *= ramp[::-1]
                mix[out_s : out_s + length] += chunk
        elif seg["type"] in {"freeze", "outro"}:
            p_end = min(total_samples, out_s + ping_len)
            mix[out_s:p_end] += ping[: p_end - out_s]

    if bgm_path and bgm_path.exists():
        bgm_wav = tmp_dir / "bgm.wav"
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-stream_loop", "-1", "-i", str(bgm_path),
            "-t", f"{total_out_sec:.3f}",
            "-ar", str(sr), "-ac", "2", "-c:a", "pcm_s16le", str(bgm_wav),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0 and bgm_wav.exists():
            bgm_arr, _ = read_wav_stereo_f32(bgm_wav)
            n = min(total_samples, len(bgm_arr))
            bgm_slice = bgm_arr[:n] * float(bgm_volume)
            fi = min(int(1.0 * sr), n // 3)
            fo = min(int(1.5 * sr), n // 3)
            if fi > 0:
                bgm_slice[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
            if fo > 0:
                bgm_slice[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]
            mix[:n] += bgm_slice

    write_wav_stereo_f32(out_wav, mix, sr=sr)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Render annotated frame-by-frame snowboarding technical breakdown video."
    )
    parser.add_argument("video", type=Path, help="Path to original riding video.")
    parser.add_argument("--config", type=Path, required=True, help="Path to JSON annotation config.")
    parser.add_argument("--out", type=Path, required=True, help="Output MP4 path.")
    parser.add_argument("--bgm", type=Path, default=None, help="Optional background music audio path.")
    parser.add_argument("--bgm-volume", type=float, default=0.22, help="BGM mix volume (default: 0.22).")
    parser.add_argument(
        "--max-duration",
        type=float,
        default=None,
        help="Target max output duration in seconds (default: config max_output_duration_sec or 20.0).",
    )
    parser.add_argument(
        "--full-video",
        action="store_true",
        help="Disable smart highlight clipping and render the full source video length.",
    )
    parser.add_argument("--font", type=str, default=None, help="Optional path to CJK font.")
    parser.add_argument("--no-enhance", action="store_true", help="Disable brightness/contrast/sharpen lift.")
    args = parser.parse_args()

    if not args.video.exists():
        print(f"Error: video not found: {args.video}", file=sys.stderr)
        sys.exit(1)
    if not args.config.exists():
        print(f"Error: config JSON not found: {args.config}", file=sys.stderr)
        sys.exit(1)

    ffmpeg, ffprobe = check_tools()
    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    font_path = find_cjk_font(args.font)
    meta = probe_video(ffprobe, args.video)

    annotations = sorted(cfg.get("annotations", []), key=lambda a: float(a.get("timestamp", 0.0)))
    title = str(cfg.get("title", "单板滑雪逐帧技术拆解"))
    outro_cfg = cfg.get("outro")
    outro_raw_dur = float(outro_cfg.get("duration", 3.2)) if (outro_cfg and outro_cfg.get("items")) else 0.0
    max_dur = args.max_duration if args.max_duration is not None else float(cfg.get("max_output_duration_sec", 20.0))

    with tempfile.TemporaryDirectory(prefix="sb_render_") as tmp:
        tmp_dir = Path(tmp)
        sdr_video = tmp_dir / "preprocessed.mp4"
        preprocess_video_to_sdr(
            ffmpeg=ffmpeg,
            src_video=args.video,
            dst_video=sdr_video,
            is_hdr=meta["is_hdr"],
            enhance=not args.no_enhance,
        )

        cap = cv2.VideoCapture(str(sdr_video))
        if not cap.isOpened():
            print("Error: failed to open preprocessed video.", file=sys.stderr)
            sys.exit(1)

        fps = cap.get(cv2.CAP_PROP_FPS) or meta["fps"] or 30.0
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total_src_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        total_src_dur = total_src_frames / max(fps, 1.0)

        clip_windows, freeze_durs, adj_outro_dur = plan_clip_windows(
            total_src_dur=total_src_dur,
            annotations=annotations,
            outro_dur=outro_raw_dur,
            max_output_dur=max_dur,
            explicit_windows=cfg.get("clip_windows"),
            full_video=args.full_video,
        )

        # Map each annotation to its nearest frame inside the kept windows
        ann_by_frame: dict[int, list[tuple[dict[str, Any], float]]] = {}
        for ann, fdur in zip(annotations, freeze_durs):
            ts = max(0.0, min(total_src_dur - 0.05, float(ann.get("timestamp", 0.0))))
            fidx = max(0, min(total_src_frames - 1, int(round(ts * fps))))
            ann_by_frame.setdefault(fidx, []).append((ann, fdur))

        raw_video = tmp_dir / "rendered_silent.mp4"
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(raw_video), fourcc, fps, (w, h))

        segments: list[dict[str, Any]] = []
        out_frame_count = 0
        last_frame_bgr: np.ndarray | None = None
        dip_frames = max(1, int(round(0.18 * fps)))

        for w_idx, (ws, we) in enumerate(clip_windows):
            start_f = max(0, min(total_src_frames - 1, int(round(ws * fps))))
            end_f = max(start_f, min(total_src_frames - 1, int(round(we * fps))))
            cap.set(cv2.CAP_PROP_POS_FRAMES, start_f)

            play_seg_out_start = out_frame_count / fps
            play_seg_src_start = start_f / fps

            for fidx in range(start_f, end_f + 1):
                ok, frame_bgr = cap.read()
                if not ok:
                    break
                last_frame_bgr = frame_bgr
                src_t = fidx / fps

                # Subtle dip-to-dark transition between non-contiguous highlight windows
                disp_bgr = frame_bgr
                if len(clip_windows) > 1:
                    rel_in = fidx - start_f
                    rel_out = end_f - fidx
                    fade_k = 1.0
                    if w_idx > 0 and rel_in < dip_frames:
                        fade_k = min(fade_k, (rel_in + 1) / float(dip_frames))
                    if w_idx < len(clip_windows) - 1 and rel_out < dip_frames:
                        fade_k = min(fade_k, (rel_out + 1) / float(dip_frames))
                    if fade_k < 0.99:
                        disp_bgr = np.clip(frame_bgr.astype(np.float32) * fade_k, 0, 255).astype(np.uint8)

                hud_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                draw_hud(hud_layer, title, src_t, total_src_dur, clip_windows, annotations, font_path)
                base_rgba = Image.fromarray(cv2.cvtColor(disp_bgr, cv2.COLOR_BGR2RGB)).convert("RGBA")
                out_rgb = Image.alpha_composite(base_rgba, hud_layer).convert("RGB")
                writer.write(cv2.cvtColor(np.array(out_rgb), cv2.COLOR_RGB2BGR))
                out_frame_count += 1

                if fidx in ann_by_frame:
                    cur_out_t = out_frame_count / fps
                    segments.append(
                        {
                            "type": "play",
                            "out_start": play_seg_out_start,
                            "out_end": cur_out_t,
                            "src_start": play_seg_src_start,
                            "src_end": src_t,
                        }
                    )
                    for ann, freeze_dur in ann_by_frame[fidx]:
                        freeze_frames = max(1, int(round(freeze_dur * fps)))
                        target_zoom = float(ann.get("zoom", 1.35))
                        anchor = ann.get("anchor", [w / 2.0, h / 2.0])
                        focus_xy = (float(anchor[0]), float(anchor[1]))

                        f_out_start = out_frame_count / fps
                        for k in range(freeze_frames):
                            local_t = k / fps
                            ramp_t = min(0.42, freeze_dur * 0.22)
                            if local_t < ramp_t:
                                z_prog = ease_in_out_cubic(local_t / ramp_t)
                            elif local_t > freeze_dur - ramp_t:
                                z_prog = ease_in_out_cubic((freeze_dur - local_t) / ramp_t)
                            else:
                                z_prog = 1.0
                            cur_zoom = 1.0 + (target_zoom - 1.0) * z_prog
                            zoomed_bgr, transform = zoom_and_spotlight(
                                frame_bgr, focus_xy, cur_zoom, spotlight_strength=z_prog
                            )
                            overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                            draw_hud(overlay, title, src_t, total_src_dur, clip_windows, annotations, font_path)
                            draw_freeze_annotation(overlay, ann, transform, local_t, freeze_dur, font_path)
                            z_rgba = Image.fromarray(cv2.cvtColor(zoomed_bgr, cv2.COLOR_BGR2RGB)).convert("RGBA")
                            comp = Image.alpha_composite(z_rgba, overlay).convert("RGB")
                            writer.write(cv2.cvtColor(np.array(comp), cv2.COLOR_RGB2BGR))
                            out_frame_count += 1
                        segments.append({"type": "freeze", "out_start": f_out_start, "out_end": out_frame_count / fps})

                    play_seg_out_start = out_frame_count / fps
                    play_seg_src_start = src_t

            cur_out_t = out_frame_count / fps
            if cur_out_t > play_seg_out_start:
                segments.append(
                    {
                        "type": "play",
                        "out_start": play_seg_out_start,
                        "out_end": cur_out_t,
                        "src_start": play_seg_src_start,
                        "src_end": end_f / fps,
                    }
                )

        cap.release()

        if outro_cfg and last_frame_bgr is not None and adj_outro_dur > 0:
            outro_frames = max(1, int(round(adj_outro_dur * fps)))
            o_start = out_frame_count / fps
            for k in range(outro_frames):
                local_t = k / fps
                alpha_k = min(1.0, local_t / 0.30) * min(1.0, max(0.0, (adj_outro_dur - local_t) / 0.30))
                outro_bgr = render_outro_frame(last_frame_bgr, outro_cfg, alpha_k, font_path)
                writer.write(outro_bgr)
                out_frame_count += 1
            segments.append({"type": "outro", "out_start": o_start, "out_end": out_frame_count / fps})

        writer.release()
        total_out_sec = out_frame_count / fps

        mixed_wav = tmp_dir / "mixed_audio.wav"
        build_synchronized_audio(
            ffmpeg=ffmpeg,
            src_video=args.video,
            has_audio=meta["has_audio"],
            segments=segments,
            total_out_sec=total_out_sec,
            bgm_path=args.bgm,
            bgm_volume=args.bgm_volume,
            out_wav=mixed_wav,
            tmp_dir=tmp_dir,
        )

        args.out.parent.mkdir(parents=True, exist_ok=True)
        mux_cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(raw_video), "-i", str(mixed_wav),
            "-c:v", "libx264", "-preset", "medium", "-crf", "19",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", "-shortest", str(args.out),
        ]
        subprocess.run(mux_cmd, check=True)

    print(
        json.dumps(
            {
                "status": "ok",
                "output": str(args.out.resolve()),
                "resolution": f"{w}x{h}",
                "fps": round(fps, 2),
                "source_duration_sec": round(total_src_dur, 2),
                "clip_windows_sec": [[round(s, 2), round(e, 2)] for s, e in clip_windows],
                "output_duration_sec": round(total_out_sec, 2),
                "annotations_rendered": len(annotations),
                "hdr_tonemapped": meta["is_hdr"],
            },
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
