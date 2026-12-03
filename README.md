# PanAI Physical World Engine

**面向物理 AI 的世界引擎。** PanAI 将场景、刚体、传感器和多物理系统绑定到同一个世界版本。应用可以施加动作、推进仿真、读取观测，并从归档状态续算。每次作业保留资产、仿真时钟、输入、求解器版本和结果来源。

[下载 v0.7.0](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.7.0) · [仿真画廊](#仿真与验收画廊) · [原生 IFC](#原生-ifc-与工程求解) · [专业场景](#专业场景) · [构建引擎](docs/engine-guide.md#构建和入口) · [项目授权](LICENSE.md)

v0.7.0 加入持续世界会话。应用可在同一 Gazebo 场景里连续提交动作、采集同步观测，并从归档动作逐批校验恢复。 [版本说明](docs/release-v0.7.0.md)

## 完整 IFC 住宅与实景重建

[![从完整 IFC 双拼住宅导出的 GLB，依次展示外立面、屋顶隐藏与室内楼层](docs/images/panai-ifc-duplex.gif)](#原生-ifc-与工程求解)

PanAI 用 OpenCASCADE 将 Duplex Apartment 的 IFC2X3 模型转换成 GLB，并按 IFC 构件身份定位屋顶与楼层。动图依次显示住宅外立面、隐藏屋顶和首层室内。模型来自 buildingSMART International 的 Duplex Apartment Test Files，版权归原作者，画面为 PanAI 的渲染和分层展示。 [IFC 源模型](https://github.com/buildingsmart-community/Community-Sample-Test-Files/blob/7ddf57a201f88a0c213d5322b02ed15e94a60a40/IFC%202.3.0.1%20%28IFC%202x3%29/Duplex%20Apartment/Duplex_A_20110907.ifc) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

[Sceaux 城堡实拍重建](#世界推进与物理交互) · [汽车行驶与充电](#专业场景) · [IFC 工程求解](#原生-ifc-与工程求解)

## 仿真与验收画廊

### 世界推进与物理交互

深度控制基准每轮推进 36 步，步长 5 ms。第 7 轮 Open3D 相机测得 **0.30 m**，Gazebo 载体收到停车动作，末态速度为零。 [工况与接口](docs/workflow-guide.md#由深度观测推进世界)

<table>
  <tr>
    <td width="33%" valign="top"><a href="docs/workflow-guide.md#由深度观测推进世界"><img src="docs/images/panai-depth-feedback-v2.gif" width="320" alt="相机显示逐轮深度，载体在 0.30 米处停车"></a><br><strong>深度反馈控制</strong><br>画中画用伪彩色显示 Open3D 原生深度帧，读数按控制采样更新。</td>
    <td width="33%" valign="top"><a href="docs/workflow-guide.md#导入-openusd-物理场景"><img src="docs/images/panai-joint-90.gif" width="320" alt="OpenUSD 转动关节到达 90 度限位并在恢复后反向转动"></a><br><strong>OpenUSD 关节限位</strong><br>当前 <code>main</code> 的算例到达 90° 限位，第 120 步恢复后反向推进。</td>
    <td width="33%" valign="top"><a href="docs/workflow-guide.md#newton-批量世界轨迹"><img src="docs/images/panai-newton-collision.gif" width="320" alt="八个隔离的 CUDA 环境执行不同初速和方向的刚体动作"></a><br><strong>Newton CUDA 批量仿真</strong><br>8 个环境并行推进。00 号静止，其余环境按各自动作碰撞并推动目标刚体。</td>
  </tr>
  <tr>
    <td width="33%" valign="top"><a href="docs/workflow-guide.md#三维软体压入"><img src="docs/images/panai-soft-contact.gif" width="320" alt="球形压头加载时，弹性样块表面网格产生变形"></a><br><strong>MuJoCo 刚柔接触</strong><br>根据压头位置和四面体节点位移回放加载、保持与卸载。</td>
    <td width="33%" valign="top"><a href="cae/advanced/README.md#双向流固耦合"><img src="docs/images/panai-fsi-interface.jpg" width="320" alt="流体网格与固体在界面处耦合"></a><br><strong>OpenFOAM／MFEM 流固耦合</strong><br>preCICE 交换界面力与位移。图中界面位移放大 1500 倍。</td>
    <td width="33%" valign="top"><a href="docs/verification-guide.md#colmap-稠密重建"><img src="docs/images/panai-colmap-orbit.gif" width="320" alt="绕视 Sceaux 城堡照片重建的彩色稠密点云"></a><br><strong>COLMAP 实景重建</strong><br>由 11 张实拍照片重建 Sceaux 城堡，动图展示彩色点云。<br><a href="https://github.com/openMVG/ImageDataset_SceauxCastle/tree/master/images">查看 Pierre Moulon 的输入照片</a></td>
  </tr>
</table>

以上画面使用 Blender 根据归档数据渲染。关节和批量仿真在归档采样间插值。底座、路径与视锥为示意叠加。

### 原生 IFC 与工程求解

PanAI 读取原生 `IfcBeam` 的轴线、父级放置和长度单位，以构件 GlobalId 和源文件摘要关联分析结果。算例将 2.5 m 悬臂梁离散为 18 个 MED 梁单元，施加 6 kN 横向端载荷，Code_Aster 算得端部位移 **9.375 mm**。矩形截面由工况给定，动图按载荷比例插值并将位移放大 32 倍。

- **原生建模与交付**可生成 IFC 扫掠构件，用精确几何后端读取模型，导出 GLB 给浏览器和 WebXR 使用。 [设计、工程与现场数据](docs/engine-guide.md#设计工程和现场数据)
- **构件到结构计算**可从 IFC 直轴矩形截面梁自动生成分析网格和计算命令，归档源 IFC、MED 网格及位移场。 [自动网格与 Code_Aster](docs/workflow-guide.md#ifc-直梁自动分析与网格)
- **空间到建筑能源**可根据 IFC 空间及围护边界建立 EnergyPlus 热区，读取逐时负荷，并将用电时序交给电池模型回放。 [IFC 热区与逐时负荷](docs/workflow-guide.md#ifc-建筑热区与逐时负荷)

### 工程与跨领域工作流

<table>
  <tr>
    <td width="33%" valign="top"><a href="docs/workflow-guide.md#ifc-直梁自动分析与网格"><img src="docs/images/panai-ifc-analysis.gif" width="320" alt="原生 IFC 直梁转换为 MED 梁单元后读取 Code_Aster 位移场"></a><br><strong>IFC 与结构求解</strong><br>从原生构件轴线生成 18 个梁单元，并回读 Code_Aster 位移场。</td>
    <td width="33%" valign="top"><a href="docs/verification-guide.md#跨模块工作流"><img src="docs/images/panai-cam-gallery.gif" width="320" alt="沿 STEP 工件表面的归档刀具接触点移动"></a><br><strong>CAD 到 CAM</strong><br>橙色标记按顺序回放 120 个刀具接触点。</td>
    <td width="33%" valign="top"><a href="docs/verification-guide.md#s2-双卡铸造"><img src="docs/images/panai-casting-gallery.jpg" width="320" alt="两个铸造工况在 1.3 秒时的充型单元和充型率"></a><br><strong>铸造充型</strong><br>两个炉次在 1.3 秒时的单元分布。青色标出金属体积分数低于 90% 的单元。</td>
  </tr>
  <tr>
    <td width="33%" valign="top"><a href="docs/verification-guide.md#v030-求解器与工作台"><img src="docs/images/panai-structural-gallery.gif" width="320" alt="MFEM 试件从初态拉伸到自由端位移 25 毫米"></a><br><strong>非线性结构</strong><br>按归档载荷步插值回放，Neo-Hookean 试件自由端位移达到 25 mm。</td>
    <td width="33%" valign="top"><a href="docs/verification-guide.md#kicad-板体与-c-sdk-原生-ifc"><img src="docs/images/panai-pcb-gallery.jpg" width="320" alt="STEP 板体上叠加 KiCad 源文件的焊盘和铜线"></a><br><strong>KiCad 与精确 CAD</strong><br>在回读的 STEP 板体上叠加源文件中的焊盘和走线。</td>
    <td width="33%" valign="top"><a href="docs/workflow-guide.md#热泵耗电与电池供电"><img src="docs/images/panai-ifc-energy-day.gif" width="320" alt="沿本地时间播放 IFC 热区的冬夏设计日逐时热泵用电"></a><br><strong>IFC 建筑热区与能源</strong><br>按本地时刻播放同一 IFC 热区在冬、夏设计日的逐时用电。</td>
  </tr>
</table>

## 专业场景

动图使用 Blender 回放求解输出。车辆外观采用 CC0 实尺度轿车模型，车速、排队和功率取自已归档的仿真。RTL 案例取自本地 Verilator 实跑。 [轿车模型与 CC0 说明](https://www.innerscene.com/tools/library/3d-parts/electric-performance-sedan-four-doors-generic-grey-v2-bb3adb5c)

<table>
  <tr>
    <td width="33%" valign="top"><a href="docs/workflow-guide.md#到站充电与配电负载"><img src="docs/images/pro-ev.gif" width="320" alt="按驾驶循环移动的电动车、到站排队和充电功率回放"></a><br><strong>汽车 · 行驶到充电</strong><br>按驾驶循环回放车速与电耗，接着展示到站队列、占用及受馈线限制后的充电功率。</td>
    <td width="33%" valign="top"><a href="docs/workflow-guide.md#器件与电路板温升"><img src="docs/images/pro-pcb.gif" width="320" alt="由电路功率驱动的两处电路板器件温升"></a><br><strong>电子 · 电路与温升</strong><br>ngspice 功率输入热网络，回放 R1 和 R2 的温度随时间变化。</td>
    <td width="33%" valign="top"><a href="docs/engine-guide.md#设计工程和现场数据"><img src="docs/images/pro-hdl.gif" width="320" alt="Verilator 验证时两个四位操作数和五位结果的位状态"></a><br><strong>芯片 · RTL 功能验证</strong><br>PanAI 调用 Verilator 检查 18 组加法向量，显示输入位、输出位和进位。</td>
  </tr>
  <tr>
    <td width="33%" valign="top"><a href="docs/workflow-guide.md#工业换热与余热回收"><img src="docs/images/pro-process.gif" width="320" alt="换热器热侧与冷侧温度剖面的沿程扫描"></a><br><strong>化工 · 过程换热</strong><br>沿归档剖面扫描热、冷两侧温度和局部温差。</td>
    <td width="33%" valign="top"><a href="docs/verification-guide.md#跨模块工作流"><img src="docs/images/pro-cnc.gif" width="320" alt="按归档移动的三轴刀具、累计去料体积及最终毛坯高度场"></a><br><strong>机床 · 三轴加工</strong><br>回放刀具运动和累计去料体积，右侧显示最终毛坯高度场。</td>
    <td width="33%" valign="top"><a href="docs/workflow-guide.md#泵阀蓄水与电耗闭环"><img src="docs/images/pro-mechanical.gif" width="320" alt="泵阀启停响应水箱水位并改变流量和功率"></a><br><strong>机械 · 泵阀与水力负载</strong><br>随水位回放泵的启停、流量与功率变化。</td>
  </tr>
  <tr>
    <td width="33%" valign="top"><a href="docs/workflow-guide.md#肌骨工程仿真"><img src="docs/images/pro-biomechanics.gif" width="320" alt="MyoHub 骨骼网格按肘关节轨迹移动，并显示肌肉力矩"></a><br><strong>医疗工程 · 肌骨动力学</strong><br>在 MyoHub 肱骨、桡骨与尺骨网格上回放关节运动，显示肌肉力矩。</td>
    <td width="33%" valign="top"><a href="docs/workflow-guide.md#气象驱动的作物用水"><img src="docs/images/pro-crop.gif" width="320" alt="AquaCrop 作物冠层覆盖率、模拟干产量和累计灌溉变化"></a><br><strong>生物与农业 · 作物生长</strong><br>回放冠层覆盖、模拟干产量和累计灌溉，田块符号面积对应覆盖率。</td>
    <td width="33%" valign="top"><a href="docs/workflow-guide.md#民用卫星轨道与地面可见窗口"><img src="docs/images/pro-orbit.gif" width="320" alt="卫星在真实地球影像上沿地固轨迹运行，通过可见窗口时连接地面站"></a><br><strong>航天 · 轨道与地面站</strong><br>在 NASA 地球影像上回放 SGP4 地固轨迹、高度和地面站可见窗口。</td>
  </tr>
</table>

芯片案例覆盖 RTL 功能验证。化工案例覆盖过程换热。医药与生物方向目前分别展示肌骨工程和作物生长。 [MyoHub 模型与授权](https://github.com/MyoHub/myo_sim/tree/5cd36ee4d823bced6cbd7c02424458ed0fefb2b2) · [NASA Blue Marble 地球影像](https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/base-topography-bathymetry/)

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
