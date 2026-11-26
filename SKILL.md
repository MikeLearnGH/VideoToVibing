---
name: VideoToVibing
description: 用户发来视频链接/分享口令（如小红书、B站、抖音、X、YouTube 等）或本地视频文件（产品演示录屏），并问"这个是怎么做的"时使用。流程：自动解析视频链接（失败则回退引导本地视频）→ 视频抽帧+OCR+线上源码取证 → 输出有证据的分析报告 → 与用户商量确定差异化功能需求 → 产出需求文档与开发文档。触发词包括"分析这个视频""这个怎么做的""按这个视频做一个""视频转需求"，或直接粘贴视频分享链接。
---

# VideoToVibing：链接/视频 → 分析 → 商量 → 需求/开发文档

把「看到一个好东西 → 拆解它 → 做出自己的版本」变成一条可复用的流水线。

```
分享链接 / 本地视频 ──▶ 自动解析下载（若受阻则提示提供本地视频）
                            │
                            ▼
              抽帧长图 ──▶ OCR文字证据 ──▶ 线上源码取证 ──▶ 分析报告
                                                            │
                                                            ▼
                                          与用户商量（差异化功能）
                                                            │
                                                            ▼
                                          需求确认（最小闭环+数值）
                                                            │
                                                            ▼
                                    docs/需求文档.md + docs/开发文档.md
```

## 目录约定

- 分析素材：`<项目>/analysis/`（解析下载的源视频与元信息、抽帧、拼图、OCR 结果、抓取的源码）
- 交付文档：`<项目>/docs/`
- 脚本目录：`SKILL_SCRIPTS="$HOME/.claude/skills/VideoToVibing/scripts"`（Windows Git Bash 下同样生效），不要在每个项目里重复写脚本

## 第 0 步：环境准备与输入获取（支持直接粘贴视频链接）

确认 `ffmpeg`、`ffprobe`、`python` 可用。解析与 OCR 环境**必须装在项目内的 venv 里，不要动系统 Python**：

```bash
python -m venv analysis/.venv
# Windows:
analysis/.venv/Scripts/python.exe -m pip install rapidocr-onnxruntime pillow yt-dlp
# macOS/Linux:
analysis/.venv/bin/python -m pip install rapidocr-onnxruntime pillow yt-dlp
```

`rapidocr-onnxruntime` 自带中文模型，不需要 GPU；`yt-dlp` 用于解析主流视频站点。

### 情况 A：用户发来的是视频链接或带口令的分享文案（优先自动解析！）

不要一上来就让用户手动下载！先直接调用 `fetch_video.py` 自动提取 URL、跟踪短链（如 `xhslink.com`、`b23.tv` 等）并尝试拉取视频与帖子标题/简介：

```bash
<venv-python> "$SKILL_SCRIPTS/fetch_video.py" --input "<用户粘贴的整段分享文本或URL>" --out analysis/source
```

然后用 `Read` 读取 `analysis/source/meta.json`（UTF-8）：

- **`"ok": true`（解析成功）**：
  - 拿到本地视频路径 `video_path`（通常为 `analysis/source/video.mp4`），直接进入 **第 1 步**！
  - 同时留意 `meta.json` 中的 `title` 与 `description`——博主往往会在正文/简介里直接写出所用技术栈、开源地址或线上体验域名，这本身就是极高价值的一手证据。
- **`"ok": false`（退出码 2，解析受阻回退）**：
  - 读取 `meta.json` 里的 `reason_zh` 和 `hint_zh`（如触发平台登录墙、反爬验证、纯图文非视频、或当前运行环境无外网权限）。
  - **此时再向用户说明具体受阻原因**，礼貌请用户将视频保存到本地或手机/电脑录屏后提供本地文件路径，拿到后再继续第 1 步。
  - *注：除非用户明确提出并授权读取本机浏览器登录态，否则不要擅自传 `--cookies-from-browser`。*

### 情况 B：用户直接提供了本地视频文件

