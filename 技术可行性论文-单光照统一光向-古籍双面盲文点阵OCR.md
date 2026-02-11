# 技术可行性论文：单光照统一光向的古籍双面盲文（interpoint）点阵 OCR

日期：2026-02-10  
适用场景：场景 A（古籍抢救队，静态高精度），**单光照、单张照片**，且**光照方向在全库统一且已知/可控**。  
输出目标：语言无关的 **规整盲文点阵（cell 6-bit）/Unicode Braille Patterns**，并提供 recto/verso 分离能力与置信度输出（后续可接规则或大模型做文本层纠错）。

> 本文写作目标：详细到“另一个 AI/工程师只读本文即可实现原型代码”。因此包含：原理、算法路径、参数建议、失败模式、质量门控、以及必要的核心代码片段（Python + OpenCV + NumPy）。

关联文档（本仓库）：
- `技术调研报告-古籍_双面盲文OCR_点阵识别.md`
- `实现方案-场景A-古籍双面盲文OCR.md`

---

## 摘要（Abstract）

盲文点阵 OCR 的核心信息来自纸面微小的三维凸起/凹陷，而非墨迹纹理。古籍退化（发黄、霉斑、纸纹、褶皱、页弯曲）与双面压印 interpoint（本面凸点 + 背面凹痕叠加）会显著干扰单张照片的点检测。本文给出一种在**单光照单张**且**光照方向可控统一**的约束下，基于“方向光的明暗符号差异”实现凸/凹分离，并结合盲文强几何先验（规则网格）输出规整点阵的完整算法方案。该方案不依赖语言模型即可输出可校对的 Unicode 盲文，并通过置信度与候选集合的方式，为后续规则/LLM 提供安全的纠错接口。

核心思想是：用“沿光照方向的奇对称匹配滤波器（方向导数/偶极子模板）”在原图上直接生成**带符号的形状响应**；其符号对凸点/凹点呈稳定区分；再在响应图上进行多尺度极值检测得到凸/凹点候选；随后使用点阵的周期性与节律约束拟合网格，将凸点映射为 cell 6-bit 输出，并用凹点层作为 interpoint 干扰抑制与不确定性估计。

---

## 1. 问题定义与假设

### 1.1 输入与输出

**输入**
- 单张 RGB 或灰度照片 `I_rgb`（建议最高质量、低压缩、锁曝光/锁对焦，详见 §2）
- 已知/可控的光照方向（在图像坐标系中）`d = (dx, dy)`，单位向量  
  - 例如“光从图像左侧照向右侧”：`d ≈ (1, 0)`  
  - 若页面会旋转（相机固定、书页摆放有旋转），需在旋转校正后同步旋转 `d`（§4.1）

**输出（语言无关的点阵层）**
- `cells[row][col] = (bitmask6, conf)`  
  - `bitmask6`：6-bit（按点位 1..6）  
  - `conf`：该 cell 的置信度（0~1 或分级）
- `unicode_braille[row][col]`：Unicode Braille Patterns（U+2800~U+28FF）
- 可选：recto/verso 两套点阵（用于双面内容恢复）

> 强烈建议把“点阵层输出”作为第一阶段交付：可视化、可校对、可回放定位错误来源；语言层（盲文→拼音/汉字）后置。

#### 1.1.1 “点阵图”到底是什么形式（建议同时输出 3 种）

很多人说“点阵图”，既可能指“图像”，也可能指“结构化矩阵”。工程上建议三种都输出：

**A) 点级（dot-level）输出：用于调试与 interpoint 分离**
- `dots_convex`: `[{x,y,score,conf,scale}, ...]`（recto 凸点候选）
- `dots_concave`: `[{x,y,score,conf,scale}, ...]`（verso 凹痕候选）

其中：
- `score` 是响应图（§6 的 `C/V`）在峰值处的原始分数；
- `conf` 是把 `score` + 冲突信息 + 网格残差综合后的 [0,1] 置信度（见 §1.1.2）；
- `scale` 是该点来自哪个尺度 `σ`（多尺度时用于自适应匹配半径）。

**B) 单元级（cell-level）矩阵：用于“可读的点阵结果”与后处理**
- `cell_grid[row][col]` 每格包含：
  - `bits6`: `[b1..b6]`（0/1）
  - `p6`: `[p1..p6]`（每个点位为 1 的概率/置信度，0~1）
  - `conf_cell`: 一个聚合置信度（例如 `mean(p6)` 或 `min(p6)`，见 §1.1.2）

> `p6` 就是你想要的“每个点增加置信度”的最直接实现：它不仅告诉你“有没有点”，还告诉你“这点像不像点/是否冲突/是否偏离网格”。

**C) 文本级（text-level）表示：便于存档、渲染、与翻译链路对接**
- `unicode_lines`: 多行字符串，每个 cell 输出一个 Unicode Braille Patterns 字符（U+2800..U+28FF），行与行用 `\n` 分隔。
- 同时保留 `cell_grid`，这样文字是可追溯的：每个 Unicode 字符都能定位回 cell 与原图区域。

建议的 JSON 结构（示例）：

```json
{
  "meta": { "light_dir": [1.0, 0.0], "theta_grid": 0.12, "du_small": 12.4, "dv_small": 13.1 },
  "dots_convex":  [ { "x": 123.4, "y": 55.2, "score": 0.83, "conf": 0.91, "scale": 2.6 }, ... ],
  "dots_concave": [ { "x": 130.1, "y": 55.0, "score": 0.60, "conf": 0.72, "scale": 2.6 }, ... ],
  "cells": [
    [ { "bits6":[1,0,1,0,0,0], "p6":[0.9,0.1,0.8,0.2,0.1,0.1], "conf_cell":0.37, "unicode":"⠅" }, ... ],
    ...
  ],
  "unicode_lines": "⠅⠕⠗...\n..."
}
```

#### 1.1.2 置信度怎么定义（dot/bit/cell 三层一致）

你提出“前期不需要 100% 正确，低置信度交给后期纠错”，这是可行的；关键是**置信度要可解释、可校准、可用于受约束纠错**。建议统一三层置信度：

**(1) dot-level 置信度 `conf_dot`（每个检测到的点）**

在本文的单光照方法里，你天然有一个“物理相关”的原始分数：响应图峰值 `score = C(x,y)`（凸点）或 `V(x,y)`（凹点）。  
把它变成稳定的 [0,1] 置信度时，建议乘上两类惩罚项：

- **冲突惩罚（interpoint）**：同一位置凹响应更强时降低凸点置信度  
  - `margin = C(x,y) - V(x,y)`  
  - `conf_sign = sigmoid(margin / t)`（t 是温度）
- **网格残差惩罚（结构一致性）**：点偏离最近的“期望点位”越远，置信度越低  
  - `conf_geo = exp(-(dist_to_grid^2)/(2*s_geo^2))`

