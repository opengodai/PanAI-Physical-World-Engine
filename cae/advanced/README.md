# 连续体与耦合求解

Linux 构建启用 `PANAI_BUILD_MFEM=ON` 后，`advanced-cae` 从 MFEM 4.10 网格或 Gmsh 体网格组装三维稀疏方程。支持协调的一阶四面体和六面体，以及按体属性划分的多种材料。坐标、力、应力、密度、温度和时间分别用 m、N、Pa、kg/m³、K 和 s。计算使用 CPU 双精度。

```sh
build/panai-physical-world-engine advanced-cae nonlinear cae/advanced/tension.case stretch-result
```

[拉伸算例](tension.case)复用了仓库的矩形杆网格。轴向伸长比为 1.25，原长 0.1 m，端部位移的解析值为 0.025 m。结果目录含同一网格的 `model.mesh`、MFEM `.gf` 场、分步 CSV 和 `result.json`。程序以新目录发布已收敛的作业，重复指定已有目录会失败。

## 工况文件

首行是 `PANAI_CAE 1 SI`。其余每行一条记录，支持 `#` 注释和双引号路径。文件路径相对工况文件解析。坐标轴用 `x`、`y`、`z`。材料编号和边界编号分别对应网格体属性和面属性。

| 公共记录 | 含义 |
|---|---|
| `mesh FILE`、`metres-per-mesh-unit S` | 模型及坐标转换因子。米制默认为 1，毫米制用 0.001。 |
| `material ID E NU RHO` | 每个体属性的杨氏模量、泊松比和密度。 |
| `displacement FACE AXIS VALUE` | 指定方向的位移，乘当前载荷因子。静力工况须约束每个独立实体的六个刚体自由度。 |
| `traction FACE TX TY TZ`、`body-force ID FX FY FZ` | 面力 Pa 和体力 N/m³，乘当前载荷因子。 |
| `nodal-load FILE` | 每行一个零基节点编号与三个力分量 N，乘当前载荷因子。`interface` 模式可导出节点编号及边界面。 |
| `step TIME FACTOR`、`substeps N` | 相邻时刻间线性插值。默认从 `0 0` 到 `1 1`。非单调因子可表达卸载和反向加载。 |
| `tolerance R`、`iterations N` | 默认相对容差 1e-8，非线性或交替迭代上限 120。 |
| `threads N` | OpenMP 稀疏矩阵向量乘线程数，默认 1。回执给出实际参与的最大线程组大小。 |
| `initial-state DIR` | 从先前发布的作业续算，读回原网格、材料配置与历史状态。静力、接触、断裂、热弹从上一次结束的载荷因子开始。 |

## 计算模型

| 模式 | 输入与方程 | 可检查的结果 |
|---|---|---|
| `nonlinear` | 默认可压缩 Neo-Hookean，总拉格朗日形式、一致材料切线、增量 Newton 和回溯。金属用 `plastic ID YIELD_PA H_PA` 选择小应变 J2 径向返回和线性各向同性硬化。未指定塑性的材料区保持弹性。 | 位移、单元平均六分量柯西应力、约束反力、积分点塑性历史、弹性能、耗散能、最小形变雅可比及自由自由度残差。 |
| `contact` | `plane SLAVE NX NY NZ OFFSET KN KT MU` 或 `pair SLAVE MASTER SEARCH_M KN KT MU`。法向为主面外法向或指定单位向量，平面的可行侧满足 n·x ≥ OFFSET。对从面高斯点投影到三角或双线性四边形主面。单侧法向罚约束和增量库仑黏滑使用 N/m³ 罚刚度。参考构形配对适用于小滑移。体材料可设 `bulk-law elastic`、`neo-hookean` 或 `j2`。 | 点间隙、接触压力、切向力密度、积分法向力及最大穿透量。接触双方共享同一插值及其转置。 |
| `structural-dynamics` | `integrator newmark` 使用一致质量平均加速度法。`integrator generalized-alpha` 配合 `spectral-radius R` 控制高频耗散。两者支持 `damping MASS_COEFF STIFFNESS_COEFF`。无阻尼固定约束的显式工况可用 `central-difference`，使用集中质量并检查保守稳定步长。 | 位移、速度、加速度、支座反力、动能、弹性能、外功及能量差。广义 α 检查其算法阶段的平衡。 |
| `fatigue` | 默认求比例载荷的线弹性场，`axis X` 选取有符号的轴向应力或应变（X 写作小写轴名）。也可用 `history FILE` 输入逐单元历程，CSV 列名是 `time_s,cell_0,cell_1,...`。`stress-life SIGMA_F B` 使用 Basquin，可选 `goodman ULTIMATE_PA`。`strain-life SIGMA_F B EPS_F C E` 反解 Coffin–Manson–Basquin。雨流计数保存半循环，按 Miner 法累积损伤。 | 每个范围的均值、幅值、计数和损伤贡献，逐单元寿命损伤场。续算从尚未闭合的转折点恢复。 |
| `fracture` | `toughness ID GC LENGTH` 指定临界断裂能 J/m² 和正则化长度 m。AT2 模型采用体积—偏量分裂。位移与损伤交替求解，损伤受上一步状态和 1 的双侧约束。可用 `crack-boundary FACE` 或 `initial-damage FILE` 给定预裂纹，`residual-stiffness ETA` 指定剩余刚度比例。 | 位移、节点裂纹相场、裂纹表面能、弹性能和投影 KKT 残差。 |
| `multiphysics` | 在一个矩阵内同时求解准静态小应变弹性与后向 Euler 热扩散。温升通过热应力反馈到位移，体积应变率通过参考温度反馈到热方程。`thermal ID K CV ALPHA` 分别为热导率 W/(m·K)、体积热容 J/(m³·K)、线膨胀系数 1/K。`reference-K T0` 给定初温，`temperature FACE T` 按载荷因子从 T0 插值；`heat-source ID Q` 和 `heat-flux FACE Q` 为体热源和入流热通量。 | 绝对温度场、位移场以及热量、膨胀功和边界供热平衡。 |