跳过链接解析，直接将 `<视频路径>` 指向该本地文件进入 **第 1 步**。

## 第 1 步：视频 → 可分析的素材

```bash
ffprobe -v error -show_entries format=duration,size -show_entries stream=codec_type,width,height,r_frame_rate -of default=noprint_wrappers=1 "<视频路径>"

<venv-python> "$SKILL_SCRIPTS/make_strips.py" --video "<视频路径>" --out analysis/strips --interval 3
```

输出：`frames/`（单帧，供 OCR 用）+ `strip*.jpg`（竖版长图，供 Read 看图用）。

### ⚠️ 关键坑：小图读不出来，竖长图可以

在这个桌面环境里，`Read` 普通尺寸图片（如 640×360、1280×720、1080×2000）可能直接返回 `[Unsupported Image]`，而**长边 ≥ ~4200px 的竖长图能正常渲染**（已验证 2178×4310、1080×4500 可用）。

因此：**给模型看图一律用竖版长条拼图，不要直接 Read 单帧**。脚本已按 2 列 × 7 行（1080×608/帧）拼好并标注时间戳，不足高度自动补齐。

### 可选：镜头切分定位关键时刻

```bash
ffmpeg -i "<视频>" -filter:v "select='gt(scene,0.35)',showinfo" -f null - 2>&1 | grep -oE "pts_time:[0-9.]+"
```

## 第 2 步：OCR 提取文字证据

```bash
<venv-python> "$SKILL_SCRIPTS/ocr_frames.py" --frames analysis/strips/frames --out analysis/ocr.jsonl --interval 3
```

生成 `ocr.jsonl` + 同名 `_digest.txt`（按时间戳分组）。**先读 digest**，再对关键时间点抽原帧放大。

### ⚠️ 关键坑：Windows 控制台会把中文打成乱码

**任何中文结果一律写 UTF-8 文件后用 `Read` 读，禁止直接 print 到控制台**（GBK 终端下 `python -c "print(...)"` 输出的是 ``）。查询过滤也一样：结果写文件，不要打印。

### 关键帧放大 OCR

代码截图、地址栏、技术文档等密集文字，直接整帧 OCR 会漏，必须裁剪 + 放大：

```bash
ffmpeg -ss <秒> -i "<视频>" -frames:v 1 -q:v 2 analysis/hires/t<秒>.jpg
<venv-python> "$SKILL_SCRIPTS/ocr_crop.py" --frame analysis/hires/t<秒>.jpg --out analysis/crop.txt --scale 2
# 只切文档区域（left,top,right,bottom 像素）：
<venv-python> "$SKILL_SCRIPTS/ocr_crop.py" --frame ... --box 0,400,900,720 --scale 4 --out ...
```

**重点找四类证据**：
1. 制作方式：prompt 文本、代码注释里的 AI 工具名、生成阶段标签
2. 技术栈：文档截图里的「技术构成 / 前端 / 后端」段落
3. 线上入口：地址栏域名、下载链接（以及 `meta.json` 简介中提到的网址）
4. 功能清单：UI 文字、菜单、地图、聊天内容

## 第 3 步：外部取证（若视频里是线上产品）

视频只能告诉你"长什么样"，源码才能告诉你"怎么做的"。**只要找到域名就去抓**（WebFetch 可能被权限拒绝，优先 curl）：

```bash
curl -sSL --max-time 25 -o analysis/site/index.html https://<域名>/
```

检查清单：

| 目标 | 看什么 |
|---|---|
| 技术栈 | `script src`、是否打包、框架引用、vendor 库（three/babylon/pixi） |
| 架构 | 模块清单与命名（world/scene/avatar/board…）、代码注释 |
| 联网方式 | WebSocket/WebRTC、消息类型、鉴权、重连策略 |
| 角色实现 | 几何体类型、贴图生成（Canvas）、缓存 |
| 部署 | 响应头 Server、DNS 与托管商（`nslookup` + `curl ipinfo.io/<ip>/json`） |
| 客户端 | 下载包大小 + 字符串扫描判断壳（`Nullsoft`→NSIS；Electron 包 ≥80MB） |

