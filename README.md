# 盲文古籍 OCR / Braille Ancient Books OCR

建议的 GitHub 项目名（英文）：`braille-ancient-books-ocr`  
中文项目名：盲文古籍 OCR

本仓库聚焦一个可复用的“中间表示”与工程闭环：  
**古籍盲文照片（含双面 interpoint） → 规整盲文点阵（cell 6-bit） → Unicode Braille Patterns**。  
优先支持 **场景 A：古籍抢救队（静态高精度）**；场景 B（快拍低延迟）不作为主线。

核心交付刻意定义为“语言无关的点阵层输出”，原因是：
- 点阵层可视化、可校对、可回放定位错误来源；
- 语言层（中文盲文 → 拼音/汉字）存在强上下文消歧与规则复杂度，适合后置为独立模块。

---

## 你会在这里找到什么

- **文档（可直接给 AI/工程师阅读）**：从调研 → 方案 → MVP → 可实现的完整 pipeline（含关键代码片段）。
- **一个可跑的原型脚本**：`tools/braille_photo_to_grid.py`（照片 → 点检测 → 网格规整 → Unicode 盲文 + 调试可视化）。
- **样例输入/调试产物**：用于快速验证管线是否跑通。

---

## 关键术语（AI/工程统一口径）

- **dot（点）**：单个凸点/凹痕的中心位置。
- **cell（单元格）**：盲文的 6 点单元（3 行 × 2 列），输出为 `bitmask6` 或 `bits6=[b1..b6]`。
- **Unicode Braille Patterns**：U+2800 ~ U+28FF，每个 cell 映射为 1 个字符，便于显示/对齐/存档。
- **interpoint（双面压印/双面印刷）**：recto 面凸点与 verso 面凹痕在同一张图中叠加干扰。
- **recto / verso**：正面 / 背面（在单张照片里 verso 通常以“凹痕阴影”形式出现）。

---

## 快速开始（运行原型）

### 1) Python 依赖

- Python 3.9+（建议 3.10+）
- 主要依赖：OpenCV、NumPy、SciPy
- 可选依赖：
  - `liblouis`（提供 `lou_translate` 命令，用于把 Unicode 盲文“反译”回文本，便于对照）
  - `pypinyin`（可选：用 `--pinyin-g2` 做 g2 拼音解码实验）

安装：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2) 运行

```bash
python3 tools/braille_photo_to_grid.py --image "盲文古籍照片 1.jpg" --out /tmp/braille_demo
```

可选：只处理图片局部区域（ROI）：

```bash
python3 tools/braille_photo_to_grid.py --image "盲文古籍照片 1.jpg" --roi "100,120,1200,900" --out /tmp/braille_demo
```

### 3) 输出（默认写入 `/tmp/braille_demo`）

- `unicode_braille.txt`：规整后的 Unicode 盲文网格（每行对应一行 cell）
- `meta.json`：关键中间量（点数、估计角度、`du/dv`、行列数、翻译返回码等）
- `debug_preproc.png`：预处理结果
- `debug_dots_overlay.png`：点检测叠加可视化
- `debug_grid_targets_overlay.png`：网格目标点位叠加（用于检查规整是否贴合）
- `translation.*.txt`：可选（需要 `lou_translate` 与对应表）

---

## 文档导航（建议阅读顺序）

1) `MVP方案-单光照统一光向-古籍双面盲文点阵OCR.md`  
   最小闭环：按步骤把“单张 + 单光照 + 光向统一可控”跑通（允许错误，强调可视化与可调参）。

2) `技术可行性论文-单光照统一光向-古籍双面盲文点阵OCR.md`  
   方案完整版：从物理直觉到工程实现（预处理、带符号的方向滤波、peak、网格规整、置信度、质量门控）。

3) `技术调研报告-古籍_双面盲文OCR_点阵识别.md`  
   结论先行的调研报告：对古籍域与 interpoint 难点分层，并给出 R1/R2/R3 三条路线的取舍。

4) `实现方案-场景A-古籍双面盲文OCR.md`  
   面向场景 A 的落地实现建议：强烈推荐“多光照（2~4 张）→ 凸凹分离 → 点阵”的稳定路线。

5) `技术分析报告-中文盲文OCR.md`  
   语言层与整体可行性分析：将“视觉点阵”与“中文解码/消歧”拆开评估，给出风险与里程碑。

6) `调研/`  
   可维护的入口清单：GitHub/HF/魔搭资源、论文清单与检索式。

---

## 当前原型做了什么（以及没做什么）

`tools/braille_photo_to_grid.py` 当前实现的是一个**可解释的传统 CV baseline**：

- 预处理：高反差增强 + 局部归一化（避免把“微结构”抹掉）
- 点检测：blob detector（先保证召回）
- 网格恢复：估计主轴角 → 旋转对齐 → 估计间距 → 1D 聚类 → 按盲文节律分组（列两两配对、行三行一组）
- 点阵输出：对每个 cell 的 6 个点位做半径匹配，输出 Unicode 盲文
- 可选：用 `liblouis` 做“反译”以便人工对照

它**不是**最终方案：
- interpoint 的“凸/凹分离”与“质量门控”是完整版文档里更关键的主线；
- 原型仅用于把输出格式、可视化与调参闭环先跑通。

---

## 输出格式约定（建议稳定为接口）

建议分三层同时输出（与 `技术可行性论文-单光照统一光向-古籍双面盲文点阵OCR.md` 保持一致）：

- dot-level：`dots_convex` / `dots_concave`（点中心 + 分数/置信度 + 尺度）
- cell-level：`cells[row][col].bits6` + 可选 `p6`（每点位概率）
- text-level：`unicode_lines`（便于渲染/对齐/存档）

---

## external/（可选外部参考）

本项目的调研与实现会参考若干公开仓库（如 AngelinaReader、DSBI、DotNeuralNet）。为了避免把第三方代码直接发布进本仓库，建议按需克隆到 `external/`（见 `external/README.md`）。

---

## English (short)

This repository focuses on an engineering-friendly intermediate representation for Braille OCR on degraded / double-sided (interpoint) pages:  
**photo → regularized Braille cell grid (6-bit) → Unicode Braille Patterns**.  
The current `tools/braille_photo_to_grid.py` is a runnable baseline to validate the pipeline and output formats.
