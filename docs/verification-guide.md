# PanAI 验收记录与图版

[项目首页](../README.md) · [构建与接入](engine-guide.md) · [领域工作流](workflow-guide.md)

## 验收

### v0.3.0 求解器与工作台

以下图片取自 v0.3.0 的本地发行构建、浏览器实跑和求解输出。该配置通过 21 项 CTest 和 3 项浏览器 SDK 测试。[数值验收记录](../verification/advanced-cae.md)

![浏览器工作台显示已成功的 Neo-Hookean 拉伸任务及位移、应力和迭代文件](images/v030-cae-workbench.png)

在 Chrome 中提交轴向拉伸任务，等待任务成功后通过 HTTP 回读结果。自由端位移为 25.000 mm，与解析值一致。

![Neo-Hookean 杆的参考与变形后截面、轴向位移以及各载荷步的应变能](images/v030-nonlinear-benchmark.png)

图中色带按有限元节点结果线性插值。四个加载步的最大相对残差为 9.36e-12，应变能取自求解器迭代日志。

![OpenFOAM 与 MFEM 流固耦合首步中，流向网格加密前后的界面位移和壁面压力](images/v030-fsi-refinement.png)

流向从 4 个单元加密到 16 个单元后，界面位移和平均壁压相对一维对照值的误差均降至约 0.86%。

![Y 形浇道两个分支直径候选的附加体积和短时充型率](images/v030-casting-optimization.png)

两个候选均完成 CAD、网格、充型与冷却计算。在短时充型基准的给定约束下，2.5 mm 分支的附加体积最小，为 87.660 mm³。

### 历史验收图版

以下截图和图表来自 [v0.2.2 全平台离线发布](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.2.2) 使用的样例或验收数据。

### 全平台离线验收

![全平台离线验收汇总，26 个子命令、21 项断网样例和两个 SDK](images/platform-offline-validation.png)

最终归档解包后，回读 26 个子命令，21 项断网样例全部通过。C++ SDK 的两个示例可构建运行，浏览器 SDK 可离线安装调用。

### IFC 模型与 XR 查看器

![PanAI 空间查看器在 Chromium 中加载 IFC 样例生成的底板 GLB](images/ifc-xr-preview.png)

使用离线包的 OpenCASCADE 后端将 [底板 IFC 样例](../formats/fixtures/baseplate.ifc) 转换为 GLB，再用 Chromium WebGL2 打开并截图。

### COLMAP 稠密重建

![Sceaux 城堡稠密点云在两个主成分平面上的投影](images/colmap-dense-points.png)

