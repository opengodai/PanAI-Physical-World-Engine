# PanAI Physical World Engine v0.5.0

同一源码提交交付 Linux x86_64 引擎、工作台、C++ SDK、浏览器 SDK 和源码归档。

## 世界引擎能力

- 从 MARSIM 扫描、FAST-LIVO2 定位建图、ImMesh 三角网格重建接入 PanAI 世界资产。BALM 可精修带初始位姿的多帧点云。
- Gazebo 读取 ImMesh 归档网格并计算碰撞。世界推进按同一份网格、变换和时间步长重放轨迹，核对前缀后执行追加动作。Open3D Gaussian 可随续算输出 RGB PNG 和米制深度 PFM。
- 新增 Gazebo 原生 IMU、MOOSE 瞬态热扩散、Code_Aster 稳态导热和 Ifc2CA 工况求解。IFC 可自动生成直梁分析模型和网格。

## 运行与验证

- Linux 合成工况通过 ImMesh → Gazebo 碰撞 → 续算 → Open3D Gaussian 观测。验证比对了归档网格 SHA-256、精确轨迹前缀、追加动作和观测的仿真时刻。
- CARLA 作业适配器及 Cosmos 3 生成接口作为可选接入。CARLA 原生车辆作业、Cosmos 3 原生视频生成和实测工况留待后续验证。
- 程序包包含 PanAI 构建产物，原生共享库、Open3D 渲染资源、外部求解器和模型权重由部署方提供。按 `PLATFORM-MANIFEST.json` 与 [工作流手册](workflow-guide.md) 配置。

下载附件后使用 `SHA256SUMS` 核对。浏览器 SDK 可用 `npm install ./panai-physical-world-engine-sdk-0.5.0.tgz` 安装。 [构建与接入说明](engine-guide.md)
