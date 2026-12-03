# PanAI Physical World Engine

**面向物理 AI 的世界引擎。** PanAI 将场景、刚体、传感器和多物理系统绑定到同一个世界版本。应用可以施加动作、推进仿真、读取观测，并从归档状态续算。每次作业保留资产、仿真时钟、输入、求解器版本和结果来源。

[下载 v0.7.0](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.7.0) · [构建引擎](docs/engine-guide.md#构建和入口) · [工作流示例](docs/workflow-guide.md) · [项目授权](LICENSE.md)

v0.7.0 加入持续世界会话。应用可在同一 Gazebo 场景里连续提交动作、采集同步观测，并从归档动作逐批校验恢复。 [版本说明](docs/release-v0.7.0.md)

## 从物理状态到下一步动作

[![PanAI 合成仿真中的连续深度控制，前四轮继续推进，第五轮在距墙约 0.42 米处停车](docs/images/panai-depth-control.png)](docs/workflow-guide.md#由深度观测推进世界)

在 v0.6.0 的合成房间工况中，Gazebo 推进机器人位姿，Open3D 为随体相机渲染 RGB 和米制深度。PanAI 用上一帧深度选择下一轮速度。作业自动执行 5 轮，在距墙约 **0.42 m** 处停车，并保留每轮深度、决策和续算来源。该工况验证的是仿真中的控制链路。 [发行与验证记录](docs/release-v0.6.0.md)

## 引擎能力

| 能力 | 已交付的工作流 |
|---|---|
| 世界状态与动作 | 创建版本化场景，提交速度动作，查询资产状态，并按已归档轨迹续算。刚体后端包括 Newton、Genesis、Drake、Chrono 和 Gazebo。 |
| 感知与重建 | MARSIM → FAST-LIVO2 → ImMesh 串联扫描、定位建图与网格重建，BALM 可精修多帧轨迹。重建网格能进入 Gazebo 参与碰撞。 |
| 虚拟传感器与控制 | Gazebo 原生 IMU、Open3D Gaussian 的 RGB 与深度输出，以及按仿真时钟运行的随体相机和连续深度控制。 |
| 多物理联合仿真 | OpenFOAM 与 MFEM 经 preCICE 交换力和位移。SOFA、MOOSE、FMI、EnergyPlus 和 MODFLOW 提供不同领域的求解与结果回读。 |
| 设计与工程数据 | 处理 STEP、BREP、IFC、OpenUSD、点云和体素数据，支持 IFC 直梁自动生成分析模型和网格，并交给 Code_Aster 求解。 |
| 预测与选优 | 归档观测、校准参数、比较分支与方案。PhysicsNeMo 地下水预测可用 MODFLOW 工况核对。 |

CARLA 和 Cosmos 3 已提供可选接入。CARLA 原生车辆运行、Cosmos 3 原生视频生成及实测工况仍待验证。 [能力与验证边界](docs/release-v0.6.0.md)

## 工作流图例

<table>
  <tr>
    <td width="33%" valign="top">
      <a href="docs/engine-guide.md#用原生求解器推进世界"><img src="docs/images/panai-world-advance.png" alt="Drake 重放已归档的 40 ms，并应用速度动作推进至 90 ms"></a><br>
      <strong>推进世界状态</strong><br>
      Drake 重放已归档的刚体轨迹，核对一致后应用新动作。
    </td>
    <td width="33%" valign="top">
      <a href="physical-ai/coupled-process-example.json"><img src="docs/images/panai-coupled-world.png" alt="FMI 与 PyBaMM 联算的水箱液位，110.54 秒发生欠压"></a><br>
      <strong>多物理联合仿真</strong><br>
      FMI 水箱与 PyBaMM 电池从联合检查点续算，定位欠压事件。
    </td>
    <td width="33%" valign="top">
      <a href="docs/workflow-guide.md#热泵耗电与电池供电"><img src="docs/images/panai-energy-decision.png" alt="EnergyPlus 两个设计日下四种供热策略的耗电与缺口比较"></a><br>
      <strong>用物理结果做决策</strong><br>
      在两个 EnergyPlus 设计日中比较四种供热策略，并按约束选优。
    </td>
  </tr>
</table>

## 下载与安装

| 交付 | 版本与入口 |
|---|---|
| 浏览器 SDK | [v0.7.0 安装包](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/download/v0.7.0/panai-physical-world-engine-sdk-0.7.0.tgz) · [SHA-256 清单](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/download/v0.7.0/SHA256SUMS) |
| Linux 引擎、工作台与 C++ SDK | [v0.7.0 发行附件](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.7.0) · [全平台包说明](docs/engine-guide.md#全平台发布包) |

```sh
sha256sum --ignore-missing -c SHA256SUMS
mkdir panai-v0.7.0
tar -xzf PanAI-Physical-World-Engine-0.7.0-*-platform-linux-x86_64.tar.gz -C panai-v0.7.0
./panai-v0.7.0/panai capabilities
./panai-v0.7.0/panai serve --host 127.0.0.1 --port 8077
```

打开 `http://127.0.0.1:8077` 查看工作台。程序包依赖宿主提供的原生库与上游运行环境。按发行附件中的 `PLATFORM-MANIFEST.json` 配置需要的后端。 [全平台安装说明](docs/engine-guide.md#全平台发布包)

## 接入应用

**浏览器 SDK**

```sh
npm install ./panai-physical-world-engine-sdk-0.7.0.tgz
```

`PanAIPlatformClient` 可提交场景、查询状态和继续推进世界。通过 `runDepth()` 提交连续深度控制作业后，可查询每轮动作、深度依据和下一次续算来源。 [浏览器 SDK](sdk/browser) · [深度控制请求](docs/workflow-guide.md#由深度观测推进世界)

**C++ SDK**

安装对应版本的 C++ SDK 后，在 CMake 中使用 `find_package(PanAIPhysicalWorldEngine CONFIG REQUIRED)`，并链接 `PanAI::PhysicalWorldEngine`。 [独立 C++ 示例](examples/cpp-sdk)

**源码构建**

基础引擎使用 CMake 3.24+ 和 C++17。CUDA、Gazebo、Open3D Gaussian 渲染以及各原生求解器按构建选项和宿主依赖启用。 [构建参数](docs/engine-guide.md#构建和入口)

## 文档导航

| 想做什么 | 阅读入口 |
|---|---|
| 构建、安装和调用世界 API | [构建与接入手册](docs/engine-guide.md) |
| 查找求解器、工况及跨域示例 | [领域工作流手册](docs/workflow-guide.md) |
| 集成到应用 | [浏览器 SDK](sdk/browser/README.md) · [C++ SDK 示例](examples/cpp-sdk) |
| 阅读 CAE 工况与流固耦合说明 | [高级 CAE 手册](cae/advanced/README.md) |
| 查看设计与验证证据 | [世界引擎架构](docs/world-engine-architecture.md) · [验收记录与图版](docs/verification-guide.md) |
| 核对项目授权与上游条款 | [专有授权，保留全部权利](LICENSE.md) · [第三方许可说明](THIRD_PARTY_NOTICES.md) |