再把 `score` 做鲁棒归一化（每页自适应）：
- `score_norm = clip((score - p50) / (p99 - p50 + eps), 0, 1)`（p50/p99 是分位数）

最后：
- `conf_dot = score_norm * conf_sign * conf_geo`

**(2) bit-level 置信度/概率 `p(bit=1)`（每个 cell 的 6 个点位）**

bit-level 建议从“半径匹配”升级为“软匹配”：
- 对每个期望点位 `q`，在半径 `r_match` 内找所有凸点候选 `{p_i}`
- 令每个候选贡献：
  - `w_i = conf_dot_i * exp(-||p_i-q||^2/(2*s_match^2))`
- 取 `p1 = max_i w_i`（或 `1 - ∏(1-w_i)`）
- 则 `p(bit=1)=p1`，`p(bit=0)=1-p1`

这样就能自然表达：
- 点很清晰且落在网格上 → p≈0.9~1.0
- 点模糊或偏离网格 → p≈0.4~0.7
- 没点 → p≈0~0.1

**(3) cell-level 置信度 `conf_cell`**

简单而有效的聚合：
- 保守：`conf_cell = min(p6)`（只要有一个点位很不确定，就标低）
- 平衡：`conf_cell = mean(p6)`（整体清晰就高）

古籍抢救建议用更保守策略，并在 UI/输出中高亮低置信 cell 供校对。

### 1.2 关键假设（决定可行性上限）

本文方案的可行性依赖以下约束：

1) **光照方向统一且可控**：全库都“从同一物理方向”打掠射光（raking light）。  
2) **拍摄近似顶视**：倾角不大（否则形状线索会被透视拉伸+高光漂移）。  
3) **图像分辨率足够**：单个点的直径至少 ~4–8 像素以上（否则任何方法都难）。  
4) **相机 ISP 干预可控**：尽量锁曝光/关 HDR/避免过度去噪锐化（§2.3）。

如果以上约束无法满足，建议转向“多光照差分/photometric cues”（你已接受的路线），它对这些破坏项更稳健。

### 1.3 相关工作（只取对本方案有直接启发的结论）

你在本仓库调研里已经收集了几个关键入口（DSBI、AngelinaReader 等）。在“单光照统一光向”的约束下，我们从它们抽取两条对工程最有用的经验：

1) **把输出先统一到 Unicode 盲文/bitmask**（而不是直接汉字）：这样能把问题拆成“图形学点阵”和“语言解码”两段，便于验证与回归。
2) **interpoint 的核心是凸/凹分离**：现有系统常用“反相/翻转”“双跑”来读 verso，但对古籍噪声会变脆；本文用“方向匹配滤波的符号”做更直接的凸/凹判别，并用网格先验约束输出。

本文刻意不把“端到端 image-to-text”作为主线：原因是古籍域与 interpoint 的分布偏差太大，端到端需要大量真实数据才能稳定；而点阵输出有强几何先验，可用更少数据（甚至无训练）先跑通。

---

## 2. 采集与标定（单光照能否成功的 80%）

### 2.1 物理布置（推荐）

**目标**：让凸点呈现稳定的“亮-暗偶极子”形态，且形态方向与光向一致。

建议布置：
- 相机固定在正上方（手机支架/相机支架），尽量让书页处于同一平面
- 单侧掠射光：光源高度低、角度浅（让凸点产生明显阴影）
- 避免镜面反光：可用柔光或稍微偏离镜面角；必要时用偏振片（可选）

经验规则（可写入 SOP）：
- 画面内不要过曝（凸点高光过曝会抹掉形状符号）
- 让阴影方向一致且明显（凸点“亮侧/暗侧”都可见）

### 2.2 光照方向 `d` 的确定

若灯与相机固定且页面朝向可控，`d` 可直接当常量。

若页面可能旋转（常见），你有两种做法：
- **做法 A（推荐）**：先估计页面旋转角 `θ_page` 并把图像旋正，再把 `d` 同角度旋转：  
  `d' = R(-θ_page) d`  
- **做法 B**：直接在原图用 `d` 做滤波（与页面旋转无关），后续网格拟合自己解决旋转。  
  但做法 A 更稳定：滤波器方向与点阵主方向的相对角更一致，阈值更好设。

### 2.3 相机设置（手机尤其重要）

单张方案依赖“亮暗符号”，因此要尽量避免 ISP 改写阴影：
- 锁曝光、锁对焦、锁白平衡
- 尽量关闭 HDR（或至少避免“强 HDR 模式”）
- 避免夜景长曝光引入抖动
- 画质优先：低压缩、高分辨率

如果能拍 RAW（DNG），效果通常更好（但工程复杂度更高，可作为进阶）。

---

## 3. 单光照下凸/凹可分离的原理（为什么“符号”可用）

### 3.1 简化成像模型（直觉版）

把纸面看作微小高度场 `z(x,y)`，在定向光照下：
- 凸点：朝向光源的一侧更亮，背光侧更暗（形成“亮→暗”的方向性模式）
- 凹痕：模式相反（形成“暗→亮”的方向性模式）

因此，如果我们用一个**沿光照方向的奇对称滤波器**去匹配“亮-暗”模式：
- 与凸点模式同向 → 响应为正（positive）
- 与凹痕模式相反 → 响应为负（negative）

这就是“单张也能分离凸/凹”的基础。

### 3.2 为什么用“方向导数/偶极子模板”而不是阈值/边缘

盲文点不是印刷字符，边缘不是闭合墨迹轮廓。对古籍，阈值分割/边缘检测会被霉斑纸纹淹没。  
方向导数/偶极子模板有三个优势：
- 它直接编码“光向一致的亮暗对”，比单条边缘更接近物理形态
- 其响应带符号（可区分凸/凹）
- 可做多尺度（覆盖不同分辨率/拍摄距离）

---

## 4. 算法总览（Pipeline）

下面给出完整流程；每一步都可独立调试与替换。

1) **颜色/亮度线性化**（可选但建议）  
2) **低频照明校正 + 局部归一化**（抑制黄纸与阴影）  
3) **多尺度方向匹配滤波（带符号）**：得到凸/凹响应图  
4) **点候选提取（局部极值 + NMS）**：得到凸点/凹点中心集合  
5) **几何一致性过滤**：利用网格周期性与方向一致性去掉噪声点  
6) **网格拟合与规整**：估计行列、cell 边界、点位模板  
7) **cell bitmask/Unicode 输出 + 置信度**  
8) **质量门控**：决定“可接受/需重拍/建议改用多光照”

每一步的实现细节见后续章节。

### 4.1 端到端伪代码（把全文串成可实现的主函数）

下面是“最小可跑通”的端到端流程（不含 GUI/服务化），你可以直接按此拆函数实现：