**安全红线：下载的安装包只做字节级字符串扫描，绝不执行。**

## 第 4 步：输出分析报告

结构：

1. **一句话结论**：这是什么 + 怎么做的
2. **产品形态**：功能清单（按视频出现顺序分组）
3. **制作方式**：prompt / 工具 / 阶段的直接证据
4. **技术栈表**：层 | 用什么 | 证据出处
5. **值得借鉴的设计**：3–7 条，讲清为什么
6. **复刻路线**：分阶段，每阶段可独立运行

**规则**：
- 每条结论标证据来源（视频时间戳 / 简介 / 文件名）
- 推断单独标「推测」，不得与实测混排
- 不写逐帧流水账，按系统讲
- 先回答用户当下问的问题，再展开

## 第 5 步：与用户商量

先回答用户对架构/形态的疑问（例如：需不需要云服务器、跟现有服务怎么共存、主操作在网页还是桌面挂件），再用 `AskUserQuestion` 或简短对话确认 2–4 个真正改变走向的问题：

1. **产品形态**：网页原型 / 引擎工程 / 只要方案
2. **差异化玩法**：保留参考产品的什么骨架，换成什么核心循环（避免换皮照搬）
3. **范围删减**：第一版哪些明确不做
4. **部署与命名**：子域名、服务器共存方式、产品名

用户拍板后，**把默认决定显式列出来**（"我按 A+B 设计，理由是…"），给出架构与实现思路概览，确认对齐后再进入文档产出。

## 第 6 步：需求确认

必须敲定的三件事，缺一不可：

1. **最小可玩闭环**：一句话，能同时验证所有核心风险点
2. **功能编号 + 验收标准**：如 `ACC-01 / FARM-03`，每条可测
3. **不做清单**：与做清单同等重要

另附初始数值表（资源/配方/成长），全部标注「可调、配置化」。

## 第 7 步：产出两份文档

写到 `<项目>/docs/`：

### `<产品名>-需求文档.md`
项目概述（含**与参考产品的差异声明表**）→ 目标用户 → 产品目标（含最小闭环）→ 版本范围 → 核心玩法循环 → 功能需求（编号+验收）→ 初始数值 → 非功能需求 → 里程碑验收 → 风险对策 → 待确认事项

### `<产品名>-开发文档.md`
技术选型（含**明确不引入清单**）→ 架构图 → 仓库结构（shared/server/client 分包）→ 通信协议（含幂等设计）→ 服务端设计（内存态 vs 持久化、按需结算、事务）→ 数据库 Schema → 客户端设计 → 关键时序 → 部署（不破坏现有应用）→ 安全防作弊 → 性能预算 → 里程碑 → 测试 → 编码约定

**红线**：
- 文档中必须写明"不复制参考产品的素材、代码、文案、配色"
- 复刻的是技术形态，不是对方的作品

## 收尾

- 删除临时测试文件（探测图、试渲染图），保留 `analysis/` 关键产物
- 列交付物清单 + 你替用户做的默认决定
- 不擅自开工写代码，等用户确认文档

## 脚本速查

```bash
# 0. 解析分享链接/口令并下载视频（失败退出码 2，详见 meta.json）
<venv-python> scripts/fetch_video.py --input "<分享文本或URL>" --out analysis/source

# 1. 抽帧 + 竖版长条拼图（喂给 Read 看图）
<venv-python> scripts/make_strips.py --video V --out DIR [--interval 3] [--width 1080] [--cols 2] [--rows 7]

# 2. 全帧 OCR → jsonl + digest（喂给 Read 读文字）
<venv-python> scripts/ocr_frames.py --frames DIR --out FILE.jsonl [--interval 3]

# 3. 单帧/裁剪放大 OCR
<venv-python> scripts/ocr_crop.py --frame F --out FILE.txt [--scale 2] [--box l,t,r,b]
```
