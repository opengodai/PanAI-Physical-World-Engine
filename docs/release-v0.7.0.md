# PanAI Physical World Engine v0.7.0

同一源码提交交付 Linux x86_64 引擎、工作台、C++ SDK、浏览器 SDK 和源码归档。

## 世界引擎能力

- 持续 Gazebo 世界会话接受分批动作，按独立周期采样 RGB、深度和 IMU。会话中断后可使用归档网格和动作逐批验证重放，再继续推进。
- OpenUSD 物理描述归档稳定 Prim 路径、轴向、长度和质量单位、刚体、碰撞形状、关节、驱动、材质和相机。当前 Gazebo 会话支持导入带明确质量或密度的轴对齐动态盒体。
- Newton 提供 CPU 和 CUDA 批量世界、按种子重置、逐世界动作和轨迹导出。
- OpenFOAM／MFEM 双向流固耦合及 MuJoCo 刚柔接触归档统一格式的接口约定，记录交换量、单位、时间窗、接受条件与回滚方式。
- PhysicsNeMo 地下水代理可在超出适用范围或误差超限时选择已归档的 MODFLOW 水头。默认策略仍由误差阈值拒绝该代理结果。

## 验证与运行边界

- 合成场景已用同一 Gazebo 进程推进到第 720 步，恢复后继续到第 724 步。OpenUSD 盒体导入、Newton CPU／GPU 独立环境、preCICE 原生回滚、刚柔接触和代理原生回退均已在本地验证。既有深度控制作业已回归。
- 会话恢复当前采用可验证重放。关节执行、原生会话快照和策略训练器仍在开发。CARLA 原生车辆运行、Cosmos 3 原生视频生成和实测工况仍待验证。
- 原生共享库、外部求解器、Open3D 渲染资源及模型权重由部署方提供。查看发行包的 `PLATFORM-MANIFEST.json` 以及 [工作流手册](workflow-guide.md)。

下载附件后使用 `SHA256SUMS` 核对。浏览器 SDK 可用 `npm install ./panai-physical-world-engine-sdk-0.7.0.tgz` 安装。 [专有授权声明](../LICENSE.md) · [构建说明](engine-guide.md)
