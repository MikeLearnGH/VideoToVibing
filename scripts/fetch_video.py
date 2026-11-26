"""解析分享文本或视频链接并下载本地视频 + 元信息，失败时输出明确原因以触发回退。

支持直接粘贴带口令的分享文案（如小红书「78 xxx 发布了一篇小红书笔记... http://xhslink.com/a/xxx」
或 B站「【标题】 https://b23.tv/xxx」），自动提取 URL、跟踪短链跳转，并调用 yt-dlp 下载。
针对小红书等 yt-dlp 常被拦截或页面结构变更的场景，内置网页 HTML 视频直链兜底提取。

关键约定：
- Windows 控制台是 GBK，所有中文标题/简介一律写 UTF-8 JSON 文件（meta.json），控制台只打印 ASCII 状态。
- 退出码 0 = 成功下载视频；退出码 2 = 链接解析/下载受阻（登录墙/验证码/图文非视频/权限限制），提示用户提供本地视频。

用法:
  <venv-python> fetch_video.py --input "<分享文本或URL>" --out <输出目录> [--cookies-from-browser chrome|edge]

产物（成功时）:
  <out>/video.mp4       下载并合并好的视频文件（或原格式后缀，meta.json 中记录精确路径）
  <out>/meta.json       UTF-8 元信息：url, resolved_url, title, description, uploader, duration, video_path

产物（失败时，退出码 2）:
  <out>/meta.json       UTF-8 诊断信息：ok=false, url, resolved_url, error_code, reason_zh, hint_zh
"""
import argparse
import glob
import html as html_lib
import json
import os
import re
import sys
import urllib.error
import urllib.request


UA_DESKTOP = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
UA_MOBILE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)


def extract_first_url(text: str) -> str | None:
    """从夹杂中文口令的分享文本中提取第一条 http(s) 链接。"""
    m = re.search(r"https?://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+", text)
    if not m:
        return None
    url = m.group(0).rstrip(".,;!?)'\"，。！？、）】》」』")
    return url


def resolve_redirect(url: str, timeout: float = 15.0) -> tuple[str, str]:
    """跟踪短链重定向（如 b23.tv / xhslink.com / v.douyin.com），返回 (最终URL, 页面HTML片段)。"""
    for ua in (UA_DESKTOP, UA_MOBILE):
        req = urllib.request.Request(url, headers={
            "User-Agent": ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        })
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                final_url = resp.geturl()
                raw = resp.read(512 * 1024)
                body = raw.decode("utf-8", errors="ignore")
                return final_url, body
        except urllib.error.HTTPError as e:
            final_url = e.geturl() or url
            try:
                body = e.read(256 * 1024).decode("utf-8", errors="ignore")
            except Exception:
                body = ""
            if final_url != url:
                return final_url, body
        except Exception:
            continue
    return url, ""


def try_ytdlp(url: str, out_dir: str, browser_cookies: str | None, max_height: int) -> tuple[dict | None, str]:
    """使用 yt-dlp 解析并下载视频，返回 (info_dict_or_None, error_str)。"""
    try:
        import yt_dlp
    except ImportError:
        return None, "yt-dlp not installed in current Python environment"

    # 先清除可能残留的旧 video.*
    for old in glob.glob(os.path.join(out_dir, "video.*")):
        if not old.endswith(".json"):
            try:
                os.remove(old)
            except OSError:
                pass

    outtmpl = os.path.join(out_dir, "video.%(ext)s")
    fmt = f"bestvideo[height<={max_height}]+bestaudio/best[height<={max_height}]/best"
    opts: dict = {
        "outtmpl": outtmpl,
        "format": fmt,
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "noprogress": True,
        "no_warnings": True,
        "socket_timeout": 25,
        "retries": 2,
        "http_headers": {"User-Agent": UA_DESKTOP},
    }
    if browser_cookies:
        opts["cookiesfrombrowser"] = (browser_cookies,)

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if not info:
                return None, "yt-dlp returned empty info"
            if "entries" in info and info["entries"]:
                info = info["entries"][0]
            candidates = [
                p for p in glob.glob(os.path.join(out_dir, "video.*"))
                if not p.endswith((".json", ".part", ".ytdl"))
            ]
            if not candidates:
                return None, "yt-dlp finished without producing a video file (possibly an image-only post)"
            video_path = max(candidates, key=os.path.getsize)
            if os.path.getsize(video_path) < 1024:
                return None, "downloaded video file is empty or corrupted"
            return {
                "title": info.get("title") or "",
                "description": info.get("description") or "",
                "uploader": info.get("uploader") or info.get("channel") or "",
                "duration": info.get("duration"),
                "webpage_url": info.get("webpage_url") or url,
                "video_path": os.path.abspath(video_path),
                "extractor": info.get("extractor") or "yt-dlp",
            }, ""
    except Exception as e:
        return None, str(e)