```text
Inputs:
  bgr_image: HxWx3 uint8
  light_dir_d: (dx, dy) in image coordinates (unit vector)

Outputs:
  unicode_grid: list[list[str]]  # U+2800..U+28FF
  cell_grid:    list[list[Cell]] # Cell{bits6, conf, bbox(optional)}
  debug:        dict[str, image/array]  # for visualization

Algorithm:
  # 1) preprocess
  gray_lin = to_gray_linear(bgr_image)
  I_norm   = flatfield_and_whiten(gray_lin, sigma_bg, k_whiten)

  # 2) signed directional response (convex vs concave)
  C, V = multi_scale_signed_response(I_norm, d=light_dir_d, sigma_list, delta_factor)

  # 3) peak extraction (keep recall high)
  peaks_c = extract_peaks(C, min_distance=init_min_dist, threshold_rel=thr_rel)
  peaks_v = extract_peaks(V, min_distance=init_min_dist, threshold_rel=thr_rel)
  peaks_c = refine_subpixel(peaks_c, C)  # optional
  peaks_v = refine_subpixel(peaks_v, V)  # optional

  # 4) estimate grid axes + rotate points (use convex points primarily)
  theta1, theta2 = estimate_grid_axes(peaks_c)        # angle histogram on kNN vectors
  P_uv           = rotate_points(peaks_c_xy, theta1)  # to (u,v)
  Pv_uv          = rotate_points(peaks_v_xy, theta1)

  # 5) estimate typical spacing (du_small, dv_small)
  du_small, dv_small = estimate_spacings(P_uv, theta_tol=15deg)

  # 6) 1D cluster to dot-columns/rows, then group into cell-columns/rows
  U_cols, col_counts = cluster_1d(P_uv[:,0], t_cluster=0.3*du_small)
  V_rows, row_counts = cluster_1d(P_uv[:,1], t_cluster=0.3*dv_small)
  cell_cols = pair_dot_columns(U_cols)   # (uL,uR) list
  cell_rows = group_dot_rows(V_rows)     # (vT,vM,vB) list

  # 7) assign bits per cell with radius search + conflict check using concave points
  cell_grid = build_cells(cell_rows, cell_cols, P_uv, C, Pv_uv, V, r_match=0.35*du_small)
  unicode_grid = [[bits_to_unicode(cell.bits6) for cell in row] for row in cell_grid]

  # 8) quality gate
  quality = compute_quality(P_uv, cell_grid, C, V, du_small, dv_small)
  if quality < threshold:
      mark low-confidence cells / suggest multi-illumination fallback
```

实现要点：
- `estimate_grid_axes / estimate_spacings / cluster_1d` 这些函数决定“点→网格”的鲁棒性；建议写单元测试与可视化。
- 绝大多数阈值应当用 `du_small/dv_small` 自适应，而不是写死像素值。

---

## 5. 预处理：在“不抹掉微结构”的前提下做归一化

> 你说“算力够就直接在原图分析边缘明暗”，这是方向对的；但**仍必须做归一化**，否则古籍的低频阴影/发黄会主导响应。这里的归一化不是为了省算力，而是为了分离信息尺度。

### 5.1 灰度与线性化

把 RGB 转为灰度（推荐用 luminance）：
- `Y = 0.299 R + 0.587 G + 0.114 B`（简单可用）

若图像是 sRGB（常见），强烈建议做一次近似线性化（否则阴影被压扁）：
- `Y_lin = (Y/255) ** γ`，经验 `γ≈2.2`（或用标准 sRGB 转换）

### 5.2 低频照明校正（Flat-field / Background removal）

目标：去掉“纸张整体发黄/阴影渐变/不均匀照明”等低频成分。

两种等价做法：

**做法 A（除法校正，推荐）**
- `B = GaussianBlur(Y_lin, sigma_bg)`
- `I = Y_lin / (B + eps)`

**做法 B（减法校正）**
- `I = Y_lin - B`

除法更适合“乘性光照变化”（阴影/亮度不均），通常对古籍更稳。

`sigma_bg` 的选择（非常关键）：
- 它必须明显大于盲文点尺度（点直径的 5–20 倍）
- 如果图分辨率未知，可先粗估点尺度（§6.4），再设 `sigma_bg ≈ 10 * r_dot`

### 5.3 局部对比归一化（Local whitening，推荐）

进一步抑制纸纹与局部反照率变化：
- `μ = boxBlur(I, k)`
- `σ = sqrt(boxBlur(I^2,k) - μ^2)`
- `I_norm = (I - μ) / (σ + eps)`

窗口 `k` 的选择：
- 约为点直径的 3–10 倍

这样做的好处：后续模板匹配对“亮暗符号”更敏感，对底色/霉斑更不敏感。

### 5.4 核心代码片段（预处理）

```python
import cv2
import numpy as np

def to_gray_linear(bgr: np.ndarray) -> np.ndarray:
    # bgr uint8 -> gray float32 in [0,1], approx linearized
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    gamma = 2.2
    return np.power(np.clip(gray, 0, 1), gamma)

def flatfield_and_whiten(gray_lin: np.ndarray,
                         sigma_bg: float = 40.0,
                         k_whiten: int = 51,
                         eps: float = 1e-6) -> np.ndarray:
    B = cv2.GaussianBlur(gray_lin, (0, 0), sigmaX=sigma_bg, sigmaY=sigma_bg)
    I = gray_lin / (B + eps)
    mu = cv2.blur(I, (k_whiten, k_whiten))
    mu2 = cv2.blur(I * I, (k_whiten, k_whiten))
    var = np.maximum(mu2 - mu * mu, 0.0)
    std = np.sqrt(var) + eps
    return (I - mu) / std
```

---

## 6. 方向匹配滤波：单光照下的“带符号形状响应”

### 6.1 目标

输入：归一化后的图 `I_norm`，光照方向 `d=(dx,dy)`  
输出：带符号响应 `R(x,y)`，并在多尺度下得到：
- `C(x,y)`：凸点响应（越大越像凸点中心）
- `V(x,y)`：凹点响应（越大越像凹痕中心）

### 6.2 两种等价滤波器（推荐用 B 起步）

#### A) 方向一阶高斯导数（Directional derivative of Gaussian）

定义二维高斯 `Gσ`，方向导数：
- `Kσ = d · ∇Gσ`
- `Rσ = I_norm ⊗ Kσ`

`Kσ` 是奇对称核，本质上匹配“沿 d 的亮暗变化”。

#### B) 偶极子模板（Dipole template / shifted Gaussians，工程更直观）

定义两个沿 `d` 偏移的高斯：
- `Kσ = Gσ(x - Δd) - Gσ(x + Δd)`

它也奇对称，且更直观：一个“亮瓣”减去一个“暗瓣”。  
`Δ` 选择约为点半径的 0.5~1.0 倍。

