# MVP 方案：单光照统一光向的古籍双面盲文点阵 OCR（先跑通版）

日期：2026-02-10  
目标：在“**单光照 + 单张照片 + 光照方向统一可控**”的约束下，先把 **图像 → 规整点阵（cell 6-bit）→ Unicode 盲文** 跑通；允许有一定错误；优先保证可视化、可调参、可迭代。

配套详解（完整版原理与代码片段）：
- `技术可行性论文-单光照统一光向-古籍双面盲文点阵OCR.md`

---

## 0. MVP 的范围（Scope / Non-goals）

### 0.1 MVP 必须做到
- 输入 1 张古籍盲文照片（recto 面），给定光照方向 `d=(dx,dy)`
- 输出：
  - `unicode_lines`（每个 cell 一个 Unicode Braille Patterns 字符，按行换行）
  - `cell_grid[row][col].bits6`（6-bit 点位）
  - 基础置信度：至少 `conf_cell`；更好是 `p6`（每点位概率）
  - 调试可视化图（叠加点/网格）

### 0.2 MVP 暂时不做（先忽略也没关系）
- 去弯曲（dewarp）与复杂透视矫正：先假设“基本顶视+轻微倾斜”
- 双面双拍交叉校验（recto/verso pairing）：后续增强（见完整版 §15）
- 多光照：后续增强（你已确认需要，但 MVP 先单光照跑通）
- 端到端训练（CNN/Transformer）：MVP 先做“纯图形学 + 几何先验”
- 中文翻译/语言层：MVP 只输出 Unicode/bitmask（语言无关）

---

## 1. 输入约束（为了让 MVP 成功）

强制写进 SOP：
- 光从固定方向打掠射光（例如“从左到右”或“从上到下”），尽量不变
- 锁曝光/锁对焦/尽量关 HDR（避免阴影被抹平）
- 分辨率足够：盲文点直径至少 ~4–8 像素
- 拍摄尽量顶视（倾角越大越容易失败）

MVP 默认：不做自动估计光向；光向由采集 SOP 决定并写死或手动传参。

---

## 2. MVP 端到端流程（按这个顺序做，先能跑再调）

### Step 1：灰度 + 近似线性化
- `gray = to_gray_linear(bgr)`  
目的：避免 sRGB 压暗导致阴影符号不明显。

### Step 2：低频照明校正 + 局部白化（不抹点）
- `I_norm = flatfield_and_whiten(gray, sigma_bg, k_whiten)`  
默认参数（先用这套）：
- `sigma_bg = 60`（大于点尺度很多即可；分辨率高可加大）
- `k_whiten = 51`（奇数；可按分辨率调到 31~101）

### Step 3：方向偶极子滤波（带符号）→ 凸/凹响应图
用光照方向 `d=(dx,dy)` 做多尺度方向匹配滤波，得到：
- `C = maxσ ReLU(Rσ)`（凸点热力图）
- `V = maxσ ReLU(-Rσ)`（凹点热力图，MVP 可先不用）

默认参数：
- `sigma_list = [1.5, 2.0, 2.6, 3.4]`
- `delta_factor = 0.9`（偶极子两瓣偏移，约为 σ）

### Step 4：从 `C` 提取凸点候选（先保召回）
在 `C` 上做局部极大值（peak）：
- `min_distance = 6`（后续用 du_small 自适应）
- `threshold_rel = 0.2`（先保守；噪声多就调高）

输出 `peaks_rc`（N×2，(row,col)）。

### Step 5：估计点阵主轴角 `theta_grid`（用凸点就够）
用 kNN 邻域向量角度直方图找主峰（详见完整版 §8.2 代码）。

### Step 6：旋正到网格坐标系（x,y → u,v）
把点坐标旋转到 `(u,v)`：
- `u` 主要对应列方向
- `v` 主要对应行方向

### Step 7：估计典型小间距 `du_small, dv_small`
仍用 kNN 向量，在 `(u,v)` 下按角度分离横向/纵向向量，取“最小一簇”的中位数（详见完整版 §8.4 代码）。

> MVP 里，`du_small/dv_small` 是所有阈值自适应的“尺子”，一定要算出来。

