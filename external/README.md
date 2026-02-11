# external/

本目录用于放置**可选**的第三方参考仓库（本仓库的调研文档里会引用它们的设计思路/数据格式/评测脚手架）。

为避免把第三方代码直接发布进本仓库，默认做法是：
- 在 Git 里忽略这些目录（见仓库根目录的 `.gitignore`）
- 需要时手动克隆到 `external/`，便于本地阅读与对照实现

## 建议的克隆命令

```bash
git clone https://github.com/IlyaOvodov/AngelinaReader external/AngelinaReader
git clone https://github.com/yeluo1994/DSBI external/DSBI
git clone https://github.com/snoop2head/DotNeuralNet external/DotNeuralNet
```

> 注：未来如果需要可复现性（固定版本），建议在本文补充每个仓库的 commit hash（或改为子模块并锁定到特定 commit）。
