# PanAI Physical World Engine

**面向物理 AI 的世界引擎。** PanAI 将场景、刚体、传感器和多物理系统绑定到同一个世界版本。应用可以施加动作、推进仿真、读取观测，并从归档状态续算。每次作业保留资产、仿真时钟、输入、求解器版本和结果来源。

[下载 v0.7.0](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.7.0) · [构建引擎](docs/engine-guide.md#构建和入口) · [工作流示例](docs/workflow-guide.md) · [项目授权](LICENSE.md)

v0.7.0 加入持续世界会话。应用可在同一 Gazebo 场景里连续提交动作、采集同步观测，并从归档动作逐批校验恢复。 [版本说明](docs/release-v0.7.0.md)

## 从物理状态到下一步动作

[![PanAI 深度控制仿真回放，蓝色载体在橙色障碍前停止，随体相机测得约 0.42 米深度](docs/images/panai-world-hero.jpg)](docs/workflow-guide.md#由深度观测推进世界)

Gazebo 推进载体位姿，Open3D 输出随体相机深度。PanAI 用上一帧观测选择下一轮速度，自动执行 5 轮后停车。停车时，相机测得的墙面深度约为 **0.42 m**。 [工况与复现步骤](docs/workflow-guide.md#由深度观测推进世界)

## 仿真与验收画廊

### 世界推进与物理交互

| 深度反馈控制 | OpenUSD 关节限位 | Newton CUDA 批量仿真 |
|---|---|---|
| [![随体相机的视距逐渐缩短，刚体接近障碍后停车](docs/images/panai-world-demo.gif)](docs/workflow-guide.md#由深度观测推进世界) | [![转动关节到达 20 度限位后反向转动](docs/images/panai-joint-limit.gif)](docs/workflow-guide.md#导入-openusd-物理场景) | [![八个隔离环境中只有编号 00 的刚体按动作平移](docs/images/panai-newton-batch.gif)](docs/workflow-guide.md#newton-批量世界轨迹) |
| Gazebo 动作和相机观测按仿真时间对应。 | 当前 `main` 的 Gazebo 回执记录限位和反向动作。 | 展示一个回合。逐环境动作只改变 00 号环境中的刚体。 |

| MuJoCo 刚柔接触 | OpenFOAM／MFEM 流固耦合 | COLMAP 实景重建 |
|---|---|---|
| [![球形压头加载后，弹性样块表面网格产生变形](docs/images/panai-soft-contact.gif)](docs/workflow-guide.md#三维软体压入) | [![蓝色流体网格与橙色固体在界面处耦合](docs/images/panai-fsi-interface.jpg)](cae/advanced/README.md#双向流固耦合) | [![从城堡照片重建的彩色稠密点云](docs/images/panai-colmap-scene.jpg)](docs/verification-guide.md#colmap-稠密重建) |
| 根据压头位置和四面体节点位移回放加载、保持与卸载。 | preCICE 交换界面力与位移。图中界面位移放大 1500 倍。 | Sceaux 城堡照片重建结果的三维视图，裁去距中心最远的 0.5% 点。 |

以上画面使用 Blender 根据归档数据渲染。关节和批量仿真在归档采样间插值。底座、路径与视锥为示意叠加。

### 工程与跨领域工作流

<table>
  <tr>
    <td width="33%" valign="top"><a href="docs/verification-guide.md#ifc-模型与-xr-查看器"><img src="docs/images/panai-ifc-gallery.jpg" width="320" alt="从 IFC 导出的 GLB 底板与边长标注"></a><br><strong>IFC 与 WebXR</strong><br>从 PanAI 导出的 GLB 读取底板几何，可在 WebXR 查看器中打开。</td>
    <td width="33%" valign="top"><a href="docs/verification-guide.md#跨模块工作流"><img src="docs/images/panai-cam-gallery.gif" width="320" alt="沿 STEP 工件表面的归档刀具接触点移动"></a><br><strong>CAD 到 CAM</strong><br>橙色标记按顺序回放 120 个刀具接触点。</td>
    <td width="33%" valign="top"><a href="docs/verification-guide.md#s2-双卡铸造"><img src="docs/images/panai-casting-gallery.jpg" width="320" alt="两个铸造工况在 1.3 秒时的充型单元和充型率"></a><br><strong>铸造充型</strong><br>两个炉次在 1.3 秒时的单元分布。青色标出金属体积分数低于 90% 的单元。</td>
  </tr>
  <tr>
    <td width="33%" valign="top"><a href="docs/verification-guide.md#v030-求解器与工作台"><img src="docs/images/panai-structural-gallery.gif" width="320" alt="MFEM 试件从初态拉伸到自由端位移 25 毫米"></a><br><strong>非线性结构</strong><br>按归档载荷步插值回放，Neo-Hookean 试件自由端位移达到 25 mm。</td>
    <td width="33%" valign="top"><a href="docs/verification-guide.md#kicad-板体与-c-sdk-原生-ifc"><img src="docs/images/panai-pcb-gallery.jpg" width="320" alt="STEP 板体上叠加 KiCad 源文件的焊盘和铜线"></a><br><strong>KiCad 与精确 CAD</strong><br>在回读的 STEP 板体上叠加源文件中的焊盘和走线。</td>
    <td width="33%" valign="top"><a href="docs/workflow-guide.md#热泵耗电与电池供电"><img src="docs/images/panai-energy-gallery.jpg" width="320" alt="EnergyPlus 热区及冬夏设计日逐时热泵用电"></a><br><strong>建筑热区与能源</strong><br>线框取自 EnergyPlus 热区边界，柱高对应冬、夏设计日的逐时用电。</td>
  </tr>
</table>

## 引擎能力

| 能力 | 可以做什么 | 算例与接口 |
|---|---|---|
| 世界状态与恢复 | 版本化管理资产、坐标系与工况，查询指定时刻的状态和场量。在同一 Gazebo 会话中追加动作，进程中断后按归档动作逐批验证重放。 | [持续世界会话](docs/workflow-guide.md#持续世界会话) · [原生求解器续算](docs/engine-guide.md#用原生求解器推进世界) |
| 刚体、关节与机器人 | 使用 Gazebo、Newton、Genesis、Drake 或 Chrono 推进刚体场景。当前 `main` 支持在 Gazebo 中执行 OpenUSD 固定关节、限位转动关节和有限扭矩角驱动，并回读转角和角速度。 | [OpenUSD 物理场景](docs/workflow-guide.md#导入-openusd-物理场景) |
| 并行仿真与训练数据 | Newton 在 CPU 或 CUDA 上并行推进隔离环境，按种子重置、施加逐环境动作、导出轨迹。Isaac Lab 和 MuJoCo Playground 提供参考训练入口。 | [Newton 批量轨迹](docs/workflow-guide.md#newton-批量世界轨迹) · [物理 AI 后端](docs/workflow-guide.md#物理-ai-后端) |
| 传感器、重建与控制 | 按仿真时钟采集随体 RGB、深度和 IMU，用深度反馈控制下一轮动作。MARSIM、FAST-LIVO2、ImMesh 和 BALM 提供扫描、定位、重建与精修，重建网格可参与 Gazebo 碰撞。 | [Gaussian 观测](docs/workflow-guide.md#gaussian-世界观测) · [网格碰撞](docs/workflow-guide.md#gazebo-重建网格碰撞) · [多帧精修](docs/workflow-guide.md#balm-多帧精修) |
| 软体与多物理耦合 | MuJoCo 处理刚柔压入、布片与缝合，SOFA 提供四面体弹性场。OpenFOAM／MFEM 通过 preCICE 交换界面力与位移并支持迭代回滚。FMI 可跨求解器联算。 | [刚柔接触](docs/workflow-guide.md#三维软体压入) · [流固耦合](cae/advanced/README.md#双向流固耦合) · [耦合接口约定](docs/workflow-guide.md#耦合接口约定) |
| 预测、决策与生成 | 回放观测、校准参数并比较分支与约束方案。PhysicsNeMo 地下水代理可用 MODFLOW 结果核验并在配置允许时回退。Cosmos 3 可选接口接收原生世界末态生成的条件帧。 | [地下水代理](docs/workflow-guide.md#physicsnemo-地下水代理) · [世界状态到 Cosmos 3](docs/workflow-guide.md#物理-ai-后端) |
| 工作台与 SDK | 用 DAG 编排场景和求解器，异步提交、取消或重试作业，查看时间轴和结果对比。支持 CLI、REST、C++ SDK 和浏览器 SDK。 | [工作台与接口](docs/engine-guide.md#设计工程和现场数据) · [接入应用](#接入应用) |

CARLA 原生车辆运行、Cosmos 3 原生视频生成和实测工况仍待验证。持续会话的原生快照与 PanAI 世界到策略训练器的通用接入仍在开发。 [v0.7.0 发行与验收记录](docs/release-v0.7.0.md)

## 跨领域算例

| 领域 | 代表工况 |
|---|---|
| 设计、空间数据与工程 | STEP／BREP 精确几何、原生 IFC、OpenUSD 装配、点云配准、照片重建和 WebXR 预览。[设计与空间数据](docs/engine-guide.md#设计工程和现场数据) · [IFC 直梁自动分析与网格](docs/workflow-guide.md#ifc-直梁自动分析与网格) |
| 结构、热工与制造 | 非线性结构、接触、疲劳、相场断裂、热弹耦合、铸造充型与凝固、三轴刀路与去料回放。[高级 CAE](cae/advanced/README.md) · [铸造与加工](docs/engine-guide.md#设计工程和现场数据) |
| 能源、电力与电子 | EnergyPlus 建筑热负荷、热泵与电池、配电与储能、光伏和风电联算，KiCad／ngspice 电路瞬态与板级温升。[供热与电池](docs/workflow-guide.md#热泵耗电与电池供电) · [配电调度](docs/workflow-guide.md#配电网络与储能调度) · [电路瞬态](docs/workflow-guide.md#kicad-与-ngspice-电路瞬态) |
| 道路、铁路、航运与航空航天 | 车辆能耗和充电负载、电气化铁路及站务、港口潮窗与泊位岸电、固定翼动力学和卫星可见窗口。[车辆电耗](docs/workflow-guide.md#道路驾驶循环与车辆电耗) · [铁路与站务](docs/workflow-guide.md#电气化铁路运行与站务) · [港口潮窗](docs/workflow-guide.md#港口潮窗与吃水) · [卫星轨道](docs/workflow-guide.md#民用卫星轨道与地面可见窗口) |
| 水环境、农业与食品 | 雨洪和道路通行、管网供水与泵阀控制、地层和地下水、作物灌溉、果园水分及食品冷链。[城市雨洪](docs/workflow-guide.md#城市雨洪与道路通行) · [供水闭环](docs/workflow-guide.md#泵阀蓄水与电耗闭环) · [灌溉优化](docs/workflow-guide.md#作物灌溉约束搜索) · [食品冷链](docs/workflow-guide.md#食品冷链热工) |

[领域工作流手册](docs/workflow-guide.md) · [后端注册表](physical-ai/backends.json) · [验收记录](docs/verification-guide.md)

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