### Step 8：1D 聚类得到 dot-columns / dot-rows
用 `cluster_1d` 对 `u`、`v` 聚类得到：
- `U_cols`（所有点列中心）
- `V_rows`（所有点行中心）

阈值建议：
- `t_cluster_u = 0.30 * du_small`
- `t_cluster_v = 0.30 * dv_small`
- `min_cluster_size = 3`（噪声列通常很稀疏，会被自然过滤）

### Step 9：节律分组得到 cell-columns / cell-rows
MVP 用最简单策略即可：
- `pair_dot_columns(U_cols)`：把“相邻差为小”的两列配成一个 cell 的左右列
- `group_dot_rows(V_rows)`：把连续三行（两次小间隔）组成一个 cell-row

> 这一步可能会在缺列/噪声大时错位；MVP 先允许错位，先把闭环跑通。

### Step 10：生成 cell，输出 `bits6` +（可选）`p6`
对每个 cell 的 6 个期望点位：
- 在凸点集合里半径匹配 `r_match = 0.35 * du_small`
- 匹配到则 bit=1，否则 bit=0

MVP 置信度建议（两档任选其一）：
- 最快：`conf_cell = mean(score_norm_of_matched_peaks)`（没匹配到的点位记 0）
- 更好：输出 `p6`（每点位概率），再 `conf_cell = mean(p6)`（见完整版 §1.1.2 / §9.5）

### Step 11：转 Unicode + 导出结果
输出：
- `unicode_lines`（每个 cell 一个 Unicode Braille Patterns 字符）
- `result.json`：包含 `dots_convex`、`cells(bits6/p6/conf)`、`meta(theta_grid, du_small, dv_small, light_dir)`
- 调试图：
  - `debug_C.png`（凸点热力图）
  - `debug_points.jpg`（原图叠加凸点，按 conf 上色）
  - `debug_grid.jpg`（原图叠加网格线/点位模板，可选）

---

## 3. MVP 的“能跑通”判据（别追求 100% 正确）

你需要的不是每个点都对，而是：
- `du_small/dv_small` 能稳定估出来（不是乱跳）
- `U_cols/V_rows` 能形成比较合理的列/行数
- `unicode_lines` 看起来像“盲文排版”（有规律的行列，而不是乱码散点）
- 调试叠加图能看出：点大体落在凸点上，网格大体贴合

只要满足以上，MVP 就算跑通，下一步再逐个补鲁棒性。

---

## 4. MVP 常见失败点与“最小修复”

### 4.1 点太多（霉斑/纸纹误检）
- 提高 `threshold_rel`（0.2 → 0.3/0.4）
- 增大 `sigma_bg` 或加大 `k_whiten`（加强低频/局部反照率抑制）
- 增大 `min_cluster_size`（更强地过滤稀疏噪声列/行）

### 4.2 点太少（漏检）
- 降低 `threshold_rel`（0.2 → 0.1）
- 增加 `sigma_list` 的更大尺度（例如加 4.5, 5.5）
- 检查曝光是否过曝/阴影是否被 HDR 抹平（采集 SOP）

### 4.3 网格错位（配对/分组三行失败）
- 临时做法：先只输出 dot-level 点（把点叠加可视化），别急着输出 unicode
- 次优做法：对 `pair_dot_columns/group_dot_rows` 改成“允许跳过”的贪心/DP（MVP+）

---

## 5. MVP+（下一步最值得加的两项增强）

1) **用凹点 `V` 做冲突惩罚**：recto 点位若 `V` 更强则降低 `p6`（不需要完整 verso 输出，就能显著抑制 interpoint 干扰）  
2) **双面双拍交叉校验**：拍 recto/verso 两张，通过镜像+配准融合 `p6`（见完整版 §15），可大幅提升古籍可靠性

---

## 6. 直接复用的位置（别重复造轮子）

MVP 里需要的核心代码片段，完整版里已给出（直接复制即可）：
- 预处理：`to_gray_linear`, `flatfield_and_whiten`（§5.4）
- 方向偶极子滤波：`dipole_kernel`, `multi_scale_signed_response`（§6.5）
- peak 提取：`extract_peaks`（§7.3）
- 主轴估计/旋转/间距估计：§8.2/§8.3/§8.4
- 1D 聚类 + 分组 + build_cells：§9.2~§9.5