> 实操建议：先用 B，因为实现简单、效果直观；若要更严谨可换 A。

### 6.3 多尺度（必须）

拍摄距离/分辨率不同会导致点的像素尺寸变化。  
做法：选一组 `sigma_list`，对每个 `σ` 计算 `Rσ`，再做跨尺度最大池化：
- `C = maxσ ReLU(Rσ)`
- `V = maxσ ReLU(-Rσ)`

同时记录每个像素来自哪个 `σ`（可用于自适应半径）。

### 6.4 如何自动选尺度（推荐做成“自标定”）

你不想手工猜 dot size，完全可以做一个“尺度自标定”：

1) 对每个 `σ` 计算 `Cσ = ReLU(Rσ)`  
2) 在 `Cσ` 上做一次很粗的 peak 计数（阈值设低一点）  
3) 计算一个“盲文周期性评分”（例如：点数是否落在合理范围、最近邻距离分布是否集中）  
4) 选择评分最高的 `σ*` 作为主尺度，并以其为中心做少量多尺度补充

### 6.5 核心代码片段（生成偶极子核 + 卷积）

```python
import cv2
import numpy as np

def gaussian2d(size: int, sigma: float) -> np.ndarray:
    ax = np.arange(-(size//2), size//2 + 1, dtype=np.float32)
    xx, yy = np.meshgrid(ax, ax)
    g = np.exp(-(xx*xx + yy*yy) / (2*sigma*sigma))
    g /= np.sum(g)
    return g

def dipole_kernel(sigma: float, dx: float, dy: float, delta: float) -> np.ndarray:
    # build K = G(x-Δd) - G(x+Δd) with bilinear sampling on a grid
    # kernel size: cover ~3σ on each side plus delta
    radius = int(np.ceil(3*sigma + delta + 1))
    size = 2*radius + 1
    ax = np.arange(-radius, radius+1, dtype=np.float32)
    xx, yy = np.meshgrid(ax, ax)
    # sample shifted coordinates
    x1, y1 = xx - delta*dx, yy - delta*dy
    x2, y2 = xx + delta*dx, yy + delta*dy
    g1 = np.exp(-(x1*x1 + y1*y1) / (2*sigma*sigma))
    g2 = np.exp(-(x2*x2 + y2*y2) / (2*sigma*sigma))
    k = g1 - g2
    # zero-mean is natural; normalize L1 for stability
    k /= (np.sum(np.abs(k)) + 1e-6)
    return k.astype(np.float32)

def multi_scale_signed_response(I_norm: np.ndarray, d: tuple[float,float],
                                sigma_list=(1.5, 2.0, 2.6, 3.4),
                                delta_factor=0.9) -> tuple[np.ndarray, np.ndarray]:
    dx, dy = d
    dx, dy = float(dx), float(dy)
    n = (dx*dx + dy*dy) ** 0.5 + 1e-6
    dx, dy = dx/n, dy/n
    C = np.zeros_like(I_norm, dtype=np.float32)
    V = np.zeros_like(I_norm, dtype=np.float32)
    for sigma in sigma_list:
        delta = delta_factor * sigma
        k = dipole_kernel(sigma, dx, dy, delta)
        R = cv2.filter2D(I_norm, ddepth=-1, kernel=k, borderType=cv2.BORDER_REFLECT)
        C = np.maximum(C, np.maximum(R, 0))
        V = np.maximum(V, np.maximum(-R, 0))
    return C, V
```

> 实际工程中，你应当把 `sigma_list` 做成可配置，并结合 §6.4 的自标定选择范围。

---

## 7. 点候选提取：从响应图到（凸点/凹点）中心

### 7.1 局部极值 + NMS

对凸点响应 `C`：
- 找局部极大值（peak）
- 设最小间距 `min_dist`（≈ 点直径的一半到一倍）
- 设阈值 `thr`（可用相对阈值：`thr = α * percentile(C, 99)`）

对凹点响应 `V` 同理。

### 7.2 亚像素精修（建议做）

局部极值在噪声下会偏移。可在峰值附近做一次“重心”或二次拟合：
- 取 `r` 半径邻域，做加权重心：  
  `x̂ = Σ w_i x_i / Σ w_i`，`w_i = C(x_i,y_i)`

这对后续网格拟合很有帮助。

### 7.3 核心代码片段（peak detection）

```python
import numpy as np
from skimage.feature import peak_local_max

def extract_peaks(score: np.ndarray,
                  min_distance: int = 6,
                  threshold_rel: float = 0.2,
                  max_peaks: int | None = None) -> np.ndarray:
    # returns (N,2) array of (row, col)
    coords = peak_local_max(score,
                            min_distance=min_distance,
                            threshold_rel=threshold_rel,
                            exclude_border=False,
                            num_peaks=max_peaks)
    return coords
```

参数建议（经验）：
- `min_distance`：可先设 6~12（取决于分辨率），后续可从点间距自适应
- `threshold_rel`：0.1~0.3 之间调，优先保证召回（后面有网格反筛）

---

## 8. 几何一致性过滤：把“看起来像点”的噪声踢掉

古籍上霉斑/纸纹会制造很多局部峰。单张方案必须依靠“盲文网格先验”反筛。

### 8.1 构建邻域图（kNN）

对凸点候选集合 `P = {(x_i, y_i)}`：
- 用 kNN（k=6~12）找近邻
- 收集向量 `v_ij = p_j - p_i`

### 8.2 估计网格主方向（两条近似正交轴）

做角度直方图：
- `angle = atan2(vy, vx)`（取到 `[0, π)` 因为方向无符号）
- 在直方图中找两个峰，相差约 `π/2`

得到主轴方向 `θ1, θ2`。  
这一步对后续“旋正坐标系”与“1D 聚类”非常关键。

> 注意：这里用的是“点之间的向量角”，比直接对点坐标做 PCA 更稳（PCA 易被外点拉偏）。

#### 核心代码片段：kNN 角度直方图找主轴

依赖：`scipy`（本环境已有）。输入是峰值点坐标（skimage 返回的 `(row, col)`），输出是两条主轴角度（弧度）。

