# PanAI Physical World Engine v0.8.1

本版交付 Linux x86_64 平台与工作台、C++ SDK、浏览器 SDK，以及同一提交的完整源码归档。

- **重型机械制造**新增减速箱壳体算例，从 STEP 原生几何出发，复核几何体积、生成四面体网格并回放铸后冷却温度场。
- **算力芯片设计**新增 4×4 INT8 脉动阵列、SystemVerilog 测试平台和逐拍日志回放。四组矩阵的 640 个逐拍单元检查全部通过。 [算例与复现](industrial-scenes.md)
- **祈年殿**用 31 张实拍照片融合 558,532 个彩色点，并附上 PLY 和来源说明。台基下部、楼梯与背面仍有采集缺口。 [照片来源与重建记录](temple-of-heaven-reconstruction.md)

下载后使用 `SHA256SUMS` 核对。平台按发行清单配置宿主依赖。浏览器 SDK 可用 `npm install ./panai-physical-world-engine-sdk-0.8.1.tgz` 安装。 [构建与部署说明](engine-guide.md) · [专有授权声明](../LICENSE.md)
