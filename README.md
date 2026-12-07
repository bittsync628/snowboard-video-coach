# Snowboard Video Coach Skill

![Version](https://img.shields.io/badge/version-1.0.0-blue) ![License](https://img.shields.io/badge/license-MIT-green) ![Agents](https://img.shields.io/badge/agents-Workbuddy%20%7C%20Codex%20%7C%20Claude%20Code-purple)

一个面向通用 AI Agent（支持 **OpenAI Codex**、**Workbuddy**、**Claude Code**、**Gemini** 等标准 Agent Skills 规范）的单板滑雪视频逐帧分析、降阶训练与**标注拆解视频生成** Skill。

## 核心特性

- **强制前置信息收集**：分析前自动核对滑行视频、具体改进方向、装备参数（板型/硬度/站姿角度/前倾角等）与雪道坡度/雪况。
- **视频质量红线把关**：拒绝或暂停分析自拍杆/360°/超广角畸变、画面过远或拍不到板刃接触面的素材，杜绝“看图猜动作”。
- **100px 坐标网格精准取点**：`scripts/extract_keyframes.py --grid` 自动在关键帧上叠加 100px 像素网格，Agent 必须看图读取头盔、脊柱、髋部、膝盖、手臂的精确 `(x, y)` 坐标，严禁凭空猜测。
- **清晰 1 / 2 / 3 阶段定级 + 单主因聚焦**：对照 3 项基础支柱与 4 项高阶支柱评估 **Stage 1（初学入门）/ Stage 2（进阶全山）/ Stage 3（高阶动态）**，按 6 层因素快查后严格锁定唯一 P0 主问题，输出三步降阶练习（`Regress → Build → Apply`）。
- **一键渲染逐帧技术拆解视频（适合复盘 / 发抖音）**：`scripts/render_analysis_video.py` 直接在原视频上输出：
  - 手机 HLG / BT.2020 HDR 自动转 BT.709 SDR（防止雪地发灰）与轻微提亮锐化；
  - 顶部短视频安全区常驻 HUD 时间轴（标题、实时时间码、进度条及绿/红/黄彩色锚点）；
  - 关键时间戳定格（约 2.8–3.4 秒）+ 平滑拉近（1.25x–1.5x）+ 径向聚光压暗 + 脉冲标靶 + 生物力学矢量线 + 高对比度技术卡片；
  - 结尾 1–3 条编号“下一趟上雪聚焦清单”卡片；
  - 滤风噪刻雪原声 + NumPy 零依赖合成锁定提示音 + 可选连续 BGM 淡入淡出混音。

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
系统需安装 Python 3.9+ 和 `ffmpeg`（含 `ffprobe`），Python 依赖如下：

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

## 使用示例

- 帮我分析这段单板滑雪视频，找出最需要改进的一个问题并给我三步练习。
- 请逐帧分析我的转弯，生成标注视频和图文报告。

## 免责声明

本项目为开源单板滑雪生物力学分析与自我训练辅助工具，不隶属于任何官方滑雪教练认证机构，也不构成官方考级评定。视频分析存在视角与判断局限，请量力而行，遵守雪场安全规范；必要时请教合格教练。
