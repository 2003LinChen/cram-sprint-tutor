# 教材刷题外挂 · cram-sprint-tutor

> 让 AI 只能翻着你的教材和课件说话。
>
> Turn a designated textbook + lecture slides into a page-verifiable knowledge base, so the model cites exact pages instead of hallucinating.

把老师指定的**教材**（PDF / 纸质拍照）和**课件**（PPT / PPTX / PDF）建成逐页可核查的本地知识库，再把作业、往年题逐题定位到某一页：先摘原文、过引文核验，再讲解。

**教材定对错，课件定轻重，题目定怎么考。**

```
$ python3 scripts/verify_citation.py --kb ~/教材库/演示课/教材 --page 29 \
    --quote "对最高频率为 fm 的带限信号，采样频率必须大于 2fm 才能无失真恢复"
PASS  印刷 P29 / PDF 32  相似度 1.00
   → 可以引用

$ python3 scripts/verify_citation.py --kb ~/教材库/演示课/教材 --page 29 \
    --quote "采样频率必须大于四倍最高频率才能完全无失真恢复信号"
FAIL  印刷 P29 / PDF 32  相似度 0.52  页内缺口 52 字
   → 不要引用这段
```

## 它解决什么

AI 复习有三个固定毛病，这个工具逐条堵：

| 毛病 | 典型表现 | 这里的做法 |
| --- | --- | --- |
| 页码幻觉 | “教材第 212 页讲过”，翻过去是习题答案 | 建库时记录「书上页码 + PDF 页序」，回答必须给两个 |
| 原文幻觉 | 公式符号和书上不一样，还讲得头头是道 | 引文必须逐字，脚本判 PASS / WEAK / FAIL，转述和拼接会被「页内缺口」拦下 |
| 范围幻觉 | 说“必考”，PPT 里其实写着“了解即可” | 扫课件里的掌握 / 了解 / 必考 / 不考，范围只决定优先级，不当原文 |

核心不是“让模型更努力地回忆”，而是**先检索到，才允许开口**。

## 工作原理

```
教材 PDF ─┐
课件 PPTX ─┼→ 逐页文本 + 印刷页/PDF页映射 → pages.jsonl
整页照片 ─┘                                   │
                                              ↓
                          跨源检索 → 读页 → 摘原文 → 核验 → 解答
                                              │
                                     教材/课件/概念卡/错题/考前清单
```

- 一个来源一个子库（`教材/`、`课件/`），页码互不干扰，可以单独重建。
- 课程层再合并：概念卡、录题、报告、错题本、考前清单。
- 检索是纯本地的词面匹配，不调用 embedding、不上传数据，结果可解释。

## 核心机制

**1. 页码双轨。** 印刷页码从页脚自动识别（识别不到再用 PDF 标注 / 线性偏移），同时保留 PDF 页序。插页、前言、封面造成的十几页偏移不会把引用带错。

**2. 逐字核验。** 归一化（全半角、去空白标点）后做字符级比对，同时看两个指标：

- 覆盖率：引文有多少字在这页上出现；
- 页内缺口：引文是不是跳过了页内文字。三句话拼成一句，覆盖率可能仍是 1.00，但缺口会暴露它。

FAIL 时脚本会全库回找最接近的一页，直接告诉你“该引哪里”。

**3. 覆盖度四态。** ✅ 教材明确 / ⚠️ 教材可推导 / 📌 课件补充 / ❌ 两边都没有。📌 和 ❌ 不许编教材页码。

**4. 双源分工。** 定义、定理、推导以教材为准；老师强调、考试范围、补充例题看课件。冲突时以教材为准并注明课件写法。

**5. OCR 增量。** 扫描页按批补 OCR，重跑保留历史结果；原生文本页不会被 OCR 覆盖。

## 快速开始

### 依赖

- Python 3.9+，`pip install -r requirements.txt`（PyMuPDF，可选 Pillow）
- 可选：LibreOffice（`.pptx` 自动转 PDF）、Tesseract + `chi_sim`（扫描页 OCR）

```bash
# 最小安装
pip install pymupdf

# 可选能力
sudo apt install libreoffice tesseract-ocr tesseract-ocr-chi-sim   # Debian/Ubuntu
brew install --cask libreoffice tesseract                          # macOS
```

### 装进 agent

```bash
git clone https://github.com/<your-name>/cram-sprint-tutor.git
cp -r cram-sprint-tutor ~/.doubao/agent_mode/workspace/.user_skills/      # 豆包
cp -r cram-sprint-tutor ~/.claude/skills/                                 # Claude Code
```

`agents/*.yaml` 是豆包技能面板的显示配置，其他环境可以忽略；核心是 `SKILL.md`。

