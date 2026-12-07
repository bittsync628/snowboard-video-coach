#!/usr/bin/env python3
"""Extract sequential keyframes, contact sheets, and 100px coordinate-grid frames.

Designed for biomechanical snowboarding video analysis:
- Extracts frames by fixed FPS (--fps) or exact timestamps (--timestamps).
- Optionally overlays a crisp 100px pixel coordinate grid (--grid) so an AI agent
  can visually read exact (x, y) body-part coordinates (helmet, spine, hips,
  knees, arms, board edges) without guessing.
- Generates a labeled contact sheet (--contact-sheet) and manifest.json.

Dependencies: ffmpeg/ffprobe on PATH. Pillow (PIL) or OpenCV (cv2) for --grid.

Examples:
    python3 scripts/extract_keyframes.py riding.mp4 --out ./frames --fps 4 --contact-sheet
    python3 scripts/extract_keyframes.py riding.mp4 --out ./grid_frames --timestamps 2.4,6.1,10.5 --grid
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path


def check_ffmpeg() -> tuple[str, str | None]:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg:
        print(
            "Error: ffmpeg is not installed or not on PATH. "
            "Install ffmpeg (e.g., brew install ffmpeg / apt-get install ffmpeg).",
            file=sys.stderr,
        )
        sys.exit(1)
    return ffmpeg, ffprobe


def probe_video(ffprobe: str | None, video_path: Path) -> dict:
    if not ffprobe:
        return {}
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
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        return {}
    try:
        data = json.loads(res.stdout)
    except json.JSONDecodeError:
        return {}

    video_stream = next(
        (s for s in data.get("streams", []) if s.get("codec_type") == "video"),
        {},
    )
    fmt = data.get("format", {})
    return {
        "duration_sec": float(fmt.get("duration", 0) or 0),
        "width": video_stream.get("width"),
        "height": video_stream.get("height"),
        "r_frame_rate": video_stream.get("r_frame_rate"),
        "color_transfer": video_stream.get("color_transfer"),
        "color_primaries": video_stream.get("color_primaries"),
    }


def extract_by_fps(
    ffmpeg: str,
    video_path: Path,
    out_dir: Path,
    fps: float,
    start: float | None,
    duration: float | None,
    max_width: int,
) -> list[tuple[float, Path]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("frame_*.jpg"):
        old.unlink()

    vf_filters = [f"fps={fps}"]
    if max_width > 0:
        vf_filters.append(f"scale='min({max_width},iw)':-2")

    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    if start is not None and start > 0:
        cmd.extend(["-ss", str(start)])
    cmd.extend(["-i", str(video_path)])
    if duration is not None and duration > 0:
        cmd.extend(["-t", str(duration)])

    cmd.extend(
        [
            "-vf",
            ",".join(vf_filters),
            "-q:v",
            "2",
            str(out_dir / "frame_%04d.jpg"),
        ]
    )

    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"Error extracting frames: {res.stderr}", file=sys.stderr)
        sys.exit(res.returncode)

    start_offset = start or 0.0
    frames = sorted(out_dir.glob("frame_*.jpg"))
    return [(round(start_offset + idx / fps, 2), f) for idx, f in enumerate(frames)]


def extract_by_timestamps(
    ffmpeg: str,
    video_path: Path,
    out_dir: Path,
    timestamps: list[float],
    max_width: int,
) -> list[tuple[float, Path]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[tuple[float, Path]] = []
    for idx, ts in enumerate(timestamps, start=1):
        out_file = out_dir / f"ts_{idx:03d}_{ts:06.2f}s.jpg"
        cmd = [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{ts:.3f}",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
        ]
        if max_width > 0:
            cmd.extend(["-vf", f"scale='min({max_width},iw)':-2"])
        cmd.extend(["-q:v", "2", str(out_file)])
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not out_file.exists():
            print(f"Warning: failed to extract frame at {ts}s: {res.stderr}", file=sys.stderr)
            continue
        results.append((round(ts, 2), out_file))
    return results


def draw_coordinate_grid(image_path: Path, grid_out_path: Path, step: int = 100) -> tuple[int, int]:
    """Overlay a crisp pixel coordinate grid (default 100px) onto an image."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        import cv2

        img = cv2.imread(str(image_path))
        if img is None:
            raise RuntimeError(f"Could not read image: {image_path}")
        h, w = img.shape[:2]
        overlay = img.copy()
        for x in range(0, w, step):
            color = (0, 255, 255) if (x % (step * 2) == 0) else (200, 200, 200)
            cv2.line(overlay, (x, 0), (x, h), color, 1)
        for y in range(0, h, step):
            color = (0, 255, 255) if (y % (step * 2) == 0) else (200, 200, 200)
            cv2.line(overlay, (0, y), (w, y), color, 1)
        blended = cv2.addWeighted(overlay, 0.55, img, 0.45, 0)
        for x in range(0, w, step):
            cv2.rectangle(blended, (x + 2, 2), (x + 50, 22), (15, 15, 15), -1)
            cv2.putText(blended, str(x), (x + 5, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1, cv2.LINE_AA)
        for y in range(step, h, step):
            cv2.rectangle(blended, (2, y + 2), (50, y + 22), (15, 15, 15), -1)
            cv2.putText(blended, str(y), (5, y + 17), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1, cv2.LINE_AA)
        cv2.imwrite(str(grid_out_path), blended, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
        return w, h

    base = Image.open(image_path).convert("RGBA")
    w, h = base.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 14)
    except Exception:
        font = ImageFont.load_default()

    # Vertical grid lines
    for x in range(0, w, step):
        major = x % (step * 2) == 0
        line_color = (0, 240, 255, 175) if major else (255, 255, 255, 120)
        draw.line([(x, 0), (x, h)], fill=line_color, width=2 if major else 1)
        label = str(x)
        draw.rectangle([x + 2, 2, x + 46, 22], fill=(10, 14, 22, 200))
        draw.text((x + 5, 4), label, fill=(0, 245, 255, 255), font=font)
        # Bottom edge label too for tall vertical videos
        if h > 600:
            draw.rectangle([x + 2, h - 24, x + 46, h - 4], fill=(10, 14, 22, 200))
            draw.text((x + 5, h - 22), label, fill=(0, 245, 255, 255), font=font)

    # Horizontal grid lines
    for y in range(0, h, step):
        major = y % (step * 2) == 0
        line_color = (0, 240, 255, 175) if major else (255, 255, 255, 120)
        draw.line([(0, y), (w, y)], fill=line_color, width=2 if major else 1)
        if y > 0:
            label = str(y)
            draw.rectangle([2, y + 2, 46, y + 22], fill=(10, 14, 22, 200))
            draw.text((5, y + 4), label, fill=(255, 230, 80, 255), font=font)
            if w > 600:
                draw.rectangle([w - 48, y + 2, w - 4, y + 22], fill=(10, 14, 22, 200))
                draw.text((w - 45, y + 4), label, fill=(255, 230, 80, 255), font=font)

    # Subtle intersection crosshairs
    for x in range(step, w, step):
        for y in range(step, h, step):
            draw.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(255, 80, 80, 190))

    # Resolution badge in top-right corner
    res_label = f"{w}x{h} (grid={step}px)"
    draw.rectangle([w - 175, 2, w - 2, 24], fill=(10, 14, 22, 220))
    draw.text((w - 170, 5), res_label, fill=(255, 255, 255, 255), font=font)

    composed = Image.alpha_composite(base, overlay).convert("RGB")
    composed.save(grid_out_path, quality=92)
    return w, h


