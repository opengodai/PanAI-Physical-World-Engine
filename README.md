# PanAI-Physical-World-Engine

**PanAI-Physical-World-Engine 是面向真实工程场景的物理 AI 仿真引擎。** PanAI 维护可版本化的世界状态，将工程模型、物理求解器、学习预测和观测反馈串进同一套作业。工作台、CLI、REST 和 SDK 共用工况、作业状态与结果归档。

v0.8.8.2 完成 Engine/Platform 应用层彻底分仓：Engine 源树 Python 清零，物理 AI、工作台、验收与领域工具全部归入 Platform；Engine 保留原生 C++ 核心、SDK 与薄启动器。详见 [v0.8.8.2 发布说明](docs/release-v0.8.8.2.md)。

[下载 v0.8.8.2](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.8.8.2) · [钢结构分析](#钢结构别墅全楼骨架) · [机器人刻字](#一台六轴机器人雕刻-panai) · [仿真画廊](#仿真与验收画廊) · [构建引擎](docs/engine-guide.md#构建和入口) · [项目授权](LICENSE.md)

在同一世界会话中，应用可提交动作、推进仿真、读取同步观测，再据此更新下一步动作。会话中断后，PanAI 可用已归档的网格和动作重建场景，继续推进前逐批核对状态摘要。 [会话接口](docs/workflow-guide.md#持续世界会话)

地下水神经算子在 12 个留出数值工况上相对 MODFLOW 的平均 RMSE 为 **2.26 mm**。FMI、电池和水箱联算通过中断恢复对照。下方场景给出输入模型、求解范围和复现入口。 [学习预测验收](verification/p1-offline.md) · [联合仿真验收](verification/p0-offline.md) · [版本说明](docs/release-v0.8.8.2.md)

## 民用建筑热工研发验收（v0.8.6 起）

以下为本机软件运行实测，与独立解析解或矩阵参考比较。工况输入为合成建筑模型，表中误差不是现场测量误差。

| 能力 | 已验证工况 | 数值证据 |
|---|---|---|
| 检查点续算 | 128 节点、24 小时 | 完整运行与分段续算逐项一致 · [明细](verification/building-thermal-checkpoint.md) |
| 分时天气边界 | 12 房间、7 天、6 次续算 | 8,064 个温度样本，最大误差 2.40 × 10⁻¹¹ K · [明细](verification/building-weather.md) |
| 分层墙体与网格收敛 | 8 → 64 个单元 | 解析瞬态最大误差 1.873 × 10⁻³ → 3.254 × 10⁻⁵ K · [明细](verification/building-wall.md) |
| 二维规则热桥 | 8 个单元、96 时间窗 | 768 个温度样本，最大误差 1.896 × 10⁻⁹ K · [明细](verification/building-thermal-bridge.md) |
| 房间—围护联算 | 双房间及外墙 | 960 个温度样本，最大误差 1.410 × 10⁻¹¹ K · [明细](verification/building-energy-model.md) |

三个构造建模入口生成标准 thermal-network JSON 请求，复用原生求解与状态归档。示例、误差定义、输入范围和复现命令均随源码提供。

### 民用建筑组件独立交付（v0.8.7 民用项目，基于原有引擎接口）

原生建筑 C++ SDK 与民用建筑应用已独立建仓，并通过从 GitHub 重新克隆、构建、安装及发布制品校验：

- [PanAI-BuildingSDK v0.8.7](https://github.com/opengodai/PanAI-Physical-World-Engine/tree/dae2b61/archive/PanAI-BuildingSDK/v0.8.7)（私有仓库，原生 SDK）
- [PanAI-CivilBuildingPlatform v0.8.7](https://github.com/opengodai/PanAI-Physical-World-Platform/tree/6e1d269/archive/PanAI-CivilBuildingPlatform/v0.8.7)（私有仓库，民用建筑应用）

原仓库中的独立开发入口和复现说明：

- [原生建筑 SDK](native/building-sdk/README.md)：建筑热工、IFC 文档接口及安装后的独立 C++ 调用。
- [独立民用建筑应用平台](https://github.com/opengodai/PanAI-Physical-World-Platform/blob/main/platform/building-civil/README.md)：建筑模型输入工具、HVAC 回放、IFC—EnergyPlus 前处理。
- [组合交付复现](development/building-delivery/README.md)：独立源码与安装归档、依赖清单、校验清单及安装后回归。
- [v0.8.7 民用项目发行验收](development/building-delivery/RELEASE-v0.8.7.md)：两个独立项目的远端发布与回读记录。

建筑应用的正式源码及测试已迁至 Platform。构建 Engine 的相关兼容入口时，默认从同级
`PanAI-Physical-World-Platform` 检出目录读取，也可显式设置 CMake 参数
`-DPANAI_PLATFORM_SOURCE_DIR=/path/to/PanAI-Physical-World-Platform`。
原有 `physical-ai/building_*.py` 入口支持同名环境变量。

IFC 前处理读取两个实际 IFC 算例，覆盖四种建筑设计日输入；迁移前后八个输出文件的 SHA256 一致。另有 [EnergyPlus 26.2.0 原生回归](verification/building-energyplus-native-20261208.json)，四个设计日算例与一个全年算例均完成。输入为工程算例，不是现场实测。通用引擎正式发行为 v0.8.8.2，v0.8.6 保留为前一版。

## 钢结构别墅全楼骨架

[![完整别墅、原位钢骨架、屋面和各层梁组的爆炸展开](docs/images/panai-villa-skeleton.gif)](verification/p0-offline.md#整栋钢骨架展示)

首段直接展示原 Blender 场景中的别墅、庭院和泳池，沿用模型保存的材质色。随后显示 **387 个原位钢构件**，按屋面、楼层梁组和钢梯展开。 [二层 99 根梁的位移结果](verification/p0-offline.md#完整二层楼面梁系)

[北京天坛实景重建](#北京天坛祈年殿实景重建) · [吉普角斗士行驶工况](#车辆驾驶循环与肌骨动力学)

## 一台六轴机器人雕刻 PanAI

[![一台 C12 参考机械臂带动一根电主轴和一把球头刀，沿弧形工件的表面法线连续变姿雕刻 PanAI](docs/images/panai-c12-engraving.gif)](docs/industrial-scenes.md#单台六轴机器人雕刻-panai)

一台机械臂、一根电主轴、一把球头刀，在半径 **360 mm** 的球冠上刻出 PanAI。刀轴沿曲面法线倾转 **2.9°–35.7°**（相对竖直方向），名义刻深 **2.5 mm**。缩短换笔行程并调整进给后，同一字形的离线仿真周期由 **82.85 s** 降至 **30.66 s**。 [轨迹模型与复现](docs/industrial-scenes.md#单台六轴机器人雕刻-panai)

## 仿真与验收画廊

### 航空概念画 · PanAI 编队动态演出

[![暮色中前景飞机掠过，远处小飞机在空中展开 PanAI 字样](docs/images/panai-aviation-performance.gif)](docs/images/panai-aviation-performance.mp4)

十四秒循环概念动画。前景飞机掠过固定镜头，远处的 **PanAI** 字形聚成金色五角星，光色沿星尖流动，再展开并重组成字。[观看高清 MP4](docs/images/panai-aviation-performance.mp4) · [查看原画](docs/images/panai-uncrewed-flight-concept.png)

### 北京天坛祈年殿实景重建

[![北京天坛祈年殿。左侧为参与重建的实拍照片，右侧为 PanAI 工作流输出的彩色点云和小范围绕视。](docs/images/panai-temple-roof.gif)](docs/temple-of-heaven-reconstruction.md)

PanAI 从维基共享资源的 **31 张实拍照片**中注册了 **30 个视角**，用通过几何一致性检查的深度图融合出 **558,532 个彩色点**。动图聚焦宝顶、三重檐和殿身。 [照片来源、授权与复现命令](docs/temple-of-heaven-reconstruction.md)

### 104 米风机叶片过弯运输

[![前后车组协同运输风机叶片，俯视图同步显示叶片扫掠区、叶尖轨迹和道路边界余量](docs/images/panai-wind-blade-transport.gif)](docs/industrial-scenes.md#风机叶片过弯运输)

参考 OIA Global 亨特斯顿项目公开的 **104 m** 叶片长度。PanAI 在假设的 90° 弯道上回放双支点车组，计算叶片相对路边的水平余量。两车都沿中心线行驶时，叶尖仍扫出外侧路边 **9.72 m**。 [OIA 项目资料](https://www.oiaglobal.com/zh/case-study/worlds-largest-wind-turbines/) · [工况与复现](docs/industrial-scenes.md#风机叶片过弯运输)

### 机柜级 AI 算力仿真 · Vera Rubin NVL72 参考

[![PanAI 机柜级推理仿真，显示 CPU 调度、GPU 张量计算、HBM 读取、NVLink 交换及带宽对比](docs/images/panai-vera-rubin-rack.gif)](docs/industrial-scenes.md#vera-rubin-nvl72-机柜级推理仿真)

PanAI 按 Vera Rubin NVL72 的公开规模搭建 **36 CPU、72 GPU** 的逻辑机柜，一次仿真串联主机调度、HBM 读取、张量计算和 NVLink 集合通信。对同一批合成推理任务，将模型中的 HBM 带宽减半后，批次 P95 延迟从 **2.22 ms** 变为 **2.25 ms**。将 NVLink 带宽减半后，P95 变为 **4.49 ms**。这些数字来自 PanAI 的离散事件模型。 [参数、假设与复现命令](docs/industrial-scenes.md#vera-rubin-nvl72-机柜级推理仿真)

### CPU、GPU 与张量阵列设计

[![CPU 指令流、GPU 通道掩码和张量阵列部分和](docs/images/panai-cpu-gpu-tpu.gif)](docs/industrial-scenes.md#cpu--gpu--tpu-算力架构)

PanAI 回放三种计算架构的 RTL 仿真日志，可逐拍核对指令写回、并行通道和矩阵乘加结果。 [设计源码与验证工况](docs/industrial-scenes.md#cpu--gpu--tpu-算力架构)

### 车辆驾驶循环与肌骨动力学

<p align="center">
  <a href="https://www.fueleconomy.gov/feg/noframes/47620.shtml"><img src="docs/images/panai-jeep-gladiator.gif" width="48%" alt="吉普角斗士双排座皮卡外观模型，结合公开城市驾驶循环显示目标车速与折算距离。"></a>
  <a href="docs/workflow-guide.md#肌骨工程仿真"><img src="docs/images/pro-biomechanics.gif" width="48%" alt="医疗工程 · 肌骨动力学。在 MyoHub 肱骨、桡骨与尺骨网格上回放关节运动，显示肌肉力矩。"></a>
  <br><a href="https://www.fueleconomy.gov/feg/noframes/47620.shtml"><strong>吉普角斗士 · 城市驾驶循环</strong></a> · <a href="docs/workflow-guide.md#肌骨工程仿真"><strong>医疗工程 · 肌骨动力学</strong></a>
</p>

- **吉普角斗士。** 按 Jeep Gladiator 4WD 汽油皮卡外观建模，回放 EPA UDDS 城市驾驶循环的前 125 秒。车速和累计距离取自标准目标曲线，油耗数字采用 EPA 的车型标签。 [Jeep 车型外观](https://www.jeep.com/az/2024/gladiator/gallery.html) · [EPA 标准驾驶循环](https://www.epa.gov/vehicle-and-fuel-emissions-testing/dynamometer-drive-schedules) · [EPA 车型油耗](https://www.fueleconomy.gov/feg/noframes/47620.shtml) · [电动车充电工作流](docs/workflow-guide.md#到站充电与配电负载)
- **交互车辆实验室。** 从工作台顶部打开「车辆实验室」。可旋转车辆、换色和查看座舱剖视，调整货斗载重及道路坡度，回放同一目标车速下的悬架俯仰、四轮载荷和轮端驱动功，并下载逐帧结果。车身与内饰采用示意几何，物理结果适用于当前离线算例。
- **肘关节动力学。** 在 PanAI 工作台将肌骨模型绑定为世界资产，按时段施加肌肉激活和外力矩，回读关节角度、肌肉张力及各肌肉的力矩贡献。 [工况与求解接口](docs/workflow-guide.md#肌骨工程仿真) · [MyoHub 模型与授权](https://github.com/MyoHub/myo_sim/tree/5cd36ee4d823bced6cbd7c02424458ed0fefb2b2)

### 国际空间站轨道与日照

[![PanAI 回放国际空间站公开轨道根数对应的一圈轨迹，显示 NASA 空间站模型、星下点和进出地影](docs/images/panai-iss-orbit.gif)](physical-ai/iss-orbit-example.json)

PanAI 在 WGS84 世界中登记国际空间站（NORAD 25544），从 **2026 年 6 月 19 日**的公开两行轨道根数传播 **93 分钟**，同步归档高度、星下轨迹与日照。该时段采样高度为 **416.2–435.3 km**，计算得到约 **36.0 分钟**处于地球本影。三维视图使用 NASA/JSC 的空间站模型和 NASA 地球影像，轨道与日照面板回放同一次 PanAI 作业。三维视角和站体姿态用于展示模型。 [运行工况](physical-ai/iss-orbit-example.json) · [归档与日照接口](docs/workflow-guide.md#民用卫星轨道与地面可见窗口) · [CelesTrak 轨道根数](https://celestrak.org/software/tutorials/sgp4.php) · [NASA/JSC IGOAL 空间站模型](https://science.nasa.gov/3d-resources/international-space-station-iss-d-igoal/) · [NASA Blue Marble 地球影像](https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/base-topography-bathymetry/)

### 双水源供水与泵站调度

[![PanAI 回放 EPA Net3 供水管网中的压力、主干流向、泵站开关和水箱水位](docs/images/panai-net3-water.gif)](docs/net3-water-network.md)

PanAI 用 **EPA Net3** 的原始管网、泵曲线和水箱控制运行 24 小时。需水倍率从 **1.00** 调到 **1.15** 后，335 号泵的运行时间由 **6.90 h** 增至 **15.08 h**。动图同步显示管网压力、泵站运行状态及两种工况的水箱水位和泵组功率。 [输入来源、结果与复现命令](docs/net3-water-network.md)

### 求解器与接口验收

<details>
<summary>查看最小回归工况与复现入口</summary>

| 验收范围 | 工况与结果入口 |
|---|---|
| 世界推进与物理交互 | [深度反馈停车](docs/workflow-guide.md#由深度观测推进世界) · [OpenUSD 关节限位](docs/workflow-guide.md#导入-openusd-物理场景) · [批量世界推进](docs/workflow-guide.md#newton-批量世界轨迹) · [刚柔压入](docs/workflow-guide.md#三维软体压入) |
| 流固耦合 | [柔性片输入](cae/advanced/fsi_vane_demo.py) · [界面迭代与续算](cae/advanced/README.md#双向流固耦合) |
| 气动弹性 | [Technion Pre-Pazy 准静态弯曲算例](cae/advanced/pazy_wing_demo.py) · [风洞测量数据](https://github.com/ngoiz/pazy-aepw3-results/tree/v1.0) |
| 结构与制造 | [IFC 直梁求解](docs/workflow-guide.md#ifc-直梁自动分析与网格) · [CAD 到 CAM](docs/verification-guide.md#跨模块工作流) · [铸造充型](docs/verification-guide.md#s2-双卡铸造) · [非线性结构](docs/verification-guide.md#v030-求解器与工作台) |
| 建筑能源与电子 | [IFC 热区与逐时负荷](docs/workflow-guide.md#ifc-建筑热区与逐时负荷) · [KiCad 板体](docs/verification-guide.md#kicad-板体与-c-sdk-原生-ifc) · [电路与温升](docs/workflow-guide.md#器件与电路板温升) · [RTL 验证](docs/engine-guide.md#设计工程和现场数据) |
| 过程工业、水力与农业 | [过程换热](docs/workflow-guide.md#工业换热与余热回收) · [泵阀与水力负载](docs/workflow-guide.md#泵阀蓄水与电耗闭环) · [作物用水](docs/workflow-guide.md#气象驱动的作物用水) |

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

**验证范围。** 现有结果覆盖离线物理求解、特定领域的学习预测和仿真闭环。原生会话快照和通用策略训练器接入仍在开发。CARLA 原生车辆运行和 Cosmos 3 原生视频生成已有入口，端到端验收待完成。设备实测按当前项目范围暂缓。 [v0.8.8.2 发布说明](docs/release-v0.8.8.2.md)

## 跨领域算例

| 领域 | 代表工况 |
|---|---|
| 设计、空间数据与工程 | STEP／BREP 精确几何、原生 IFC、OpenUSD 装配、点云配准、照片重建和 WebXR 预览。[设计与空间数据](docs/engine-guide.md#设计工程和现场数据) · [IFC 直梁自动分析与网格](docs/workflow-guide.md#ifc-直梁自动分析与网格) |
| 结构、热工与制造 | 非线性结构、接触、疲劳、相场断裂、热弹耦合、铸造充型与凝固、刀路与去料回放。[高级 CAE](cae/advanced/README.md) |
| 能源、电力与电子 | EnergyPlus 建筑热负荷、热泵与电池、配电与储能、光伏和风电联算，KiCad／ngspice 电路瞬态与板级温升。[供热与电池](docs/workflow-guide.md#热泵耗电与电池供电) · [配电调度](docs/workflow-guide.md#配电网络与储能调度) · [电路瞬态](docs/workflow-guide.md#kicad-与-ngspice-电路瞬态) |
| 道路、铁路、航运与航空航天 | 车辆能耗和充电负载、电气化铁路及站务、港口潮窗与泊位岸电、固定翼动力学和卫星可见窗口。[车辆电耗](docs/workflow-guide.md#道路驾驶循环与车辆电耗) · [铁路与站务](docs/workflow-guide.md#电气化铁路运行与站务) · [港口潮窗](docs/workflow-guide.md#港口潮窗与吃水) · [卫星轨道](docs/workflow-guide.md#民用卫星轨道与地面可见窗口) |
| 水环境、农业与食品 | 雨洪和道路通行、管网供水与泵阀控制、地层和地下水、作物灌溉、果园水分及食品冷链。[城市雨洪](docs/workflow-guide.md#城市雨洪与道路通行) · [供水闭环](docs/workflow-guide.md#泵阀蓄水与电耗闭环) · [灌溉优化](docs/workflow-guide.md#作物灌溉约束搜索) · [食品冷链](docs/workflow-guide.md#食品冷链热工) |

[领域工作流手册](docs/workflow-guide.md) · [后端注册表](physical-ai/backends.json) · [验收记录](docs/verification-guide.md)

### 待接入的器件验证基准

- **航空发动机转子**。北京理工大学期刊的转子示意用于界定部件和装配关系。NASA Rotor 67 提供独立气动基准，含叶片与环道几何，以及转子前、中、后九个展向位置的相对马赫数和流角测量。 [北理工转子结构](https://journal.bit.edu.cn/zr/supplement/462c13ee-7456-4fc3-9e61-c082eb6a6a3a) · [NASA Rotor 67](https://ntrs.nasa.gov/citations/19900001929)
- **内窥镜照明与成像**。SCHOTT 的器件资料给出导光、传像和中继光学的不同路径。公开的 SCHOTT 153385 光纤束弯曲实验可用于设计形变下的成像验证工况。 [SCHOTT 内窥镜](https://www.schott.com/zh-cn/expertise/applications/endoscopy) · [Badt 与 Katz 的实验](https://doi.org/10.1038/s41467-022-33462-y)

## 跨设备开发恢复

源码、原生依赖锁、运行时锁、离线依赖归档与恢复脚本见 [跨设备开发恢复手册](development/RECOVERY.md) · [开发恢复附件](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.8.4-dev-recovery.4)。

## 下载与安装

| 交付 | 版本与入口 |
|---|---|
| 浏览器 SDK | [v0.8.8.2 安装包](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/download/v0.8.8.2/panai-physical-world-engine-sdk-0.8.8.2.tgz) · [SHA-256 清单](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/download/v0.8.8.2/SHA256SUMS) |
| Linux 引擎、工作台与 C++ SDK | [v0.8.8.2 发行附件](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.8.8.2) · [全平台包说明](docs/engine-guide.md#全平台发布包) |

```sh
sha256sum --ignore-missing -c SHA256SUMS
mkdir panai-v0.8.8.2
tar -xzf PanAI-Physical-World-Engine-0.8.8.2-*-platform-linux-x86_64.tar.gz -C panai-v0.8.8.2
./panai-v0.8.8.2/panai capabilities
./panai-v0.8.8.2/panai serve --host 127.0.0.1 --port 8077
```

打开 `http://127.0.0.1:8077` 查看工作台。程序包依赖宿主提供的原生库与上游运行环境。按发行附件中的 `PLATFORM-MANIFEST.json` 配置需要的后端。 [全平台安装说明](docs/engine-guide.md#全平台发布包)

## 接入应用

**浏览器 SDK**

```sh
npm install ./panai-physical-world-engine-sdk-0.8.8.2.tgz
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
