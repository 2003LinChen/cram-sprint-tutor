# 课程知识库结构（教材 + 课件）

## 课程目录

```
~/教材库/<课程>/
├── 教材/                子库：定义、定理、页码基准
│   ├── meta.json
│   ├── 00-目录.md
│   ├── pages.jsonl
│   └── chapters/
├── 课件/                子库：老师重点、考试范围（PPT 转出的 PDF 也存在这里）
│   ├── meta.json
│   ├── pages.jsonl
│   └── chapters/
├── concepts/
│   ├── 00-概念索引.md
│   └── chXX-概念.md
├── questions/<日期>-<来源>.md
├── reports/<日期>-刷题报告.md
├── mistakes.md
└── 00-课程总览.md
```

每个子库由 `build_kb.py` 生成，**不要手改** `pages.jsonl` 和 `chapters/*.md`。增量信息写进 `concepts/`、`questions/`、`reports/`、`mistakes.md`。

## 子库 meta.json 关键字段

```json
{
  "course": "信号与系统",
  "source_name": "教材",
  "source_type": "textbook",       // textbook | slides | notes
  "title": "信号与系统",
  "edition": "第三版",
  "source": "信号与系统_第三版.pdf",
  "source_pdf": "/abs/path/...pdf",
  "pages": 512,
  "chars_per_page": 1102,
  "printed_label_source": "footer",
  "low_text_pages": [12, 13],
  "chapters": [{"no":1,"title":"第1章 …","printed_start":"1","printed_end":"24",
                "pdf_start":17,"pdf_end":40,"file":"chapters/ch01-….md"}]
}
```

- `source_type` 决定引用写法与低文本阈值：`slides` 一页一张幻灯片，10 字以下才算异常。
- `printed_label_source`：`footer`（页脚页码）、`pdf-label`（PDF 标注）、`offset`（按顺序编号）、`offset(forced)`。
- 课件如果是 PPTX 转来的，`source` 记 `.pptx` 原名，`source_pdf` 指向子库里的转换后 PDF。

## pages.jsonl

每页一行：

```json
{"pdf": 226, "printed": "212", "chars": 1834, "ocr": false, "text": "……"}
```

- `pdf`：PDF 页序；`printed`：书上/幻灯片上的页码（可能为空）。
- 课件没有页码时 `printed` = 幻灯片序号，读作"第 3 讲第 8 页"。

## chapters 的页标记

```markdown
<!-- page printed="212" pdf="226" -->
```

引用以 `printed` 为准，`pdf` 用于 `page_image.py` 取图与人工核对。

## 概念卡（教材 + 课件融合）

```markdown
# 第3章 概念卡

## K-3.3 采样定理 ｜ 教材 P29 ｜ 课件 P9（第3讲第1页）
- **教材结论**：对最高频率 fm 的带限信号，fs > 2fm 才能无失真恢复。
- **公式**：$$f_s > 2f_m$$
- **条件**：信号带限；理想冲激采样。
- **教材例**：例 3.4（P29）
- **课件强调**：标"计算题必考"，给了 fm=4kHz 求最小采样率的例题。
- **范围信号**：掌握（计算）；了解（工程取值）。
- **易错**：把 fs > 2fm 说成"大于等于"。
```

规则：

- 每条至少挂一个页码；教材和课件都有就都挂。
- 只写库里有的结论；补充内容单列「延伸（非教材）」。
- 一张卡不超过 15 行，宁可多分几条。
- 课件没讲到的知识点不写「课件强调」，别脑补老师态度。

`concepts/00-概念索引.md`：

```markdown
| 概念 | 教材页 | 课件页 | 卡 |
| 采样定理 | P29 | P9 | ch03-概念.md#K-3.3 |
```

## questions 录题

```markdown
# 2023 期末真题（来源：用户拍照）

> 转录说明：Q5 图片模糊，条件按可见部分记录并标注[不清]。

## Q1（5 分，来源：卷面第 1 题）
设 $f(t)=\cos(2\pi t)$，求其傅里叶变换。
```

题号、分值、来源必须留；看不清写 `[不清]`。原图存 `questions/assets/`。

## reports 刷题报告

```markdown
# 信号与系统 · 2023 期末真题精讲
范围：第 1–3 章｜库版本：教材第三版 P1–34 / 课件第1–3讲｜生成 2026-12-15

| 题号 | 考点 | 引用页 | 覆盖度 | 答案要点 |
| --- | --- | --- | --- | --- |
| Q1 | 傅里叶变换定义 | 教材 P25 | ✅ | 两个冲激 |
| Q2 | 采样定理 | 教材 P29；课件 P9 | ✅ | fs>2fm |
```

## mistakes.md

```markdown
| 日期 | 题 | 错因 | 对应页 | 重做 |
| --- | --- | --- | --- | --- |
| 12-15 | 2023期末 Q2 | 把 2fm 当成充分条件 | 教材 P29 | ☐ |
```

## 命名

- 课程目录用中文原名：`信号与系统`、`高等数学（上）`。
- 子库名固定用 `教材` / `课件` / `讲义`，`--source-name` 与之一致，`course_search.py` 才能按名字取到。
- 日期一律 `YYYY-MM-DD`。