def build_contact_sheet(
    ffmpeg: str,
    frames: list[Path],
    out_path: Path,
    cols: int,
    tile_width: int,
) -> Path | None:
    if not frames:
        return None
    rows = math.ceil(len(frames) / cols)
    list_file = out_path.parent / "_concat_frames.txt"
    with list_file.open("w", encoding="utf-8") as fh:
        for f in frames:
            fh.write(f"file '{f.resolve()}'\n")
    vf = f"scale={tile_width}:-2,tile={cols}x{rows}:padding=4:margin=4:color=black"
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(list_file),
        "-frames:v",
        "1",
        "-vf",
        vf,
        "-q:v",
        "2",
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    list_file.unlink(missing_ok=True)
    if res.returncode != 0:
        print(f"Warning: could not build contact sheet: {res.stderr}", file=sys.stderr)
        return None
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract sequential keyframes and optional 100px coordinate-grid frames for snowboarding analysis."
    )
    parser.add_argument("video", type=Path, help="Path to the snowboarding video file.")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("./frames"),
        help="Output directory for extracted frames (default: ./frames).",
    )
    parser.add_argument(
        "--fps",
        type=float,
        default=4.0,
        help="Frames per second when extracting by interval (default: 4.0; use 6.0 for fast short turns).",
    )
    parser.add_argument(
        "--timestamps",
        type=str,
        default=None,
        help="Comma-separated exact timestamps in seconds (e.g., '2.5,5.8,10.5'). Overrides --fps.",
    )
    parser.add_argument(
        "--start",
        type=float,
        default=None,
        help="Optional start timestamp in seconds (used with --fps).",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=None,
        help="Optional clip duration in seconds from --start (used with --fps).",
    )
    parser.add_argument(
        "--max-width",
        type=int,
        default=0,
        help="Max frame width in pixels (default: 0 keeps original resolution for accurate coordinate mapping).",
    )
    parser.add_argument(
        "--grid",
        action="store_true",
        help="Overlay a pixel coordinate grid (default 100px) onto every extracted frame for exact (x, y) readout.",
    )
    parser.add_argument(
        "--grid-step",
        type=int,
        default=100,
        help="Grid spacing in pixels when --grid is enabled (default: 100).",
    )
    parser.add_argument(
        "--contact-sheet",
        action="store_true",
        help="Also generate a tiled contact_sheet.jpg overview image.",
    )
    parser.add_argument(
        "--cols",
        type=int,
        default=4,
        help="Number of columns in the contact sheet (default: 4).",
    )
    args = parser.parse_args()

    if not args.video.exists():
        print(f"Error: video file not found: {args.video}", file=sys.stderr)
        sys.exit(1)

    ffmpeg, ffprobe = check_ffmpeg()
    meta = probe_video(ffprobe, args.video)

    if args.timestamps:
        ts_list = [float(x.strip()) for x in args.timestamps.split(",") if x.strip()]
        extracted = extract_by_timestamps(
            ffmpeg=ffmpeg,
            video_path=args.video,
            out_dir=args.out,
            timestamps=ts_list,
            max_width=args.max_width,
        )
    else:
        extracted = extract_by_fps(
            ffmpeg=ffmpeg,
            video_path=args.video,
            out_dir=args.out,
            fps=args.fps,
            start=args.start,
            duration=args.duration,
            max_width=args.max_width,
        )

    grid_dir = args.out / "grid"
    if args.grid:
        grid_dir.mkdir(parents=True, exist_ok=True)

    manifest_frames = []
    frame_w, frame_h = meta.get("width"), meta.get("height")
    for idx, (ts, frame_path) in enumerate(extracted, start=1):
        entry = {
            "index": idx,
            "timestamp_sec": ts,
            "file": str(frame_path.name),
            "path": str(frame_path.resolve()),
            "grid_path": None,
        }
        if args.grid:
            grid_path = grid_dir / f"grid_{frame_path.name}"
            gw, gh = draw_coordinate_grid(frame_path, grid_path, step=args.grid_step)
            frame_w, frame_h = gw, gh
            entry["grid_path"] = str(grid_path.resolve())
        manifest_frames.append(entry)

    contact_sheet_path = None
    if args.contact_sheet and extracted:
        contact_sheet_path = build_contact_sheet(
            ffmpeg=ffmpeg,
            frames=[p for _, p in extracted],
            out_path=args.out / "contact_sheet.jpg",
            cols=args.cols,
            tile_width=480,
        )

    summary = {
        "video": str(args.video),
        "metadata": meta,
        "extracted_resolution": {"width": frame_w, "height": frame_h},
        "grid_enabled": args.grid,
        "grid_step_px": args.grid_step if args.grid else None,
        "frame_count": len(manifest_frames),
        "output_dir": str(args.out.resolve()),
        "contact_sheet": str(contact_sheet_path.resolve()) if contact_sheet_path else None,
        "frames": manifest_frames,
    }
    manifest_path = args.out / "manifest.json"
    manifest_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
