# 单板滑雪逐帧技术教练 · Snowboard Video Coach

![Version](https://img.shields.io/badge/version-1.1.0-blue) ![License](https://img.shields.io/badge/license-MIT-green) ![Agents](https://img.shields.io/badge/agents-Workbuddy%20%7C%20Codex%20%7C%20Claude%20Code-purple)

**语言 / Language:** [中文](#中文) | [English](#english)

## 中文

上传一段单板滑行视频，辅助完成逐帧生物力学诊断、1–3 阶段定级、三步降阶训练处方，并输出**逐帧标注拆解视频 + 图文分析报告**。

## 详细介绍

普通 AI 看单板视频往往容易泛泛而谈，列出的问题太多，不方便在雪道上练习。这个 Skill 将滑行复盘组织为一个完整流程：从素材质检、关键帧定位，到单主因聚焦与降阶练习，再生成可复盘的拆解视频与可存档的图文报告。

## 核心能力

- **前置信息收集 + 视频质量检查**：先核对改进目标、装备参数与雪道坡度、雪况；对自拍杆、360° 或超广角畸变、画面过远等不适合分析的素材提出补拍建议。
- **100px 坐标网格辅助取点**：在关键帧叠加像素坐标网格，辅助读取头盔、脊柱、髋部、膝盖、手臂与板刃位置。标注精度取决于画面质量和人工或模型取点，需核对关键帧。
- **雪板优先、自下而上的逐帧拆解**：按入弯（Initiation）→ 控制（Execution）→ 结束（Completion）记录可见的雪痕、喷雪位置与关节联动；参考 Stage 1（初学入门）、Stage 2（进阶全山）、Stage 3（高阶动态）区分基准水平与当前坡度表现。
- **聚焦一个核心问题**：先排查装备、场地与滑行策略，再聚焦一个 P0 核心问题；针对它输出 `降阶感知（Regress）→ 巩固进阶（Build）→ 回归目标坡度（Apply）` 三步练习，每步附体感口令与自检标准。
- **依据实际水平选择练习**：先根据视频确认基准水平；明显未达到 Stage 2 时，使用 Stage 1 相关概念与练习，避免套用高阶理论。
- **智能裁剪视频**：默认围绕标注时间戳选取精彩片段，目标将成片控制在 20 秒左右；可在配置中通过 `clip_windows` 手动指定片段，或使用 `--full-video` 关闭自动裁剪。标注较多或手动片段较长时，成片可能超过目标时长。
- **改进建议更具体**：工作流要求每条 P0/P1 错误补充改进方案（`fix`）、练习方法（`drill`）与验收标准（`acceptance`），用于视频卡片和报告。渲染脚本会展示已提供的字段，但不会拦截缺失字段。
- **双成果同步交付**：
  - **逐帧技术拆解视频（MP4）**：支持 HLG / BT.2020 HDR 转 BT.709、顶部 HUD 时间轴与彩色锚点、关键帧定格拉近、聚光、标靶、矢量线、分析卡和结尾练习清单；支持处理原声、合成提示音及混入 BGM。
  - **图文分析报告（HTML + Markdown）**：与视频共用结构化数据，包含关键帧、能力画像与练习清单；HTML 可通过浏览器打印为 PDF。

## 适用人群

- 想系统复盘动作、突破瓶颈的单板滑手，例如练习绿道连弯、蓝道走刃、陡坡小弯和地形适应。
- 希望为学员或雪友制作标注视频和图文复盘报告的教学分享者与内容创作者。

## 使用示例

- “帮我逐帧分析一下这段黑道小弯视频，定一下我现在的阶段，顺便生成拆解视频和图文分析报告。”
- “我用 152 中硬 Camber 板、Goofy +15/-12，想练蓝道走刃，这段跟拍视频帮我看看最核心的问题是什么，给一套降阶练习。”

## 目录结构

```text
snowboard-video-coach/
├── LICENSE                               # MIT 开源协议
├── README.md
├── SKILL.md                              # 6 阶段核心工作流（含拆解视频渲染规范）
├── assets/
│   └── annotation-example.json           # 逐帧视频标注 JSON 配置示例
├── references/
│   ├── riding-stages-and-mechanics.md    # 5 项基础技能、基础/高阶支柱、Stage 1-3 分级
│   ├── video-quality-and-intake.md       # 信息收集清单、装备红旗与视频质检红线
│   ├── diagnostic-framework.md           # 雪板优先诊断法、6 层排查顺序与问题对照矩阵
│   └── progressive-drills.md             # 根因映射的三步降阶练习库（含口令与自检标准）
└── scripts/
    ├── extract_keyframes.py              # 抽帧、拼图与 100px 像素坐标网格叠加脚本
    ├── render_analysis_video.py          # 逐帧技术拆解视频渲染引擎（HDR/HUD/矢量/音画同步）
    └── render_analysis_report.py         # 零依赖图文 HTML（可打印 PDF）与 Markdown 分析报告生成脚本
```

## 环境依赖与安装

### 1. 安装依赖
完整视频渲染需要 Python 3.9+、`ffmpeg`（含 `ffprobe`）及以下 Python 库。独立 HTML 和 Markdown 报告脚本无需第三方 Python 库；抽取视频关键帧及视频渲染仍需相应依赖。

```bash
pip install opencv-python pillow numpy
```

### 2. 安装到 Codex / Workbuddy / 通用 Agent
将 `snowboard-video-coach/` 复制到目标 Agent 的 skills 目录（如 `~/.codex/skills/snowboard-video-coach/` 或 `.agents/skills/snowboard-video-coach/`），或通过 GitHub 仓库安装：

```bash
npx skills add bittsync628/snowboard-video-coach --skill snowboard-video-coach
```

### 3. 本地命令示例

```bash
# 1) 初筛抽帧 + 接触表拼图
python3 scripts/extract_keyframes.py riding.mp4 --out ./frames --fps 4 --contact-sheet

# 2) 按关键时间戳抽帧 + 叠加 100px 坐标网格（读取精确身体坐标）
python3 scripts/extract_keyframes.py riding.mp4 --out ./grid_frames --timestamps 2.4,5.8,8.9 --grid

# 3) 渲染逐帧技术拆解视频
python3 scripts/render_analysis_video.py riding.mp4 \
  --config assets/annotation-example.json \
  --out ./breakdown.mp4 \
  --max-duration 20 \
  --bgm bgm.mp3
```

### 4. 同步生成独立图文分析报告（HTML + Markdown）

```bash
python3 scripts/render_analysis_report.py \
  --config assets/annotation-example.json \
  --frames-dir ./grid_frames \
  --out-html ./analysis_report.html \
  --out-md ./analysis_report.md
```

## 免责声明

本 Skill 为开源单板滑雪生物力学分析与自我训练辅助工具，不隶属于任何官方滑雪教练认证机构，也不构成官方考级评定。分析受画面质量、视角和模型判断能力限制，请遵守雪场安全规范，在自身可控坡度内练习；必要时请教合格教练。

---

## English

Upload a snowboarding video for assisted frame-by-frame movement analysis, a Stage 1–3 assessment, a three-step training plan, an annotated breakdown video, and an illustrated report.

### Overview

Snowboard Video Coach guides an AI agent through video quality checks, keyframe observation, prioritizing one main issue, and progressive practice. It can generate an annotated video for review and an HTML/Markdown report for reference.

### Key features

- **Intake and video quality:** Gather the rider’s goals, equipment, slope and snow conditions. Flag footage unsuitable for analysis, including heavily distorted or distant footage, and suggest how to reshoot it.
- **100-pixel coordinate grid:** Overlay keyframes with a grid to help identify the helmet, spine, hips, knees, arms and board edge. Accuracy depends on the footage and the person or model selecting the points; check keyframes before rendering.
- **Board-first, bottom-up analysis:** Observe visible tracks, spray and joint movements through initiation, execution and completion. Distinguish the rider’s baseline level from performance on the current slope, using Stage 1 (beginner), Stage 2 (intermediate) and Stage 3 (advanced) as reference levels.
- **One priority and progressive practice:** Screen equipment, terrain and riding strategy, then focus on one primary P0 issue. Build a Regress → Build → Apply practice sequence with cues and self-checks.
- **Level-appropriate coaching:** Establish the baseline from the footage. When the rider is clearly below Stage 2, use Stage 1 concepts and drills rather than advanced material.
- **Smart video trimming:** Select windows around annotated timestamps, with a target of approximately 20 seconds by default. Set `clip_windows` in the configuration for manual selection or use `--full-video` to disable automatic trimming. Many annotations or long manual windows may result in a longer video.
- **Actionable feedback:** The workflow asks for a `fix`, `drill` and `acceptance` criterion for each P0/P1 fault. The renderers display provided fields but do not reject missing ones.
- **Two deliverables:** An annotated MP4 with keyframe freezes, zoom, visual overlays and optional audio, plus a standalone HTML and Markdown report. The HTML can be printed to PDF from a browser.

### Who it is for

Snowboarders reviewing their riding and progressing from linked turns to carving, steeper terrain or varied conditions; coaches, instructors and creators preparing annotated reviews for students or friends.

### Example prompts

- “Analyze this black-run short-turn video frame by frame, assess my current stage, and generate an annotated video and illustrated report.”
- “I ride a 152 cm medium-stiff camber board, goofy stance, +15/-12. I want to carve on blue runs. What is my main issue in this follow-cam video? Give me a progressive practice plan.”

### Installation and use

For complete video rendering, install Python 3.9+, `ffmpeg` (including `ffprobe`) and the Python libraries below. The standalone HTML/Markdown report script does not require third-party Python libraries; frame extraction and video rendering have their own dependencies.

```bash
pip install opencv-python pillow numpy
npx skills add bittsync628/snowboard-video-coach --skill snowboard-video-coach
```

Alternatively, copy the `snowboard-video-coach/` folder into your agent’s skills directory. See the directory tree and command examples in the Chinese section above: they show how to extract keyframes, add a grid, render an annotated MP4 and generate the HTML/Markdown report.

### Disclaimer

This open-source tool supports snowboarding analysis and self-directed practice. It is not affiliated with any official instructor certification body and is not an official assessment. Results depend on footage, camera angle and model judgment. Follow resort safety rules, practise on terrain within your ability and consult a qualified instructor when needed.
