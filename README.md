# PanAI Physical World Engine

**面向物理 AI 的世界引擎。** PanAI 将场景、刚体、传感器和多物理系统绑定到同一个世界版本。应用可以施加动作、推进仿真、读取观测，并从归档状态续算。每次作业保留资产、仿真时钟、输入、求解器版本和结果来源。

[下载 v0.7.0](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.7.0) · [工程实拍](#真实工程实拍) · [钢结构别墅](#钢结构别墅与场地模型) · [六轴加工](#六轴联动加工) · [仿真画廊](#仿真与验收画廊) · [构建引擎](docs/engine-guide.md#构建和入口) · [项目授权](LICENSE.md)

v0.7.0 加入持续世界会话。应用可在同一 Gazebo 场景里连续提交动作、采集同步观测，并从归档动作逐批校验恢复。 [版本说明](docs/release-v0.7.0.md)

## 真实工程实拍

以下 GIF 从原始摄像素材截取，用于对照观察刀具与工件、旋翼与试验台、光学装配夹具的实际运动。出处和原片时段随图列出。PanAI 的运行结果在下方仿真画廊展示。

<p align="center">
  <a href="https://svs.gsfc.nasa.gov/14610/"><img src="docs/images/live-nicer-milling.gif" width="47%" alt="NASA 工坊实拍：切削刀具在夹具内掏铣 NICER 铝制维修零件"></a>
  <a href="https://science.nasa.gov/photojournal/testing-next-generation-mars-helicopter-rotors/"><img src="docs/images/live-mars-rotor-test.gif" width="47%" alt="真空试验舱双机位实拍：火星直升机双旋翼旋转"></a>
  <br><strong>铝件掏铣</strong> · <strong>旋翼试验</strong>
</p>

- **NICER 铝件掏铣**。镜头拍到刀具和铝坯在机床夹具内的相对运动。截取慢动作工坊原片 01:04–01:10，摄制 NASA／Sophia Roberts、Scott Wiessinger。 [NASA SVS 原片](https://svs.gsfc.nasa.gov/14610/)
- **火星直升机双旋翼试验**。在 25 英尺空间模拟舱内拍摄，右上角为同次测试的第二台相机。截取原片 00:50–00:56，来源 NASA／JPL-Caltech。 [NASA PIA26079 原片](https://science.nasa.gov/photojournal/testing-next-generation-mars-helicopter-rotors/)

[![JWST 主镜装配夹具，NASA Goddard 洁净室台架实拍](docs/images/live-webb-mirror-fixture.gif)](https://svs.gsfc.nasa.gov/11213/)

**JWST 主镜装配夹具**。洁净室实拍用于主镜镜段装配的定位夹具。截取台架 B-roll 原片 00:39.4–00:44.3，来源 NASA Goddard Space Flight Center。 [NASA SVS 原片](https://svs.gsfc.nasa.gov/11213/)

## 钢结构别墅与场地模型

[![钢结构别墅绕视，展示屋面、幕墙、楼梯、庭院、泳池与道路](docs/images/panai-steel-villa.gif)](#原生-ifc-与工程求解)

场景来自 Arch-GPT 的《钢结构 IFC 深化》原始 Blender 模型。镜头从庭院绕到建筑正面，可看到幕墙、外部楼梯、泳池、停车位和道路标线。画面使用原有场地几何和材质色，在 Blender 中重新布光渲染。 [原生 IFC 工作流](#原生-ifc-与工程求解)

[Sceaux 城堡实拍重建](#世界推进与物理交互) · [汽车行驶与充电](#专业场景)

## 六轴联动加工

[![六轴机床的 X 横滑台、Y 龙门、Z 滑枕、A/B 摆头和 C 转台联动，随后切入曲面型腔的加工近景](docs/images/panai-six-axis-machine-motion.gif)](cam/six-axis-demo.py)

整机镜头标出 **X 横滑台、Y 龙门、Z 滑枕、A/B 两级摆头和 C 转台**。加工近景同步显示刀尖坐标、转角和剩余坯料。算例在 60 × 44 × 16 mm 坯料上切出曲面型腔，共检查 2,039 个姿态。0.50 mm 体素估算去料 **9,742.6 mm³**，改用 0.25 mm 体素后结果相差 **0.36%**。

可用 Python 和 NumPy 运行 [六轴体素加工算例](cam/six-axis-demo.py)，输出六轴位姿、逐帧毛坯和累计去料量。算例采用自定义虚拟机床坐标，实机控制器验证与加工验收须另行完成。

## 仿真与验收画廊

### 世界推进与物理交互

深度控制基准每轮推进 36 步，步长 5 ms。第 7 轮 Open3D 相机测得 **0.30 m**，Gazebo 载体收到停车动作，末态速度为零。 [工况与接口](docs/workflow-guide.md#由深度观测推进世界)

<p align="center">
  <a href="docs/workflow-guide.md#由深度观测推进世界"><img src="docs/images/panai-depth-feedback-v2.gif" width="47%" alt="深度反馈控制。画中画用伪彩色显示 Open3D 原生深度帧，读数按控制采样更新。"></a>
  <a href="docs/workflow-guide.md#导入-openusd-物理场景"><img src="docs/images/panai-joint-90.gif" width="47%" alt="OpenUSD 关节限位。当前 main 的算例到达 90° 限位，第 120 步恢复后反向推进。"></a>
  <br><a href="docs/workflow-guide.md#由深度观测推进世界"><strong>深度反馈控制</strong></a> · <a href="docs/workflow-guide.md#导入-openusd-物理场景"><strong>OpenUSD 关节限位</strong></a>
</p>

<p align="center">
  <a href="docs/workflow-guide.md#newton-批量世界轨迹"><img src="docs/images/panai-newton-collision.gif" width="47%" alt="Newton CUDA 批量仿真。8 个环境并行推进。00 号静止，其余环境按各自动作碰撞并推动目标刚体。"></a>
  <a href="docs/workflow-guide.md#三维软体压入"><img src="docs/images/panai-soft-contact.gif" width="47%" alt="MuJoCo 刚柔接触。根据压头位置和四面体节点位移回放加载、保持与卸载。"></a>
  <br><a href="docs/workflow-guide.md#newton-批量世界轨迹"><strong>Newton CUDA 批量仿真</strong></a> · <a href="docs/workflow-guide.md#三维软体压入"><strong>MuJoCo 刚柔接触</strong></a>
</p>

<p align="center">
  <a href="cae/advanced/README.md#双向流固耦合"><img src="docs/images/panai-fsi-interface.jpg" width="47%" alt="OpenFOAM／MFEM 流固耦合。preCICE 交换界面力与位移。图中界面位移放大 1500 倍。"></a>
  <a href="docs/verification-guide.md#colmap-稠密重建"><img src="docs/images/panai-colmap-orbit.gif" width="47%" alt="COLMAP 实景重建。由 11 张实拍照片重建 Sceaux 城堡，动图展示彩色点云。"></a>
  <br><a href="cae/advanced/README.md#双向流固耦合"><strong>OpenFOAM／MFEM 流固耦合</strong></a> · <a href="docs/verification-guide.md#colmap-稠密重建"><strong>COLMAP 实景重建</strong></a>
</p>

[COLMAP 输入照片 · Pierre Moulon](https://github.com/openMVG/ImageDataset_SceauxCastle/tree/master/images)

以上画面使用 Blender 根据归档数据渲染。关节和批量仿真在归档采样间插值。底座、路径与视锥为示意叠加。

### 原生 IFC 与工程求解

PanAI 读取原生 `IfcBeam` 的轴线、父级放置和长度单位，以构件 GlobalId 和源文件摘要关联分析结果。算例将 2.5 m 悬臂梁离散为 18 个 MED 梁单元，施加 6 kN 横向端载荷，Code_Aster 算得端部位移 **9.375 mm**。矩形截面由工况给定，动图按载荷比例插值并将位移放大 32 倍。

- **原生建模与交付**可生成 IFC 扫掠构件，用精确几何后端读取模型，导出 GLB 给浏览器和 WebXR 使用。 [设计、工程与现场数据](docs/engine-guide.md#设计工程和现场数据)
- **构件到结构计算**可从 IFC 直轴矩形截面梁自动生成分析网格和计算命令，归档源 IFC、MED 网格及位移场。 [自动网格与 Code_Aster](docs/workflow-guide.md#ifc-直梁自动分析与网格)
- **空间到建筑能源**可根据 IFC 空间及围护边界建立 EnergyPlus 热区，读取逐时负荷，并将用电时序交给电池模型回放。 [IFC 热区与逐时负荷](docs/workflow-guide.md#ifc-建筑热区与逐时负荷)

### 工程与跨领域工作流

<p align="center">
  <a href="docs/workflow-guide.md#ifc-直梁自动分析与网格"><img src="docs/images/panai-ifc-analysis.gif" width="47%" alt="IFC 与结构求解。从原生构件轴线生成 18 个梁单元，并回读 Code_Aster 位移场。"></a>
  <a href="docs/verification-guide.md#跨模块工作流"><img src="docs/images/panai-cam-gallery.gif" width="47%" alt="CAD 到 CAM。橙色标记按顺序回放 120 个刀具接触点。"></a>
  <br><a href="docs/workflow-guide.md#ifc-直梁自动分析与网格"><strong>IFC 与结构求解</strong></a> · <a href="docs/verification-guide.md#跨模块工作流"><strong>CAD 到 CAM</strong></a>
</p>

<p align="center">
  <a href="docs/verification-guide.md#s2-双卡铸造"><img src="docs/images/panai-casting-gallery.jpg" width="47%" alt="铸造充型。两个炉次在 1.3 秒时的单元分布。青色标出金属体积分数低于 90% 的单元。"></a>
  <a href="docs/verification-guide.md#v030-求解器与工作台"><img src="docs/images/panai-structural-gallery.gif" width="47%" alt="非线性结构。按归档载荷步插值回放，Neo-Hookean 试件自由端位移达到 25 mm。"></a>
  <br><a href="docs/verification-guide.md#s2-双卡铸造"><strong>铸造充型</strong></a> · <a href="docs/verification-guide.md#v030-求解器与工作台"><strong>非线性结构</strong></a>
</p>

<p align="center">
  <a href="docs/verification-guide.md#kicad-板体与-c-sdk-原生-ifc"><img src="docs/images/panai-pcb-gallery.jpg" width="47%" alt="KiCad 与精确 CAD。在回读的 STEP 板体上叠加源文件中的焊盘和走线。"></a>
  <a href="docs/workflow-guide.md#热泵耗电与电池供电"><img src="docs/images/panai-ifc-energy-day.gif" width="47%" alt="IFC 建筑热区与能源。按本地时刻播放同一 IFC 热区在冬、夏设计日的逐时用电。"></a>
  <br><a href="docs/verification-guide.md#kicad-板体与-c-sdk-原生-ifc"><strong>KiCad 与精确 CAD</strong></a> · <a href="docs/workflow-guide.md#热泵耗电与电池供电"><strong>IFC 建筑热区与能源</strong></a>
</p>

## 专业场景

动图使用 Blender 回放求解输出。车辆外观采用 CC0 实尺度轿车模型，车速、排队和功率取自已归档的仿真。RTL 案例取自本地 Verilator 实跑。 [轿车模型与 CC0 说明](https://www.innerscene.com/tools/library/3d-parts/electric-performance-sedan-four-doors-generic-grey-v2-bb3adb5c)

机床方向参见上方的[六轴联动加工](#六轴联动加工)。

<p align="center">
  <a href="docs/workflow-guide.md#到站充电与配电负载"><img src="docs/images/pro-ev.gif" width="47%" alt="汽车 · 行驶到充电。按驾驶循环回放车速与电耗，接着展示到站队列、占用及受馈线限制后的充电功率。"></a>
  <a href="docs/workflow-guide.md#器件与电路板温升"><img src="docs/images/pro-pcb.gif" width="47%" alt="电子 · 电路与温升。ngspice 功率输入热网络，回放 R1 和 R2 的温度随时间变化。"></a>
  <br><a href="docs/workflow-guide.md#到站充电与配电负载"><strong>汽车 · 行驶到充电</strong></a> · <a href="docs/workflow-guide.md#器件与电路板温升"><strong>电子 · 电路与温升</strong></a>
</p>

<p align="center">
  <a href="docs/engine-guide.md#设计工程和现场数据"><img src="docs/images/pro-hdl.gif" width="47%" alt="芯片 · RTL 功能验证。PanAI 调用 Verilator 检查 18 组加法向量，显示输入位、输出位和进位。"></a>
  <a href="docs/workflow-guide.md#工业换热与余热回收"><img src="docs/images/pro-process.gif" width="47%" alt="化工 · 过程换热。沿归档剖面扫描热、冷两侧温度和局部温差。"></a>
  <br><a href="docs/engine-guide.md#设计工程和现场数据"><strong>芯片 · RTL 功能验证</strong></a> · <a href="docs/workflow-guide.md#工业换热与余热回收"><strong>化工 · 过程换热</strong></a>
</p>

<p align="center">
  <a href="docs/workflow-guide.md#泵阀蓄水与电耗闭环"><img src="docs/images/pro-mechanical.gif" width="47%" alt="机械 · 泵阀与水力负载。随水位回放泵的启停、流量与功率变化。"></a>
  <a href="docs/workflow-guide.md#肌骨工程仿真"><img src="docs/images/pro-biomechanics.gif" width="47%" alt="医疗工程 · 肌骨动力学。在 MyoHub 肱骨、桡骨与尺骨网格上回放关节运动，显示肌肉力矩。"></a>
  <br><a href="docs/workflow-guide.md#泵阀蓄水与电耗闭环"><strong>机械 · 泵阀与水力负载</strong></a> · <a href="docs/workflow-guide.md#肌骨工程仿真"><strong>医疗工程 · 肌骨动力学</strong></a>
</p>

<p align="center">
  <a href="docs/workflow-guide.md#气象驱动的作物用水"><img src="docs/images/pro-crop.gif" width="47%" alt="生物与农业 · 作物生长。回放冠层覆盖、模拟干产量和累计灌溉，田块符号面积对应覆盖率。"></a>
  <a href="docs/workflow-guide.md#民用卫星轨道与地面可见窗口"><img src="docs/images/pro-orbit.gif" width="47%" alt="航天 · 轨道与地面站。在 NASA 地球影像上回放 SGP4 地固轨迹、高度和地面站可见窗口。"></a>
  <br><a href="docs/workflow-guide.md#气象驱动的作物用水"><strong>生物与农业 · 作物生长</strong></a> · <a href="docs/workflow-guide.md#民用卫星轨道与地面可见窗口"><strong>航天 · 轨道与地面站</strong></a>
</p>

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
| 结构、热工与制造 | 非线性结构、接触、疲劳、相场断裂、热弹耦合、铸造充型与凝固、刀路与去料回放。[高级 CAE](cae/advanced/README.md) · [六轴体素加工算例](#六轴联动加工) |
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
