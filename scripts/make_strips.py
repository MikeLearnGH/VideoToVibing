"""从视频抽帧并拼成「竖版长条」拼图。

为什么是竖长图：部分环境下 Read 普通尺寸截图会返回 [Unsupported Image]，
而长边 >= ~4200px 的竖长图可以正常渲染。每帧带时间戳标签。

用法:
  <venv-python> make_strips.py --video <视频> --out <输出目录> [--interval 3] [--width 1080]
      [--cols 2] [--rows 7] [--min-height 4300]

产物:
  <out>/frames/f00001.jpg...   单帧（供 ocr_frames.py 使用）
  <out>/strip01.jpg...         竖版长条（供 Read 看图）
"""
import argparse
import glob
import math
import os
import subprocess

from PIL import Image, ImageDraw, ImageFont


def find_font(size: int):
    for path in (
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\seguisb.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ):
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--interval", type=float, default=3.0, help="每 N 秒取一帧")
    ap.add_argument("--width", type=int, default=1080, help="单帧缩放宽度")
    ap.add_argument("--cols", type=int, default=2)
    ap.add_argument("--rows", type=int, default=7)
    ap.add_argument("--gap", type=int, default=6)
    ap.add_argument("--min-height", type=int, default=4300, help="竖长图最小高度，避免小图渲染异常")
    ap.add_argument("--quality", type=int, default=82)
    a = ap.parse_args()

    os.makedirs(a.out, exist_ok=True)
    frames_dir = os.path.join(a.out, "frames")
    os.makedirs(frames_dir, exist_ok=True)

    fps = f"fps=1/{a.interval},scale={a.width}:-1"
    pattern = os.path.join(frames_dir, "f%05d.jpg")
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
           "-i", a.video, "-vf", fps, "-q:v", "3", pattern]
    print("extracting frames ...")
    subprocess.run(cmd, check=True)

    files = sorted(glob.glob(os.path.join(frames_dir, "f*.jpg")))
    if not files:
        raise SystemExit("no frames extracted")
    first = Image.open(files[0])
    tw, th = first.size

    per_sheet = a.cols * a.rows
    font = find_font(34)
    n_sheets = math.ceil(len(files) / per_sheet)
    print(f"{len(files)} frames -> {n_sheets} strips ({a.cols}x{a.rows}, {tw}x{th} per cell)")

    for s in range(0, len(files), per_sheet):
        chunk = files[s:s + per_sheet]
        cw = a.cols * tw + (a.cols + 1) * a.gap
        ch = max(a.rows * th + (a.rows + 1) * a.gap, a.min_height)
        sheet = Image.new("RGB", (cw, ch), (16, 16, 16))
        draw = ImageDraw.Draw(sheet)
        for i, f in enumerate(chunk):
            idx = s + i
            r, c = divmod(i, a.cols)
            x = a.gap + c * (tw + a.gap)
            y = a.gap + r * (th + a.gap)
            im = Image.open(f).convert("RGB")
            if im.size != (tw, th):
                im = im.resize((tw, th))
            sheet.paste(im, (x, y))
            t = idx * a.interval
            label = f"#{idx + 1:03d}  {int(t) // 60:02d}:{int(t) % 60:02d}"
            draw.rectangle([x, y, x + 300, y + 44], fill=(0, 0, 0))
            draw.text((x + 8, y + 4), label, font=font, fill=(255, 230, 0))
        out = os.path.join(a.out, f"strip{s // per_sheet + 1:02d}.jpg")
        sheet.save(out, "JPEG", quality=a.quality)
        print(f"  {out}  {sheet.size}")
    print("done")


if __name__ == "__main__":
    main()
