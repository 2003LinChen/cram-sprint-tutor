#!/usr/bin/env python3
"""查看/生成一个课程的知识库总览（教材 + 课件 + 讲义多来源）。

用法:
  course_status.py --course ~/教材库/信号与系统
  course_status.py --course ~/教材库/信号与系统 --write
  course_status.py --subject 信号与系统            # 用默认 ~/教材库
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path


def load_sources(course):
    items = []
    for d in sorted(p for p in course.iterdir() if p.is_dir()):
        meta_path = d / "meta.json"
        if not meta_path.exists():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        meta["_dir"] = d
        items.append(meta)
    return items


def main():
    ap = argparse.ArgumentParser(description="课程知识库总览")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--course", help="课程目录，如 ~/教材库/信号与系统")
    src.add_argument("--subject", help="课程名（配合 --kb-root）")
    ap.add_argument("--kb-root", default="~/教材库")
    ap.add_argument("--write", action="store_true", help="写入 00-课程总览.md")
    args = ap.parse_args()

    course = Path(args.course).expanduser() if args.course else \
        Path(args.kb_root).expanduser() / args.subject
    if not course.exists():
        raise SystemExit(f"目录不存在: {course}")

    items = load_sources(course)
    if not items:
        raise SystemExit(f"{course} 下还没有知识库（子目录里没有 meta.json）")

    lines = [f"# {course.name} · 知识库总览", ""]
    lines.append(f'生成时间：{datetime.now().strftime("%Y-%m-%d %H:%M")}')
    lines += ["", "| 来源 | 类型 | 页数 | 字/页 | 章节 | 低文本页 | 建库时间 | 目录 |",
              "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for m in items:
        typ = {"textbook": "教材", "slides": "课件", "notes": "讲义"}.get(
            m.get("source_type"), m.get("source_type", ""))
        lines.append(
            f'| {m.get("source_name", "")} | {typ} | {m.get("pages", "")} | '
            f'{m.get("chars_per_page", "")} | {len(m.get("chapters", []))} | '
            f'{len(m.get("low_text_pages", []))} | {m.get("built_at", "")} | '
            f'{m["_dir"].name}/ |')

    lines += ["", "## 引用格式", ""]
    has_textbook = any(m.get("source_type") == "textbook" for m in items)
    has_slides = any(m.get("source_type") == "slides" for m in items)
    if has_textbook:
        lines.append("- 教材：「……」（教材 P212，PDF 第 226 页）")
    if has_slides:
        lines.append("- 课件：「……」（课件 P15，第 3 讲第 8 页）")
    lines += ["", "## 检索顺序", "",
              "1. 用 course_search.py 跨来源搜，看命中落在教材还是课件。",
              "2. 读原文时教材优先：定义、公式、推导以教材为基准。",
              "3. 课件用于确认老师强调到哪一步、考不考；两者冲突以教材为准，并注明课件写法。",
              "4. 两边都没有：标 ❌ 未覆盖，不作为原文引用。"]

    materials = []
    for sub, pattern in [("concepts", "*.md"), ("questions", "*.md"), ("reports", "*.md")]:
        d = course / sub
        if d.exists():
            files = sorted(d.glob(pattern))
            if files:
                materials.append(f'- {sub}/：{len(files)} 个文件（{", ".join(f.name for f in files[:3])}'
                                 + ("…" if len(files) > 3 else "") + "）")
    if (course / "mistakes.md").exists():
        materials.append("- mistakes.md：错题本")
    if materials:
        lines += ["", "## 已有材料", ""] + materials
    else:
        lines += ["", "## 已有材料", "", "- 暂无概念卡/题目/报告。"]

    text = "\n".join(lines) + "\n"
    print(text)

    if args.write:
        (course / "00-课程总览.md").write_text(text, encoding="utf-8")
        print(f"已写入 {course / '00-课程总览.md'}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        sys.exit(0)