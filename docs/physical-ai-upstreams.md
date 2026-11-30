# PanAI 跨行业物理求解器接入清单

当前 PanAI 已有几何、IFC、CAE、OpenFOAM 与铸造、CAM、EDA 工作流、Newton／Genesis 刚体场景入口，以及 SUMO 道路交通作业。下表记录已核对的官方仓库和各领域落地工况。优先调用原生求解器，读取状态、场量、事件和结果摘要，并将结果回写同一个项目。

## 按行业落地

| 行业 | 上游 GitHub 项目 | 第一个可验证的 PanAI 作业 |
|---|---|---|
| 汽车 | [Project Chrono](https://github.com/projectchrono/chrono) 用于整车、多体、轮胎与地形；[CARLA](https://github.com/carla-simulator/carla) 用于道路场景、摄像头和其他传感器 | 先用 Chrono 跑车辆过减速带，读取轮载、悬架位移及车身加速度；需要传感器数据时再加 CARLA |
| 道路交通 | [Eclipse SUMO](https://github.com/eclipse-sumo/sumo) 已接入原生道路交通仿真 | 当前支持有向路网、默认信号配时、车辆路线及逐步轨迹。下一层是显式配时和与整车模型交换状态 |
| 机械与机电系统 | [Project Chrono](https://github.com/projectchrono/chrono) 与 [OpenModelica](https://github.com/OpenModelica/OpenModelica) | 一套传动机构或泵站模型，回读转速、扭矩和功率 |
| 金属材料与冶金 | [pycalphad](https://github.com/pycalphad/pycalphad) 计算相平衡；[MOOSE](https://github.com/idaholab/moose) 提供相场与多物理求解框架 | 用已授权的热力学数据库沿固定温度序列读取相分数，与 PanAI 铸造冷却工单关联 |
| 矿产与地下工程 | [MODFLOW 6](https://github.com/MODFLOW-ORG/modflow6) 与 [FloPy](https://pypi.org/project/flopy/) 已接入分层承压渗流和等效水平裂隙。[GemPy](https://github.com/gempy-project/gempy) 用于隐式地质建模，[PorePy](https://github.com/pmgbergen/porepy) 用于显式混合维裂隙 | 工作台已输出水头、孔隙水表压、达西比流量与水量预算。钻孔地层建模和显式断裂面待接入 |
| 能源 | [PyPSA 1.4.0](https://github.com/PyPSA/PyPSA) 与 [HiGHS](https://github.com/ERGO-Code/HiGHS) 接入线性配电调度。[PyBaMM](https://github.com/pybamm-team/PyBaMM) 接入电池物理模型 | 建筑与泵站电负载可绑定配电母线或电池回放。配电结果给出线路功率、储能状态与未供电量 |
| 化工 | [CoolProp 8.1.0](https://pypi.org/project/CoolProp/8.1.0/) 已接入工业换热的焓值与密度。[Cantera](https://github.com/Cantera/cantera) 提供热力学与传输模型，[DWSIM](https://github.com/DanWBR/dwsim) 提供流程求解 | 工作台可计算单相换热及反算传热能力，发布进出口状态和能量闭合。工业流程的设备串联待扩展 |
| 电子与半导体 | [Xyce](https://github.com/Xyce/Xyce) 用于电路求解；[DEVSIM](https://github.com/devsim/devsim) 用于半导体器件 TCAD | 在现有 KiCad 工作流后接 RC 瞬态响应，再扩展单器件 I–V 扫描 |
| 医疗与生物力学 | [SOFA](https://github.com/sofa-framework/sofa) 用于柔性组织等交互仿真；[OpenSim](https://github.com/opensim-org/opensim-core) 用于肌骨建模和运动分析 | 用合成几何验证软组织压入的力–位移，或对公开运动样例回读关节力矩。结果用于工程与研究算例 |
| 建筑 | [EnergyPlus 26.2](https://github.com/NatLabRockies/EnergyPlus/releases/tag/v26.2.0) 和 [IfcOpenShell](https://github.com/IfcOpenShell/IfcOpenShell) 已接入显式空间边界、外窗、运行时序和设计日、EPW 全年求解 | 工作台读取理想负荷、整栋峰值、窗太阳得热、人员、设备及空气量。窗框、遮阳及实际机电系统待接入 |
| 制造 | [JaamSim](https://github.com/jaamsim/jaamsim) 用于离散事件仿真；[Project Chrono](https://github.com/projectchrono/chrono) 用于设备运动和接触 | 先分析产线缓冲、停机和吞吐，再对独立工位做设备运动仿真 |
| 物流 | [OR-Tools](https://github.com/google/or-tools) 用于路径及调度优化；[JaamSim](https://github.com/jaamsim/jaamsim) 用于仓库事件仿真 | 计算含时间窗的配送路线，然后回放装卸、队列和到货时间 |
| 远洋与船舶 | [GeographicLib 2.1](https://pypi.org/project/geographiclib/2.1/) 已接入椭球导航，采用 MIT 许可。[Capytaine](https://github.com/capytaine/capytaine) 提供线性势流波浪水动力，[Oceananigans](https://github.com/CliMA/Oceananigans.jl) 提供海洋流体动力学 | 航程使用给定海流与功率曲线，确认到港事件接入 SimPy 泊位队列。波浪水动力和独立海域流速场待接入 |
| 气象 | [WRF](https://github.com/wrf-model/WRF) 是区域数值天气模式 | 先读完已有 WRF 输出的风、温度和气压字段供工程工况使用，后续再接运行环境 |
| 航空 | [JSBSim 1.3.3](https://pypi.org/project/jsbsim/1.3.3/) 已接入民用飞行动力学，作为独立运行依赖，发布包随附 LGPL 2.1 正文。[SU2](https://github.com/su2code/SU2) 可提供 CFD 气动数据 | Cessna 172P 配平、风扰动、六自由度轨迹与类型化终态由工作台运行。独立 CFD 气动系数仍待接入 |
| 航天 | [SGP4 2.27](https://pypi.org/project/sgp4/2.27/) 与 [Skyfield 1.55](https://pypi.org/project/skyfield/1.55/) 已接入民用卫星轨道与地面几何，二者采用 MIT 许可。[Basilisk](https://github.com/AVSLab/basilisk) 可提供航天器姿态动力学 | TLE 和 OMM 元素传播、TEME 状态和地面可见窗口从工作台运行。姿态与传感器模型待接入 |
| 地铁 | [Eclipse SUMO](https://sumo.dlr.de/docs/Simulation/Railways.html) 的 Rail 模型和 [JuPedSim](https://github.com/PedestrianDynamics/jupedsim) 的行人动力学已接入 | 多列车闭塞、站务工单和到站驱动的下车客流已实跑。JuPedSim 使用 1.4.2 版独立运行环境，核心为 LGPL-3.0-or-later |
| 高铁 | [Eclipse SUMO](https://sumo.dlr.de/docs/Simulation/Railways.html) 的自定义车辆参数已接入；[OSRD](https://github.com/OpenRailAssociation/osrd) 用于线路容量和运行图 | 已运行含区间限速和三站停车的单车高铁工况，多车运行图待接入 |

## 优先接入顺序

1. **系统联算入口。** 用 [FMPy](https://github.com/CATIA-Systems/FMPy) 运行来源经过确认的 FMI 模型，用 [OMSimulator](https://github.com/OpenModelica/OMSimulator) 扩展 FMI／SSP 系统联算。首个工况用机械负载与电机或热网络，核对输入、输出、单位、时步及检查点。FMU 可包含本机二进制，只在受控运行环境加载。
2. **汽车和交通。** 用 Chrono 与 SUMO 分别接入车辆动力学和路网交通，联算时以明确的时间、坐标和车辆 ID 交换边界状态。CARLA 可在需要**相机和传感器**时独立接入。
3. **金属、能源和化工。** pycalphad 0.12.0 已通过原生 API 接入相平衡和 CPU 铸造凝固，计算基于独立登记的热力学数据库。MatCalc 铝合金算例的数据库遵循 ODbL 1.0，内容遵循 DbCL 1.0。PyBaMM 26.11.0.0 与 pybammsolvers 0.13.0 已用于电芯和水泵负载联算。Cantera 仍待接入。 [pycalphad 官方发布](https://pypi.org/project/pycalphad/0.12.0/) · [MatCalc 数据与许可](https://github.com/materialsgenomefoundation/2026-calphad-workshop/blob/4fda46686a24143850eb2d0d58d6e50eaf2c1bc9/pycalphad/databases/mc_al_v2.032.pycalphad.tdb) · [PyBaMM](https://github.com/pybamm-team/PyBaMM)

刚体状态、连续介质场、铁路与物流事件分别保留其原生时间尺度和参考系。工作台统一记录项目、模型版本、物理量和产物。同格式的输入可以在依赖节点间按摘要复用。跨求解器在线耦合还涉及同步、单位、守恒和回滚。

## 农林牧渔、加工与救援的产品覆盖

| 场景 | 已有可运行能力 | 专项模型边界 |
|---|---|---|
| 数字农业与大田种植 | 田块身份、天气及灌溉输入、AquaCrop 日水分与生长作业 | 按实际地块标定土壤、作物品种和观测误差 |
| 果园与园林 | 资产与观测管理、工序与资源模型 | 多年生树冠、生长和灌溉模型需要专用适配 |
| 林业 | FSvolLib 原生估算活立木材积、木质生物量与碳，按样木扩展系数汇总至林分，并按样木身份比较两期清查 | NSVB 当前用于美国 FIA 区域。林分生长预测、土壤碳与灾害演化需要独立模型 |
| 牧业 | 设施、工位、饲料及作业调度可建模 | 牧草、饲喂代谢、畜舍微气候需要专用模型 |
| 养殖与渔业 | 池体溶氧和观测绑定，投喂、起捕及加工可建流程作业 | 鱼类生长、营养盐、水动力和捕捞船队需要专用模型 |
| 汽车制造、重工业与机床 | 生产工单、设备资源、CAE、铸造与 CAM 路径 | 车型装配、切削力、刀具磨损和机床控制器是独立模型 |
| 轻工业、纺织与服装 | 批次路由、机台排队、用时和瓶颈分析 | 纱线、织物变形、染整及服装接触需要专用模型 |
| 食品加工与物流 | 批次工序、仓储和运输流程 | 冷链传热、发酵和产品质量需要独立参数与观测 |
| 道路救援与工程安全 | SUMO 路网仿真、优先级与救援资源流程 | 路网与派遣的动态联算、现场应急规则和作业授权仍属独立边界 |

这些能力共用世界版本、对象标识与作业回执。行业覆盖以具体对象、已接入模型和独立证据登记。
