# PanAI Physical World Engine v0.5.0-preview.1

本次交付为源码开发预览。通过本 Release 的 Source code ZIP 或 tar.gz 下载对应源码。C++ 引擎与浏览器 SDK 的源码版本为 `0.5.0-preview.1`，CMake 包的数值版本为 `0.5.0`。正式版的 Linux 引擎、工作台和 SDK 安装包见 [v0.4.0](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.4.0)。

## 新增能力

- 世界资产可归档 ROS 里程计、点云与网格。MARSIM、FAST-LIVO2 和 ImMesh 可在同一作业内串联仿真扫描、定位建图和网格重建。BALM 可用多帧点云精修轨迹。
- Gazebo 重建网格碰撞作业可直接引用 ImMesh 归档。Open3D Gaussian 观测可读取碰撞网格和刚体末态，输出 RGB PNG 与米制深度 PFM。
- 新增 Gazebo 刚体世界及原生 IMU、MOOSE 瞬态热扩散、Code_Aster 稳态导热，以及 Ifc2CA 分析输入和 IFC 直梁自动建模求解。
- CARLA 车辆作业可连接由使用方配置的本机实例，归档车辆时序与原生帧号。

## 验证状态

- 开发期间用合成工况验证了 MARSIM → FAST-LIVO2 → ImMesh 联动、FAST-LIVO2 相机模式、BALM 精修和 IFC 直梁分析。
- 重建网格进入 Gazebo 碰撞、Open3D Gaussian 原生渲染和 CARLA 原生车辆运行仍待验证。此次发布准备只执行版本与源码检查。
- 预览版提供源码。预编译运行包、浏览器 SDK 安装包、外部求解器和模型权重由相应发行渠道提供。

参见 [构建说明](engine-guide.md) 和 [工作流手册](workflow-guide.md)。
