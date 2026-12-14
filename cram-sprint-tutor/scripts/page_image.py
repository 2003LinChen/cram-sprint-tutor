#!/usr/bin/env python3
"""把教材某页渲染成 PNG，用于看图/OCR 兜底，以及给用户当"原文在此"的证据。

用法:
  page_image.py --kb <kb> --page 212 --out /tmp/p212.png
  page_image.py --kb <kb> --page 212-214 --out-dir /tmp/evidence
  page_image.py --kb <kb> --page pdf:226 --dpi 180 --crop
"""
import argparse
import json
import sys
from pathlib import Path

try:
    import pymupdf as fitz
except ImportError:
    import fitz


def load_pages(kb):
    pages = []
    with open(Path(kb).expanduser() / "pages.jsonl", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                pages.append(json.loads(line))
    return pages


def resolve(pages, token):
    token = token.strip()
    if token.lower().startswith("pdf:"):
        n = int(token.split(":", 1)[1])
        return next((p for p in pages if p["pdf"] == n), None)
    if token.isdigit():
        hit = next((p for p in pages if str(p.get("printed")) == token), None)
        if hit:
            return hit
        return next((p for p in pages if p["pdf"] == int(token)), None)
    return None


def trim_white(path):
    try:
        from PIL import Image, ImageChops
    except ImportError:
        return
    img = Image.open(path).convert("RGB")
    bg = Image.new("RGB", img.size, (255, 255, 255))
    diff = ImageChops.difference(img, bg)
    box = diff.getbbox()
    if box:
        pad = 12
        box = (max(box[0] - pad, 0), max(box[1] - pad, 0),
               min(box[2] + pad, img.width), min(box[3] + pad, img.height))
        img.crop(box).save(path)


def main():
    ap = argparse.ArgumentParser(description="渲染教材页为图片")
    ap.add_argument("--kb", required=True)
    ap.add_argument("--page", required=True, help='印刷页 212 / 范围 212-214 / pdf:226')
    ap.add_argument("--out", help="单页输出路径")
    ap.add_argument("--out-dir", help="多页输出目录")
    ap.add_argument("--dpi", type=int, default=170)
    ap.add_argument("--crop", action="store_true", help="裁掉白边")
    args = ap.parse_args()

    pages = load_pages(args.kb)
    meta = json.loads((Path(args.kb).expanduser() / "meta.json").read_text(encoding="utf-8"))
    pdf_path = Path(meta.get("source_pdf") or "")
    if not pdf_path.is_absolute():
        pdf_path = Path(args.kb).expanduser() / pdf_path
    if not pdf_path.exists():
        sys.exit(f"找不到源 PDF：{pdf_path}（meta.json 里的 source_pdf 字段）")

    spec = args.page
    if "-" in spec and not spec.lower().startswith("pdf:"):
        a, b = spec.split("-", 1)
        targets = []
        for i in range(int(a), int(b) + 1):
            p = resolve(pages, str(i))
            if p:
                targets.append(p)
    else:
        p = resolve(pages, spec)
        if not p:
            sys.exit(f"找不到页 {spec}")
        targets = [p]

    if pdf_path.is_dir():
        imgs = sorted([f for f in pdf_path.iterdir()
                       if f.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}])
        out_dir = Path(args.out_dir) if args.out_dir else None
        for p in targets:
            src_img = imgs[p["pdf"] - 1]
            out = Path(args.out) if (args.out and len(targets) == 1) else \
                (out_dir / f'p{p.get("printed") or p["pdf"]}_pdf{p["pdf"]}{src_img.suffix}')
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(src_img.read_bytes())
            if args.crop:
                trim_white(str(out))
            print(f'印刷 P{p.get("printed")} / PDF {p["pdf"]} → {out}')
        return

    doc = fitz.open(str(pdf_path))
    out_dir = Path(args.out_dir) if args.out_dir else None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
    for p in targets:
        out = Path(args.out) if (args.out and len(targets) == 1) else \
            (out_dir / f'p{p.get("printed") or p["pdf"]}_pdf{p["pdf"]}.png')
        out.parent.mkdir(parents=True, exist_ok=True)
        page = doc[p["pdf"] - 1]
        page.get_pixmap(dpi=args.dpi).save(str(out))
        if args.crop:
            trim_white(str(out))
        print(f'印刷 P{p.get("printed")} / PDF {p["pdf"]} → {out}')
    doc.close()


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        sys.exit(0)