```python
import numpy as np
from scipy.spatial import cKDTree
from scipy.ndimage import gaussian_filter1d

def estimate_grid_axes_from_points_rc(points_rc: np.ndarray,
                                      k: int = 8,
                                      nbins: int = 180,
                                      smooth_sigma: float = 2.0) -> tuple[float, float]:
    """
    points_rc: (N,2) float or int, (row, col)
    return: (theta1, theta2) in [0, pi)
    """
    if len(points_rc) < 20:
        return 0.0, np.pi / 2

    # convert to (x,y)
    pts_xy = np.stack([points_rc[:, 1], points_rc[:, 0]], axis=1).astype(np.float32)
    tree = cKDTree(pts_xy)
    dists, idx = tree.query(pts_xy, k=min(k, len(pts_xy)))
    # neighbor vectors (skip itself at [:,0])
    vecs = pts_xy[idx[:, 1:]] - pts_xy[:, None, :]
    angles = (np.arctan2(vecs[..., 1], vecs[..., 0]) % np.pi).ravel()
    weights = (1.0 / (dists[:, 1:] + 1e-6)).ravel()

    hist, edges = np.histogram(angles, bins=nbins, range=(0.0, np.pi), weights=weights)
    hist = hist.astype(np.float32)
    hist_s = gaussian_filter1d(hist, sigma=smooth_sigma, mode="wrap")
    centers = (edges[:-1] + edges[1:]) * 0.5

    theta1 = float(centers[int(np.argmax(hist_s))])

    # second axis: choose best peak near theta1 + pi/2 (mod pi)
    target = (theta1 + np.pi / 2) % np.pi
    dist = np.abs(centers - target)
    circ = np.minimum(dist, np.pi - dist)  # circular distance on [0,pi)
    window = np.deg2rad(20.0)
    mask = circ < window
    if np.any(mask):
        theta2 = float(centers[mask][int(np.argmax(hist_s[mask]))])
    else:
        theta2 = float(target)

    return theta1, theta2
```

### 8.3 旋转到网格坐标系

设 `θ = θ1`，构造旋转矩阵 `R`，把点坐标旋转到 `(u,v)`：

```
[u]   [ cosθ  sinθ] [x]
[v] = [-sinθ  cosθ] [y]
```

在 `(u,v)` 下：
- `u` 主要对应“列方向”
- `v` 主要对应“行方向”

#### 核心代码片段：旋转点坐标

```python
import numpy as np

def rotate_points_xy(points_xy: np.ndarray, theta: float) -> np.ndarray:
    """
    points_xy: (N,2)
    theta: rotation angle in radians
    returns: (N,2) rotated to (u,v)
    """
    c, s = np.cos(theta), np.sin(theta)
    R = np.array([[c, s], [-s, c]], dtype=np.float32)
    return (points_xy @ R.T).astype(np.float32)
```

### 8.4 估计典型点间距（用于自适应阈值）

对每个点，找“沿 u 方向”的最近邻（角度接近 0 或 π），得到 `Δu` 分布；  
对 v 同理得到 `Δv`。

用中位数/众数估计典型小间距：
- `du_small = median(Δu in [p10,p90])`
- `dv_small = median(Δv in [p10,p90])`

这两个量用于：
- NMS 的 `min_distance` 自适应
- 1D 聚类带宽/阈值
- cell 匹配半径 `r_match`

#### 核心代码片段：用 kNN 向量估计 `du_small/dv_small`

思路：在旋正后的 `(u,v)` 空间里，对每个点取近邻向量，按角度分类为“横向/纵向”，再取最小一簇的中位数作为典型小间距。

```python
import numpy as np
from scipy.spatial import cKDTree

def _robust_small(vals: np.ndarray) -> float:
    vals = vals[np.isfinite(vals)]
    vals = vals[vals > 1e-3]
    if len(vals) < 10:
        return float(np.median(vals)) if len(vals) else 10.0
    vals = np.sort(vals)
    m = max(10, int(0.2 * len(vals)))  # use the smallest 20%
    return float(np.median(vals[:m]))

def estimate_spacings_uv(points_uv: np.ndarray,
                         k: int = 8,
                         angle_tol_deg: float = 15.0) -> tuple[float, float]:
    if len(points_uv) < 20:
        return 10.0, 10.0
    tree = cKDTree(points_uv)
    dists, idx = tree.query(points_uv, k=min(k, len(points_uv)))
    vecs = points_uv[idx[:, 1:]] - points_uv[:, None, :]  # (N,k-1,2)
    du = vecs[..., 0].ravel()
    dv = vecs[..., 1].ravel()
    ang = (np.arctan2(dv, du) % np.pi)  # [0,pi)
    tol = np.deg2rad(angle_tol_deg)

    # horizontal: angle near 0 (or pi), vertical: near pi/2
    horiz = np.minimum(ang, np.pi - ang) < tol
    vert = np.abs(ang - np.pi / 2) < tol

    du_vals = np.abs(du[horiz])
    dv_vals = np.abs(dv[vert])

    return _robust_small(du_vals), _robust_small(dv_vals)
```

### 8.5 过滤规则（可组合）

对每个点：
1) 若其近邻向量角度不集中在 `θ1/θ2` 附近 → 可能是噪声  
2) 若其最近邻距离远离 `du_small/dv_small` 合理范围 → 噪声  
3) 若其局部密度显著异常（太孤立或太密） → 噪声

工程上建议：先宽松保留，后续网格拟合时再淘汰。

---

## 9. 网格拟合与规整：从散点到 cell 6-bit

### 9.1 盲文网格的节律先验（非常关键）

盲文（6 点）结构：
- 每个 cell：2 列 × 3 行的点位
- 列间距：cell 内两列的间距较小（`dx_in`），cell 与 cell 之间有较大间距（`dx_gap`）
- 行间距：cell 内三行通常呈“小、小”，行与行之间（下一行 cell）有较大间距（`dy_gap`）

因此在旋正后的坐标 `(u,v)` 上：
- dot columns 的中心序列 gaps ≈ `dx_in, dx_gap, dx_in, dx_gap, ...`
- dot rows 的中心序列 gaps ≈ `dy_in, dy_in, dy_gap, dy_in, dy_in, dy_gap, ...`

这使得“纯几何”就能恢复 cell 网格。

### 9.2 从点到 dot-columns / dot-rows（1D 聚类）

步骤：
1) 用 `u` 坐标对点做 1D 聚类得到 dot-columns（每列是一条竖向点列）
2) 用 `v` 坐标对点做 1D 聚类得到 dot-rows

实现建议（不依赖额外库）：
- 将坐标排序
- 相邻坐标差 `< t_cluster` 则归为同一簇  
  - `t_cluster` 可设为 `0.3 * du_small` 或 `0.5 * dot_diameter`
- 每个簇的中心取中位数（抗外点）

得到：
- `U_cols = [u0, u1, ...]`（升序）
- `V_rows = [v0, v1, ...]`（升序）

#### 核心代码片段：1D 聚类得到 dot-columns / dot-rows

