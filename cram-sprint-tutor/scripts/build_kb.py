#!/usr/bin/env python3
"""把教材/课件（PDF、PPTX 或整页照片）建成可逐页检索、可核验页码的 Markdown 知识库。

产物目录:
  <kb>/meta.json          结构化元数据（章节、页码映射、覆盖率）
  <kb>/00-目录.md         人类可读的章节/小节页码对照表
  <kb>/chapters/chXX-*.md 按章切分的正文，每页带 <!-- page ... --> 标记
  <kb>/pages.jsonl        每页一行 JSON，供 kb_search / verify_citation 检索
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import unicodedata
import tempfile
from datetime import datetime
from pathlib import Path

try:
    import pymupdf as fitz
except ImportError:  # 旧版 PyMuPDF
    import fitz


CH_PATTERNS = [
    (re.compile(r"^\s*第\s*([一二三四五六七八九十百零〇\d]{1,4})\s*章"), "第{}章"),
    (re.compile(r"^\s*第\s*([一二三四五六七八九十百零〇\d]{1,4})\s*篇"), "第{}篇"),
    (re.compile(r"^\s*第\s*([一二三四五六七八九十百零〇\d]{1,4})\s*部分"), "第{}部分"),
    (re.compile(r"^\s*第\s*([一二三四五六七八九十百零〇\d]{1,4})\s*讲"), "第{}讲"),
    (re.compile(r"^\s*专题\s*([一二三四五六七八九十\d]{1,3})"), "专题{}"),
    (re.compile(r"^\s*Lecture\s+(\d{1,3})\b", re.I), "Lecture {}"),
    (re.compile(r"^\s*Chapter\s+(\d{1,3})\b", re.I), "Chapter {}"),
]
NUMBER_ONLY = re.compile(r"^[\s\-—–·]*(\d{1,4})[\s\-—–·]*$")
ROMAN_ONLY = re.compile(r"^[\s\-—–·]*([ivxlcdmIVXLCDM]{1,7})[\s\-—–·]*$")
HEADING_LEVEL = re.compile(r"^\s*(\d{1,2})\.(\d{1,2})(\.\d{1,2})?\s+\S")


def line_key(line: str) -> str:
    """页眉页脚归一化：去数字、空白、标点，只留文字，兼容全半角。"""
    line = unicodedata.normalize("NFKC", line)
    line = re.sub(r"[\d\s]", "", line)
    return re.sub(r"[^\w\u4e00-\u9fff]", "", line)


def is_chapter_title(line: str) -> bool:
    return any(p.match(line) for p, _ in CH_PATTERNS)


def clean_filename(text: str, limit: int = 28) -> str:
    text = re.sub(r"[\\/:*?\"<>|\n\r\t]", " ", text)
    text = re.sub(r"\s+", "-", text.strip())
    text = text.strip("-.,，。")
    return text[:limit] or "untitled"


def digits_only(line: str):
    m = NUMBER_ONLY.match(line)
    return int(m.group(1)) if m else None


def roman_only(line: str):
    m = ROMAN_ONLY.match(line)
    return m.group(1).lower() if m else None


def page_candidates(text: str):
    """返回页眉/页脚区域可能的页码候选（数字或罗马数字）。"""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    out = []
    for line in lines[:2] + lines[-2:]:
        if not line or len(line) > 24:
            continue
        d = digits_only(line)
        if d is not None and 0 < d <= 5000:
            out.append(("num", d))
            continue
        r = roman_only(line)
        if r and len(r) <= 7:
            out.append(("roman", r))
    return out


def choose_printed_pages(doc, raw_texts):
    """决定"印刷页码"的取法：自动识别 > PDF 标注 > 线性偏移。"""
    n = len(raw_texts)
    labels, detected = [], []
    for i, page in enumerate(doc):
        lab = ""
        try:
            lab = (page.get_label() or "").strip()
        except Exception:
            lab = ""
        labels.append(lab)
        cands = page_candidates(raw_texts[i])
        # 数字优先，其次罗马数字
        num = next((v for t, v in cands if t == "num"), None)
        detected.append(str(num) if num is not None else
                        next((v for t, v in cands if t == "roman"), None))

    def coverage(vals):
        return sum(1 for v in vals if v) / max(n, 1)

    def monotonic(vals):
        nums = []
        for v in vals:
            if v and str(v).isdigit():
                nums.append(int(v))
        if len(nums) < max(5, n // 4):
            return False
        bad = sum(1 for a, b in zip(nums, nums[1:]) if b <= a)
        return bad <= len(nums) * 0.05

    def numeric_ratio(vals):
        nums = [v for v in vals if v and str(v).isdigit()]
        return len(nums) / max(sum(1 for v in vals if v), 1)

    if coverage(detected) >= 0.5 and monotonic(detected) and numeric_ratio(detected) > 0.8:
        return detected, "footer"
    if coverage(labels) >= 0.9 and len(set(labels)) > n * 0.8:
        return labels, "pdf-label"
    if coverage(detected) >= 0.3:
        # 只覆盖部分页：用检测值做锚点拟合线性偏移，其余用偏移补齐
        anchors = [(i, int(v)) for i, v in enumerate(detected) if v and str(v).isdigit()]
        if anchors:
            offset = round(sum(p - i for i, p in anchors) / len(anchors))
            vals = [str(i + offset) for i in range(n)]
            for i, p in anchors:
                vals[i] = str(p)
            return vals, "anchor+offset"
    return None, "none"


def collect_margin_keys(doc):
    """按坐标找出落在页边空白带、且在多页重复出现的页眉/页脚。"""
    from collections import Counter
    counter = Counter()
    n = len(doc)
    for page in doc:
        h = page.rect.height
        try:
            blocks = page.get_text("dict")["blocks"]
        except Exception:
            continue
        for block in blocks:
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                y0, y1 = line["bbox"][1], line["bbox"][3]
                if y1 < h * 0.09 or y0 > h * 0.91:
                    txt = "".join(s.get("text", "") for s in line["spans"]).strip()
                    key = line_key(txt)
                    if 1 <= len(key) <= 40:
                        counter[key] += 1
    threshold = max(3, int(n * 0.4))
    return {k for k, c in counter.items() if c >= threshold}


def clean_text(text, noise):
    out = []
    for line in text.splitlines():
        key = line_key(line)
        stripped = line.strip()
        pure_page_no = bool(NUMBER_ONLY.match(stripped) or ROMAN_ONLY.match(stripped))
        if pure_page_no or (key and key in noise):
            continue
        out.append(line.rstrip())
    return "\n".join(out).strip("\n")


def strip_running_lines(doc, texts):
    """去掉页边重复的页眉页脚与纯页码行。"""
    noise = collect_margin_keys(doc)
    return [clean_text(t, noise) for t in texts], noise


def detect_chapters(doc, texts, printed, min_gap=4):
    n = len(texts)
    chapters = []

    toc = []
    try:
        toc = doc.get_toc(simple=True)
    except Exception:
        toc = []

    if toc:
        level1 = [t for t in toc if t[0] == 1 and t[2] and 0 < t[2] <= n]
        ch_toc = [t for t in level1 if is_chapter_title(t[1])]
        use = ch_toc if len(ch_toc) >= 2 else level1
        if 2 <= len(use) <= 40:
            pages = sorted({t[2] for t in use})
            if len(pages) >= 2 and sum(1 for a, b in zip(pages, pages[1:]) if b > a) >= len(pages) - 2:
                first_by_page = {}
                for _, title, page in use:
                    first_by_page.setdefault(page, title.strip())
                for page, title in sorted(first_by_page.items()):
                    chapters.append({"title": title, "start": page})

    if not chapters:
        for i in range(n):
            lines = [l.strip() for l in texts[i].splitlines() if l.strip()]
            head = lines[:3]
            for line in head:
                if len(line) <= 60 and is_chapter_title(line):
                    chapters.append({"title": line, "start": i + 1})
                    break
        dedup, seen = [], set()
        for c in chapters:
            if c["start"] not in seen:
                seen.add(c["start"])
                dedup.append(c)
        chapters = dedup
        # 去掉间距过近的误检（目录页常见）
        filtered = []
        for c in chapters:
            if not filtered or c["start"] - filtered[-1]["start"] >= min_gap:
                filtered.append(c)
        chapters = filtered

    if min_gap == 1 and len(chapters) > 1:
        # 课件：按"第X讲/专题/Lecture"归组，避免把每张幻灯片都当成一章
        grouped, last_key = [], None
        for c in chapters:
            m = re.match(r"^\s*(第\s*[一二三四五六七八九十百零〇\d]{1,4}\s*讲|专题\s*[一二三四五六七八九十\d]{1,3}|Lecture\s*\d+|Chapter\s*\d+)",
                         c["title"], re.I)
            key = m.group(1) if m else c["title"]
            if key != last_key:
                grouped.append(c)
                last_key = key
        chapters = grouped

    if len(chapters) < 2:
        return [{
            "no": 1, "title": "全书", "file": "chapters/ch01-全书.md",
            "pdf_start": 1, "pdf_end": n,
            "printed_start": printed[0] if printed else "1",
            "printed_end": printed[-1] if printed else str(n),
            "chars": sum(len(t) for t in texts),
        }]

    out = []
    for idx, ch in enumerate(chapters, 1):
        start = ch["start"]
        end = chapters[idx]["start"] - 1 if idx < len(chapters) else n
        if end < start:
            end = start
        title = ch["title"]
        out.append({
            "no": idx, "title": title,
            "file": f"chapters/ch{idx:02d}-{clean_filename(title)}.md",
            "pdf_start": start, "pdf_end": end,
            "printed_start": printed[start - 1] if printed else str(start),
            "printed_end": printed[end - 1] if printed else str(end),
            "chars": sum(len(t) for t in texts[start - 1:end]),
        })
    return out


def ocr_page(page, dpi=220):
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "p.png"
        page.get_pixmap(dpi=dpi).save(str(png))
        proc = subprocess.run(
            ["tesseract", str(png), "stdout", "-l", "chi_sim+eng", "--psm", "3"],
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            return ""
        return proc.stdout


def kb_dir_of(args):
    if args.out:
        return Path(args.out)
    base = Path(args.kb_root).expanduser() / args.subject
    return base / args.source_name if args.source_name else base


def load_prev_ocr(kb):
    """上次已 OCR 的页，增量补 OCR 时保留，避免重复劳动。"""
    prev = {}
    path = kb / "pages.jsonl"
    if not path.exists():
        return prev
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                p = json.loads(line)
            except json.JSONDecodeError:
                continue
            if p.get("ocr") and p.get("text"):
                prev[p["pdf"]] = p["text"]
    return prev


def convert_to_pdf(src, kb):
    """PPT/PPTX/ODP 先用 LibreOffice 转 PDF，转换结果存进知识库目录，后续取图仍可用。"""
    src = Path(src)
    if src.suffix.lower() == ".pdf":
        return src
    if src.suffix.lower() not in {".pptx", ".ppt", ".odp"}:
        sys.exit(f"不支持的格式: {src.suffix}（支持 PDF / PPTX / PPT / ODP）")
    kb.mkdir(parents=True, exist_ok=True)
    print(f"→ 正在把 {src.name} 转成 PDF …", file=sys.stderr)
    proc = subprocess.run(
        ["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(kb), str(src)],
        capture_output=True, text=True,
    )
    out = kb / (src.stem + ".pdf")
    if proc.returncode != 0 or not out.exists():
        sys.exit(f"转换失败：{proc.stderr.strip()[:300]}")
    return out


def build_from_pdf(args):
    kb = kb_dir_of(args)
    prev_ocr = load_prev_ocr(kb)
    pdf_path = convert_to_pdf(args.pdf, kb)
    doc = fitz.open(str(pdf_path))
    n = len(doc)
    raw = []
    for page in doc:
        try:
            raw.append(page.get_text("text") or "")
        except Exception:
            raw.append("")

    printed, label_source = choose_printed_pages(doc, raw)
    if args.force_offset:
        printed = [str(i + 1 + args.offset) for i in range(n)]
        label_source = "offset(forced)"
    if printed is None:
        printed = [str(i + 1 + args.offset) for i in range(n)]
        label_source = "offset"
    elif args.offset and not args.force_offset:
        print("⚠ 已识别到书上的页码，--offset 被忽略（识别结果优先）。"
              "若识别错了，请改用 --out 重建并手工核对。", file=sys.stderr)

    cleaned, noise_keys = strip_running_lines(doc, raw)

    min_chars = 10 if args.source_type == "slides" else 40
    low_text = [i + 1 for i, t in enumerate(cleaned) if len(t.strip()) < min_chars]
    ocr_targets = set()
    if args.ocr:
        if args.ocr_pages:
            for part in args.ocr_pages.split(","):
                part = part.strip()
                if "-" in part:
                    a, b = part.split("-", 1)
                    ocr_targets.update(range(int(a), int(b) + 1))
                elif part:
                    ocr_targets.add(int(part))
            # 用户给的是印刷页码时，换算成 PDF 页序
            if args.ocr_pages_are_printed:
                wifi = {p: i + 1 for i, p in enumerate(printed)}
                ocr_targets = {wifi.get(str(p), p) for p in ocr_targets}
        else:
            ocr_targets = set(low_text)

    ocr_done = []
    for idx in sorted(ocr_targets):
        if 1 <= idx <= n:
            txt = ocr_page(doc[idx - 1], dpi=args.dpi_for_ocr)
            txt = clean_text(txt, noise_keys)
            native = cleaned[idx - 1].strip()
            # 原生文本页不要用 OCR 覆盖（OCR 通常更差）；只补真正没字的扫描页
            if len(native) < 40 or len(txt.strip()) > len(native) * 1.25:
                if len(txt.strip()) > len(native):
                    cleaned[idx - 1] = txt.strip()
                    ocr_done.append(idx)

    # 保留历史 OCR 结果（本次没重做的页）
    for idx, txt in prev_ocr.items():
        if idx not in ocr_targets and 1 <= idx <= n:
            cleaned[idx - 1] = txt
            ocr_done.append(idx)
    ocr_done = sorted(set(ocr_done))

    chapters = detect_chapters(doc, cleaned, printed,
                               min_gap=1 if args.source_type == "slides" else 4)
    write_kb(args, cleaned, printed, chapters, label_source, ocr_done, low_text,
             source_name=Path(args.pdf).name, source_path=str(pdf_path.resolve()),
             sha1=hashlib.sha1(Path(args.pdf).read_bytes()).hexdigest()[:12],
             toc=doc.get_toc(simple=True) if args.with_sections else [])
    doc.close()


def build_from_images(args):
    files = sorted([p for p in Path(args.images).iterdir()
                    if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}])
    if not files:
        sys.exit("图片目录里没有 jpg/png 文件")
    texts = []
    for f in files:
        proc = subprocess.run(
            ["tesseract", str(f), "stdout", "-l", "chi_sim+eng", "--psm", "3"],
            capture_output=True, text=True,
        )
        texts.append(proc.stdout.strip() if proc.returncode == 0 else "")
    printed = []
    for f in files:
        m = re.search(r"(\d{2,4})", f.stem)
        printed.append(str(int(m.group(1))) if m else "")
    if sum(1 for p in printed if p) < len(printed) * 0.6:
        printed = [str(i + 1) for i in range(len(files))]
        label_source = "offset"
    else:
        label_source = "filename"
    chapters = [{
        "no": 1, "title": "照片页", "file": "chapters/ch01-照片页.md",
        "pdf_start": 1, "pdf_end": len(texts),
        "printed_start": printed[0], "printed_end": printed[-1],
        "chars": sum(len(t) for t in texts),
    }]
    write_kb(args, texts, printed, chapters, label_source,
             list(range(1, len(texts) + 1)), [],
             source_name=Path(args.images).name,
             source_path=str(Path(args.images).resolve()), sha1="images", toc=[])


def write_kb(args, texts, printed, chapters, label_source, ocr_done, low_text,
             source_name, source_path, sha1, toc):
    kb = kb_dir_of(args)
    kb.mkdir(parents=True, exist_ok=True)
    (kb / "chapters").mkdir(exist_ok=True)
    (kb / "concepts").mkdir(exist_ok=True)

    with open(kb / "pages.jsonl", "w", encoding="utf-8") as fh:
        for i, text in enumerate(texts, 1):
            fh.write(json.dumps({
                "pdf": i, "printed": printed[i - 1],
                "chars": len(text), "ocr": i in set(ocr_done),
                "text": text,
            }, ensure_ascii=False) + "\n")

    for ch in chapters:
        lines = [
            "---",
            f'chapter: "{ch["title"]}"',
            f'printed_pages: "{ch["printed_start"]}-{ch["printed_end"]}"',
            f'pdf_pages: "{ch["pdf_start"]}-{ch["pdf_end"]}"',
            f'source: "{source_name}"',
            "---",
            "",
            f'# {ch["title"]}',
            "",
        ]
        for i in range(ch["pdf_start"], ch["pdf_end"] + 1):
            tag = ' ocr="true"' if i in set(ocr_done) else ""
            lines.append(f'<!-- page printed="{printed[i-1]}" pdf="{i}"{tag} -->')
            lines.append(texts[i - 1].strip())
            lines.append("")
        Path(kb / ch["file"]).write_text("\n".join(lines), encoding="utf-8")

    total_chars = sum(len(t) for t in texts)
    meta = {
        "course": args.subject,
        "source_name": args.source_name or "教材",
        "source_type": args.source_type,
        "subject": args.subject,
        "title": args.title or args.subject,
        "edition": args.edition or "",
        "source": source_name,
        "source_pdf": source_path,
        "source_sha1": sha1,
        "built_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "pages": len(texts),
        "chars": total_chars,
        "chars_per_page": round(total_chars / max(len(texts), 1), 1),
        "printed_label_source": label_source,
        "ocr_pages": ocr_done,
        "low_text_pages": low_text[:40],
        "chapters": chapters,
    }
    (kb / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    # 00-目录.md
    kind = {"slides": "课件知识库", "notes": "讲义知识库"}.get(args.source_type, "教材知识库")
    out = [f'# 《{meta["title"]}》{kind}', ""]
    if args.edition:
        out.append(f'- 版本：{args.edition}')
    out += [
        f'- 科目：{args.subject}',
        f'- 来源：{args.source_name or "教材"}（{args.source_type}）',
        f'- 源文件：{source_name}',
        f'- 页数：{meta["pages"]}　字符数：{total_chars:,}　平均每页 {meta["chars_per_page"]} 字',
        f'- 印刷页码来源：{label_source}',
        "",
        "## 章节 → 页码",
        "",
        "| 章 | 标题 | 印刷页 | PDF 页 | 字数 | 文件 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for ch in chapters:
        out.append(f'| {ch["no"]} | {ch["title"]} | {ch["printed_start"]}–{ch["printed_end"]} '
                   f'| {ch["pdf_start"]}–{ch["pdf_end"]} | {ch["chars"]:,} | {ch["file"]} |')

    if toc:
        printed_by_pdf = {i: p for i, p in enumerate(printed, 1)}
        out += ["", "## 小节目录", ""]
        current = ""
        for item in toc:
            if len(item) < 3:
                continue
            lvl, title, page = item[0], str(item[1]).strip(), item[2]
            if lvl <= 3 and title and 0 < page <= len(texts):
                ch_title = next((c["title"] for c in chapters
                                 if c["pdf_start"] <= page <= c["pdf_end"]), "")
                if ch_title != current:
                    out += ["", f"### {ch_title}"]
                    current = ch_title
                indent = "  " * max(lvl - 1, 0)
                out.append(f'{indent}- {title} — P{printed_by_pdf.get(page, page)}')

    (kb / "00-目录.md").write_text("\n".join(out) + "\n", encoding="utf-8")

    summary = {
        "kb": str(kb),
        "pages": len(texts),
        "chars": total_chars,
        "chars_per_page": meta["chars_per_page"],
        "printed_label_source": label_source,
        "chapters": len(chapters),
        "ocr_pages": len(ocr_done),
        "low_text_pages": len(low_text),
        "low_text_sample": low_text[:12],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if low_text and not ocr_done:
        hint = "（课件页文字本来就少，只有整页为空才是图/扫描页）" if args.source_type == "slides" else ""
        print(f"\n⚠ 存在低文本页{hint}。用 --ocr --ocr-pages \"起-止\" 补 OCR，"
              "或用 page_image.py 渲染后直接看图。", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description="教材 PDF/照片 → 可逐页核验的 Markdown 知识库")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--pdf", help="教材 PDF 或课件 PPT/PPTX 路径（PPT 自动转 PDF）")
    src.add_argument("--images", help="整页照片目录（jpg/png，按文件名数字当页码）")
    ap.add_argument("--kb-root", default="~/教材库", help="知识库根目录，默认 ~/教材库")
    ap.add_argument("--subject", help="科目名/课程名，作为知识库目录")
    ap.add_argument("--source-name", default="教材",
                    help='来源名，默认"教材"；课件用"课件"、讲义用"讲义"')
    ap.add_argument("--source-type", default="textbook",
                    choices=["textbook", "slides", "notes"],
                    help="来源类型，决定目录标题与引用方式")
    ap.add_argument("--out", help="直接指定输出目录（覆盖 --kb-root/--subject）")
    ap.add_argument("--title", default="", help="教材书名")
    ap.add_argument("--edition", default="", help="版次/出版社/ISBN 等")
    ap.add_argument("--offset", type=int, default=0,
                    help="印刷页 = PDF页 + offset；书前有十几页前言时用负数，如 -12")
    ap.add_argument("--force-offset", action="store_true",
                    help="忽略自动识别的页码，强制按 offset 计算（页码映射校对失败时用）")
    ap.add_argument("--ocr", action="store_true", help="对低文本页做 OCR")
    ap.add_argument("--ocr-pages", default="", help='指定 OCR 页，如 "17-40,55"')
    ap.add_argument("--ocr-pages-are-printed", action="store_true",
                    help="--ocr-pages 给的是书上的印刷页码")
    ap.add_argument("--dpi-for-ocr", type=int, default=220)
    ap.add_argument("--with-sections", action="store_true", default=True,
                    help="把 PDF 书签里的二三级标题写进目录（默认开）")
    args = ap.parse_args()

    if not args.subject and not args.out:
        sys.exit("需要 --subject（科目名）或 --out（输出目录）")

    if args.pdf:
        if not Path(args.pdf).exists():
            sys.exit(f"文件不存在: {args.pdf}")
        suffix = Path(args.pdf).suffix.lower()
        if suffix in {".pptx", ".ppt", ".odp"} and args.source_type == "textbook":
            args.source_type = "slides"
            print("→ 检测到 PPT，按课件（slides）建库", file=sys.stderr)
        build_from_pdf(args)
    else:
        build_from_images(args)


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        sys.exit(0)