RTX 5090 上注册全部 11 张照片，生成 47,750 个稠密点。图中展示实际点云的两个正交投影，绘图时裁掉距中心最远的 0.5% 点。照片来源为 Pierre Moulon。[Sceaux Castle 数据集](https://github.com/openMVG/ImageDataset_SceauxCastle)

![COLMAP 2,386 个稀疏点的重投影误差分布](images/colmap-reprojection-errors.png)

误差分布取自重建的稀疏模型。该次重建报告的平均重投影误差为 0.832 像素。

### PhysX 关节测试

![PhysX CUDA 关节角度在 2 秒内收敛至 20 度目标](images/physx-hinge.png)

[转动关节样例](../physics/hinge.usda)的目标角度为 20°，120 个求解步后回读为 19.9998°。曲线取自验收输出的 CSV。

### 反向建模与 STEP 回读

![五个输入点的位置和拟合平面的逐点残差](images/step-plane-fit.png)

用五个点拟合平面并写出 STEP。重新读取后确认有一个面，拟合的 RMS 偏差为 0.004 mm。

### S2 双卡铸造

![S2 两个炉次的充型率与同机 CPU、双卡 CUDA 的实测耗时](images/s2-two-lots.png)

A、B 炉均完成 1.3 秒充型及后续凝固，最终充型率分别为 99.4666% 和 98.2591%。图中耗时来自同机同工况验收。

![A、B 两炉充型后的平均温度与液相分数随时间变化](images/casting-cooling-curves.png)

曲线来自凝固验收的两份 `cooling.csv`。充型后计算至 28 秒，两炉结束时的液相分数均为 0。

### MFEM 轴向弹性分析

![有限元轴向拉伸时试件的位移分布与节点结果](images/mfem-axial-displacement.png)

[试件网格](../cae/bar.mesh)长 100 mm，一端固定，另一端施加 10 MPa 轴向面力。CPU 求解回读自由端最大位移为 1.000 mm。

### KiCad 板体与 C++ SDK 原生 IFC

![KiCad 板体 STEP 经精确 CAD 后端重新读取](images/kicad-step-readback.png)

KiCad 导出的板体 STEP 回读为一个实体，体积为 304 mm³。图中俯视和侧视轮廓取自重开后的实际模型。

![C++ SDK 生成的 200 × 300 × 3000 mm 原生 IFC 柱](images/cpp-sdk-ifc-column.png)

独立 C++ SDK 示例创建 `IfcColumn`。重新解析 IFC 后，实测截面为 200 × 300 mm，柱高为 3000 mm。

### 跨模块工作流

**CAD → CAM**。实际带孔 STEP 工件产生 16 段共 200 个刀具接触点，图中箭头表示各段记录的采样顺序。

![带孔 STEP 工件与 CAM 刀具接触点](images/cad-cam-contact-paths.png)

**刀位 → 三轴机床运动。** 两个命令共用毫米坐标。下例使用直径 2 mm 的球头刀和 [XYZ 机床参数](../cam/machine-example.csv)。机床参数的行程上下限须换算到同一工件坐标系。本例的工件与夹具最高点填 4 mm，抬刀平面填 10 mm。首次进刀从第一段上方开始，最后退至抬刀平面。

```bash
panai-physical-world-engine drop-cutter block.brep 2 10 2 0.05 contacts.csv
panai-physical-world-engine mill-motion contacts.csv cam/machine-example.csv 10 4 5 2 motion.csv
```

`motion.csv` 记录进刀、切削、抬刀和平移的起止位置、时间、峰值速度及加减速时长。分段平移在抬刀平面完成，每条直线运动的两端都为静止状态。控制器转角混合和 NC 后处理仍需单独建模。 [LinuxCNC 轨迹规划](https://linuxcnc.org/docs/stable/html/user/user-concepts.html)

**刀具总成 → 夹具干涉检查。** 夹具 STEP 或 BREP 使用与刀位相同的毫米坐标。下例采用直径 2 mm 的球头刀、直径 4 mm 的圆柱刀柄，刀柄底面距刀尖 4.2 mm、高 3 mm。刀杆采用与球头同半径的圆柱，刀具总成保持竖直。末尾两个数值分别为最小间隙 0.1 mm 和干涉定位步幅上限 0.01 mm。

```bash
panai-physical-world-engine mill-clearance motion.csv fixture.step 2 4 4.2 3 0.1 0.01 clearance.json
```

检查先用包围盒排除间距充足的整段运动，再沿连续平移用 OCCT 实体距离和区间位移上界核查间隙。报告包含最早无法放行的刀路区间、时间和已测得的违例点。相交或低于所需间隙时返回 `clearance-violation`，分辨率内仍无法证明间隙充足时返回 `clearance-unresolved`。两种结果均发布报告并返回 5。将毛坯重放节点设为检查节点的下游，即可自动阻断。 [OCCT 实体距离](https://occt3d.com/dev/doc/refman/html/class_b_rep_extrema___dist_shape_shape.html)

**刀尖运动 → 毛坯材料去除。** 下例的矩形毛坯为 10 × 8 × 5 mm，球头刀直径与上游保持 2 mm。最大网格间距为 0.1 mm，计算实际列距后覆盖完整 XY 区域。毛坯和夹具最高点应以实际布置为准，使用这块毛坯时应将上游 `mill-motion` 的障碍顶面值至少设为 5 mm。

```bash
panai-physical-world-engine mill-stock motion.csv 0 10 0 8 0 5 2 0.1 stock-result
```

对每个柱格中心，沿连续直线运动求竖直球头刀的最低扫掠面。进刀和切削降低剩余柱高，重复经过同一位置只计新去除的材料。顶面只有单一高度，模型适用于从上方可达的表面和矩形毛坯，球头以上按同半径理想圆柱延伸。体积和干涉的空间分辨率取决于网格间距。

`stock-height.csv` 保存最终柱高，`stock-removal.csv` 保存逐段去除量、平均去除率和干涉量，`result.json` 汇总体积及重放状态。若刀具起始位置或快移扫掠与剩余毛坯相交，回执给出 `initial-interference` 或 `rapid-interference` 和阻断段，毛坯保留在此前最后一段完成的状态。干涉时退出码为 5，工作台保留报告并阻止下游节点运行。 [NIST 材料去除体积报告](https://nvlpubs.nist.gov/nistpubs/Legacy/IR/nistir4804.pdf)

**多道铣削。** 下一道工序使用自己的刀路和球头直径，并从上一道已完成的毛坯快照续算。坐标、柱距和剩余高度沿用上道工序的快照，每道工序的时间从零起算，分别保存材料账本。

```bash
panai-physical-world-engine mill-stock finish-motion.csv --resume rough-stock 2 finish-stock
```

`initialVolumeMm3` 是本次工序开始时的材料体积，`removedVolumeMm3` 是本次新去除量，`totalRemovedVolumeMm3` 是相对于原始矩形毛坯的累计去除量。工作台的精加工节点应依赖上一道毛坯节点及本次运动节点，检验节点读取最后一道毛坯。

**精加工方案选型。** Linux 上的 `mill-optimize` 接受一个已完成的毛坯目录和最多 12 个候选间距。每个候选以同一输入快照生成刀路，依次核查夹具、重放材料去除、检查残料和缺料。间距同时作为 XY 采样间隔上限。通过全部门槛的候选按仿真运动用时排序，用时相同时依次比较残料体积、缺料体积和网格间距。算例使用 2 mm 球头刀和粗加工留下的毛坯。输入路径相对于方案文件目录。

```json
{
  "schema": "panai.mill-design-space.v1",
  "design": "design.step",
  "fixture": "fixture.brep",
  "machine": "machine.csv",
  "stock": "rough-stock",
  "gridStepsMm": [2, 0.75, 0.5, 0.25],
  "tool": {
    "ballDiameterMm": 2,
    "lengthMm": 10,
    "holderDiameterMm": 4,
    "holderOffsetMm": 10,
    "holderLengthMm": 3
  },
  "process": {
    "clearanceZMm": 10,
    "obstacleTopMm": 5,
    "cutMmS": 5,
    "plungeMmS": 2,
    "chordErrorMm": 0.05,
    "fixtureClearanceMm": 0.1,
    "localizationMm": 0.01,
    "excessToleranceMm": 0.05,
    "missingToleranceMm": 0.05
  }
}
```

```bash
panai-physical-world-engine mill-optimize finishing.json finishing-result
```

`result.json` 记录所有候选的决策、合格方案排序和输入摘要。选中刀路和毛坯分别发布到 `selected-motion.csv` 和 `selected-stock/`，可直接交给后续节点。若所有候选均被拒绝，报告保留，命令返回 5，工作台阻断下游。当前最小用时是在给定离散候选中按机床运动模型计算的。 [OpenCAMLib 刀位算法](https://github.com/aewallin/opencamlib)

**铣削工位 → 配电。** 工作台的「铣削工位用电」以原生运动和毛坯记录为输入。将 `PANAI_MILLING_ENERGY_REGISTRY` 指向工作台数据目录之外的本地注册文件。文件按轨迹 ID 索引，每项包含 `motion`、`removal` 和 `stock` 三条记录，每条使用 `{"file":"相对路径","sha256":"对应文件的小写 SHA-256"}`。例如选型结果可登记 `selected-motion.csv`、`selected-stock/stock-removal.csv` 和 `selected-stock/result.json`。作业核对摘要，并逐段校验两条时序与已完成的毛坯回执。

```json
{
  "schemaVersion": 1,
  "machineId": "mill-a",
  "traceId": "finish-a",
  "electricalClock": {"startAt": "2026-11-27T09:00:00Z", "stepSeconds": 10, "steps": 16},
  "power": {
    "feedAuxW": 950, "rapidAuxW": 500, "standbyW": 90,
    "specificCutJMm3": 3, "spindleEfficiency": 0.82,
    "driveEfficiency": 0.9, "equivalentAxisMassKg": [120, 90, 70]
  }
}
```

模型把每段去除量乘以材料比切削能，按主轴效率换算电耗。轴驱动按等效移动质量和速度曲线计算加速能耗，减速按无电能回馈计算，进给、快移和工序结束后的待机分别计辅助负载。切削负载在单段内取均值，配电时段按积分守恒聚合。功率及效率使用工况输入。 [Sandvik 铣削功率公式](https://www.sandvik.coromant.com/en-gb/knowledge/machining-formulas-definitions/milling-formulas-definitions)

机床节点绑定 `milling-machine` 资产。PyPSA 节点绑定电网资产，使用同一个 UTC 起点、步长和时段数，并通过 `electrical-load-to-grid` 接收机床端口。选择 `electricalLoad` 可按时段平均功率计算电量和缺口，选择 `powerReservation` 可按时段峰值分配机床可用功率。基线输入可设 `reservationFloorW`，为延后加工在各时段保留最低申请功率。 [PyPSA 调度模型](https://docs.pypsa.org/latest/user-guide/network-optimization/)

**限供下的机床运动。** 配电节点绑定 `{"node":"mill","port":"powerReservation","adapter":"electrical-load-to-grid","parameters":{"busId":"mill-bus"}}` 后，新增一个绑定原机床的「铣削工位用电」节点。该节点的工况只提交 `{"schemaVersion":1,"machineId":"mill-a"}`，并依赖配电节点。

```json
{"node":"grid","port":"millingSupply","adapter":"grid-supply-to-milling","parameters":{"minimumSpeedScale":0.25}}
```

重放沿用原始轨迹摘要、机床参数和时钟。在每个静止段边界，计算整个下一段都满足可供功率上限的最高速度比例。速度按比例缩放，切削功率按同一比例缩放，轴加速峰值功率按该比例的三次方缩放。若该段无法按最低速度比例执行，机床等待下一时段，功率恢复后按原顺序继续。回执记录减速段、等待时间、已去除材料、末端刀尖坐标和下一段编号。时间窗口内尚有剩余动作时，回执状态为 `incomplete`。该模型使用已知时段功率和逐段静止轨迹，控制器实时制动属于独立能力。 [LinuxCNC 逐段停止轨迹](https://www.linuxcnc.org/docs/devel/html/nb/user/user-concepts.html)

**跨作业恢复。** 若供电窗口结束时仍未完成，`milling-dispatch.json` 会包含断点。在同一项目、世界版本和机床的新作业中，为新的用电基线节点保留原轨迹 ID 和用电参数，填写从上一个窗口结束时刻起算或更晚的配电时钟，并在工况中加上 `"resumeFrom":{"jobId":"上一作业 ID","nodeId":"上一作业的限供重放节点 ID"}`。配电节点和限供重放节点沿用上面的绑定，从新基线申请剩余轨迹的功率。

工作台核验旧回执摘要，新工况用原生记录复核断点的段数、原始时间、刀尖位置和去除量。随后仅安排剩余段，各作业新增量与累计量分别记账。世界版本变化、时间窗口重叠、输入摘要变化或旧回执已完成全部刀路时，系统拒绝恢复。

**仿真毛坯 → 设计公差检查。** 用新版本 `mill-stock` 生成包含 `stock-grid.csv` 的已完成工况。设计 STEP 或 BREP 须包含一个有效固体，并与毛坯使用同一毫米坐标，毛坯 XY 网格须覆盖整个设计投影。下例允许每个取样柱的残料厚度为 0.20 mm、缺料厚度为 0.05 mm。

```bash
panai-physical-world-engine mill-inspect design.step stock-result 0.20 0.05 inspection
```

OCCT 沿各柱格中心求设计实体的材料区间，并与仿真毛坯柱比较。穿孔、空腔等空区也参与比较，同一柱内的多余材料和缺失材料分别累计。`inspection-columns.csv` 给出每柱差异，`result.json` 汇总差异体积、最大柱厚差异和超差柱数。体积按柱格采样积分，回执另列原生设计实体体积，便于看出采样差异。超差或存在未能判定的柱格都会保留报告并返回 5，工作台会阻止依赖该检查的节点。判定针对仿真毛坯，空间分辨率由上游柱网格决定。 [OCCT 曲线与实体表面求交](https://occt3d.com/dev/doc/refman/html/class_int_curves_face___shape_intersector.html)

**PDM 与 Git**。A、B 两个工单分别绑定 Git 提交和研究文件摘要。恢复 A 炉文件后，SHA-256 与基线一致。

![PDM 的两条工单基线、Git 提交与历史文件恢复](images/pdm-git-baselines.png)

**CAD → USD-BREP → STEP**。带双孔的实体经 USD 场景引用装配后回导 STEP，原件和回导件均回读为一个实体。

![带双孔 STEP 经 USD-BREP 装配回导后保持一个实体和原有体积](images/usd-brep-roundtrip.png)

**OpenVDB → NanoVDB**。图中是 GPU 实际读取的 Z=0 剖面，包含 289 个体素采样值。黑线表示零等值线，格点为实际采样位置。

![球形 NanoVDB 距离场剖面及 CUDA 采样位置](images/nanovdb-gpu-slice.png)

**EDA 与 HDL**。KiCad 网表读回 `/SENSE` 两端，ERC 和 DRC 均无违规。Verilator 对同一验收工单分别回读 A 炉待复核和 B 炉限内。

![KiCad 网表、规则检查和 Verilator 仿真回执](images/kicad-verilator-evidence.png)

0.2.0 的铸造、PDM、EDA、Git、HDL 和 SDK 读回见 [0.2.0 验收记录](../verification/0.2.0.md)。原生几何、S2 双卡和实拍重建见[历史验收记录](../verification/2026-11-25.md)。

`ctest --test-dir build --output-on-failure` 执行该配置的回归测试。指定 `PANAI_TEST_OPEN3D_CUDA=ON`、`PANAI_TEST_FEM_CUDA=ON` 可启用真卡测试。`PANAI_COLMAP_TEST_IMAGES` 接受有重叠的真实照片目录，测试稀疏与稠密输出、文件重开及已知项目变换恢复。`PANAI_PLAYWRIGHT_MODULE` 与 `PANAI_CHROMIUM_EXECUTABLE` 启用实际浏览器 GLB 加载测试。工程现场应用分别验收控制点精度、分析工况、设备配置和执行成果。
