#!/usr/bin/env python3
"""跨来源检索一个课程的全部知识库（教材 + 课件 + 讲义）。

用法:
  course_search.py --course ~/教材库/信号与系统 --overview
  course_search.py --course ... --query "采样定理 混叠"
  course_search.py --course ... --read 课件:11
  course_search.py --course ... --read 教材:29
  course_search.py --course ... --hints          # 扫课件里的"掌握/了解/必考/不考"
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kb_search import chapter_of, snippet, term_list  # noqa: E402

TYPE_LABEL = {"textbook": "教材", "slides": "课件", "notes": "讲义"}


def discover(course):
    sources = []
    for d in sorted(p for p in course.iterdir() if p.is_dir()):
        meta_path = d / "meta.json"
        pages_path = d / "pages.jsonl"
        if not (meta_path.exists() and pages_path.exists()):
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        pages = []
        with open(pages_path, encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    pages.append(json.loads(line))
        meta["_dir"] = d
        meta["_pages"] = pages
        meta.setdefault("source_name", TYPE_LABEL.get(meta.get("source_type"), d.name))
        meta.setdefault("source_type", "textbook")
        sources.append(meta)
    return sources


def loc(meta, page):
    """统一的引用位置写法：教材 P29 / 课件 P11（第3讲第3页）。"""
    ch = chapter_of(meta, page["pdf"])
    base = f'{meta["source_name"]} P{page.get("printed") or page["pdf"]}'
    if meta["source_type"] == "slides" and ch.get("pdf_start"):
        idx = page["pdf"] - ch["pdf_start"] + 1
        base += f'（{ch["title"]} 第{idx}页）'
    elif meta["source_type"] == "textbook" and ch.get("title"):
        base += f'（{ch["title"]}）'
    return base


def resolve_page(pages, token):
    token = str(token).strip()
    if re.match(r"^L\d+-\d+$", token, re.I):
        return None  # L 形式在 cmd_read 里按章换算
    if token.lower().startswith("pdf:"):
        n = int(token.split(":", 1)[1])
        return next((p for p in pages if p["pdf"] == n), None)
    if token.isdigit():
        return next((p for p in pages if str(p.get("printed")) == token), None) or \
               next((p for p in pages if p["pdf"] == int(token)), None)
    return next((p for p in pages if str(p.get("printed")) == token), None)


def resolve_L(meta, token):
    m = re.match(r"^L(\d+)-(\d+)$", token, re.I)
    if not m:
        return None
    lec, idx = int(m.group(1)), int(m.group(2))
    chapters = meta.get("chapters", [])
    if not (1 <= lec <= len(chapters)):
        return None
    ch = chapters[lec - 1]
    target = ch["pdf_start"] + idx - 1
    if target > ch["pdf_end"]:
        return None
    return next((p for p in meta["_pages"] if p["pdf"] == target), None)


def pick_source(sources, name):
    if not name:
        return sources
    hit = [m for m in sources if name in m["source_name"] or name in m["_dir"].name
           or name == TYPE_LABEL.get(m["source_type"])]
    return hit or sources


def cmd_overview(sources):
    total_pages = sum(len(m["_pages"]) for m in sources)
    print(f'课程：{sources[0].get("course") or sources[0]["_dir"].parent.name}　'
          f'来源 {len(sources)} 个　共 {total_pages} 页')
    for m in sources:
        typ = TYPE_LABEL.get(m["source_type"], m["source_type"])
        print(f'\n[{typ}] {m["source_name"]}｜{m.get("title","")} {m.get("edition","")}')
        print(f'  {len(m["_pages"])} 页｜{m.get("chars",0):,} 字｜'
              f'平均 {m.get("chars_per_page",0)} 字/页｜章节 {len(m.get("chapters",[]))} 个')
        for ch in m.get("chapters", []):
            print(f'    {ch["title"]}  P{ch["printed_start"]}–{ch["printed_end"]}')
    print("\n检索顺序：先教材（定义/定理/页码基准），再课件（老师重点/范围）。"
          "两者冲突以教材为准，同时标注课件说法。")


def cmd_query(sources, query, limit, source_filter):
    terms = term_list(query)
    if not terms:
        sys.exit("query 为空")
    scored = []
    for m in pick_source(sources, source_filter):
        for p in m["_pages"]:
            text = p["text"]
            score, hits = 0.0, 0
            for t in terms:
                c = text.count(t)
                if c:
                    hits += 1
                    score += c * (1 + min(len(t), 8) / 8)
            if not score:
                continue
            score *= (1 + 0.6 * (hits - 1))
            score /= (1 + 0.08 * math.log10(max(p["chars"], 10)))
            scored.append((score, hits, m, p))
    scored.sort(key=lambda x: -x[0])
    shown = scored[:limit]
    if not shown:
        print(f"0 命中。关键词: {' '.join(terms)}")
        print("→ 换教材说法/同义词；确认该来源是否已建库、扫描页是否 OCR。")
        return
    print(f'命中 {len(scored)} 页（{len(sources)} 个来源）｜关键词: {" ".join(terms)}')
    for score, hits, m, p in shown:
        print(f'\n[{loc(m, p)}]  score={score:.1f} 命中词={hits}/{len(terms)}')
        print("  " + snippet(p["text"], terms))
    dist = {}
    for _, _, m, p in scored:
        dist[m["source_name"]] = dist.get(m["source_name"], 0) + 1
    print("\n来源分布: " + "　".join(f"{k}:{v}" for k, v in
                                sorted(dist.items(), key=lambda kv: -kv[1])))
    best = shown[0]
    print(f'→ 读原文: course_search.py --course <course> --read {best[2]["source_name"]}:'
          f'{best[3]["pdf"]}')


def cmd_read(sources, spec, around):
    src_name, _, page_token = spec.partition(":")
    if page_token:
        sources = pick_source(sources, src_name)
    else:
        page_token = spec
    targets = []
    for m in sources:
        p = resolve_L(m, page_token) or resolve_page(m["_pages"], page_token)
        if p:
            targets.append((m, p["pdf"]))
            continue
        rng = re.match(r"^(\d+)-(\d+)$", page_token)
        if rng:
            for t in range(int(rng.group(1)), int(rng.group(2)) + 1):
                q = resolve_page(m["_pages"], str(t))
                if q:
                    targets.append((m, q["pdf"]))
    if not targets:
        sys.exit(f"找不到页: {spec}（写法：教材:29 / 教材:29-31 / 课件:11 / 课件:L3-8）")
    seen = set()
    for m, pdf in targets:
        for q in m["_pages"]:
            key = (str(m["_dir"]), q["pdf"])
            if key in seen:
                continue
            if abs(q["pdf"] - pdf) <= around:
                seen.add(key)
                print(f'\n===== [{loc(m, q)}] PDF {q["pdf"]}'
                      f'{" | OCR" if q.get("ocr") else ""} =====')
                print(q["text"].strip() or "（本页无文字——扫描页/图片页，用 page_image.py 看图）")


def cmd_hints(sources, source_filter):
    terms = ["掌握", "熟悉", "了解", "理解", "重点", "考点", "必考", "不考",
             "不要求", "考试范围", "期末", "作业", "例题", "记住"]
    pool = [m for m in pick_source(sources, source_filter)
            if m["source_type"] in ("slides", "notes")] or sources
    rows, seen = [], set()
    for m in pool:
        for p in m["_pages"]:
            for line in p["text"].splitlines():
                line = line.strip(" ·•\t")
                if not line or len(line) > 80:
                    continue
                if not any(t in line for t in terms):
                    continue
                key = re.sub(r"\s+", "", line)
                if key in seen:
                    continue
                seen.add(key)
                rows.append((m, p, line))
    if not rows:
        print("没有扫到明确的范围信号。可以直接检索“重点/考点”或看课件目录。")
        return
    print(f"扫到 {len(rows)} 条范围/重点信号（教师原话，按来源排列）：")
    for m, p, line in rows[:60]:
        print(f'- [{loc(m, p)}] {line}')
    print("\n用法：这些句子决定“考什么”，教材决定“怎么答”。范围信号写进考前清单，"
          "不要当作教材原文引用。")


def main():
    ap = argparse.ArgumentParser(description="课程级跨来源检索（教材+课件+讲义）")
    ap.add_argument("--course", required=True, help="课程目录，如 ~/教材库/信号与系统")
    ap.add_argument("--overview", action="store_true", help="列出来源与章节")
    ap.add_argument("--query", help="跨来源检索")
    ap.add_argument("--read", help='读页：教材:29 / 课件:11 / 课件:L3-8')
    ap.add_argument("--hints", action="store_true", help="扫课件的范围/重点信号")
    ap.add_argument("--source", help="限定来源名，如 教材 / 课件")
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--around", type=int, default=0)
    args = ap.parse_args()

    course = Path(args.course).expanduser()
    if not course.exists():
        sys.exit(f"课程目录不存在: {course}")
    sources = discover(course)
    if not sources:
        sys.exit(f"{course} 下没有知识库（子目录缺 meta.json）")

    if args.overview:
        cmd_overview(sources)
    elif args.query:
        cmd_query(sources, args.query, args.limit, args.source)
    elif args.read:
        cmd_read(sources, args.read, args.around)
    elif args.hints:
        cmd_hints(sources, args.source)
    else:
        ap.print_help()


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        sys.exit(0)