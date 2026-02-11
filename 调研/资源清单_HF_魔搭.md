# 资源清单（HuggingFace & 魔搭 ModelScope）

> 目的：把“可迁移的模型/数据集/演示”按任务归档，并记录适配盲文 OCR 的改造点。

## 记录模板（Models）

### <模型/家族名>
- 平台：HF / 魔搭
- 任务：分割 / 关键点 / 检测 / 图像增强 / image-to-text / 语言模型
- 适配点：输入通道（多光照）/ 输出格式（点阵/序列）/ 训练脚手架
- interpoint 相关性：高/中/低
- 许可证/商用限制：
- 备注：

## 记录模板（Datasets）

### <数据集名>
- 平台：HF / 魔搭 / 其他
- 数据类型：新纸/古籍；单面/双面 interpoint；单光照/多光照/深度
- 标注：点中心 / 分割 / 盲文序列 / 拼音/汉字
- 规模：
- 许可证/隐私/版权注意事项：
- 备注：

## 已收集

> 下面条目为 2026-02-10 通过 HuggingFace API 搜索 `braille` 得到的初步线索；建议逐个点进卡片确认：数据形式（图片/文本）、标注形式、许可证。

## HuggingFace（Models）

- [snoop2head/yolov8m-braille](https://huggingface.co/snoop2head/yolov8m-braille) — 与点/字符检测相关（建议核对训练数据来源是否匹配古籍/双面）
- [Violet-yo/mt5-small-ft-Chinese-Braille](https://huggingface.co/Violet-yo/mt5-small-ft-Chinese-Braille) — 中文盲文相关的序列模型（更偏“盲文文本→文本”方向）
- [Prakash999/Braille_Dot_Detection](https://huggingface.co/Prakash999/Braille_Dot_Detection) — 点检测相关线索（需核对任务类型/标注）

## HuggingFace（Datasets，偏“中文盲文文本/规则”）

- [Violet-yo/Chinese-Braille-Dataset-Full-Tone](https://huggingface.co/datasets/Violet-yo/Chinese-Braille-Dataset-Full-Tone)
- [Violet-yo/Chinese-Braille-Dataset-No-Tone](https://huggingface.co/datasets/Violet-yo/Chinese-Braille-Dataset-No-Tone)
- [Violet-yo/Chinese-Braille-Dataset-10per-Tone](https://huggingface.co/datasets/Violet-yo/Chinese-Braille-Dataset-10per-Tone)
- [sunwu51/chinese_braille_3k_rows](https://huggingface.co/datasets/sunwu51/chinese_braille_3k_rows)
- [Violet-yo/Passage-Chinese-Braille-Dataset-Full-Tone](https://huggingface.co/datasets/Violet-yo/Passage-Chinese-Braille-Dataset-Full-Tone)
- [Violet-yo/Phrase-Chinese-Braille-Dataset-Full-Tone](https://huggingface.co/datasets/Violet-yo/Phrase-Chinese-Braille-Dataset-Full-Tone)

用途建议：
- 这些数据更适合用于 **“盲文序列→拼音/汉字”** 的规则/模型后处理与消歧，不直接解决“凸点检测”。

## HuggingFace（Spaces，快速看 Demo/交互）

- [snoop2head/braille-detection](https://huggingface.co/spaces/snoop2head/braille-detection)
- [snoop2head/braille-translation](https://huggingface.co/spaces/snoop2head/braille-translation)
- [doctorclaude/Braille-Lens](https://huggingface.co/spaces/doctorclaude/Braille-Lens)
- [lep1/braille-recognition-model](https://huggingface.co/spaces/lep1/braille-recognition-model)

## 魔搭（ModelScope）

本次未能稳定抓取魔搭的结构化搜索 API（站点存在反爬/跳转），但推荐你按任务在站内直接搜：
- 视觉：`文档` / `OCR` / `图像增强` / `图像分割` / `关键点`
- 中文后处理：`拼音` / `纠错` / `分词` / `语言模型`