def try_html_direct_video(url: str, html_text: str, out_dir: str) -> tuple[dict | None, str]:
    """当 yt-dlp 失败时，尝试从页面 meta og:video 或内嵌 JSON 提取公开 MP4 直链（适配小红书等公开分享页）。"""
    if not html_text:
        _, html_text = resolve_redirect(url)
    if not html_text:
        return None, "empty webpage HTML"

    # 检查是否明确被验证码或登录墙拦截
    if any(k in html_text for k in ("captcha", "安全限制", "请完成验证", "登录即可查看")):
        if "og:video" not in html_text and "masterUrl" not in html_text:
            return None, "blocked by login wall or captcha"

    video_url = None
    # 1. <meta name="og:video" content="..."> 或 property="og:video"
    for pat in (
        r'<meta[^>]+(?:property|name)=["\']og:video["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']og:video["\']',
        r'"masterUrl"\s*:\s*"([^"]+)"',
        r'"originVideoKey"\s*:\s*"([^"]+)"',
    ):
        m = re.search(pat, html_text)
        if m:
            candidate = html_lib.unescape(m.group(1)).encode("utf-8").decode("unicode_escape", errors="ignore")
            candidate = candidate.replace("\\u002F", "/").replace("\\/", "/")
            if pat.endswith('"([^"]+)"') and "originVideoKey" in pat and not candidate.startswith("http"):
                candidate = f"https://sns-video-bd.xhscdn.com/{candidate}"
            if candidate.startswith("http"):
                video_url = candidate
                break

    if not video_url:
        # 判断是否是纯图文笔记
        if "og:image" in html_text and "xiaohongshu.com" in url:
            return None, "page appears to be an image-note without video stream (or requires login)"
        return None, "no direct video stream found in webpage HTML"

    title_m = re.search(
        r'<meta[^>]+(?:property|name)=["\']og:title["\'][^>]+content=["\']([^"\']*)["\']',
        html_text,
    ) or re.search(r"<title>([^<]*)</title>", html_text)
    desc_m = re.search(
        r'<meta[^>]+(?:property|name)=["\'](?:og:description|description)["\'][^>]+content=["\']([^"\']*)["\']',
        html_text,
    )
    title = html_lib.unescape(title_m.group(1)).strip() if title_m else ""
    desc = html_lib.unescape(desc_m.group(1)).strip() if desc_m else ""

    dest = os.path.join(out_dir, "video.mp4")
    req = urllib.request.Request(video_url, headers={
        "User-Agent": UA_MOBILE,
        "Referer": url,
    })
    try:
        with urllib.request.urlopen(req, timeout=45) as resp, open(dest, "wb") as fh:
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
        if os.path.getsize(dest) < 1024:
            return None, "direct video stream downloaded < 1KB"
        return {
            "title": title,
            "description": desc,
            "uploader": "",
            "duration": None,
            "webpage_url": url,
            "video_path": os.path.abspath(dest),
            "extractor": "html-og-video",
        }, ""
    except Exception as e:
        return None, f"direct video download failed: {e}"


