# 资源清单（GitHub）

> 用法：每找到一个仓库，按“1 条 = 1 段”记录。优先记录可复现内容：数据、标注工具、评测脚本、多光照/3D 采集方案。

## 记录模板（复制后填写）

### <项目名>
- 链接：
- 主题标签：点检测 / interpoint / 多光照 / 版面规整 / 中文盲文 / 后处理 / 标注工具 / 数据集
- 是否覆盖 interpoint：是/否/不确定
- 输入：单张 / 多张光照 / 深度
- 标注形式：点中心 / 分割掩码 / 字符序列 / 文本
- 复现成本：低/中/高（含依赖、数据可得性）
- 许可证：
- 备注（关键思路/可直接复用的代码路径）：

## 已收集

> 下面条目为 2026-02-10 通过 GitHub Search/API 初步筛到的“高相关”资源；建议后续按模板补齐复现备注与许可证。

## 盲文基础设施（编码/翻译/生态）

- [liblouis/liblouis](https://github.com/liblouis/liblouis) — 盲文翻译/回译引擎与多语言表格（做“盲文→拼音/汉字”前的关键基础设施）
- [brltty/brltty](https://github.com/brltty/brltty) — 盲文终端/显示器生态（理解真实使用链路与输出格式）

## 盲文 OCR 引擎/实现（单面/通用）

- [IlyaOvodov/AngelinaReader](https://github.com/IlyaOvodov/AngelinaReader) (★86) — Braille photo → text 的开源实现
- [IlyaOvodov/AngelinaDataset](https://github.com/IlyaOvodov/AngelinaDataset) (★41) — Angelina Braille Images Dataset
- [snoop2head/DotNeuralNet](https://github.com/snoop2head/DotNeuralNet) (★26) — 轻量级 OBR（“in the wild”）方向
- [antony-jr/OpticalBrailleRecognition](https://github.com/antony-jr/OpticalBrailleRecognition) (★5) — OpenCV/Python 的 OBR 实现（可作传统基线/预处理参考）
- [alenakokorina24/Braille-translation](https://github.com/alenakokorina24/Braille-translation) (★2) — 合成数据 + Faster R-CNN（值得重点看“合成数据”策略）

## 双面 interpoint（数据/专题）

- [yeluo1994/DSBI](https://github.com/yeluo1994/DSBI) (★26) — Double-Sided Braille Image Dataset（双面识别的关键入口）
- [tanveerTFF/Bangla-Double-Sided-Braille-Dataset-annotated-for-YOLOv8](https://github.com/tanveerTFF/Bangla-Double-Sided-Braille-Dataset-annotated-for-YOLOv8) (★0) — Bangla 双面盲文数据集（YOLOv8 框标注）

## 中文盲文/拼音/端到端（与本项目最贴近）

- [AlanYWu/ChineseBrailleTranslation](https://github.com/AlanYWu/ChineseBrailleTranslation) (★10) — NeurIPS HS 2024：Vision-Braille（中文盲文图像→文本端到端）
- [tengben0905/braille2text_chinese](https://github.com/tengben0905/braille2text_chinese) (★4) — 汉语与中国盲文互译（规则/工程实现可能可复用）
- [BaldPulse/Braille_Simplified_Chinese_Translater](https://github.com/BaldPulse/Braille_Simplified_Chinese_Translater) (★3) — 盲文符号→简体中文拼音（“盲文→拼音”链路参考）
- [DWSDavid/SenTranslator-Physical-Chinese-braille-translator](https://github.com/DWSDavid/SenTranslator-Physical-Chinese-braille-translator) (★4) — 中文/英文/数字盲文翻译与物理输出（系统工程参考）
- [KujouRinka/AngelinaReader](https://github.com/KujouRinka/AngelinaReader) (★2) — AngelinaReader fork，增加简单中文支持
- [wangjialiang678/chinese-braille-ocr](https://github.com/wangjialiang678/chinese-braille-ocr) (★0) — 中文盲文 OCR（描述里提到古籍修复/移动快拍；值得跟进）

## 通用视觉（为“凸凹分离 / 多光照”提供可复用底座）

- [satoshi-ikehata/SDM-UniPS-CVPR2023](https://github.com/satoshi-ikehata/SDM-UniPS-CVPR2023) (★198) — 通用 Photometric Stereo（CVPR 2023）
- [guanyingc/SDPS-Net](https://github.com/guanyingc/SDPS-Net) (★192) — 学习式非标定 PS（CVPR 2019 Oral）
- [guanyingc/PS-FCN](https://github.com/guanyingc/PS-FCN) (★112) — 学习式标定 PS（ECCV 2018）

## 页面去弯曲/文档处理（古籍拍摄必要）

- [taeho-kil/Document-Image-Dewarping](https://github.com/taeho-kil/Document-Image-Dewarping) (★410) — 经典 dewarp 工程入口
- [lmmx/page-dewarp](https://github.com/lmmx/page-dewarp) (★197) — cubic sheet model 的 page dewarp 库
- [gwxie/Document-Dewarping-with-Control-Points](https://github.com/gwxie/Document-Dewarping-with-Control-Points) (★195) — 控制点式 dewarp

