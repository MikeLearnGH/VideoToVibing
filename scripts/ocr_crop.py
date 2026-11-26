"""对单帧（可裁剪、可放大）做中文 OCR。用于代码截图、地址栏、密集文档等整帧 OCR 漏字的情况。

结果写 UTF-8 文件（Windows 控制台打印中文会乱码），控制台只输出 ASCII。

用法:
  <venv-python> ocr_crop.py --frame <图片> --out <结果.txt> [--scale 2] [--box left,top,right,bottom] [--min-score 0.3]

输出格式（按 y 排序）:  y  坐标  [置信度] 文本
"""
import argparse
import os

import numpy as np
from PIL import Image


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--frame", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--scale", type=float, default=2.0, help="放大倍数（文字小就 2~4）")
    ap.add_argument("--box", default=None, help="left,top,right,bottom 像素，留空=整帧")
    ap.add_argument("--min-score", type=float, default=0.3)
    a = ap.parse_args()

    from rapidocr_onnxruntime import RapidOCR
    engine = RapidOCR()

    im = Image.open(a.frame).convert("RGB")
    if a.box:
        l, t, r, b = (int(v) for v in a.box.split(","))
        im = im.crop((l, t, r, b))
    if a.scale and a.scale != 1.0:
        im = im.resize((int(im.width * a.scale), int(im.height * a.scale)), Image.LANCZOS)

    res, _ = engine(np.array(im))
    lines = [f"frame: {a.frame}  crop: {a.box or 'full'}  scale: {a.scale}  size: {im.size}"]
    if not res:
        lines.append("(no text)")
    else:
        items = []
        for box, text, score in res:
            try:
                sc = float(score)
            except Exception:
                sc = 0.0
            if sc < a.min_score or not text.strip():
                continue
            ys = [p[1] for p in box]
            xs = [p[0] for p in box]
            items.append((round(sum(ys) / 4), round(sum(xs) / 4), text.strip(), round(sc, 2)))
        items.sort()
        for y, x, text, sc in items:
            lines.append(f"y{y:5d} x{x:5d} [{sc}] {text}")

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"done: {a.out} ({len(lines) - 1} lines)")


if __name__ == "__main__":
    main()