def classify_failure(err: str, url: str) -> tuple[str, str, str]:
    """将底层报错归类为清晰的中文原因与引导语。"""
    low = err.lower()
    if "image-note" in low or "image-only" in low:
        return (
            "NOT_A_VIDEO",
            "该链接似乎是图文内容（未检测到视频流），或视频需登录后才可见。",
            "请确认链接是否为视频作品，或直接录制/下载视频文件发给我。",
        )
    if any(k in low for k in ("login", "sign in", "cookie", "403", "401", "captcha", "安全限制", "验证")):
        return (
            "AUTH_OR_ANTIBOT",
            "目标平台触发了登录墙、Cookie 校验或反爬验证，无法直接拉取视频流。",
            "请将视频保存到本地（或直接手机/电脑录屏一段），把本地视频文件路径发给我即可继续分析。",
        )
    if any(k in low for k in ("urlopen error", "timed out", "timeout", "connection", "network", "getaddrinfo")):
        return (
            "NETWORK_BLOCKED",
            "当前运行环境网络受限或连接目标平台超时，无法在线拉取视频。",
            "请提供本地已下载的视频文件或录屏文件，我可以直接做离线抽帧与 OCR 分析。",
        )
    return (
        "PARSE_FAILED",
        f"无法自动解析该视频链接（平台接口限制或不受支持的链接格式）。",
        "请把视频下载到本地或录屏后提供本地文件路径，即可无缝继续后续拆解流程。",
    )


def write_json(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="用户粘贴的分享口令文本或视频 URL")
    ap.add_argument("--out", required=True, help="输出目录（如 analysis/source）")
    ap.add_argument("--cookies-from-browser", default=None, help="可选：chrome / edge / firefox（仅在用户明确授权时使用）")
    ap.add_argument("--max-height", type=int, default=1080, help="最高下载分辨率，默认 1080p 足够清晰且快")
    a = ap.parse_args()

    os.makedirs(a.out, exist_ok=True)
    meta_path = os.path.join(a.out, "meta.json")

    raw_url = extract_first_url(a.input)
    if not raw_url:
        write_json(meta_path, {
            "ok": False,
            "input": a.input,
            "error_code": "NO_URL_FOUND",
            "reason_zh": "未在输入文本中识别到有效的 http/https 链接。",
            "hint_zh": "请粘贴完整的视频链接，或直接提供本地视频文件路径。",
        })
        print("status=failed code=NO_URL_FOUND meta=" + meta_path)
        sys.exit(2)

    print("resolving url ...")
    resolved_url, html_snippet = resolve_redirect(raw_url)

    print("trying yt-dlp ...")
    info, ytdlp_err = try_ytdlp(resolved_url, a.out, a.cookies_from_browser, a.max_height)
    if not info and resolved_url != raw_url:
        info, ytdlp_err2 = try_ytdlp(raw_url, a.out, a.cookies_from_browser, a.max_height)
        ytdlp_err = ytdlp_err or ytdlp_err2

    if not info:
        print("yt-dlp failed, trying webpage HTML fallback ...")
        info, html_err = try_html_direct_video(resolved_url, html_snippet, a.out)
        combined_err = f"{ytdlp_err} | {html_err}"
    else:
        combined_err = ""

    if info:
        meta = {
            "ok": True,
            "input_url": raw_url,
            "resolved_url": resolved_url,
            **info,
        }
        write_json(meta_path, meta)
        size_mb = round(os.path.getsize(info["video_path"]) / (1024 * 1024), 2)
        print(f"status=ok extractor={info['extractor']} size_mb={size_mb} video={info['video_path']} meta={meta_path}")
        sys.exit(0)

    code, reason_zh, hint_zh = classify_failure(combined_err, resolved_url)
    write_json(meta_path, {
        "ok": False,
        "input_url": raw_url,
        "resolved_url": resolved_url,
        "error_code": code,
        "reason_zh": reason_zh,
        "hint_zh": hint_zh,
        "raw_error": combined_err[:1000],
    })
    print(f"status=failed code={code} meta={meta_path}")
    sys.exit(2)


if __name__ == "__main__":
    main()