应力寿命方程使用应力幅 `σa = σf' (2Nf)^b`。应变寿命方程使用总应变幅 `εa = (σf'/E)(2Nf)^b + εf'(2Nf)^c`。输入外部历程时，每个单元一列，信号分别为 Pa 或无量纲应变。断裂分析宜以材料标定的长度尺度选网格，并检查加密收敛。

## 世界资产场量查询

从已完成的连续体作业读取 `model.mesh` 和相应的 MFEM 场。点文件每行填写一个探针 ID 和三个参考构形的米制坐标，支持用 `-` 从标准输入提供点。

```sh
printf 'midpoint 0.05 0.005 0.005\n' |
  build/panai-physical-world-engine advanced-cae field-probe stretch-result displacement - sample-result
```

工作台可在同一工作流中添加「世界资产场量查询」节点，配置如下。网格和选定世界版本须使用同一个本地米制原点、轴向和参考构形。平台从对象台账读取坐标，保存世界版本、坐标及上游网格和场文件的 SHA-256。

```json
{"id":"probes","solver":"field-probe","dependsOn":["stretch"],"fieldProbe":{"fromNode":"stretch","field":"displacement","meshOrigin":"plant-local","assetIds":["midpoint"]}}
```

`samples.csv` 返回单元号、各分量和每点状态。支持一阶四面体和六面体上的位移、速度、加速度、温度、裂纹相场，以及单元平均应力和疲劳损伤。网格外、定位未收敛和不连续场的共享单元边界均保留独立状态，数值留空。「结果对比」可下载查询 CSV。 [MFEM 原生逆映射](https://docs.mfem.org/4.8/classmfem_1_1InverseElementTransformation.html)

`field-samples.json` 提供带场名、单位、分量数和状态的结构化 `samples` 端口。溶氧平衡、水箱与池体联算和约束方案搜索可从该端口取同一水体资产的温度。

```json
{"node":"pond-temperature","port":"samples","adapter":"freshwater-temperature-to-saturation","parameters":{}}
```

在下游节点的 `resultFrom` 填入上述绑定，并从计算工况省略 `saturationOxygenMgL`。适配器校验温度单位、资产 ID、读数状态和结果摘要，按 0–40 °C、零盐度和 101.325 kPa 的条件计算饱和溶氧。上游最终温度作为下游工况的恒定边界条件。作业回执记录实际温度、计算结果和来源。 [USGS Benson–Krause 方程](https://water.usgs.gov/water-resources/memos/documents/WQ.2011.03.pdf)

## 铸造温度载荷与热应力

CPU 或 CUDA 铸造热作业会归档计算网格和最终结点温度。用 `thermal-load` 在完全凝固、完全充满的铸件上计算静态小应变热弹性。结构工况须使用相同的米制网格与编号，逐材料提供 `thermal-expansion ID ALPHA_PER_K`，显式输入无应力的 `reference-K T0` 和结构约束。求解器以铸造最终温度作为已知场，输出位移、反力、单元平均应力及 von Mises 场。

```sh
build/panai-physical-world-engine advanced-cae thermal-load structure.case stress-result casting-result
```

在工作台为铸造热节点和「铸件温度载荷与热应力」节点选择同一个 `casting`、`manufactured-part` 或 `part` 资产。下游填写结构工况和输出目录，再绑定以下结果。工作流记录网格、温度及凝固场文件的摘要。结构输出仍可作为「世界资产场量查询」的上游。

```json
{"node":"cooling","port":"temperature","adapter":"casting-temperature-to-structure","parameters":{}}
```

该模式描述给定温度和参考状态下的瞬时弹性平衡。产生塑性、蠕变或相变本征应变的冷却历史需由相应材料模型计算。

## 双向流固耦合


配置 `PANAI_OPENFOAM_BIN` 指向 OpenFOAM Foundation 13 的可执行目录后，统一入口为 `fluid-structure CASE.json NEW_DIR`。流体用不可压层流 OpenFOAM PIMPLE 和 ALE 移动网格，固体用 MFEM 小应变动力学。两侧在同一物理步反复交换压力、黏性牵引力和位移，以 Aitken 松弛迭代至位移及界面载荷均收敛。流体界面节点可与固体表面不匹配。

工况的 `schema` 为 `panai.fsi.si.v1`。指定米制 ASCII Gmsh 2.2 `fluidMesh`、米制 `solidMesh`、`materials`、`supports`、`solidBoundary`、`boundaries`、`fluidDensity`、`kinematicViscosity`、`dt` 和 `steps`。固体材料按体编号记录 `youngPa`、`poisson`、`density`，支承如 `[[2,"xyz"]]`。流体面组逐个设置 `coupled`、`wall`、`slip`、`velocity` 或 `pressure`，后两者分别带 `velocity` 向量或 `pressurePa`。当前支持一个耦合面组和至少一个压力参考边界。可调 `relativeTolerance`、`displacementToleranceM`、`forceToleranceN`、`mappingToleranceM`、`maxIterations` 和 `relaxation`。

`couplingMethod` 默认为 `aitken`。设为 `precice` 时，`PANAI_PRECICE_LIBRARY` 指向带 C 绑定的 preCICE 3.5 共享库绝对路径，其依赖须可被动态加载。PanAI 先用现有虚功一致映射把 OpenFOAM 面载荷转成固体节点力，preCICE 在相同的固体界面采样点交换节点力和位移，使用本机回环套接字和并行隐式耦合。每次迭代从上个接受步重建两个原生试算。窗口被接受后，PanAI 再核对位移、载荷残差和网格质量。配置与两个参与者日志随结果归档，回执记录 preCICE 版本和每步回滚次数。 [preCICE 3.5](https://github.com/precice/precice/releases/tag/v3.5.0)

`fluid/` 保存接受步的移动网格、速度、压力和壁面剪力，`solid/` 保存结构场，`coupling.json` 给出每步迭代、连续性残差、载荷差和界面虚功误差。`restart` 指向已完成结果目录时，`steps` 表示追加步数。重启会核对材料、工况、网格摘要及接受步场文件的 SHA-256。[可运行的流固工况与独立对照值](check_fsi.py)

preCICE 模式从接受的原生检查点和界面载荷启动新的耦合会话。开启 `PANAI_TEST_FSI_PRECICE=ON` 可将双窗口、续算和失败原子性检查加入 CTest。

## 分支浇道优化与工作流

启用 OCCT、Gmsh、MFEM 和 `PANAI_BUILD_CASTING_FILL` 后，运行 `casting-optimize SEARCH.json NEW_DIR`。`panai.casting.design-space.v1` 工况把 `junctionsMm`、与铸件相接的 `castingJunctions` 和 `segments` 定义为浇道图。每段包含 `from`、`to`、`kind`、`group`。`diametersMm` 给出各组可制造直径，`study` 指定原始铸造工单。选择 `minimize` 与 `upperBounds` 后，程序在 `maxCandidates` 预算内穷举组合，逐个生成 CAD、体网格、充型场和冷却场。指标包含浇道体积、未充满体积分数、液相分数以及启用筛查时的 Niyama 风险体积分数。只有所有候选实际完成且存在可行解时才发布最优设计。最优性针对输入给定的拓扑和离散直径集合。

工作台右侧选择求解器即可创建节点。同一操作可通过 REST 或浏览器 SDK 提交。以下为节点示例，输入文件放在项目目录下，已存在的 `artifacts` 可作为新结果目录的父目录。

```json
{"id":"stretch","solver":"nonlinear","args":["tension.case","artifacts/stretch"],"dependsOn":[]}
```

可选 `PANAI_TEST_PLATFORM_HTTP=ON` 启用真实回环 HTTP 回归。`ctest --test-dir build -R 'panai-advanced-|panai-casting-discrete-optimum' --output-on-failure` 执行该构建具备的数值与产品验证。