### 三分钟演示（纯合成数据，无版权问题）

```bash
python3 examples/make_demo.py                     # 生成假教材 + 假课件
python3 scripts/build_kb.py \
  --pdf /tmp/cram-demo/信号与系统_第三版.pdf \
  --subject 演示课 --source-name 教材 --title 信号与系统
python3 scripts/build_kb.py \
  --pdf /tmp/cram-demo/信号与系统_课件.pdf \
  --subject 演示课 --source-name 课件 --source-type slides
python3 scripts/course_search.py --course ~/教材库/演示课 --query "采样定理 混叠"
```

## 命令

| 目的 | 命令 |
| --- | --- |
| 建教材库 | `build_kb.py --pdf 书.pdf --subject 课程 --source-name 教材` |
| 建课件库 | `build_kb.py --pdf 课件.pptx --subject 课程 --source-name 课件 --source-type slides` |
| 整页照片建库 | `build_kb.py --images 照片目录 --subject 课程 --source-name 教材` |
| 课程总览 | `course_status.py --course ~/教材库/课程 --write` |
| 跨源检索 | `course_search.py --course ~/教材库/课程 --query "词1 词2"` |
| 跨源读页 | `course_search.py --course ~/教材库/课程 --read 教材:29` / `课件:L3-1` |
| 扫范围信号 | `course_search.py --course ~/教材库/课程 --hints` |
| 单库检索 | `kb_search.py --kb ~/教材库/课程/教材 --query "采样定理"` |
| 渲染页图 | `page_image.py --kb ~/教材库/课程/教材 --page 29 --out /tmp/p29.png` |
| 核验引文 | `verify_citation.py --kb 子库 --page 29 --quote "……"` |
| 批量核验 | `verify_citation.py --kb 子库 --batch cites.json` |

## 目录结构

```
cram-sprint-tutor/
├── SKILL.md                 agent 主流程（触发词、步骤、铁律）
├── agents/                  豆包面板元数据
├── references/
│   ├── sourcing.md          取书/取课件、版次核对、版权红线
│   ├── kb-schema.md         知识库文件格式
│   └── solving.md           讲题协议、四态、冲突处理
├── scripts/
│   ├── build_kb.py          PDF/PPTX/照片 → 逐页知识库
│   ├── kb_search.py         单库检索/读页/统计
│   ├── course_search.py     跨源检索/读页/范围信号
│   ├── course_status.py     课程总览
│   ├── verify_citation.py   引文核验
│   └── page_image.py        渲染页图
├── examples/
│   └── make_demo.py         合成假教材 + 假课件
└── docs/
    └── usage-zh.md          中文使用说明（含抖音口播脚本）
```

## 实测（合成数据，可复现）

对同一本 37 页假教材：

| 输入 | 结果 |
| --- | --- |
| 逐字引用 P29 | PASS，1.00 |
| 页码故意写成 P12 | FAIL，0.10，脚本提示正确页 P28（相似度 1.00） |
| 编一句书上没有的话 | FAIL，0.52 |
| 三句拼接、跳过中间一句 | 覆盖率 1.00，页内缺口 8 字，判 WEAK |
| 13 页课件扫范围信号 | 扫出 9 条“掌握 / 不考 / 必考 + 页码” |

## 设计取舍

- **不用向量库。** 教材是封闭语料，2–4 字关键词 + 短语检索足够，而且可解释、离线、零成本。语义召回靠让 agent 换同义词解决。
- **教材和课件分库。** 两者页码空间不同、版本独立，混在一个 `pages.jsonl` 里必然冲突；分库后可以单独重建，再在课程层合并。
- **引文核验做成硬门槛。** 提示词约束不住模型，脚本可以。`verify_citation.py` 的返回值直接决定能不能写进答案。
- **概念卡按需蒸馏。** 不预先总结整本书，刷到哪章做哪章，避免上下文浪费和二次失真。

## 限制

- 页码只对**同一版次**成立；版次不同会整体偏移，回答里会标注“建库版”。
- 扫描页、图片型 PPT 依赖 OCR，公式和符号可能认错，关键公式以原图为准。
- 词面检索对“学生说法 vs 教材说法”敏感，需要换词；这是刻意的取舍，不是 bug。
- 目前支持 PDF / PPTX / PPT / ODP / 整页图片，不支持 ePub、Word 正文。
- 不提供教材下载，也不处理盗版资源；只处理你自己拥有的副本。

## 免责声明

本项目只提供工具，不提供任何教材、课件或试题内容。请在你合法拥有的材料上使用。不保证考试结果，“考前清单”只是按课件信号排的优先级。

## License

MIT