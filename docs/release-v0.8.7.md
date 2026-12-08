# PanAI Physical World Engine v0.8.7

本版完成民用建筑组件独立建仓与 Platform 迁移，并把 Engine、Platform、C++ SDK 与浏览器 SDK 纳入同一套 fresh-clone 验收。

## 民用建筑组件

- 原生 Building SDK 独立为 v0.8.7，包含建筑热工、IFC 文档编辑及安装后 C++ consumer。
- Platform 成为建筑模型输入、HVAC 回放、IFC—EnergyPlus 前处理和迁移安装包的正式源码归属。
- 服装修订、服装质检与纸样、纺织烘干、固定式光伏与风电、果园水量和项目管理源码归入 Platform。
- IFC 前处理覆盖两个实际 IFC 算例和四种设计日输入；EnergyPlus 26.2.0 完成四个设计日与一个全年工况。

## 验收范围

- 从 GitHub 重新克隆 Engine 与 Platform 后独立构建。
- 通用全量配置 ctest：62/62 通过。
- Platform 应用 ctest：12/12 通过。
- 两个建筑应用独立交付：building-civil 4/4，building-model-tools 1/1，building-hvac 1/1，building-energy 2/2。
- 安装态 CLI、工作台 API、C++ SDK consumer 和浏览器 SDK 5/5 通过。
- 发行候选包解包后重新回读能力、命令和工作台。
- Platform v0.8.7 发行已独立发布；非建筑应用独立交付 8/8 通过。
- Engine 与 Platform 的轻量 GitHub Actions 门禁均已实际运行通过。

## 保留与边界

- 两个旧建筑仓库的源码、标签、Git bundle 与全部发行资产已保存在新主仓 `archive/`，内容完整性已核对。
- 两个旧仓库已在本版发布后删除；源码、标签、Git bundle 与全部发行资产保留在新主仓 `archive/`，删除回执见 `verification/old-repo-deletion-20261208.json`。
- Platform 配套发行：https://github.com/opengodai/PanAI-Physical-World-Platform/releases/tag/v0.8.7
- 本版验收属于本机软件与工程算例验收，不是现场测量，也不包含第二台物理设备验收。
- 通用引擎的完整功能范围仍以本仓库文档和各领域验收记录为准；本版新增重点是民用建筑组件迁移与发布闭环。

详细证据见 `verification/general-fresh-clone-20261208.json`、`verification/general-release-candidate-20261208.json`、`verification/old-repo-archive-completeness-20261208.json` 与 `development/building-delivery/RELEASE-v0.8.7.md`。
