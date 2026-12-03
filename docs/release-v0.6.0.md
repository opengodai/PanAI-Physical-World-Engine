# PanAI Physical World Engine v0.6.0

同一源码提交交付 Linux x86_64 引擎、工作台、C++ SDK、浏览器 SDK 和源码归档。

## 世界引擎能力

- Gaussian 相机可绑定到动态刚体。PanAI 按物理位姿计算世界相机的位置和朝向，归档同一仿真时刻的 RGB 与米制深度。
- 世界推进可读取已归档的深度帧，选择继续前进或发出停车指令。决策保留观测来源、深度摘要和已发送的速度动作。
- 新增连续深度控制作业和浏览器 SDK 的 `runDepth()`。一次提交可自动完成多轮推进与观测，遇到障碍时停车，或在达到轮数上限时结束。作业支持取消，并保留最后一轮成功推进的续算来源。

## 运行与验证

- Linux 合成房间验证了相机随体、原生 Gazebo 推进、Open3D Gaussian 深度观测和自动停车。连续作业在第 5 轮停车，也验证了轮数上限、取消和幂等提交。
- 深度控制用于仿真。此次未接入实测。CARLA 原生车辆作业和 Cosmos 3 原生视频生成仍待验证。
- 程序包包含 PanAI 构建产物。Gazebo、Open3D 渲染资源、外部求解器和模型权重由部署方提供。按 `PLATFORM-MANIFEST.json` 与 [工作流手册](workflow-guide.md) 配置。

下载附件后用 `SHA256SUMS` 核对。浏览器 SDK 可用 `npm install ./panai-physical-world-engine-sdk-0.6.0.tgz` 安装。 [构建与接入说明](engine-guide.md)
