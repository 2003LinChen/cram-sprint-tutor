#!/usr/bin/env python3
"""生成一套可用于演示的假教材 + 假课件（纯合成，无版权问题）。

用法:
    python3 examples/make_demo.py [输出目录]

默认输出到 /tmp/cram-demo：
    信号与系统_第三版.pdf   37 页，含封面、罗马页码前言、3 章、1 页扫描页
    信号与系统_课件.pdf     13 页 16:9 幻灯片，按"第X讲"组织
"""
import sys
from pathlib import Path

import pymupdf as fitz

FONT = "china-s"
W, H = 595, 842


def new_page(doc, header=""):
    page = doc.new_page(width=W, height=H)
    if header:
        page.insert_text((72, 60), header, fontsize=9, fontname=FONT, color=(0.4, 0.4, 0.4))
    return page


def body(page, lines, y=100, size=11, step=20):
    for line in lines:
        page.insert_text((72, y), line, fontsize=size, fontname=FONT)
        y += step
    return y


def pageno(page, n):
    text = str(n)
    page.insert_text((W / 2 - len(text) * 3, H - 45), text, fontsize=10, fontname=FONT)


def build_textbook(path):
    doc = fitz.open()

    cover = doc.new_page(width=W, height=H)
    cover.insert_text((150, 260), "信号与系统", fontsize=30, fontname=FONT)
    cover.insert_text((170, 310), "（第三版）", fontsize=16, fontname=FONT)
    cover.insert_text((150, 380), "主编 张某某", fontsize=12, fontname=FONT)
    cover.insert_text((150, 410), "高等教育出版社", fontsize=12, fontname=FONT)

    p = new_page(doc, "信号与系统（第三版）")
    body(p, ["前言", "本书为电子信息类专业基础课教材，第三版对例题与习题做了较大幅度修订。",
             "全书共三章，建议学时 64 学时。"], y=120)
    pageno(p, "i")

    p = new_page(doc, "信号与系统（第三版）")
    body(p, ["目录", "第1章 信号与系统概述 ……………………… 1",
             "第2章 连续时间系统的时域分析 …………… 11",
             "第3章 傅里叶变换与频域分析 ……………… 23"], y=120)
    pageno(p, "ii")

    chapters = [
        ("第1章 信号与系统概述", [
            ("1.1 信号的分类", ["信号可以按时间连续性分为连续时间信号与离散时间信号。",
                              "按周期性可分为周期信号与非周期信号，周期信号满足 f(t)=f(t+T)。"]),
            ("1.2 基本信号", ["单位阶跃信号 u(t) 在 t=0 处发生跳变，其值为 1（t>0）。",
                            "单位冲激信号 δ(t) 的面积为 1，且满足筛分性质。"]),
            ("1.3 系统的性质", ["线性系统同时满足齐次性与可加性，二者合称叠加性。",
                              "时不变系统的输入延迟会导致输出同样延迟，即 y(t-t0)=T[x(t-t0)]。"]),
        ]),
        ("第2章 连续时间系统的时域分析", [
            ("2.1 冲激响应与阶跃响应", ["冲激响应 h(t) 是系统在单位冲激输入下的零状态响应。",
                                    "阶跃响应 g(t) 与冲激响应满足 g(t) 为 h(t) 的积分。"]),
            ("2.2 卷积积分", ["两个信号的卷积定义为 y(t)=∫x(τ)h(t-τ)dτ。",
                            "卷积运算满足交换律、结合律与分配律。"]),
            ("2.3 系统稳定性判据", ["若系统的冲激响应绝对可积，即 ∫|h(t)|dt 收敛，则系统稳定。",
                                "因果系统的冲激响应在 t<0 时恒为零，这是因果性的时域判据。"]),
        ]),
        ("第3章 傅里叶变换与频域分析", [
            ("3.1 傅里叶级数", ["周期信号可以展开为三角级数，各次谐波频率为基频的整数倍。",
                              "傅里叶系数由信号在一个周期内的积分确定。"]),
            ("3.2 傅里叶变换性质", ["时移性质表明，信号在时域延迟 t0 对应频域乘以 e^{-jωt0}。",
                                 "频移性质表明，时域乘以 e^{jω0t} 对应频谱右移 ω0。",
                                 "卷积定理指出，时域卷积对应频域相乘。"]),
            ("3.3 采样定理", ["对最高频率为 fm 的带限信号，采样频率必须大于 2fm 才能无失真恢复。",
                            "当采样频率低于 2fm 时，频谱发生混叠，无法由采样值恢复原信号。",
                            "工程上常取采样频率为 2.5 至 5 倍最高频率，以留出滤波器过渡带。"]),
            ("3.4 习题选讲", ["习题 3-7：求矩形脉冲的频谱，结果为一抽样函数形式。",
                            "习题 3-9：说明采样定理的物理意义，并解释频谱混叠现象。"]),
        ]),
    ]

    printed, pdf_no = 1, 4
    for ch_title, sections in chapters:
        per = 10 // len(sections) if ch_title.startswith("第1") else 12 // len(sections)
        for si, (sec_title, paras) in enumerate(sections):
            for k in range(per):
                p = new_page(doc, "信号与系统（第三版）")
                y = 100
                if k == 0:
                    p.insert_text((72, y), ch_title, fontsize=16, fontname=FONT)
                    y += 32
                    p.insert_text((72, y), sec_title, fontsize=13, fontname=FONT)
                    y += 26
                elif k == 1:
                    p.insert_text((72, y), sec_title, fontsize=13, fontname=FONT)
                    y += 26
                lines = paras if k < 2 else paras + [
                    f"本节说明：{sec_title}的基本概念与工程含义。",
                    "例：设输入为 f(t)，输出为 y(t)，二者关系可由系统函数描述。",
                    "读者应注意区分时域方法与频域方法的适用范围。",
                ]
                body(p, lines, y=y)
                pageno(p, printed)
                printed += 1
                pdf_no += 1

    # 模拟一页扫描件：把某一页渲染成图片贴回去，制造"无文字层"的页
    src = doc[29]
    pix = src.get_pixmap(dpi=150)
    p = doc.new_page(width=W, height=H)
    p.insert_image(fitz.Rect(0, 0, W, H), pixmap=pix)
    pageno(p, printed)

    doc.set_toc([[1, "第1章 信号与系统概述", 4],
                 [1, "第2章 连续时间系统的时域分析", 14],
                 [1, "第3章 傅里叶变换与频域分析", 26]])
    doc.save(str(path))
    doc.close()


