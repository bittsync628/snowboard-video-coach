#!/usr/bin/env python3
"""Generate standalone HTML (illustrated, print-to-PDF ready) and Markdown snowboarding analysis reports.

Consumes the same structured JSON config used by render_analysis_video.py so the
written analysis report and the annotated breakdown video stay 100% synchronized.
Zero third-party dependencies (Python 3 standard library only).

Example:
    python3 scripts/render_analysis_report.py \\
        --config assets/annotation-example.json \\
        --frames-dir ./frames \\
        --out-html ./analysis_report.html \\
        --out-md ./analysis_report.md
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

PRIORITY_META = {
    "progress": ("进步 / 达标", "#22c55e", "rgba(34, 197, 94, 0.14)"),
    "positive": ("进步 / 达标", "#22c55e", "rgba(34, 197, 94, 0.14)"),
    "p0": ("P0 核心瓶颈", "#ff4d4f", "rgba(255, 77, 79, 0.14)"),
    "primary": ("P0 核心瓶颈", "#ff4d4f", "rgba(255, 77, 79, 0.14)"),
    "p1": ("P1 连带问题", "#facc15", "rgba(250, 204, 21, 0.14)"),
    "secondary": ("P1 连带问题", "#facc15", "rgba(250, 204, 21, 0.14)"),
}


def format_timecode(sec: float) -> str:
    sec = max(0.0, float(sec))
    mins = int(sec // 60)
    rem = sec - mins * 60
    return f"{mins:02d}:{rem:05.2f}"


def find_frame_for_timestamp(frames_dir: Path | None, ts: float) -> Path | None:
    if not frames_dir or not frames_dir.exists():
        return None
    manifest = frames_dir / "manifest.json"
    if manifest.exists():
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            best_path = None
            best_diff = 9999.0
            for item in data.get("frames", []):
                fts = float(item.get("timestamp_sec", -999))
                diff = abs(fts - ts)
                if diff < best_diff:
                    p = Path(item.get("path", ""))
                    if not p.exists():
                        p = frames_dir / str(item.get("file", ""))
                    if p.exists():
                        best_diff = diff
                        best_path = p
            if best_path and best_diff <= 0.6:
                return best_path
        except Exception:
            pass
    target_tag = f"{ts:06.2f}s"
    for p in sorted(frames_dir.glob("*.jpg")):
        if target_tag in p.name:
            return p
    return None


def image_to_data_uri(img_path: Path | None) -> str | None:
    if not img_path or not img_path.exists():
        return None
    ext = img_path.suffix.lower().lstrip(".") or "jpeg"
    if ext == "jpg":
        ext = "jpeg"
    b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
    return f"data:image/{ext};base64,{b64}"


def render_markdown(cfg: dict[str, Any], frames_dir: Path | None) -> str:
    title = str(cfg.get("title", "单板滑雪逐帧技术分析报告"))
    rep = cfg.get("report", {}) or {}
    anns = sorted(cfg.get("annotations", []), key=lambda a: float(a.get("timestamp", 0.0)))
    outro = cfg.get("outro", {}) or {}

    lines: list[str] = [f"# {title}", ""]
    lines.append(f"- **生成日期**：{rep.get('date') or datetime.now().strftime('%Y-%m-%d')}")
    if rep.get("level_verdict"):
        lines.append(f"- **阶段定级**：{rep['level_verdict']}")
    if rep.get("goal"):
        lines.append(f"- **改进方向**：{rep['goal']}")
    if rep.get("equipment"):
        lines.append(f"- **装备配置**：{rep['equipment']}")
    if rep.get("terrain"):
        lines.append(f"- **雪道与雪况**：{rep['terrain']}")
    if rep.get("video_file"):
        lines.append(f"- **关联拆解视频**：`{rep['video_file']}`")
    lines.append("")

    if rep.get("coach_summary"):
        lines.append("## 教练核心反馈")
        lines.append(f"> {rep['coach_summary']}")
        lines.append("")

    if rep.get("competencies"):
        lines.append("## 核心能力画像")
        lines.append("| 能力维度 | 评估 | 观察说明 |")
        lines.append("| :--- | :--- | :--- |")
        for comp in rep["competencies"]:
            lines.append(
                f"| {comp.get('name', '')} | {comp.get('status', '')} | {comp.get('note', '')} |"
            )
        lines.append("")

    if rep.get("quick_check"):
        lines.append("## 装备 / 场地 / 策略快捷排查")
        for item in rep["quick_check"]:
            lines.append(f"- **{item.get('factor', '')}**：{item.get('finding', '')}")
        lines.append("")

    lines.append("## 逐帧技术拆解")
    for idx, ann in enumerate(anns, start=1):
        prio = str(ann.get("priority", "p0")).lower()
        default_badge = PRIORITY_META.get(prio, ("技术标注", "", ""))[0]
        badge = ann.get("badge") or default_badge
        ts = format_timecode(float(ann.get("timestamp", 0.0)))
        lines.append(f"### {idx}. [{badge}] `{ts}` {ann.get('title', '')}")
        frame_path = find_frame_for_timestamp(frames_dir, float(ann.get("timestamp", 0.0)))
        if frame_path:
            lines.append(f"- **关键帧参考**：`{frame_path.name}`")
        lines.append(f"- **力学诊断**：{ann.get('diagnosis', '')}")
        if ann.get("fix"):
            lines.append(f"- **改进方案**：{ann.get('fix')}")
        if ann.get("drill"):
            lines.append(f"- **如何做练习**：{ann.get('drill')}")
        if ann.get("acceptance"):
            lines.append(f"- **验收标准**：{ann.get('acceptance')}")
        if ann.get("cue"):
            lines.append(f"- **体感口令**：{ann.get('cue')}")
        lines.append("")

    if outro.get("items"):
        lines.append(f"## {outro.get('title', '下一趟上雪聚焦清单')}")
        if outro.get("subtitle"):
            lines.append(f"*{outro['subtitle']}*")
            lines.append("")
        for idx, item in enumerate(outro["items"], start=1):
            if isinstance(item, str):
                lines.append(f"{idx}. {item}")
            else:
                lines.append(f"{idx}. **{item.get('title', '')}**")
                if item.get("detail"):
                    lines.append(f"   - {item['detail']}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def render_html(cfg: dict[str, Any], frames_dir: Path | None) -> str:
    esc = html.escape
    title = str(cfg.get("title", "单板滑雪逐帧技术分析报告"))
    rep = cfg.get("report", {}) or {}
    anns = sorted(cfg.get("annotations", []), key=lambda a: float(a.get("timestamp", 0.0)))
    outro = cfg.get("outro", {}) or {}
    date_str = str(rep.get("date") or datetime.now().strftime("%Y-%m-%d"))

    meta_cards = []
    for label, key in [
        ("改进方向", "goal"),
        ("装备配置", "equipment"),
        ("雪道与雪况", "terrain"),
        ("关联视频", "video_file"),
    ]:
        val = rep.get(key)
        if val:
            meta_cards.append(
                f'<div class="meta-item"><div class="meta-label">{esc(label)}</div>'
                f'<div class="meta-value">{esc(str(val))}</div></div>'
            )

    comp_rows = []
    for comp in rep.get("competencies", []):
        comp_rows.append(
            f"<tr><td><strong>{esc(str(comp.get('name', '')))}</strong></td>"
            f"<td><span class='pill'>{esc(str(comp.get('status', '')))}</span></td>"
            f"<td>{esc(str(comp.get('note', '')))}</td></tr>"
        )
    comp_html = ""
    if comp_rows:
        comp_html = (
            "<section class='section'><h2>核心能力画像</h2>"
            "<table><thead><tr><th>能力维度</th><th>状态</th><th>观察说明</th></tr></thead>"
            f"<tbody>{''.join(comp_rows)}</tbody></table></section>"
        )

    qc_items = []
    for item in rep.get("quick_check", []):
        qc_items.append(
            f"<li><strong>{esc(str(item.get('factor', '')))}：</strong>"
            f"{esc(str(item.get('finding', '')))}</li>"
        )
    qc_html = ""
    if qc_items:
        qc_html = (
            "<section class='section'><h2>装备 / 场地 / 策略快捷排查</h2>"
            f"<ul class='clean-list'>{''.join(qc_items)}</ul></section>"
        )

    coach_html = ""
    if rep.get("coach_summary"):
        coach_html = (
            "<section class='coach-box'>"
            "<div class='coach-title'>教练核心反馈</div>"
            f"<p>{esc(str(rep['coach_summary']))}</p></section>"
        )

    ann_cards = []
    for idx, ann in enumerate(anns, start=1):
        prio = str(ann.get("priority", "p0")).lower()
        default_badge, color, bg_tint = PRIORITY_META.get(
            prio, ("技术标注", "#38bdf8", "rgba(56, 189, 248, 0.14)")
        )
        badge = str(ann.get("badge") or default_badge)
        ts = format_timecode(float(ann.get("timestamp", 0.0)))
        frame_path = find_frame_for_timestamp(frames_dir, float(ann.get("timestamp", 0.0)))
        data_uri = image_to_data_uri(frame_path)
        thumb_html = (
            f"<div class='thumb-wrap'><img src='{data_uri}' alt='Frame at {esc(ts)}' /></div>"
            if data_uri
            else ""
        )
        cue = str(ann.get("cue", "")).strip()
        cue_html = (
            f"<div class='cue-box' style='border-color:{color};background:{bg_tint};'>"
            f"<strong>体感口令：</strong>{esc(cue)}</div>"
            if cue
            else ""
        )
        ann_cards.append(
            f"<article class='ann-card' style='border-left:4px solid {color};'>"
            f"<div class='ann-body'>"
            f"<div class='ann-header'>"
            f"<span class='badge' style='background:{color};'>{esc(badge)}</span>"
            f"<span class='tc'>@ {esc(ts)}</span>"
            f"</div>"
            f"<h3>{idx}. {esc(str(ann.get('title', '')))}</h3>"
            f"<p class='diag'><strong>力学诊断：</strong>{esc(str(ann.get('diagnosis', '')))}</p>"
            + (f"<p class='diag' style='color:#7dd3fc;'><strong>改进方案：</strong>{esc(str(ann.get('fix', '')))}</p>" if ann.get("fix") else "")
            + (f"<p class='diag' style='color:#e2e8f0;'><strong>如何做练习：</strong>{esc(str(ann.get('drill', '')))}</p>" if ann.get("drill") else "")
            + (f"<p class='diag' style='color:#86efac;'><strong>验收标准：</strong>{esc(str(ann.get('acceptance', '')))}</p>" if ann.get("acceptance") else "")
            + f"{cue_html}</div>{thumb_html}</article>"
        )

    outro_cards = []
    step_colors = ["#ff4d4f", "#38bdf8", "#22c55e"]
    for idx, item in enumerate(outro.get("items", []), start=1):
        scol = step_colors[(idx - 1) % len(step_colors)]
        if isinstance(item, str):
            it_t, it_d = item, ""
        else:
            it_t = str(item.get("title", ""))
            it_d = str(item.get("detail", ""))
        outro_cards.append(
            f"<div class='step-card'>"
            f"<div class='step-num' style='background:{scol};'>{idx}</div>"
            f"<div class='step-content'><h4>{esc(it_t)}</h4>"
            f"{f'<p>{esc(it_d)}</p>' if it_d else ''}</div></div>"
        )
    outro_html = ""
    if outro_cards:
        sub_txt = str(outro.get("subtitle", "")).strip()
        sub_html = f"<p class='subtitle'>{esc(sub_txt)}</p>" if sub_txt else ""
        outro_html = (
            f"<section class='section'><h2>{esc(str(outro.get('title', '下一趟上雪聚焦清单')))}</h2>"
            f"{sub_html}"
            f"<div class='step-list'>{''.join(outro_cards)}</div></section>"
        )

    level_badge = (
        f"<div class='level-badge'>{esc(str(rep['level_verdict']))}</div>"
        if rep.get("level_verdict")
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{esc(title)}</title>
<style>
  :root {{
    --bg: #0b1120;
    --panel: #111827;
    --panel-2: #1e293b;
    --text: #f8fafc;
    --muted: #94a3b8;
    --border: rgba(148, 163, 184, 0.2);
    --accent: #38bdf8;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 28px 18px 48px;
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif;
    line-height: 1.6;
  }}
  .container {{ max-width: 920px; margin: 0 auto; }}
  header {{
    background: linear-gradient(135deg, #111827, #1e293b);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 24px 26px;
    margin-bottom: 20px;
  }}
  .top-row {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }}
  .date {{ color: var(--muted); font-size: 13px; }}
  h1 {{ margin: 8px 0 12px; font-size: 26px; line-height: 1.3; }}
  .level-badge {{
    display: inline-block;
    background: rgba(56, 189, 248, 0.16);
    color: var(--accent);
    border: 1px solid rgba(56, 189, 248, 0.4);
    padding: 5px 12px;
    border-radius: 999px;
    font-size: 14px;
    font-weight: 600;
  }}
  .meta-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 12px;
    margin-top: 16px;
  }}
  .meta-item {{
    background: rgba(15, 23, 42, 0.65);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 10px 12px;
  }}
  .meta-label {{ font-size: 12px; color: var(--muted); margin-bottom: 3px; }}
  .meta-value {{ font-size: 14px; color: var(--text); }}
  .coach-box {{
    background: rgba(34, 197, 94, 0.1);
    border: 1px solid rgba(34, 197, 94, 0.35);
    border-radius: 14px;
    padding: 16px 20px;
    margin-bottom: 20px;
  }}
  .coach-title {{ font-weight: 700; color: #4ade80; margin-bottom: 6px; font-size: 14px; }}
  .coach-box p {{ margin: 0; font-size: 15px; }}
  .section {{
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 20px 22px;
    margin-bottom: 20px;
  }}
  h2 {{ margin: 0 0 14px; font-size: 19px; color: var(--text); }}
  .subtitle {{ margin: -6px 0 14px; color: var(--muted); font-size: 14px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
  th, td {{ text-align: left; padding: 10px 12px; border-bottom: 1px solid var(--border); }}
  th {{ color: var(--muted); font-weight: 600; font-size: 13px; }}
  .pill {{
    display: inline-block;
    background: var(--panel-2);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 12px;
    color: var(--accent);
  }}
  .clean-list {{ margin: 0; padding-left: 18px; }}
  .clean-list li {{ margin-bottom: 8px; font-size: 14px; color: #e2e8f0; }}
  .ann-card {{
    display: flex;
    gap: 18px;
    justify-content: space-between;
    background: var(--panel-2);
    border-radius: 12px;
    padding: 16px 18px;
    margin-bottom: 14px;
    align-items: flex-start;
  }}
  .ann-body {{ flex: 1; min-width: 0; }}
  .ann-header {{ display: flex; align-items: center; gap: 10px; margin-bottom: 6px; }}
  .badge {{
    color: #0b1120;
    font-weight: 700;
    font-size: 12px;
    padding: 3px 9px;
    border-radius: 6px;
  }}
  .tc {{ font-family: ui-monospace, SFMono-Regular, monospace; font-size: 13px; color: var(--accent); }}
  .ann-card h3 {{ margin: 4px 0 8px; font-size: 17px; }}
  .diag {{ margin: 0 0 10px; font-size: 14px; color: #cbd5e1; }}
  .cue-box {{
    border: 1px solid;
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 14px;
    color: #fff;
  }}
  .thumb-wrap {{ width: 170px; flex-shrink: 0; }}
  .thumb-wrap img {{ width: 100%; border-radius: 8px; border: 1px solid var(--border); display: block; }}
  .step-list {{ display: flex; flex-direction: column; gap: 12px; }}
  .step-card {{
    display: flex;
    gap: 14px;
    align-items: flex-start;
    background: var(--panel-2);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 14px 16px;
  }}
  .step-num {{
    width: 30px; height: 30px; border-radius: 50%;
    color: #0b1120; font-weight: 800; font-size: 15px;
    display: flex; align-items: center; justify-content: center; flex-shrink: 0;
  }}
  .step-content h4 {{ margin: 0 0 4px; font-size: 15px; }}
  .step-content p {{ margin: 0; font-size: 13.5px; color: #cbd5e1; }}
  @media (max-width: 640px) {{
    .ann-card {{ flex-direction: column; }}
    .thumb-wrap {{ width: 100%; }}
  }}
  @media print {{
    body {{ background: #fff; color: #0f172a; padding: 0; }}
    header, .section, .ann-card, .step-card, .meta-item {{
      background: #fff !important; color: #0f172a !important;
      border-color: #cbd5e1 !important; break-inside: avoid;
    }}
    .diag, .step-content p, .clean-list li {{ color: #334155 !important; }}
  }}
</style>
</head>
<body>
<div class="container">
  <header>
    <div class="top-row">
      {level_badge}
      <div class="date">报告日期：{esc(date_str)}</div>
    </div>
    <h1>{esc(title)}</h1>
    <div class="meta-grid">{''.join(meta_cards)}</div>
  </header>
  {coach_html}
  {comp_html}
  {qc_html}
  <section class="section">
    <h2>逐帧技术拆解</h2>
    {''.join(ann_cards)}
  </section>
  {outro_html}
</div>
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Render standalone HTML and Markdown snowboarding analysis reports from annotations JSON."
    )
    parser.add_argument("--config", type=Path, required=True, help="Path to annotations JSON config.")
    parser.add_argument(
        "--frames-dir",
        type=Path,
        default=None,
        help="Optional directory with extracted keyframes (from extract_keyframes.py) to embed thumbnails.",
    )
    parser.add_argument("--out-html", type=Path, default=None, help="Output HTML report path.")
    parser.add_argument("--out-md", type=Path, default=None, help="Output Markdown report path.")
    args = parser.parse_args()

    if not args.config.exists():
        print(f"Error: config JSON not found: {args.config}", file=sys.stderr)
        sys.exit(1)
    if not args.out_html and not args.out_md:
        args.out_html = Path("./analysis_report.html")
        args.out_md = Path("./analysis_report.md")

    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    outputs: dict[str, str] = {}

    if args.out_html:
        args.out_html.parent.mkdir(parents=True, exist_ok=True)
        args.out_html.write_text(render_html(cfg, args.frames_dir), encoding="utf-8")
        outputs["html"] = str(args.out_html.resolve())

    if args.out_md:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(render_markdown(cfg, args.frames_dir), encoding="utf-8")
        outputs["markdown"] = str(args.out_md.resolve())

    print(json.dumps({"status": "ok", "outputs": outputs}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
