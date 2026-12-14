#!/usr/bin/env python3
"""核验"某段原文确实在教材第 N 页"——写答案前的强制关卡。

用法:
  verify_citation.py --kb <kb> --page 212 --quote "若系统函数的所有极点位于单位圆内"
  verify_citation.py --kb <kb> --batch cites.json
  cites.json: [{"page":"212","quote":"...","id":"Q3"}, ...]

判定: PASS(≥0.92) 可直接引用 / WEAK(0.70–0.92) 改写后再引 / FAIL 页码或原文有误。
FAIL 时自动全库找最接近的一页，直接告诉你该引哪里。
"""
import argparse
import json
import re
import sys
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

PUNCT = re.compile(r"[\s，。、；：？！“”‘’（）《》〈〉【】…—－·,.;:!?\"'()\[\]{}<>/\\|`~^*_+=#@$%&]")


def norm(text):
    text = unicodedata.normalize("NFKC", text or "")
    text = text.replace("\u3000", " ")
    return PUNCT.sub("", text).lower()


def load_pages(kb):
    kb = Path(kb).expanduser()
    pages = []
    with open(kb / "pages.jsonl", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                pages.append(json.loads(line))
    return kb, pages


def resolve(pages, token, meta=None):
    token = str(token).strip()
    m = re.match(r"^L(\d+)-(\d+)$", token, re.I)
    if m and meta:
        lec, idx = int(m.group(1)), int(m.group(2))
        chapters = meta.get("chapters", [])
        if 1 <= lec <= len(chapters):
            ch = chapters[lec - 1]
            pdf = ch["pdf_start"] + idx - 1
            if pdf <= ch["pdf_end"]:
                return next((p for p in pages if p["pdf"] == pdf), None)
        return None
    if token.lower().startswith("pdf:"):
        n = int(token.split(":", 1)[1])
        return next((p for p in pages if p["pdf"] == n), None)
    if token.isdigit():
        hit = next((p for p in pages if str(p.get("printed")) == token), None)
        if hit:
            return hit
        return next((p for p in pages if p["pdf"] == int(token)), None)
    return next((p for p in pages if str(p.get("printed")) == token), None)


def coverage(quote_norm, page_norm):
    """返回 (覆盖率, 引文内最大连续缺口)。缺口大说明是转述/跳字，不是逐字原文。"""
    if not quote_norm:
        return 0.0, 0
    sm = SequenceMatcher(None, quote_norm, page_norm, autojunk=False)
    blocks = [b for b in sm.get_matching_blocks() if b.size]
    matched = sum(b.size for b in blocks)
    # 在"页"的坐标上量缺口：引文跳过了页内文字，说明不是逐字连摘
    max_gap, prev_end = 0, None
    for b in blocks:
        if prev_end is not None:
            max_gap = max(max_gap, b.b - prev_end)
        prev_end = b.b + b.size
    return matched / len(quote_norm), max_gap


def best_window(quote_norm, page_text):
    """取出页内与引文最接近的原始片段，便于人眼确认。"""
    flat = re.sub(r"\s+", " ", page_text)
    nq = len(quote_norm)
    if nq == 0 or not flat:
        return ""
    win = max(nq, 10)
    step = max(1, win // 4)
    best, best_ratio = "", 0.0
    for i in range(0, max(len(flat) - win + 1, 1), step):
        seg = norm(flat[i:i + win + 20])
        r = SequenceMatcher(None, quote_norm, seg, autojunk=False).ratio()
        if r > best_ratio:
            best_ratio, best = r, flat[max(0, i - 10): i + win + 20]
    return best.strip()


def global_search(pages, quote_norm):
    """全库粗筛：按引文 6-gram 命中数找最可能的页，再做精算。"""
    q = quote_norm
    grams = {q[i:i + 6] for i in range(max(len(q) - 5, 1))}
    if not grams:
        return None, 0.0, 0
    best, best_cov, best_gap = None, 0.0, 0
    for p in pages:
        pn = norm(p["text"])
        if not pn:
            continue
        hit = sum(1 for g in grams if g in pn)
        if hit < len(grams) * 0.2:
            continue
        cov, gap = coverage(q, pn)
        if cov > best_cov:
            best, best_cov, best_gap = p, cov, gap
    return best, best_cov, best_gap


def judge(cov, gap, length):
    """逐字原文要求：覆盖率高，且中间不能大段跳字。"""
    allowed_gap = max(3, int(length * 0.04))
    if cov >= 0.92 and gap <= allowed_gap:
        return "PASS"
    if cov >= 0.70:
        return "WEAK"
    return "FAIL"


def check_one(pages, page_token, quote, meta=None):
    nq = norm(quote)
    page = resolve(pages, page_token, meta)
    result = {"page": str(page_token), "quote": quote, "coverage": 0.0, "verdict": "FAIL"}
    if page:
        cov, gap = coverage(nq, norm(page["text"]))
        result.update({
            "coverage": round(cov, 3),
            "gap": gap,
            "verdict": judge(cov, gap, len(nq)),
            "printed": page.get("printed"),
            "pdf": page["pdf"],
            "match": best_window(nq, page["text"]),
        })
    if result["verdict"] != "PASS":
        best, cov, gap = global_search(pages, nq)
        if best is not None and cov > result["coverage"]:
            result["suggest"] = {"printed": best.get("printed"), "pdf": best["pdf"],
                                 "coverage": round(cov, 3), "gap": gap,
                                 "verdict": judge(cov, gap, len(nq)),
                                 "match": best_window(nq, best["text"])}
    return result


def show(result, prefix=""):
    if "pdf" in result:
        loc = f'印刷 P{result.get("printed")} / PDF {result["pdf"]}'
    else:
        loc = f'页 {result["page"]}（不存在）'
    print(f'{prefix}{result["verdict"]}  {loc}  相似度 {result["coverage"]:.2f}'
          + (f'  页内缺口 {result["gap"]} 字' if result.get("gap") else ""))
    if result.get("match"):
        print(f'   页内最接近: {result["match"][:160]}')
    sug = result.get("suggest")
    if sug:
        print(f'   ↳ 全库最接近: 印刷 P{sug["printed"]} / PDF {sug["pdf"]} '
              f'相似度 {sug["coverage"]:.2f} ({sug["verdict"]})')
        if sug.get("match"):
            print(f'     {sug["match"][:160]}')
    if result["verdict"] == "PASS":
        print("   → 可以引用")
    elif result["verdict"] == "WEAK":
        print("   → 意思接近但字面不同：改成自己的话，或按上面建议页重新摘原文")
    else:
        print("   → 不要引用这段。按建议页重找，找不到就标「未覆盖」或「课件补充」")


def main():
    ap = argparse.ArgumentParser(description="校验引文是否真在第 N 页")
    ap.add_argument("--kb", required=True)
    ap.add_argument("--page")
    ap.add_argument("--quote")
    ap.add_argument("--batch", help="JSON 文件: [{page, quote, id}]")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    kb, pages = load_pages(args.kb)
    meta = {}
    meta_path = Path(kb) / "meta.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))

    if args.batch:
        items = json.loads(Path(args.batch).read_text(encoding="utf-8"))
        out = []
        for it in items:
            r = check_one(pages, it.get("page"), it.get("quote", ""), meta)
            r["id"] = it.get("id", "")
            out.append(r)
            if args.json:
                continue
            show(r, prefix=f'[{r["id"]}] ' if r["id"] else "")
            print()
        if args.json:
            print(json.dumps(out, ensure_ascii=False, indent=2))
        fails = [r for r in out if r["verdict"] == "FAIL"]
        print(f'共 {len(out)} 条：PASS {sum(1 for r in out if r["verdict"]=="PASS")}，'
              f'WEAK {sum(1 for r in out if r["verdict"]=="WEAK")}，FAIL {len(fails)}')
        sys.exit(1 if fails else 0)

    if not args.page or not args.quote:
        ap.error("需要 --page 和 --quote，或用 --batch")

    r = check_one(pages, args.page, args.quote, meta)
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        show(r)
    sys.exit(0 if r["verdict"] == "PASS" else 1)


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        sys.exit(0)