def build_slides(path):
    doc = fitz.open()
    sw, sh = 960, 540
    lectures = [
        ("第1讲 信号与系统导论", [
            ("本讲提纲", ["信号的概念", "系统的分类", "课程考核方式"]),
            ("1.1 什么是信号", ["信号是信息的载体", "按时间连续性分为连续与离散信号"]),
            ("1.2 系统的分类", ["线性与非线性", "时变与时不变", "因果与非因果"]),
            ("1.3 课程要求", ["掌握：信号的基本运算、系统性质判断", "了解：信号处理的发展历史",
                          "不考：数学推导细节"]),
        ]),
        ("第2讲 卷积与系统响应", [
            ("本讲重点", ["卷积积分", "冲激响应", "稳定性判据（期末必考）"]),
            ("2.1 冲激响应", ["定义：单位冲激输入下的零状态响应", "h(t) 完全描述 LTI 系统"]),
            ("2.2 卷积积分", ["y(t)=∫x(τ)h(t-τ)dτ", "卷积满足交换律、结合律"]),
            ("2.3 稳定性", ["冲激响应绝对可积则系统稳定", "例题：判断 h(t)=e^{-2t}u(t) 的稳定性"]),
        ]),
        ("第3讲 采样定理", [
            ("本讲重点", ["采样定理（计算题必考）", "频谱混叠现象", "工程取值 2.5~5 倍"]),
            ("3.1 采样定理", ["fs > 2fm 才能无失真恢复", "fm 为信号最高频率"]),
            ("3.2 频谱混叠", ["fs < 2fm 时高频分量搬到低频", "无法通过滤波恢复"]),
            ("3.3 例题", ["给定 fm=4kHz，求最小采样频率", "答案：8kHz"]),
            ("作业", ["习题 3-2、3-5", "下周交"]),
        ]),
    ]
    toc = []
    for title, slides in lectures:
        toc.append([1, title, doc.page_count + 1])
        for st, bullets in slides:
            p = doc.new_page(width=sw, height=sh)
            p.insert_text((60, 80), title, fontsize=20, fontname=FONT)
            p.insert_text((60, 140), st, fontsize=26, fontname=FONT)
            y = 200
            for b in bullets:
                p.insert_text((80, y), "• " + b, fontsize=18, fontname=FONT)
                y += 40
            p.insert_text((sw - 80, sh - 30), str(doc.page_count), fontsize=12, fontname=FONT)
    doc.set_toc(toc)
    doc.save(str(path))
    doc.close()


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/cram-demo")
    out.mkdir(parents=True, exist_ok=True)
    book = out / "信号与系统_第三版.pdf"
    slides = out / "信号与系统_课件.pdf"
    build_textbook(book)
    build_slides(slides)
    print(f"已生成：\n  {book}\n  {slides}")
    print("\n下一步：")
    print(f'  python3 scripts/build_kb.py --pdf "{book}" --subject 演示课 --source-name 教材 --title 信号与系统')
    print(f'  python3 scripts/build_kb.py --pdf "{slides}" --subject 演示课 --source-name 课件 --source-type slides')
    print("  python3 scripts/course_search.py --course ~/教材库/演示课 --query \"采样定理 混叠\"")


if __name__ == "__main__":
    main()