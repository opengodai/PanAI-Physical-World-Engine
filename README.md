# PanAI Physical World Engine

**PanAI 是用于工程仿真、数字孪生和物理 AI 的世界引擎。** 在同一世界版本中登记模型、构件、坐标系和工况，把一个计算节点的结果交给下一节点，再按资产查询位移、温度或传感器观测。工作台、CLI、REST 和 SDK 使用同一套作业与结果记录。

[下载 v0.7.0](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.7.0) · [钢结构分析](#钢结构别墅构件分析) · [六轴加工](#六轴联动加工) · [仿真画廊](#仿真与验收画廊) · [构建引擎](docs/engine-guide.md#构建和入口) · [项目授权](LICENSE.md)

应用可通过 PanAI API 在同一世界会话中反复执行「提交动作 → 推进仿真 → 读取同步观测」。会话进程中断后，PanAI 用归档的网格和动作重建场景，逐批核对状态摘要。 [会话接口](docs/workflow-guide.md#持续世界会话) · [版本说明](docs/release-v0.7.0.md)

## 钢结构别墅构件分析

[![PanAI 钢结构分析工作流，从别墅原模型定位 L024 并回放节点位移场](docs/images/panai-villa-beam-analysis.gif)](cae/advanced/ifc_i_beam.py)

场地画面来自 Arch-GPT 的《钢结构 IFC 深化》原始 Blender 模型。PanAI 按 IFC GlobalId 读取别墅中钢梁 **L024** 的原生 **H300×200×8×12** 截面、**5.366 m** 挤出长度和项目坐标。结构分析入口根据原生几何构造实体网格与边界条件、提交求解并回读节点位移。动图通过同一构件的 IFC 放置矩阵将网格与位移场回映到原模型。 [分析入口与后端调用](cae/advanced/ifc_i_beam.py)

算例采用单端固定、另一端向下施加 **2 kN** 的静力试载。35 mm 目标网格尺寸生成 **8,055 个节点**，最大位移 **4.324 mm**，较同工况梁理论值 **4.318 mm** 高 **0.15%**。60 mm 网格的结果为 **4.252 mm**。动图将静态位移逐步放大至 **25 倍**以便观察。算例保留原始 IFC 的 SHA-256、构件身份、网格、边界条件和 MED 求解结果。 [运行入口](cae/advanced/ifc_i_beam.py)

[Sceaux 城堡实拍重建](#现场重建) · [汽车行驶与充电](#专业场景)

## 六轴联动加工

[![PanAI 六轴机床铣去字母周围的材料，最终留下凸起的 PanAI 浮雕](docs/images/panai-six-axis-machine-motion.gif)](cam/six-axis-demo.py)

PanAI 按 **X/Y/Z/A/B/C** 六轴位姿计算刀具相对工件的运动，在 **60 × 44 × 16 mm** 坯料上铣低字母周围的材料，留下名义高度 **3 mm** 的「PanAI」浮雕。成品近景直接使用模拟剩余坯料。0.25 mm 体素算例检查了 **50,803 个刀具姿态**，估算去料 **6,558.0 mm³**，与 0.50 mm 体素结果相差 **0.03%**。

可用 Python 和 NumPy 复现 [浮雕加工算例](cam/six-axis-demo.py)。输出含六轴位姿、逐帧毛坯和累计去料量，采用虚拟机床坐标。

```sh
python cam/six-axis-demo.py panai-relief.npz --relief --voxel-mm 0.25
```

## 仿真与验收画廊

### 柔性机翼风洞试验

[![PanAI 重建 Technion Pre-Pazy 风洞试件，显示随风速增加的计算翼形、翼尖位移及风洞测量点](docs/images/panai-pazy-wing.gif)](cae/advanced/pazy_wing_demo.py)

风洞场景按 **Technion Pre-Pazy** 实物试件重建。机翼采用 **NACA 0018** 截面、**550 mm** 翼展与 **100 mm** 弦长。外观参照试件照片重建翼肋、主梁、薄膜蒙皮和安装座。 [NASA 几何与试验配置](https://nescacademy.nasa.gov/workshops/AePW3/public/wg/largedeflection)

PanAI 用带蒙皮的翼尖加载试验估计等效弯曲刚度，再按给定风速和迎角计算展向升力与非线性静平衡。动画切换各风速下的静平衡构形。风洞位移点单独用于对照，**12 个有风测点的翼尖位移 RMSE 为 26.1 mm**。在 **7°、55 m/s** 下，预测 **199.4 mm**，实测 **255.1 mm**。该结果采用准静态降阶模型，适用范围为静态弯曲估计。 [PanAI 算例入口](cae/advanced/pazy_wing_demo.py) · [Technion 测量数据及 ODbL 授权](https://github.com/ngoiz/pazy-aepw3-results/tree/v1.0)

### 现场重建

**现场重建。** 画面使用重建验收生成的 Sceaux 城堡点云，来自 11 张实拍照片。PanAI 还可将登记的三角网格加载为碰撞几何，供场景推进使用。 [点云验收](docs/verification-guide.md#colmap-稠密重建) · [碰撞网格工作流](docs/workflow-guide.md#gazebo-重建网格碰撞)

<a href="docs/verification-guide.md#colmap-稠密重建"><img src="docs/images/panai-colmap-orbit.gif" width="62%" alt="Sceaux 城堡由实拍照片生成的彩色点云"></a>

## 专业场景

<p align="center">
  <a href="docs/workflow-guide.md#到站充电与配电负载"><img src="docs/images/pro-ev.gif" width="48%" alt="汽车 · 行驶到充电。按驾驶循环回放车速与电耗，接着展示到站队列、占用及受馈线限制后的充电功率。"></a>
  <a href="docs/workflow-guide.md#肌骨工程仿真"><img src="docs/images/pro-biomechanics.gif" width="48%" alt="医疗工程 · 肌骨动力学。在 MyoHub 肱骨、桡骨与尺骨网格上回放关节运动，显示肌肉力矩。"></a>
  <br><a href="docs/workflow-guide.md#到站充电与配电负载"><strong>汽车 · 行驶到充电</strong></a> · <a href="docs/workflow-guide.md#肌骨工程仿真"><strong>医疗工程 · 肌骨动力学</strong></a>
</p>

- **行驶与充电。** PanAI 将车辆到站时刻与净耗电传给站点排程，再按配电馈线可用功率重放充电计划，输出等待时间、供电功率和未完成电量。 [工况与输出](docs/workflow-guide.md#到站充电与配电负载) · [车模与 CC0 说明](https://www.innerscene.com/tools/library/3d-parts/electric-performance-sedan-four-doors-generic-grey-v2-bb3adb5c)
- **肘关节动力学。** 在 PanAI 工作台将肌骨模型绑定为世界资产，按时段施加肌肉激活和外力矩，回读关节角度、肌肉张力及各肌肉的力矩贡献。 [工况与求解接口](docs/workflow-guide.md#肌骨工程仿真) · [MyoHub 模型与授权](https://github.com/MyoHub/myo_sim/tree/5cd36ee4d823bced6cbd7c02424458ed0fefb2b2)

### 求解器与接口验收

<details>
<summary>展开刚体、软体、IFC、CAD/CAM 与跨领域回归算例</summary>

[流固耦合接口回归](cae/advanced/fsi_vane_demo.py)提供柔性片工况，用于复现耦合迭代和结果归档。 [流固耦合与续算](cae/advanced/README.md#双向流固耦合)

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

验证画面使用 Blender 根据归档数据渲染。关节和批量仿真在归档采样间插值。底座、路径与视锥为示意叠加。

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

</details>

<details>
<summary>展开电子、过程工业、水力、农业与轨道算例</summary>

<p align="center">
  <a href="docs/workflow-guide.md#器件与电路板温升"><img src="docs/images/pro-pcb.gif" width="48%" alt="电子 · 电路与温升。ngspice 功率输入热网络，回放 R1 和 R2 的温度随时间变化。"></a>
  <a href="docs/workflow-guide.md#泵阀蓄水与电耗闭环"><img src="docs/images/pro-mechanical.gif" width="48%" alt="机械 · 泵阀与水力负载。随水位回放泵的启停、流量与功率变化。"></a>
  <br><a href="docs/workflow-guide.md#器件与电路板温升"><strong>电子 · 电路与温升</strong></a> · <a href="docs/workflow-guide.md#泵阀蓄水与电耗闭环"><strong>机械 · 泵阀与水力负载</strong></a>
</p>

<p align="center">
  <a href="docs/engine-guide.md#设计工程和现场数据"><img src="docs/images/pro-hdl.gif" width="47%" alt="芯片 · RTL 功能验证。PanAI 调用 Verilator 检查 18 组加法向量，显示输入位、输出位和进位。"></a>
  <a href="docs/workflow-guide.md#工业换热与余热回收"><img src="docs/images/pro-process.gif" width="47%" alt="化工 · 过程换热。沿归档剖面扫描热、冷两侧温度和局部温差。"></a>
  <br><a href="docs/engine-guide.md#设计工程和现场数据"><strong>芯片 · RTL 功能验证</strong></a> · <a href="docs/workflow-guide.md#工业换热与余热回收"><strong>化工 · 过程换热</strong></a>
</p>

<p align="center">
  <a href="docs/workflow-guide.md#气象驱动的作物用水"><img src="docs/images/pro-crop.gif" width="47%" alt="生物与农业 · 作物生长。回放冠层覆盖、模拟干产量和累计灌溉，田块符号面积对应覆盖率。"></a>
  <a href="docs/workflow-guide.md#民用卫星轨道与地面可见窗口"><img src="docs/images/pro-orbit.gif" width="47%" alt="航天 · 轨道与地面站。在 NASA 地球影像上回放 SGP4 地固轨迹、高度和地面站可见窗口。"></a>
  <br><a href="docs/workflow-guide.md#气象驱动的作物用水"><strong>生物与农业 · 作物生长</strong></a> · <a href="docs/workflow-guide.md#民用卫星轨道与地面可见窗口"><strong>航天 · 轨道与地面站</strong></a>
</p>

[NASA Blue Marble 地球影像](https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/base-topography-bathymetry/)

</details>

## 引擎能力

| 能力 | 可以做什么 | 算例与接口 |
|---|---|---|
| 世界状态与恢复 | 版本化管理资产、坐标系与工况，查询指定时刻的状态和场量。在同一会话中追加动作，进程中断后按归档动作逐批验证重放。 | [持续世界会话](docs/workflow-guide.md#持续世界会话) · [求解器续算](docs/engine-guide.md#用原生求解器推进世界) |
| 刚体、关节与机器人 | 将 OpenUSD 刚体与关节按源路径登记到世界，在同一会话中提交驱动指令，回读固定关节和限位转动关节所组成场景的状态。 | [OpenUSD 导入与动作接口](docs/workflow-guide.md#导入-openusd-物理场景) |
| 并行仿真与训练数据 | 以同一工况在 CPU 或 CUDA 上推进隔离环境，按种子重置，逐环境施加动作，按回合、环境编号和仿真时刻导出状态轨迹。 | [批量轨迹](docs/workflow-guide.md#newton-批量世界轨迹) · [训练接口与后端](docs/workflow-guide.md#物理-ai-后端) |
| 传感器、重建与控制 | 按仿真时钟采集随体 RGB、深度和 IMU，用深度反馈控制下一轮动作。将重建网格登记为碰撞场景输入。 | [同步观测](docs/workflow-guide.md#持续世界会话) · [深度反馈](docs/workflow-guide.md#由深度观测推进世界) · [网格碰撞](docs/workflow-guide.md#gazebo-重建网格碰撞) |
| 软体与多物理耦合 | 在软体网格内按世界资产位置查询位移等场量。流固联算在不同网格间交换界面力和位移，核对收敛、接受时间步并支持续算。 | [刚柔接触与场量查询](docs/workflow-guide.md#三维软体压入) · [流固耦合](cae/advanced/README.md#双向流固耦合) · [耦合接口](docs/workflow-guide.md#耦合接口约定) |
| 预测与方案比较 | 回放观测、校准参数并比较分支与约束方案。地下水代理在有参考结果时核验预测误差，并按工况配置决定是否回退。 | [地下水代理验收](docs/workflow-guide.md#physicsnemo-地下水代理) |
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

### 待接入的器件验证基准

- **航空发动机转子**。北京理工大学期刊的转子示意用于界定部件和装配关系。NASA Rotor 67 提供独立气动基准，含叶片与环道几何，以及转子前、中、后九个展向位置的相对马赫数和流角测量。 [北理工转子结构](https://journal.bit.edu.cn/zr/supplement/462c13ee-7456-4fc3-9e61-c082eb6a6a3a) · [NASA Rotor 67](https://ntrs.nasa.gov/citations/19900001929)
- **内窥镜照明与成像**。SCHOTT 的器件资料给出导光、传像和中继光学的不同路径。公开的 SCHOTT 153385 光纤束弯曲实验可用于设计形变下的成像验证工况。 [SCHOTT 内窥镜](https://www.schott.com/zh-cn/expertise/applications/endoscopy) · [Badt 与 Katz 的实验](https://doi.org/10.1038/s41467-022-33462-y)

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