```python
import numpy as np

def cluster_1d(values: np.ndarray,
               t_cluster: float,
               min_cluster_size: int = 3) -> tuple[np.ndarray, np.ndarray]:
    """
    values: (N,) float
    returns:
      centers: (M,) sorted
      counts:  (M,) points per cluster
    """
    if len(values) == 0:
        return np.zeros((0,), np.float32), np.zeros((0,), np.int32)
    order = np.argsort(values)
    vals = values[order]
    centers = []
    counts = []
    start = 0
    for i in range(1, len(vals)):
        if vals[i] - vals[i - 1] > t_cluster:
            chunk = vals[start:i]
            if len(chunk) >= min_cluster_size:
                centers.append(float(np.median(chunk)))
                counts.append(int(len(chunk)))
            start = i
    chunk = vals[start:]
    if len(chunk) >= min_cluster_size:
        centers.append(float(np.median(chunk)))
        counts.append(int(len(chunk)))
    return np.array(centers, dtype=np.float32), np.array(counts, dtype=np.int32)
```

实用建议：
- `min_cluster_size` 可从 3 起步；古籍页通常每列会有很多点，噪声列会很稀疏，容易被过滤。
- `t_cluster` 用 `du_small/dv_small` 自适应（§8.4）。

### 9.3 从 dot-columns 到 cell-columns（两两配对）

对 `U_cols` 的相邻差 `Δu_k = U[k+1]-U[k]`：
- 小差对应 cell 内两列
- 大差对应 cell 与 cell 的间隔

实现一个简单而稳的配对策略：
1) 计算所有 `Δu_k` 的双峰聚类（小/大）  
   - 可用 1D k-means(k=2) 或用阈值 `thr = (p25+p75)/2`
2) 从左到右扫描：
   - 若 `Δu_k` 属于“小”，则 `(U[k], U[k+1])` 构成一个 cell 的左右列
   - 然后跳到 `k+2`（并期望下一次出现“大”或直接再出现“小”）

如果遇到缺列/错检，可用动态规划最大化“节律一致性”（进阶）。

#### 核心代码片段：dot-columns 两两配对成 cell-columns

```python
import numpy as np

def pair_dot_columns(U_cols: np.ndarray) -> list[tuple[float, float]]:
    if len(U_cols) < 2:
        return []
    diffs = np.diff(U_cols)
    if len(diffs) == 0:
        return []
    p25, p75 = np.percentile(diffs, [25, 75])
    thr = 0.5 * (p25 + p75)  # crude split small/large

    pairs = []
    i = 0
    while i < len(U_cols) - 1:
        if (U_cols[i + 1] - U_cols[i]) < thr:
            pairs.append((float(U_cols[i]), float(U_cols[i + 1])))
            i += 2
        else:
            i += 1  # skip stray column
    return pairs
```

说明：
- 这是“最小实现”，对缺列/多列会有错位风险；工程上可加入 DP：允许跳过少量列，使“(小,大,小,大)”节律一致性最大。

### 9.4 从 dot-rows 到 cell-rows（三行一组）

对 `V_rows` 的差 `Δv_k`：
- 连续两次“小” → cell 内三行
- 接一次“大” → 下一行 cell 的开始

扫描法：
- 找到 pattern `S,S,L,S,S,L...`（S=small, L=large）
- 将每三个 row 中心 `(r0,r1,r2)` 组成一个 cell-row 组

#### 核心代码片段：dot-rows 三行一组

```python
import numpy as np

def group_dot_rows(V_rows: np.ndarray) -> list[tuple[float, float, float]]:
    if len(V_rows) < 3:
        return []
    diffs = np.diff(V_rows)
    p25, p75 = np.percentile(diffs, [25, 75])
    thr = 0.5 * (p25 + p75)

    groups = []
    i = 0
    while i < len(V_rows) - 2:
        d1 = V_rows[i + 1] - V_rows[i]
        d2 = V_rows[i + 2] - V_rows[i + 1]
        if d1 < thr and d2 < thr:
            groups.append((float(V_rows[i]), float(V_rows[i + 1]), float(V_rows[i + 2])))
            i += 3
        else:
            i += 1
    return groups
```

### 9.5 cell 生成与 bitmask 赋值

当你得到每个 cell 的：
- 左列 u_L、右列 u_R
- 上/中/下行 v_T、v_M、v_B

则 6 个点位坐标为：
- 点 1：`(u_L, v_T)`
- 点 2：`(u_L, v_M)`
- 点 3：`(u_L, v_B)`
- 点 4：`(u_R, v_T)`
- 点 5：`(u_R, v_M)`
- 点 6：`(u_R, v_B)`

对每个点位，在凸点集合中查询半径 `r_match` 内是否存在点：
- `r_match ≈ 0.35 * du_small`（经验）
- 若存在多个点，取响应分数最高的一个

bitmask 赋值：
- 存在则该 bit=1，否则 bit=0

置信度建议：
- 由 6 个点位的“匹配分数”聚合（例如平均/最小值）
- 若某点位附近同时存在强凹点（V 高）则降低置信度（interpoint 冲突）

#### 核心代码片段：用 KDTree 做半径匹配并生成 bitmask

建议把“点坐标”和“点分数”绑定在一起：  
`P_uv[i] = (u,v)`，`score_c[i] = C_peak_score`（从响应图取样或归一化后得分）。

```python
from dataclasses import dataclass
import numpy as np
from scipy.spatial import cKDTree

@dataclass
class Cell:
    bits6: list[int]   # [b1..b6]
    conf: float        # 0..1

def build_cells(cell_rows: list[tuple[float,float,float]],
                cell_cols: list[tuple[float,float]],
                P_uv: np.ndarray,
                score_c: np.ndarray,
                Pv_uv: np.ndarray | None = None,
                score_v: np.ndarray | None = None,
                r_match: float = 6.0) -> list[list[Cell]]:
    tree_c = cKDTree(P_uv) if len(P_uv) else None
    tree_v = cKDTree(Pv_uv) if (Pv_uv is not None and len(Pv_uv)) else None

    grid: list[list[Cell]] = []
    for (vT, vM, vB) in cell_rows:
        row_out: list[Cell] = []
        for (uL, uR) in cell_cols:
            targets = [
                (uL, vT), (uL, vM), (uL, vB),
                (uR, vT), (uR, vM), (uR, vB),
            ]
            bits: list[int] = []
            confs: list[float] = []
            for (u, v) in targets:
                # convex match
                c_best = None
                c_score = 0.0
                if tree_c is not None:
                    idxs = tree_c.query_ball_point([u, v], r_match)
                    if idxs:
                        j = max(idxs, key=lambda t: float(score_c[t]))
                        c_best = j
                        c_score = float(score_c[j])
                bits.append(1 if c_best is not None else 0)

                # concave conflict penalty (optional)
                if tree_v is not None and score_v is not None:
                    vidxs = tree_v.query_ball_point([u, v], r_match)
                    if vidxs:
                        jv = max(vidxs, key=lambda t: float(score_v[t]))
                        v_score = float(score_v[jv])
                        if v_score > c_score + 1e-6:
                            c_score *= 0.5

                confs.append(c_score)

            # normalize/aggregate confidence: you should normalize score_c to [0,1] beforehand
            conf = float(np.mean(np.clip(confs, 0.0, 1.0)))
            row_out.append(Cell(bits6=bits, conf=conf))
        grid.append(row_out)
    return grid
```

