# VideoToVibing

> 把「看到一个好东西的演示视频 → 拆解技术实现 → 碰撞差异化创意 → 产出需求与开发文档」变成一条可复用的 Claude Code Skill 流水线。

[English](#english-overview) | 中文说明

---

## 这是什么？

刷小红书、B站或 X 时经常看到惊艳的独立产品 / 互动小游戏演示录屏，心里想问：**「这个是怎么做出来的？我也想做一个自己版本的 Vibe Coding 项目！」**

**VideoToVibing** 是一个专为 [Claude Code](https://claude.com/claude-code) 设计的 Skill。当你把一段产品演示视频丢给 Claude 时，它不会凭空猜测，而是通过一套**有据可查的取证与共创工作流**，带你从一段视频直接走到可开工的工程文档：

```text
演示视频 ──▶ 抽帧竖版长图 ──▶ 全帧/局部放大 OCR ──▶ 线上公开源码取证 ──▶ 有证据的分析报告
                                                                            │
                                                                            ▼
                                                           与你商量（差异化玩法 & 范围删减）
                                                                            │
                                                                            ▼
                                                           需求确认（最小可玩闭环 + 数值表）
                                                                            │
                                                                            ▼
                                                      docs/<产品名>-需求文档.md + 开发文档.md
```

## 核心特性

- **解决多模态看图痛点（竖版长条拼图）**：针对部分桌面端环境直接读取单帧小图可能触发 `[Unsupported Image]` 的问题，`make_strips.py` 自动按间隔抽帧并拼接为带时间戳的竖版高清长图（长边 ≥ 4300px），让模型一眼看清完整交互流程。
- **离线中文 OCR 取证（免 GPU）**：基于 `rapidocr-onnxruntime`，支持全帧批量扫描（生成时间轴摘要 `_digest.txt`）与关键帧局部裁剪放大识别（`ocr_crop.py`），精准提取视频里一闪而过的地址栏域名、Prompt 截图、代码注释与技术栈说明。
- **Windows 中文防乱码设计**：所有 OCR 结果强制写入 UTF-8 文件后由工具读取，彻底规避 Windows GBK 控制台打印中文乱码问题。
- **证据分级与线上取证**：若视频暴露了公开可访问的线上地址，自动检查前端依赖（如 Three.js / PixiJS / WebSocket 协议设计等），报告中严格区分「实测证据（附视频时间戳/文件名）」与「合理推测」。
- **反换皮照搬，强调差异化共创**：内置产品商量与需求收敛环节，明确要求敲定「最小可玩闭环」「不做清单」与「差异化核心循环」，只学习技术形态，不复制原作品的素材、代码、文案与配色。

---

## 目录结构

```text
VideoToVibing/
├── SKILL.md                # Claude Code Skill 核心指令与 7 步工作流定义
├── scripts/
│   ├── make_strips.py      # 视频抽帧 + 带时间戳竖版长条拼图生成
│   ├── ocr_frames.py       # 批量视频帧中文 OCR（输出 jsonl + 时间轴 digest）
│   └── ocr_crop.py         # 单帧局部裁剪 + 放大高清 OCR（针对密集文档/代码/地址栏）
├── LICENSE                 # MIT 许可证
└── README.md               # 项目说明文档
```

---

## 环境要求

在使用此 Skill 前，请确保本机已安装：

1. **FFmpeg**（需包含 `ffmpeg` 和 `ffprobe`，并已加入系统 `PATH`）
   - Windows: `winget install Gyan.FFmpeg` 或 `choco install ffmpeg`
   - macOS: `brew install ffmpeg`
   - Linux: `sudo apt install ffmpeg`
2. **Python 3.9+**
   - Python 依赖（`rapidocr-onnxruntime`、`pillow`、`numpy`）无需污染全局环境，Claude 会在具体分析项目的 `analysis/.venv` 虚拟环境中按需自动安装。

---

## 安装方法

将本仓库克隆到 Claude Code 的个人全局 Skills 目录即可生效：

### macOS / Linux / Git Bash (Windows)

```bash
git clone https://github.com/MikeLearnGH/VideoToVibing.git ~/.claude/skills/VideoToVibing
```

### Windows PowerShell

```powershell
git clone https://github.com/MikeLearnGH/VideoToVibing.git "$HOME\.claude\skills\VideoToVibing"
```

安装完成后，重启 Claude Code（或新开一个会话），Skill 会自动加载。

> **项目级安装（可选）**：如果你只想在某个特定仓库中使用，也可以克隆到 `<你的项目>/.claude/skills/VideoToVibing`。

---

## 使用方法

### 1. 在 Claude Code 中自然语言触发

打开你的新项目空目录，将录屏/下载好的演示视频放入目录中，直接对 Claude 说：

- `分析这个视频 demo.mp4，看看这个是怎么做的`
- `帮我拆解一下这个录屏里的产品技术栈，我想按这个思路做一个自己的版本`
- `视频转需求：./素材/演示.mp4`
- 或者直接输入斜杠命令：`/VideoToVibing`

### 2. 工作流七步全览

触发后，Claude 会按以下节奏与你配合：

1. **第 0 步：环境准备** — 在当前项目 `analysis/.venv` 下准备独立的 Python OCR 环境。
2. **第 1 步：抽帧与长图拼接** — 提取单帧并合成带时间戳的竖版长条图，浏览全局画面。
3. **第 2 步：OCR 提取文字证据** — 扫描全片字幕/UI 文字，并对代码截图、浏览器地址栏等关键帧做 2x~4x 放大裁剪识别。
4. **第 3 步：外部公开源码取证** — 若识别到公开线上站点，分析其前端渲染方案、网络通信方式与模块划分（安装包仅做安全静态特征查看，绝不执行）。
5. **第 4 步：输出有证据的分析报告** — 给出产品形态、制作方式、技术栈表、值得借鉴的设计与分阶段复刻路线。
6. **第 5~6 步：共创商量与需求确认** — 与你确认产品形态、差异化玩法、第一版「不做清单」及最小可玩闭环。
7. **第 7 步：产出双文档** — 在 `<项目>/docs/` 下生成可直接用于 Vibe Coding 开发的需求文档与架构开发文档，等待你确认后再开工写代码。

### 3. 独立运行辅助脚本（可选）

你也可以脱离 Claude 单独把 `scripts/` 下的工具当作视频拆解脚本使用：

```bash
# 1. 创建虚拟环境并安装依赖
python -m venv .venv
.venv/bin/pip install rapidocr-onnxruntime pillow   # Windows 使用 .venv\Scripts\pip

# 2. 每 3 秒抽一帧并生成竖版带时间戳拼图
.venv/bin/python scripts/make_strips.py --video demo.mp4 --out analysis/strips --interval 3

# 3. 批量 OCR 所有帧，输出 analysis/ocr.jsonl 和 analysis/ocr_digest.txt
.venv/bin/python scripts/ocr_frames.py --frames analysis/strips/frames --out analysis/ocr.jsonl --interval 3

# 4. 对某张关键帧局部区域放大 4 倍做精细 OCR
.venv/bin/python scripts/ocr_crop.py --frame analysis/hires/t12.jpg --box 0,400,900,720 --scale 4 --out analysis/crop.txt
```

---

## 合规与原创声明

本工具旨在辅助开发者进行**技术方案学习、交互拆解与独立产品原型设计**：

- 分析线上站点时仅限公开前端页面静态检视，请遵守目标网站的 `robots.txt` 与服务条款。
- 产出的需求与开发文档坚持**「学习技术骨架，重做差异化内容」**原则——严禁直接复制参考产品的美术素材、源码、文案或品牌配色。

---

## English Overview

**VideoToVibing** is a [Claude Code](https://claude.com/claude-code) skill that turns a product demo screen-recording (from Xiaohongshu, Bilibili, X, YouTube, etc.) into an evidence-backed technical teardown, an interactive product brainstorming session, and ready-to-build PRD + Engineering Spec documents for Vibe Coding.

### Quick Install

```bash
git clone https://github.com/MikeLearnGH/VideoToVibing.git ~/.claude/skills/VideoToVibing
```

### Requirements

- `ffmpeg` & `ffprobe` in `PATH`
- Python 3.9+ (`rapidocr-onnxruntime` and `pillow` are installed automatically inside a local virtualenv per project, no GPU required)

### License

[MIT](LICENSE)
