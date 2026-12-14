#!/usr/bin/env python3
"""在教材知识库里检索、读页、看目录/统计。

用法示例:
  kb_search.py --kb ~/教材库/信号与系统 --stats
  kb_search.py --kb ... --outline
  kb_search.py --kb ... --query "采样定理 混叠"
  kb_search.py --kb ... --read 45-47
  kb_search.py --kb ... --read pdf:61
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path


def load(kb):
    kb = Path(kb).expanduser()
    meta_path = kb / "meta.json"
    if not meta_path.exists():
        sys.exit(f"不是有效知识库（缺 meta.json）: {kb}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    pages = []
    with open(kb / "pages.jsonl", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                pages.append(json.loads(line))
    return kb, meta, pages


def term_list(query):
    parts = [p for p in re.split(r"[\s,，、;；]+", query) if p]
    return parts


def snippet(text, terms, width=70):
    flat = re.sub(r"\s+", " ", text)
    pos = -1
    for t in terms:
        p = flat.find(t)
        if p >= 0 and (pos < 0 or p < pos):
            pos = p
    if pos < 0:
        return flat[: width * 2].strip()
    start = max(0, pos - width // 2)
    end = min(len(flat), pos + width * 3 // 2)
    s = flat[start:end].strip()
    return ("…" if start > 0 else "") + s + ("…" if end < len(flat) else "")


def chapter_of(meta, pdf_page):
    for ch in meta.get("chapters", []):
        if ch["pdf_start"] <= pdf_page <= ch["pdf_end"]:
            return ch
    return {"no": 0, "title": "?", "file": ""}


def resolve_page(pages, token, printed_index):
    token = token.strip()
    if token.lower().startswith("pdf:"):
        n = int(token.split(":", 1)[1])
        return next((p for p in pages if p["pdf"] == n), None)
    if token.isdigit():
        n = int(token)
        if str(n) in printed_index:
            return printed_index[str(n)]
        return next((p for p in pages if p["pdf"] == n), None)
    return next((p for p in pages if str(p.get("printed")) == token), None)


def build_printed_index(pages):
    idx = {}
    for p in pages:
        key = str(p.get("printed") or "")
        if key and key not in idx:
            idx[key] = p
    return idx


def cmd_stats(meta, pages):
    chars = sum(p["chars"] for p in pages)
    low = [p for p in pages if p["chars"] < 40]
    ocr = [p for p in pages if p.get("ocr")]
    print(f'《{meta["title"]}》 {meta.get("edition","")}')
    print(f'知识库: {meta.get("subject","")}　建库: {meta.get("built_at","")}')
    print(f'页数 {len(pages)}｜字符 {chars:,}｜平均 {chars/max(len(pages),1):.0f} 字/页')
    print(f'印刷页码来源: {meta.get("printed_label_source")}')
    print(f'章节 {len(meta.get("chapters", []))} 个｜已 OCR {len(ocr)} 页｜低文本页 {len(low)} 页')
    if low:
        print("低文本页样例: " + ", ".join(f'PDF{p["pdf"]}(印刷{p.get("printed")})' for p in low[:10]))
        print("→ 这些页要么是扫描页，要么是图/表。读之前先用 page_image.py 渲染确认。")
    print("\n章节:")
    for ch in meta.get("chapters", []):
        print(f'  ch{ch["no"]:02d} {ch["title"]}  P{ch["printed_start"]}–{ch["printed_end"]}'
              f'  (PDF {ch["pdf_start"]}–{ch["pdf_end"]}, {ch["chars"]:,} 字)')


def cmd_outline(kb):
    path = Path(kb) / "00-目录.md"
    print(path.read_text(encoding="utf-8"))


def cmd_read(pages, meta, spec, around):
    printed_index = build_printed_index(pages)
    target = None
    m = re.match(r"^L(\d+)-(\d+)$", spec.strip(), re.I)
    if m:
        lec, idx = int(m.group(1)), int(m.group(2))
        chapters = meta.get("chapters", [])
        if 1 <= lec <= len(chapters):
            ch = chapters[lec - 1]
            pdf = ch["pdf_start"] + idx - 1
            if pdf <= ch["pdf_end"]:
                target = next((p for p in pages if p["pdf"] == pdf), None)
        if not target:
            sys.exit(f"找不到 {spec}（第 {lec} 讲没有第 {idx} 页）")
        spec = f'pdf:{target["pdf"]}'
    tokens = spec.split("-") if "-" in spec and ":" not in spec.split("-")[0] else [spec]
    if len(tokens) == 2:
        try:
            a, b = int(tokens[0]), int(tokens[1])
            want = list(range(a, b + 1))
        except ValueError:
            want = [tokens[0]]
    else:
        want = tokens
    targets = []
    for t in want:
        p = resolve_page(pages, str(t), printed_index)
        if p:
            targets.append(p)
    if not targets:
        sys.exit(f"找不到页: {spec}　（用 --stats 看页码范围；PDF 页序用 pdf:61 指定）")
    for p in targets:
        lo = max(1, p["pdf"] - around)
        hi = min(len(pages), p["pdf"] + around)
        for q in pages:
            if lo <= q["pdf"] <= hi:
                ch = chapter_of(meta, q["pdf"])
                print(f'\n===== [{ch["title"]}] 印刷 P{q.get("printed")} | PDF {q["pdf"]}'
                      f'{" | OCR" if q.get("ocr") else ""} =====')
                print(q["text"].strip() or "（本页无可提取文字——扫描页，用 page_image.py 看图）")


def cmd_query(pages, meta, query, limit, chapter_filter):
    terms = term_list(query)
    if not terms:
        sys.exit("query 为空")
    scored = []
    for p in pages:
        if chapter_filter:
            ch = chapter_of(meta, p["pdf"])
            if chapter_filter.lower() not in (ch["title"] + f'ch{ch["no"]}').lower():
                continue
        text = p["text"]
        score = 0.0
        hits = 0
        for t in terms:
            c = text.count(t)
            if c:
                hits += 1
                score += c * (1 + min(len(t), 8) / 8)
        if score == 0:
            continue
        # 命中词种数加成；长页轻微惩罚
        score *= (1 + 0.6 * (hits - 1))
        score /= (1 + 0.08 * math.log10(max(p["chars"], 10)))
        scored.append((score, hits, p))
    scored.sort(key=lambda x: -x[0])
    shown = scored[:limit]
    if not shown:
        print(f"0 命中。关键词: {' '.join(terms)}")
        print("→ 换同义词/教材说法再搜；若整本书都搜不到，先确认这一章是否已 OCR。")
        return
    print(f"命中 {len(scored)} 页（库共 {len(pages)} 页）｜关键词: {' '.join(terms)}")
    for score, hits, p in shown:
        ch = chapter_of(meta, p["pdf"])
        print(f'\n[{ch["title"]}] 印刷 P{p.get("printed")} / PDF {p["pdf"]}'
              f'  score={score:.1f} 命中词={hits}/{len(terms)}')
        print("  " + snippet(p["text"], terms))
    dist = {}
    for _, _, p in scored:
        ch = chapter_of(meta, p["pdf"])
        dist[ch["title"]] = dist.get(ch["title"], 0) + 1
    print("\n章节分布: " + "　".join(f"{k}:{v}" for k, v in
                                sorted(dist.items(), key=lambda kv: -kv[1])[:8]))
    print(f'→ 读原文: kb_search.py --kb <kb> --read {shown[0][2]["pdf"]}  (或用印刷页 {shown[0][2].get("printed")})')


def main():
    ap = argparse.ArgumentParser(description="教材知识库检索/读页")
    ap.add_argument("--kb", required=True)
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--outline", action="store_true")
    ap.add_argument("--query")
    ap.add_argument("--read", help='页码或范围，如 45 / 45-47 / pdf:61')
    ap.add_argument("--around", type=int, default=0, help="读页时前后各多读几页")
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--chapter", help="限定章节，如 第3章 / ch03")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    kb, meta, pages = load(args.kb)
    if args.stats:
        cmd_stats(meta, pages)
    elif args.outline:
        cmd_outline(kb)
    elif args.read:
        cmd_read(pages, meta, args.read, args.around)
    elif args.query:
        cmd_query(pages, meta, args.query, args.limit, args.chapter)
    else:
        ap.print_help()


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        sys.exit(0)