### 9.6 Unicode Braille Patterns 输出

Unicode Braille Patterns 的位序是固定的（点 1..6 对应特定位）。  
工程上建议统一成一个函数，并写单测确保位序正确。

核心代码片段（点位→bitmask→Unicode）：

```python
def bits_to_int(bits6: list[int]) -> int:
    # bits6 order: [1,2,3,4,5,6]
    # Unicode braille uses bit positions:
    # dot1 -> 0x01, dot2 -> 0x02, dot3 -> 0x04, dot4 -> 0x08, dot5 -> 0x10, dot6 -> 0x20
    masks = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20]
    v = 0
    for b, m in zip(bits6, masks):
        if b:
            v |= m
    return v

def bits_to_unicode(bits6: list[int]) -> str:
    return chr(0x2800 + bits_to_int(bits6))
```

---

## 10. interpoint（双面）在单光照下怎么处理得更稳

单光照下 interpoint 的目标不是“完美恢复两面”，而是至少做到：
- **recto（凸点）尽量纯净**
- verso（凹点）作为第二层可选输出或干扰抑制

### 10.1 利用“带符号响应”的凸/凹分层

在 §6 的响应中：
- 凸点候选来自 `C = ReLU(R)`
- 凹点候选来自 `V = ReLU(-R)`

对 recto 输出只使用凸点集合；凹点集合用于：
- 冲突检测：若某点位附近凹点更强，说明该位置不确定
- 误检抑制：若某凸点候选在凹点图上也强，可能是噪声/皱褶边缘

### 10.2 “反相+翻转 trick”作为 verso 输出的补充（可选）

你调研里提到 AngelinaReader 的策略：verso 识别用 `invert + flip`。  
在我们的框架里，也可用于提高 verso 的召回：
- 生成 `I_inv = 1 - I_norm`
- 对 `I_inv` 再跑一遍 §6~§9，得到另一套“凸点集合”，把它解释成 verso 的凸点

但要注意：古籍噪声在反相后会被放大，必须配合网格反筛与置信度门控。

### 10.3 单光照无法彻底解决的情况（必须认清上限）

以下情况会让凸/凹符号失真，建议直接转多光照：
- 页面强弯曲导致局部法向变化大
- 光源距离过近，整页有效光向变化大
- 强镜面反光/过曝导致高光饱和
- 手机 HDR 把阴影抹平

---

## 11. 质量门控（什么时候“单光照可用”，什么时候必须升级）

建议在 pipeline 末端输出一组质量分数，作为：
- 自动重拍提示
- 自动切换多光照模式的触发条件

推荐的可计算分数：

1) **周期性评分（Periodicity score）**  
   - 在旋正后的点集上，`Δu`、`Δv` 是否呈现清晰的双峰/三节律  
2) **网格拟合残差（Grid residual）**  
   - 点到最近网格点位的距离中位数/95 分位  
3) **凸/凹分离度（Separation score）**  
   - 在预测的点位上，`C` 与 `V` 的对比是否一致（recto 位点应 C≫V）  
4) **密度合理性（Density sanity）**  
   - 每 cell 平均点数是否在合理范围（例如 2~4），极端偏离说明误检/漏检严重  

触发升级的简单规则（示例）：
- 若网格残差 > `0.25 * du_small` → 建议重拍或多光照  
- 若凸/凹分离度低（大量点位 C≈V）→ 多光照  

---

## 12. 复杂度与工程实现建议

### 12.1 计算量

主要成本在 §6 的多尺度卷积：
- `O(#sigma * H * W * k^2)`（k 为核尺寸）

优化建议：
- 核可做成 separable 近似（高级优化）
- `sigma_list` 不必太多：先自标定找到主尺度再做±1 两档即可
- 只对页面 ROI 做处理（先粗检测页面区域/裁切）

### 12.2 推荐代码组织（可直接照着建工程）

```
braille_ocr/
  io.py                # 读图、写可视化、导出 JSON/Unicode
  preprocess.py        # §5
  directional_filter.py# §6
  peaks.py             # §7
  geometry.py          # §8（主方向/旋正/距离统计）
  grid_fit.py          # §9（1D 聚类、节律配对、cell 生成）
  interpoint.py        # §10（凸凹冲突、verso 输出）
  quality.py           # §11（质量分数与门控）
  demo.py              # CLI / notebook
```

### 12.3 调试可视化（必做，否则很难迭代）

至少输出这些中间结果：
- `I_norm`（归一化图）
- `C`、`V`（凸/凹响应热力图，最好伪彩）
- 凸点/凹点候选叠加图（不同颜色）
- 网格线/点位模板叠加图
- 输出 Unicode 点阵渲染（把点阵重新画回去，对齐原图）

---

## 13. 与语言模型/文本层容错的接口（安全用法）

你提出“点阵错个别点，LLM 仍能推回正确文字”，这在“作业快拍/现代文本”确实常见；但在古籍抢救要避免“看似通顺但不忠实”。

建议的安全接口是：**把不确定性显式传递**，让语言模型做“受约束的重打分”，而不是自由改写。

### 13.1 cell 级候选集合（最小翻转）

对低置信 cell（例如某些点位 C≈V）：
- 生成候选 bitmask：只允许翻转 1 个点位（或最多 2 个）
- 语言模型只在候选集合上选择最可能序列

这比让 LLM 直接“读图输出文本”更可控，也更容易审计。

---

## 14. 可行性结论与建议

### 14.1 可行性结论

在“单光照 + 光向统一可控 + 顶视 + 分辨率足够”的约束下：
- 单张照片实现凸/凹分离与 recto 点阵输出 **技术上可行**；
- 关键难点不在算力，而在：**照明符号稳定性、古籍反照率噪声、以及网格规整的鲁棒性**；
- 只要把“带符号方向匹配滤波 + 网格先验反筛 + 质量门控”三件事做好，就能达到可用。

### 14.2 工程建议（务实路径）

1) 先实现本文单光照 pipeline，跑通“原图→Unicode 点阵→可视化回放”闭环  
2) 用自采古籍小集做迭代（10 页起），把质量门控阈值调出来  
3) 当门控触发率过高（单光照失败多），再引入多光照模式作为“高精度开关”  

> 这能让你用单光照覆盖大部分页（低成本），对困难页再用多光照兜底（高精度）。

---

## 15. 扩展方案：双面双拍交叉校验（recto/verso pairing）

你提出的“拍正反两面 → 交叉比对校验”是一个非常强的工程思路：它相当于给单光照方案再增加一条独立证据源，常见收益是：

