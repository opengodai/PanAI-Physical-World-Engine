# PanAI Physical World Engine v0.8.0

本版交付 Linux x86_64 平台与工作台、C++ SDK、浏览器 SDK 和同一提交的完整源码归档。

- **IFC 整层结构分析**从原 IFC 的截面、轴线、放置和连接建立梁格。钢结构别墅整层算例覆盖 99 根梁，以 IFC GlobalId 关联位移。两档网格最大位移分别为 11.522 mm 与 11.619 mm。
- **跨进程恢复**记录 FMI 控制器、电池和水箱联算的检查点。注入电池子进程中断后，从 90 s 续算到 360 s，拼接结果在数值容差内与不中断基线一致。 [P0 离线验收](../verification/p0-offline.md)
- **地下水代理**使用冻结的 PhysicsNeMo 模型独立预测水头。12 个 MODFLOW 留出工况的平均 RMSE 为 2.26 mm，最坏工况 RMSE 为 4.14 mm。参考解工作流测试了越域拒绝、误差超限拒绝和原生结果回退。 [P1 离线验收](../verification/p1-offline.md)
- **发行包回放**覆盖 CPU 和 CUDA，验收场景包含 8、64 和 256 个并行世界。每组重复运行归档的轨迹摘要一致。

以上证据来自离线数值工况。代理适用范围、冷启动耗时、结构模型假设及宿主依赖见验收记录。模型权重、原生共享库和外部求解器由部署方提供。设备接入与现场数据验证留待后续阶段。

下载时使用 `SHA256SUMS` 核对文件。浏览器 SDK 可用 `npm install ./panai-physical-world-engine-sdk-0.8.0.tgz` 安装。 [构建与部署说明](engine-guide.md) · [专有授权声明](../LICENSE.md)
