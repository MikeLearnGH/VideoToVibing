"""对一目录的视频帧做中文 OCR，输出 jsonl + 按时间分组的 digest。

关键坑：Windows 控制台是 GBK，直接 print 中文会全部乱码。
所有中文结果一律写 UTF-8 文件，再用 Read 读取。控制台只输出 ASCII 进度。

用法:
  <venv-python> ocr_frames.py --frames <帧目录> --out <结果.jsonl> [--interval 3] [--min-score 0.45]

产物:
  <out>.jsonl                每行 {"t":秒, "text":..., "x":..,"y":..,"score":..}
  <out 同名>_digest.txt       按时间戳分组的易读版
"""
import argparse
import glob
import json
import os


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--interval", type=float, default=3.0)
    ap.add_argument("--min-score", type=float, default=0.45)
    a = ap.parse_args()

    from rapidocr_onnxruntime import RapidOCR
    engine = RapidOCR()

    files = sorted(glob.glob(os.path.join(a.frames, "*.jpg")) +
                   glob.glob(os.path.join(a.frames, "*.png")))
    if not files:
        raise SystemExit("no frames found")

    rows = []
    for i, f in enumerate(files):
        res, _ = engine(f)
        if res:
            for box, text, score in res:
                try:
                    sc = float(score)
                except Exception:
                    sc = 0.0
                if sc < a.min_score or not text.strip():
                    continue
                ys = [p[1] for p in box]
                xs = [p[0] for p in box]
                rows.append({
                    "t": round(i * a.interval, 1),
                    "text": text.strip(),
                    "x": round(sum(xs) / 4),
                    "y": round(sum(ys) / 4),
                    "score": round(sc, 2),
                })
        if i % 10 == 0:
            print(f"{i + 1}/{len(files)}", flush=True)

    rows.sort(key=lambda r: (r["t"], r["y"], r["x"]))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    base, _ = os.path.splitext(a.out)
    by_t = {}
    for r in rows:
        by_t.setdefault(r["t"], []).append(r)
    with open(base + "_digest.txt", "w", encoding="utf-8") as fh:
        for t in sorted(by_t):
            items = sorted(by_t[t], key=lambda r: (r["y"], r["x"]))
            fh.write(f"[{int(t) // 60:02d}:{int(t) % 60:02d}] " +
                     " / ".join(i["text"] for i in items) + "\n")

    print(f"done: {len(rows)} text lines -> {a.out} + digest")


if __name__ == "__main__":
    main()