- **降低误检（false positive）**：纸纹/霉斑造成的假点通常不会在两面同一物理位置同时出现（或符号一致出现）。
- **补回漏检（false negative）**：某些凸点在本面很弱，但在背面凹痕可能更明显（反之亦然）。
- **更好地做置信度校准**：对每个点位的 `p(bit=1)` 可以融合两面的证据，低置信度区域更集中、候选更少，更利于后端纠错。

但要强调一个现实前提：双面双拍的效果上限主要由**配准（registration）**决定。下面给出一套可实现的配准与融合路径。

### 15.1 数据采集 SOP（让“可配准”成为默认）

目标：两张照片（recto/verso）尽量满足“同一平面坐标系下只差一个镜像 + 小的仿射变化”。

建议 SOP：
- 使用固定相机支架 + 固定页面承托板（尽量平整）
- 拍 recto 后翻页拍 verso 时：
  - **翻页轴固定**（例如始终沿竖直轴像翻书一样翻，避免有时左右翻、有时上下翻）
  - **保留同一条边作为“上边/书脊边”**（避免 180° 随意旋转）
- 在承托板上放两个不会遮挡内容的“角标/标尺”（例如四角外侧小贴纸或框线），用于后续估计外框与尺度
- 两面尽量使用相同光向（仍满足本文“光向统一”假设）

如果古籍装订导致页面弯曲明显，建议在每面独立做一次 dewarp（即便是简化版：四角透视矫正），否则“镜像+仿射”会被非刚性形变破坏。

### 15.2 坐标关系：镜像 + 几何变换（最重要的概念）

物理上，同一个“凸点”（在 recto 面是凸）在 verso 面应表现为“凹”（压痕），其平面坐标是镜像后的同一位置。

若你把 verso 图片先做一次水平镜像（记为 `flipX`），使其“阅读方向”与 recto 一致，则理论上：

- recto 的凸点 ↔ verso(镜像后) 的凹点
- verso 的凸点 ↔ recto 的凹点

因此融合时，你会用到四张证据图：
- `C_R`：recto 的凸响应（convex）
- `V_R`：recto 的凹响应（concave）
- `C_V`：verso 的凸响应（convex）
- `V_V`：verso 的凹响应（concave）

以及一个几何映射 `T: verso_flip → recto`（或其逆）。

### 15.3 配准（registration）：从“粗对齐”到“细对齐”

推荐做成两级：

#### 15.3.1 粗对齐：外框/四角 → 单应性（homography）

如果能检测到页面四角（或承托板角标），先做一个透视矫正，把两面都 warp 到同一标准矩形（同尺寸）：

1) 检测四角点 `p1..p4`
2) `H = findHomography(p, P_std)` 把图像 warp 到标准平面

做完这一步，理论上 `T` 已经接近“水平镜像 + 平移/微小缩放”。

#### 15.3.2 细对齐：用点阵本身做“网格配准”

在两面分别跑完本文单光照 pipeline 的 §6~§9 后，你会得到每面各自的网格参数：
- `theta_grid`（主轴角）
- `du_small, dv_small`
- `cell_grid` 的行列数与每个 cell 的中心/边界（隐含了一套“页面坐标系”）

细对齐建议使用“控制点”而不是直接做特征匹配（点阵重复导致传统特征容易错配）：

- 在 recto：取所有 cell 的 6 个点位坐标 `Q_R = {q_k}`
- 在 verso（先 flipX）：取所有 cell 的 6 个点位坐标 `Q_V = {q'_k}`
- 用相同的 `(row,col,dot_index)` 作为对应关系，拟合一个仿射/单应性/薄板样条（TPS）：
  - 简单场景：仿射足够
  - 页弯曲：TPS / 分块仿射更稳

> 关键点：这里不要求你“先把点位全识别正确”，因为控制点可以用“网格线交点/列中心/行中心”这类更稳定的几何量，而不是用每个具体点是否存在。

### 15.4 交叉校验与概率融合：让置信度更“像概率”

一旦有了映射 `T`，你就可以把 verso 的证据投影到 recto 坐标系，再与 recto 的证据融合。

以“recto 的某个期望点位 q（属于某 cell 的某 dot_index）”为例：

- 本面证据：`p_R = p(convex at q | recto)`（来自 §1.1.2 的 bit-level 软匹配）
- 反面证据：在 verso_flip 上取同位置的凹证据：  
  `p_V = p(concave at T^{-1}(q) | verso)`（同样用软匹配得到）

融合（把两面当成近似独立证据源，工程上常用）：

- **OR 融合**（偏召回）：`p_fused = 1 - (1 - p_R) (1 - p_V)`
- **logit 融合**（更像贝叶斯加证据）：`logit(p_fused) = logit(p_R) + logit(p_V) - logit(p0)`  
  - `p0` 可取先验（例如 0.1~0.2），用于避免过度自信

同理，对于 verso 的凸点位，你融合 `p(convex | verso)` 与 `p(concave | recto)`。

> 这一步会直接改进你最关心的 `p6`：它由“单面证据”变成“两面一致性证据”，低置信度会更集中在真正困难区域（褶皱/阴影/破损）。

#### 核心代码片段：概率融合（示例）

```python
import numpy as np

def fuse_or(p1: float, p2: float) -> float:
    p1 = float(np.clip(p1, 0, 1))
    p2 = float(np.clip(p2, 0, 1))
    return 1.0 - (1.0 - p1) * (1.0 - p2)

def logit(p: float, eps: float = 1e-6) -> float:
    p = float(np.clip(p, eps, 1 - eps))
    return np.log(p / (1 - p))

def sigmoid(x: float) -> float:
    return float(1.0 / (1.0 + np.exp(-x)))

def fuse_logit(p1: float, p2: float, p0: float = 0.15) -> float:
    return sigmoid(logit(p1) + logit(p2) - logit(p0))
```

### 15.5 用双面校验“反推纠错”的正确方式

双面校验能减少你后端纠错（规则/LLM）的搜索空间。推荐顺序是：

1) 先做几何配准与 `p6` 双面融合  
2) 只对仍然低置信的 cell 生成候选（翻转 1~2 个点位）  
3) 后端模型只在候选集合上重打分

这样就能实现你说的目标：**前端不追求 100% bit-perfect，但要把不确定性变得“可用、可控、可约束”。**

### 15.6 失败模式与规避

- **配准错误**：一旦 `T` 不准，融合会把错误当证据叠加，反而更糟。  
  - 规避：先做粗对齐（外框）再做细对齐（网格控制点）；并对 `T` 的残差打分，残差过大则禁用融合。
- **页弯曲差异**：两面拍摄时弯曲形态不同，单应性不够。  
  - 规避：两面各自 dewarp；或用 TPS/分块仿射做非刚性映射。
- **压痕不可见**：纸厚/光照不合适导致另一面凹痕很弱。  
  - 规避：把反面证据作为“加分项”而不是硬约束；融合用 OR/软证据。
