# PanAI Physical World Engine v0.8.6

本版扩展民用建筑热工研发功能，延续 v0.8.5 的 C++/CUDA 电热交换、原生隐式热网络及统一 SI 状态契约。

- 建筑热网络检查点绑定模型、求解库和状态 SHA256。错误模型、时钟及二进制摘要拒绝续算。
- 新增建筑分时天气边界及温度观测比对工具，支持按时间和资产 ID 核对。
- 新增多层建筑墙体、二维规则条带热桥及多房间与围护结构联合建模入口，复用原生热网络求解和状态归档。
- 材料属性、几何、热容量、换热面积和层间热阻保持明确的 SI 量纲。
- SDK 更新检查点及分时天气类型。

开发验收包含连续 24 小时与 7 天续算，独立解析与矩阵参考、网格和时间步收敛、能量账及格式错误拒绝。详细证据见 verification 目录中的 building-thermal-checkpoint、building-weather、building-wall、building-thermal-bridge 和 building-energy-model 验收记录。

本版模型范围为集中参数房间热工与规则分层墙体；数据为本机软件验收的合成工况和独立解析、矩阵参考。通用 CFD/FEM、任意复杂建筑节点和真实现场标定不属于本次版本新增的验收声明。

离线开发环境沿用 [恢复手册](../development/RECOVERY.md) 及 r4 固定资产来源。Linux 发行包需满足 PLATFORM-MANIFEST.json 中声明的宿主依赖。
