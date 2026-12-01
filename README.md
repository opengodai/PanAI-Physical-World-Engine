# PanAI Physical World Engine

**面向工程与物理 AI 的世界引擎。** 建立版本化世界，将原生求解器连接成工作流，按时间推进状态，比较不同工况下的决策。每次运行保留资产、输入、求解器版本与结果来源。

[浏览器 SDK v0.4.0-rc.1](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.4.0-rc.1) · [稳定版 v0.3.0](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.3.0) · [构建引擎](#构建和入口) · [调用示例](#调用示例)

## 世界能力展示

三组 PanAI 工作流的模拟结果。

<table>
  <tr>
    <td width="33%" valign="top">
      <a href="#用原生求解器推进世界"><img src="docs/images/panai-world-advance.png" alt="Drake 重放已归档的 40 ms，并应用速度动作推进至 90 ms"></a><br>
      <strong>推进世界状态</strong><br>
      Drake 重放已归档的刚体轨迹，核对一致后应用新动作。
    </td>
    <td width="33%" valign="top">
      <a href="physical-ai/coupled-process-example.json"><img src="docs/images/panai-coupled-world.png" alt="FMI 与 PyBaMM 联算的水箱液位，110.54 秒发生欠压"></a><br>
      <strong>多物理联合仿真</strong><br>
      FMI 水箱与 PyBaMM 电池从联合检查点续算，定位欠压事件。
    </td>
    <td width="33%" valign="top">
      <a href="#热泵耗电与电池供电"><img src="docs/images/panai-energy-decision.png" alt="EnergyPlus 两个设计日下四种供热策略的耗电与缺口比较"></a><br>
      <strong>用物理结果做决策</strong><br>
      在两个 EnergyPlus 设计日中比较四种供热策略，并按约束选优。
    </td>
  </tr>
</table>

## 下载与安装

| 交付 | 版本与入口 |
|---|---|
| 浏览器 SDK | [v0.4.0-rc.1 预发行](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.4.0-rc.1) · [安装包](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/download/v0.4.0-rc.1/panai-physical-world-engine-sdk-0.4.0-rc.1.tgz) · [SHA-256](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/download/v0.4.0-rc.1/panai-physical-world-engine-sdk-0.4.0-rc.1.tgz.sha256) |
| 引擎、工作台与 C++ SDK | [v0.3.0 稳定版](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.3.0) · [全平台包说明](#全平台发布包) |

```sh
sha256sum -c panai-physical-world-engine-sdk-0.4.0-rc.1.tgz.sha256
npm install ./panai-physical-world-engine-sdk-0.4.0-rc.1.tgz
```

RC 的世界工作流 API 对应标签中的服务源码。浏览器端通过 `PanAIPlatformClient` 提交作业和读回结果。 [SDK 用法](sdk/browser)

## 引擎架构

| 层 | 代码与职责 |
|---|---|
| 原生计算 | C++17 提供核心与 CLI，CUDA 加速已接入的计算路径。CAD 保留精确 BRep，BIM 保留 IFC 实体和关系，OpenUSD 处理场景引用、装配与坐标变换。 [C++ 接口](include/panai) · [原生示例](examples/cpp-sdk) |
| 世界与工作流 | Python 管理世界版本、资产查询、原生求解器适配、调度和结果归档。 [工作流服务](platform) · [后端清单](physical-ai/backends.json) |
| 应用接入 | TypeScript SDK 提供浏览器端接口，工作台查看运行及产物。 [浏览器 SDK](sdk/browser) |

## 构建和入口

需要 CMake 3.24 及以上和 C++17 编译器。基础构建提供 C++ 目标 `PanAI::PhysicalWorldEngine` 和 CLI。下表中的选项按宿主已安装的 SDK 启用。CMake 从 `CMAKE_PREFIX_PATH` 或各包的 `*_DIR` 查找依赖。

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel
ctest --test-dir build --output-on-failure
build/panai-physical-world-engine capabilities
build/panai-physical-world-engine commands
```

Linux 下，`commands` 列出该配置实际生成并可执行的工具。`panai-physical-world-engine COMMAND ...` 从安装目录或构建树启动对应工具，传递参数和退出码。GPU 序号以进程可见设备为准。`cmake --install build --component EngineRuntime --prefix /path/to/prefix` 安装 CLI、启用的执行程序和查看器。目标机器需要相应的上游运行库和插件。

`cmake --install build --component EngineSDK --prefix /path/to/prefix` 安装 C++ 静态库、头文件和 CMake 包。应用通过 `find_package(PanAIPhysicalWorldEngine CONFIG REQUIRED)` 导入并链接 `PanAI::PhysicalWorldEngine`。如果该库启用了 Manifold 或 CUDA，应用的 CMake 环境须能找到对应开发包。按需指定 `COMPONENTS ExactCAD IfcDocument UsdAssembly UsdBrep`，即可链接同名的 `PanAI::` 目标。相应上游开发包也须可发现。[独立 C++ 调用示例](examples/cpp-sdk)

### 自动提交完整场景

本地工作台提供 `POST /api/v1/scenarios`。请求体可直接使用仓库中的 `{world, workflow}` 场景，例如[船舶到港与潮浪准入](physical-ai/marine-coastal-berth-example.json)或[菌房与屋面光伏](physical-ai/mushroom-room-solar-grid-example.json)。提交时指定 `Idempotency-Key`。服务为这次运行创建独立项目，先检查世界和工作流，再发布世界版本并排队执行。响应给出 `projectId`、`worldRevision` 和作业 `id`。

AI 客户端应为每次预期运行保存一个请求键。连接中断后用原键重新提交相同场景，即可取回已有作业；同一键对应不同内容时服务返回 HTTP 409。运行记录已进入终态时，重复提交仍返回原结果。服务在运行中重启时，现有恢复机制将中断作业标为失败，原作业记录可供后续诊断。

```ts
const job = await client.submitScenario(scenario, runKey)
const result = await client.waitForJob(job.id, { timeoutMs: 3_600_000 })
```

客户端可以按作业 ID 随时重新读取状态。等待超时或取消等待只结束当前观察，取消作业使用现有的 `cancel` 接口。

### 用原生求解器推进世界

`client.advanceWorld({ source, worldRevision, steps, actions }, key)` 固定已有运行的世界版本与原生模型，追加用户给出的动作。步长沿用源工况。结果通过 `client.worldAdvanceResult(job.id)` 读取新状态、归档和可继续推进的 `nextSource`。同一请求键可恢复原作业。REST 路径为 `POST /api/v1/world-advances` 和 `GET /api/v1/jobs/{jobId}/world-advance`。

- `coupled-world` 读取已完成检查点或故障恢复点。动作是 `{ kind: "forcing", forcing: {...} }`，提供新窗口的各水箱边界条件。回执保留原生事件、守恒残差和下一份联合检查点。
- Newton、Genesis World 和 Drake 读取已完成的本地米制场景，刚体 ID 须属于同一世界。动作是 `{ kind: "rigid-velocity", commands: [{ step: 0, body: "box-a", setVelocityMps: [1, 0, 0] }] }`。步号从本次推进的零步开始。原生求解器使用同一版本与设备重放此前轨迹，整段前缀逐字节回读一致后才接受新状态。累计上限仍为 600 步。 Drake 使用 `PANAI_DRAKE_PYTHON` 指向包含 `pydrake` 的 Python。 [官方发行](https://github.com/RobotLocomotion/drake/releases/tag/v1.59.0)

### 查询资产在仿真第 5 分钟的状态

将[合成水箱工况](physical-ai/tank-loop-example.json)作为 `--tank-json` 的输入提交到 `tank-loop` 节点，并在项目世界中将该节点绑定到 `tank-a`。作业完成后，查询运行锁定的世界版本和仿真第 300 秒的水位。

```ts
const waterLevel = await client.assetState(job.id, 'tank-a', {
  worldRevision: job.worldRevision!,
  quantity: 'water-level',
  timeSeconds: 300,
})
```

REST 入口为 `GET /api/v1/jobs/{jobId}/assets/{assetId}/state`，查询参数与 SDK 相同。命中原生时序采样点时返回水位、单位 `m`、采样秒数和来源文件的 SHA-256。覆盖内无采样点时返回 `missing`，超出覆盖时返回 `out-of-range`。多节点为同一资产提供同一种物理量时，可用 `nodeId` 指定来源。

[建筑热区设计日工况](physical-ai/building-thermal-example.json)使用同一入口。查询指定 IFC 空间和设计日，返回覆盖请求时刻的整小时供暖量或制冷量。此处 `heating-energy` 查询冬季设计日的第 300 秒。

```ts
const heating = await client.assetState(buildingJob.id, 'building-a', {
  worldRevision: buildingJob.worldRevision!,
  quantity: 'heating-energy',
  spaceGlobalId: '0000000000000000000001',
  designDay: 'winter',
  timeSeconds: 300,
})
```

响应为 `interval`，返回 `[0, 3600)` 秒的原生小时用热量，单位 `J`，统计方式为 `sum`。查询制冷量使用 `cooling-energy`。全年工况省略 `designDay`，从该年当地标准时间 1 月 1 日零时起算，响应同时给出当地时段边界和 UTC 偏移。

`client.assetStateCatalog(job.id, job.worldRevision!)` 列出该运行可查询的资产、物理量、单位、时间类型和时序覆盖。建筑的目录按 IFC 空间及设计日列出查询选择器。REST 路径为 `GET /api/v1/jobs/{jobId}/state-catalog?worldRevision=…`。

```ts
const firstFiveMinutes = await client.assetStateSeries(job.id, 'tank-a', {
  worldRevision: job.worldRevision!,
  quantity: 'water-level',
  startTimeSeconds: 0,
  endTimeSeconds: 300,
})
```

时间窗的 REST 路径为 `GET /api/v1/jobs/{jobId}/assets/{assetId}/state/series`。时间窗左闭右开，返回窗内的原生采样点或与窗口相交的完整原生统计区间。上例的第 300 秒采样仍可通过单点接口读取。每页默认 100 条、最多 1000 条，使用 `nextStartTimeSeconds` 作为下一页起点，并保留原查询的结束时间。

求解器能力返回已声明的状态数据源、输出物理端口和适配器输入契约。已登记的绑定在提交时核对物理量、单位、时间语义、时钟基准及参考系。使用 `client.validateWorkflow(projectId, nodes, { worldRevision })` 可检查指定项目的工作流并获得验证结果，验证过程不排队执行作业。当前端口契约覆盖日供水到灌溉、潮位到近岸波浪两条既有链路。

世界版本可声明 `relationships` 和 `modelBindings`。关系以资产 ID 连接，设备连接可同时声明两端端口。模型绑定用模型 ID、原生实体 ID 和源文件 SHA-256 固定对象身份。建筑可声明 `ifc-space` 绑定，提交时检查热区是否属于已绑定 IFC，运行时再核对读取到的源文件摘要，作业回执保留绑定。

状态查询还可读取离散事件。水箱的 `pump-switch` 返回启停布尔值和事件时刻；有效窗内没有启停时返回空序列，覆盖仍以运行起止时间为准。工作台保存有限数量的进程内时间索引，复用已解析的归档，读取时仍核对源文件摘要。

世界场量探针也进入运行状态目录。穆乔科软体探针通过单点和时间窗接口提供三分量 `displacement` 与 `deformed-position`，保留探针参考坐标、仿真时刻和源网格及场文件摘要。MFEM 静态场使用 `client.assetField(jobId, assetId, { worldRevision, quantity, nodeId })` 读取已归档探针值。结果保留原生定位状态，网格外或求值失败时数值为空。静态场查询无需指定仿真时刻。

`client.compareAssetState(query)` 在同一世界版本、资产、物理量和时间选择下比较两次运行。可选 `limits.minimum` 和 `limits.maximum` 按查询单位判定各方案是否满足范围。比较结果返回候选减基线、输入变化字段、各自求解器版本和输入及输出摘要。不同统计区间或单位的结果会标记为不可比较。REST 路径为 `POST /api/v1/state-comparisons`。

## 全平台发布包

全量构建安装 `EngineRuntime` 和 `EngineSDK` 后，分别把当前提交 SHA 写入安装根下的 `share/panai/SOURCE-COMMIT`。从同一提交构建浏览器 SDK，并在包内 `package.json` 记录 `gitHead`。用 `scripts/package-platform.py REPO RUNTIME CPP_SDK BROWSER_TGZ OUTPUT --label VERSION` 生成全平台 Linux x86_64 程序包、两个 SDK、源码和校验清单。可用 `--casting-runtime` 携带独立铸造运行包。打包器要求全量 CLI、CUDA 铸造插件和 XR 查看器均已安装。

正式版标签采用 `vX.Y.Z` 或 `X.Y.Z`。打包器核对 CMake 工程版本、安装后的 C++ 头文件和 CMake 包版本，以及浏览器 SDK 版本。

离线候选可用 `--runtime-overlay DIR --sdk-overlay DIR --browser-build-dependencies DIR --dependency-manifest FILE` 加入已核准再分发的组件。清单的 `components` 记录组件版本、来源与许可证，`hostRequirements` 记录宿主侧要求。打包器拒绝覆盖安装文件或归档指向归档外的链接，并在运行时与 C++ SDK 安装根生成 `FILES.sha256`。

在禁网环境中，将候选解包到新的路径，运行 `python3 scripts/check-offline-platform.py RUNTIME SOURCE --require-offline`。脚本为样例使用空白用户目录，输出 JSON 记录。CUDA 设备执行、COLMAP 完整重建和 XR 浏览器显示需要独立验收。

`panai simulate` 从离线包的 `tools/ovphysx`、`tools/ovstage` 和 `tools/physx-schemas` 装载 NVIDIA 运行组件。各目录也可使用 `PANAI_OVPHYSX_ROOT`、`PANAI_OVSTAGE_ROOT` 和 `PHYSX_USD_SCHEMAS_ROOT` 指定。对于须由使用方取得的组件，可预先解包到这些位置，运行时可保持断网。

解包后的 `./panai` 启动器可通过 `PANAI_PLATFORM_ENV` 加载部署环境的依赖路径。该包使用部署方安装的上游工具和共享库，清单列出依赖组。IFC 预览可用 `PANAI_IFCCONVERT` 指定宿主机上的 IfcConvert 路径。

## 十个上游组件

| 上游 | 构建选项 | 引擎入口与已实现范围 |
|---|---|---|
| [IfcOpenShell](https://github.com/IfcOpenShell/IfcOpenShell) | `PANAI_BUILD_IFC_DOCUMENT=ON`，IfcOpenShell 0.9.0 C++ SDK。预览指定 `PANAI_IFCCONVERT_EXECUTABLE` | `ifc` 原生创建 IFC4 矩形截面扫掠柱及项目空间结构，按 GlobalId 读取、批量设置或清除名称和描述，保存后重新解析。`ifc-preview` 经上游 IfcConvert 输出 GLB。 |
| [Open CASCADE](https://github.com/Open-Cascade-SAS/OCCT/tree/V8_0_1) | `PANAI_BUILD_OCCT=ON`，OCCT 8.0.1 | `cad` 生成块体、圆柱、球体，读取 BREP、STEP、IGES，执行精确并、交、差，导出前核对拓扑、实体数和体积。BRep 接口以毫米为长度约定。 |
| [CGAL](https://github.com/CGAL/cgal/tree/v6.2.1) | `PANAI_BUILD_CGAL=ON`，CGAL 6.2.1、Boost | `mesh` 三角化、连通分量、闭合性、自交、面积和可定义的体积。`fit-plane` 将选定扫描平面片按最大偏差拟合成凸边界的 OCCT 平面，写出 STEP 等精确文件。 |
| [OpenUSD](https://github.com/PixarAnimationStudios/OpenUSD/tree/v26.08) | `ARCHGPT_BUILD_OPENUSD=ON`，OpenUSD 26.08 | `usd-preview` 自包含网格转 GLB。`usd-assemble` 通过相对引用装配有默认 Prim 的资产，转换单位与向上轴，在新进程中重开核对坐标。 |
| [USD-BREP](https://github.com/NVIDIA-Omniverse/usd-brep/tree/9701dd0cf4b8f4fe379290b3032e9407deb220df) | `ARCHGPT_USD_BREP_SOURCE` 指向上游源码，同时启用 OCCT | `usd-brep` 在精确 CAD 和 BrepArray 之间转换，处理 USD 单位、轴向、Prim 的世界变换，必要时用 OCCT 修复参数曲线。同拓扑、面积、体积、解析曲面和边界核验通过后发布导出文件。运行时提供匹配的 `OMNISOLID_PLUGIN_PATH`。 |
| [Open3D](https://github.com/isl-org/Open3D/releases/tag/v0.20.0) | `ARCHGPT_BUILD_OPEN3D=ON`，Open3D 0.20.0 CPU 或 CUDA C++ SDK | `point-preview` 点云预览。`register` 支持粗对齐点云的 ICP，以及使用 `--global` 对有重叠的同尺度点云估计初始位姿。ICP 优先用 CUDA，可显式选卡或使用 CPU。融合 PLY／NPZ 重新读取核验。 |
| [OpenVDB／NanoVDB](https://github.com/AcademySoftwareFoundation/openvdb/tree/f28614d90ce02736865e5db1da10b931f78e67a3) | `NANOVDB_INCLUDE_DIR` 指向上游 nanovdb 目录，设置目标 `CMAKE_CUDA_ARCHITECTURES` | `sample-nvdb` 指定设备查询浮点体素。`sample-nvdb-batch` 按连续区间在多卡上并发采样，按输入顺序返回值以及各卡样本数。可用 `CMAKE_CUDA_RUNTIME_LIBRARY=Static` 生成独立验证程序。 |
| [NVIDIA PhysX](https://github.com/NVIDIA-Omniverse/PhysX) | `PANAI_BUILD_PHYSX=ON`，OVPhysX 0.8.0、配套 OVStage 0.4.0 与 CUDA。设置 `PANAI_PHYSX_SAMPLE_HEADERS`、`PHYSX_USD_SCHEMAS_ROOT` | `simulate` 以 60 Hz 运行本地 USD 物理场景，从用户指定的 CUDA 设备读回刚体或连杆位置。可选择具体单自由度关节，校验限位和目标回读，输出逐步位置与速度。 |
| [COLMAP](https://github.com/colmap/colmap/releases/tag/4.2.1) | `PANAI_BUILD_COLMAP=ON`，Linux 下提供能导入官方 `pycolmap-cuda12==4.2.1` 的 Python 环境和 CUDA 12 运行库 | `reconstruct` 通过 Python 绑定执行上游 C++ 的 CUDA SIFT、匹配、增量 SfM、PatchMatch 及稠密融合。保留稀疏模型、相机、数据库、稠密点云及误差报告。`reconstruct align` 用有名照片的米制相机中心拟合三维相似变换，单独报告控制和检核残差。 |
| [Manifold](https://github.com/elalish/manifold/tree/v3.5.5) | `MANIFOLD_SOURCE_DIR` 指定 Manifold 3.5.5 源码 | C++ `Engine::meshBoolean` 支持闭合三角网格并、交、差，返回体积与亏格。`mesh-boolean` 命令兼容 BIM 原生 worker 的标准输入输出协议。BIM 同源浏览器 SDK 通过现有 HTTP API 调用它。 |

启用 `PANAI_BUILD_OPENVDB=ON` 并提供 OpenVDB 14 的 `OpenVDB_DIR` 和配套 NanoVDB 头文件，可用 `vdb` 创建球形有符号距离场、检查命名浮点网格，在 `.vdb` 与 `.nvdb` 之间转换。转换核对活动体素数量、状态、标量值、背景值及仿射坐标映射。原始 VDB 继续保有自定义元数据。

第三方 SDK、二进制与商业模型原件由部署方按上游许可提供。源码仓库保留适配实现及小型自有回归样本。

## 设计、工程和现场数据

| 工作流 | 接入与使用范围 |
|---|---|
| 正向设计和逆向建模 | `cad`、`ifc` 生成精确实体和原生扫掠构件。`fit-plane` 输入以毫米表达的单个平面片，输出误差和边界顶点数，超差样本不生成面。 |
| 结构计算 | `PANAI_BUILD_MFEM=ON` 接入 [MFEM 4.10](https://github.com/mfem/mfem/tree/v4.10)。`elasticity` 处理三维六面体网格、小变形线弹性、均质各向同性材料、指定边界固定和面力，保存并重读位移场，输出残差及应变能。后端可选 CPU 或 CUDA。 |
| 加工 | `PANAI_BUILD_CAM=ON` 与 OCCT 接入 [OpenCAMLib](https://github.com/aewallin/opencamlib/tree/2023.01.11)。`drop-cutter` 生成分段刀位，`mill-motion` 生成三轴时序，`mill-clearance` 检查刀具与夹具干涉。Linux 上的 `mill-stock` 重放材料去除，`mill-inspect` 对照设计实体检查仿真毛坯。 |
| VCS 虚拟铸造 | OCCT 按目标充型时间和铸件模数布置端浇口与顶部冒口。Gmsh 保留砂芯接触面。OpenFOAM 向 MFEM 传递充型终态，MFEM 计算凝固和经标定的孔隙体积估计。`casting-feedback` 将实测孔隙率绑定到工单与批次，并生成待复核的改版工单。当前自动布置适用于端浇口和顶部冒口可直接接触的几何。 |
| PDM／PLM 和项目档案 | `PANAI_BUILD_PROJECT_STORE=ON` 启用 `project`。SQLite 事务管理零件修订、BOM 和版本基线。PDM 支持历史版本、按具体修订反查直接或上层装配引用、主动校验原件 SHA-256。当前为本地目录型项目库。 |
| IC 功能验证 | Linux 默认启用 `PANAI_BUILD_HDL`，`hdl` 接入 [Synopsys VCS](https://www.synopsys.com/zh-cn/verification/simulation/vcs.html) 和 [Verilator](https://github.com/verilator/verilator)。使用本机指定的编译器编译 Verilog／SystemVerilog，运行生成的仿真程序，分别记录构建、仿真日志和退出码。Synopsys 后端需要已配置许可证的工具环境。 |
| Git 版本控制 | Linux 默认启用 `PANAI_BUILD_VCS`，`vcs` 命令复用 Git 2.28 及以上版本。支持初始化、状态、暂存与取消暂存、差异、提交历史和本地分支。支持普通与关联工作树，保留 Git 原生提交身份。 |
| EDA | `PANAI_BUILD_EDA=ON` 通过 [KiCad 9](https://gitlab.com/kicad/code/kicad) 原生 CLI 执行原理图 ERC、PCB DRC、BOM 与 XML 网表导出，并输出供机械 CAD 使用的板体 STEP。需要 `kicad-cli`，可在 CMake 中指定绝对路径 `PANAI_KICAD_CLI`。规则违规时仍可读取 JSON 报告，进程退出码为 `5`。复杂原理图应保留原目录中的项目和子图文件。[KiCad CLI 文档](https://docs.kicad.org/9.0/en/cli/cli.html) |
| AR／MR／VR | `PANAI_BUILD_XR=ON`、`PANAI_THREE_ROOT` 指向 BIM 同版 [Three.js 0.186.1](https://github.com/mrdoob/three.js)。`build/xr/viewer/` 可通过 HTTPS 或本机回环服务打开自包含 GLB。支持桌面旋转、VR 会话和 AR 表面命中放置。沉浸显示及空间定位取决于设备支持的 WebXR 模式。 |
| 机器人及物理 AI | `simulate --joint` 按精确 Prim 路径驱动仿真关节。轨迹记录每步的时间、命令、观测位置和速度，角轴为度，线性轴为场景长度单位。实机控制器、传感器标定、多关节规划和训练部署另行接入。 |
| 浏览器 SDK | `sdk/browser` 提供零运行时依赖的 TypeScript／JavaScript 客户端。BIM 登录会话下可查引擎能力、执行网格布尔并回读结果。`measuredCastingPorosity` 可直接计算经检验的孔隙体积分数。用 `npm ci && npm run build && npm test && npm pack` 生成安装包。 |
| 项目工作台 | `PANAI_BUILD_PLATFORM=ON`（默认）安装统一项目、DAG 工作流和异步作业服务。`serve --data DIR` 启动项目浏览器、模型树、参数面板、任务队列、结果对比、时间轴和工作流编辑器。REST `/api/v1` 覆盖全部已配置命令，`/ws` 推送进度、取消和重试状态。 |

Linux 启用 MFEM 4.10 后，`advanced-cae` 提供有限变形、J2 塑性、单侧接触与摩擦、结构动力、疲劳、相场断裂和双向热弹耦合。指定 OpenFOAM Foundation 13 的 `PANAI_OPENFOAM_BIN` 可启用 `fluid-structure` 双向移动网格流固联算。完整铸造构建另有 `casting-optimize`，逐个评估分支浇道候选。工作台和 SDK 可按求解器名称提交作业。[工况格式、单位和运行示例](cae/advanced/README.md) · [数值验收记录](verification/advanced-cae.md)

### 物理 AI 后端

Linux 默认构建 `physical-ai` 入口。工作台根据启动进程的运行环境探测可用后端。可在同一项目中提交仿真、训练或推理参考任务，并通过项目产物浏览器读取轨迹、检查点或生成图像。SHA-256 和运行指标随 `result.json` 保存。

| 后端 | 运行环境变量 | 原生参考任务 |
|---|---|---|
| Isaac Sim | `PANAI_ISAAC_SIM_PYTHON` | 用 Isaac Sim 启动 PhysX，运行立方体自由落体 |
| Isaac Lab | `PANAI_ISAAC_LAB_PYTHON` | 用 Newton MuJoCo Warp 执行 Cartpole 的一轮强化学习 |
| Newton | `PANAI_NEWTON_PYTHON` | 用 XPBD 执行立方体自由落体 |
| Genesis World | `PANAI_GENESIS_WORLD_PYTHON` | 用 Genesis 的刚体求解器执行立方体自由落体 |
| Project Chrono 10 | `PANAI_CHRONO_PYTHON` | 用官方 PyChrono 的 NSC 接触求解器执行刚体场景 |
| MuJoCo Playground | `PANAI_MUJOCO_PLAYGROUND_PYTHON` | 运行 SO101PickCube 一轮 PPO 并保存检查点 |
| NVIDIA Cosmos | `PANAI_COSMOS_PYTHON` | 用本地 Cosmos 3 Diffusers 权重生成一帧工作台图像 |
| SUMO 道路交通 | `PANAI_SUMO_PYTHON` | 生成原生路网与车辆路线，运行微观交通仿真 |
| JSBSim 民用飞机 | `PANAI_FLIGHT_DYNAMICS_PYTHON` | 从配平状态推进固定翼六自由度动力学和风响应 |
| SGP4 民用卫星 | `PANAI_SATELLITE_ORBIT_PYTHON` | 传播轨道元素，计算地面轨迹与地面站几何可见窗口 |
| IFC 建筑热区 | `PANAI_BUILDING_THERMAL_PYTHON` | IFC 围护边界生成 EnergyPlus 热区和设计日热负荷 |
| AquaCrop 作物与灌溉 | `PANAI_AQUACROP_PYTHON` | 根据逐日天气、土壤、播种与灌溉计算作物生长和水量 |
| 水体溶氧 | 当前 Python | 计算恒容充分混合水体的换水、复氧与耗氧 |
| 生产与救援流程 | `PANAI_OPERATIONS_PYTHON` | 计算工单、资源占用、非抢占式优先级、等待与完成时间 |
| 畜禽与鱼类批次 | 当前 Python | 根据指定转入、转出、日增重和给饲量计算批次数量与质量收支 |
| 泵与水箱闭环 | 当前 Python | 计算阈值启停、储水、供水缺额、溢流和累计电耗 |

环境变量取各环境 Python 的绝对路径。省略时使用当前解释器。CLI 和工作台共用后端清单中的可用设备和默认设备。Isaac Sim 的使用方需先接受 Omniverse EULA，再配置 `OMNI_KIT_ACCEPT_EULA`。Cosmos 还需设置 `PANAI_COSMOS_CHECKPOINT` 为本地 Diffusers 模型目录，并准备官方安全检查器及其授权缓存。参考训练的单次迭代用于检验任务、求解器和检查点的联通。

Cosmos 3 可在同一世界版本中接收 Newton、Genesis、Drake 或 Chrono 的末态。下游节点使用 `--cosmos-json` 和 `{"schemaVersion":1,"prompt":"以参考画面为起点生成短视频","numFrames":9}`，并通过 `resultFrom: { "node": "rigid", "port": "finalWorldState", "adapter": "world-state-to-cosmos3", "parameters": {} }` 绑定。PanAI 从原生末态的尺寸和姿态生成 `condition.png`，作为 Cosmos 3 图生视频首帧条件。作业归档条件帧、生成视频及原生末态来源摘要。物理状态查询仍读取原生求解作业。 [Diffusers Cosmos 3](https://huggingface.co/docs/diffusers/main/api/pipelines/cosmos3)

Chrono 使用官方 `pychrono` 10.0 Conda 包。将 `PANAI_CHRONO_PYTHON` 指向该环境的解释器，通过 `--scene-json` 提交现有刚体场景，可使用同一资产查询、续算接口和末态端口。任务从 Conda 包记录读取运行时版本。 [Project Chrono 发行包](https://anaconda.org/projectchrono/pychrono)

| 上游候选 | 已核实的整合路径 |
|---|---|
| preCICE 3.5 | 将时间窗、场量映射和迭代检查点接入现有 OpenFOAM／MFEM 流固链。现用 OpenFOAM Foundation 13 需要单独适配。 [发行资产](https://github.com/precice/precice/releases/expanded_assets/v3.5.0) · [适配器兼容说明](https://precice.org/adapter-openfoam-support) |

### SOFA 四面体弹性场

将 `PANAI_SOFA_ELASTICITY_PYTHON` 指向可导入 SofaPython3 与 NumPy 的 Python 3.12 环境。以 [弹性试件](physical-ai/sofa-elasticity-example.json) 为输入提交 `sofa-elasticity --sofa-elasticity-json`。工作流将节点绑定到同名弹性试件资产，归档 SOFA 的时钟、网格和节点位移。后续 `field-probe` 节点可在同一世界坐标系按 `displacement` 查询，支持 `assetState()` 和 `assetStateSeries()`。 [SOFA 官方发行](https://github.com/sofa-framework/sofa/releases/tag/v26.06.00)

```sh
./panai-physical-world-engine physical-ai capabilities
./panai-physical-world-engine physical-ai newton --device cuda:0
./panai-physical-world-engine serve --data /path/to/workbench-data
python3 physical-ai/check.py ./panai-physical-world-engine --backend newton --device cuda:0
```

Newton 和 Genesis World 也可运行自定义刚体场景。工作台节点的「世界场景 JSON」接受 [示例场景](physical-ai/world-example.json)。CLI 使用同一输入格式。

```sh
./panai-physical-world-engine physical-ai newton --scene-json "$(cat physical-ai/world-example.json)"
```

场景使用米、秒、千克，Z 轴朝上。v1 支持最多 16 个动态盒体、可选平面地面、竖直重力、最多 600 个固定步和按步设置世界坐标线速度。动作在对应步积分前执行。输出保留输入 `scene.json`、初始状态及每步积分后的 `world-state.jsonl`，包含按 ID 标记的位置、XYZW 四元数、线速度和角速度。工作台将两份文件随结果回执归档。各后端的接触与摩擦模型会产生不同轨迹。

[跨行业 GitHub 上游、接入方式及首个算例](docs/physical-ai-upstreams.md)

**FMI 系统仿真。** `fmi` 调用 FMPy 运行 FMI 2.0 Co-Simulation 模型及联算网络。将 `PANAI_FMI_PYTHON` 指向装有 FMPy 的 Python，并将 `PANAI_FMI_REGISTRY` 指向工作台数据目录之外的管理员模型清单。清单以模型 ID 为键，记录相对于清单的 `file` 和该 FMU 的 `sha256`。工作台只接受已登记的模型 ID。

```json
{"modelId":"motor","stepSeconds":0.01,"steps":100,"startValues":{"inertia":0.05},"outputs":["speed"]}
```

在工作台选择「FMI 系统仿真」并填入作业 JSON。CLI 对应 `physical-ai fmi --fmu-json '<作业 JSON>'`。可选 `inputs` 接收覆盖整个区间的 `[{"timeSeconds":0,"values":{"voltage":0}}, ...]`，各采样点使用同一组 Real 输入信号。结果包含 `signals.csv`、输出单位、FMU 摘要及作业快照。 [FMPy 上游](https://github.com/CATIA-Systems/FMPy)

FMI 网络可用 `communicationTimesSeconds` 明确指定通信边界，例如 `[0, 0.25, 0.5, 1.0]`，或沿用 `stepSeconds` 和 `steps`。变步长运行要求所有 FMU 声明支持该能力。引擎在每个边界先读取全网输出，再统一设置输入和推进，轨迹保留实际通信时间。推进失败时报告对应实例及时间窗。

同一入口也接收多模型作业。连接和观察量均用 `[实例名, 变量名]` 指定。

```json
{
  "models": {
    "drive": {"modelId": "motor", "startValues": {"inertia": 0.05}},
    "load": {"modelId": "mechanical-load"}
  },
  "connections": [{"from": ["drive", "speed"], "to": ["load", "speed"]}],
  "stepSeconds": 0.01,
  "steps": 100,
  "outputs": [["drive", "speed"], ["load", "torque"]]
}
```

联算最多加载 8 个已登记的 FMU。每个 Real 输入有一个驱动源，两侧已声明的单位名须一致。反馈连接可给出 `initialValue` 作为初始化边界条件，去掉带初值的连接后，剩余初始化依赖必须可排序。默认按指定通信时间表显式推进。

`coupling: { "mode": "implicit", "absoluteTolerance": 1e-7, "relativeTolerance": 1e-6, "maxIterations": 20, "relaxation": 0.5 }` 启用隐式窗口迭代。所有参与模型须能保存和恢复状态。每次试算都从同一窗口起始状态推进，收敛后提交该窗口。容差按各变量原生单位比较，`coupling-iterations.csv` 记录归一化残差和迭代次数。

可在 `balances` 中按名称声明守恒账，字段为 `unit`、`terms`、`absoluteTolerance`、`relativeTolerance`。每项 `terms` 指定 `signal: [实例名, 变量名]` 和 `sign: 1` 或 `-1`，信号应是同单位的累计量或储量。引擎检查窗口首尾差的有符号和，将结果写入 `conservation.csv`。不收敛或守恒超限时恢复该窗口起始状态并结束作业。

设置 `writeCheckpoint: true` 可在已完成的 FMI 网络窗口末端归档联合检查点，要求所有模型都支持状态序列化。工作流的下一段可用 `resultFrom: { "node": "first", "port": "networkCheckpoint", "adapter": "fmi-network-resume", "parameters": {} }` 续算。续算核对 FMU 文件摘要、实例、连接和耦合配置，输出时钟从归档时刻连续推进。每段通信时间表和外部输入都按该段起点填写。联合检查点使用当前同一运行环境，传递上限为 32 KiB。

在工作台为每个模型实例填入 `assetId`，即可将网络绑定到当前项目的世界版本。作业回执记录模型、资产、单位和连接初值，`signals.csv` 保存输出，`connections.csv` 保存每个时步实际传递的信号。

[参考网络](physical-ai/fmi-network-example.json)复用 [Modelica Reference-FMUs v0.0.42](https://github.com/modelica/Reference-FMUs/releases/tag/v0.0.42) 的 `2.0/BouncingBall.fmu` 和 `2.0/Feedthrough.fmu`，登记为 `reference-bouncing-ball` 和 `reference-feedthrough`。在世界版本中添加 `ball-a`、`sensor-a` 和 `controller-a`。通过公开参考模型观察落球、单步传播和反馈，算例中传感器与控制器使用直通信号模型。

**跨求解器联算。** `fmi-tank` 将登记的 FMI 控制器和原生水箱接入同一事务式通信时钟。每窗先读取各参与者的端口值，再用这组起点值同步推进。泵许可来自控制器在窗口起点的输出，水箱内部液位开关继续计算泵请求。控制器支持原生布尔输出，也可通过明确的带单位阈值将实数输出转换为许可。任一参与者失败、时钟不同步或水量不闭合时，恢复该窗口的起始状态。逐窗交换与收支记录在 `coupled-exchange.jsonl`，水箱水位和体积可通过统一状态查询读取。

[五分钟合成工况](physical-ai/fmi-tank-example.json)使用 `reference-feedthrough` 传递水位，再由显式的 1.4 m 阈值生成许可。实际控制 FMU 可提供自己的布尔输出。将 `PANAI_FMI_TANK_PYTHON` 指向含 FMPy 的 Python，并复用 `PANAI_FMI_REGISTRY`。工作台节点使用 `--fmi-tank-json`，声明 `assetBindings: { "tank": "tank-a", "controller": "controller-a" }`。

续算节点保持资产、模型和通信步长，删除 `tank.initial`，并声明 `resultFrom: { "node": "first", "port": "checkpoint", "adapter": "cross-solver-resume", "parameters": {} }`。工况只填写续算时间窗内的流量。归档的 `coupled-checkpoint.json` 同时绑定水箱与 FMU 状态、模型摘要和共同时间戳，续算时逐项核对。

**声明式联算拓扑。** `coupled-world` 将参与者、连接、通信时钟和守恒规则放入工况。用[双水箱与控制器算例](physical-ai/coupled-world-example.json)启动，环境变量为 `PANAI_COUPLED_WORLD_PYTHON` 和 `PANAI_FMI_REGISTRY`，节点参数为 `--coupled-world-json`。世界中登记 `tank-a`、`tank-b` 和 `controller-a`，节点从 `participants` 自动绑定资产。

`GET /api/v1/capabilities` 公布适配器的端口、支持的资产分类与守恒量。工作流预检要求每个输入有唯一驱动，核对物理量、单位、时间语义、分量类型和参考系，并检查供给序列覆盖所有通信窗口。FMU 的状态能力在加载签名模型后、推进前核对。逐窗账本保留规则 ID 和残差，统一状态 API 可按两个水箱的世界资产 ID 查询。

续算段从各水箱模型移除 `initial`，更新时窗数与流量，使用 `resultFrom: { "node": "first", "port": "checkpoint", "adapter": "coupled-world-resume", "parameters": {} }`。续算保留拓扑、模型、通信步长及守恒规则，并核对所有参与者的检查点。调整接线可作为一个新方案提交，例如把算例中控制器的 `level` 输入改接到备用水箱。

**水量与电能联合守恒。** [电池供水声明式算例](physical-ai/coupled-power-example.json)在同一个 `coupled-world` 图中把 `electric-tank.demand` 连到 `battery.demand`，再将 `battery.supply` 连回水箱。用含 PyBaMM 的 `PANAI_COUPLED_WORLD_PYTHON` 执行此图；仅含电池与水箱的图不需要 FMI 登记表。图中每条供电连接配一条 `interfaceBalances` 规则，以 `Wh` 审计供电、泵耗与母线损失，并核对请求量等于已供与未供的总和。

每窗先试算泵的需求，声明区间电能与等效平均功率。电池在该窗试算供电；若试算欠压，废弃试算状态，从窗起点锁定断电，再按无泵供电推进水箱。回执同时记录原生试算事件时刻、实际断电时刻、未供电量和实际供水。欠压事件另由 `undervoltageEvents` 端口发布。

在同一工况新增 `"eventPolicy": {"mode":"localize","toleranceSeconds":0.005,"maxIterations":24}` 可启用窗内定位。引擎从同一份窗起点快照反复试算缩短后的时段，每次重新计算真实泵负载。将成功推进的前缀与首次包含事件的试算夹到指定容差后，提交可安全推进的前缀，在该边界锁定断电，再推进剩余时段。事件回执记录 `bracketStartSeconds`、`bracketEndSeconds`、实际断电时刻及最终试算事件时刻。试算用的是各子窗口的等效负载，因此事件位置可能不同于原整窗预测。定位超预算或守恒失败时恢复整个名义窗口。

电池联合续算以已接受的负载窗口重建 PyBaMM 状态，并恢复断路器锁定。事件对齐模式保存各子窗口的实际时长及耗电量，检查点仍在整数秒名义窗口边界发布。若图中包含 FMI，参与 FMU 须支持变步长。此图限 512 个名义窗口及七天，跨续算段累计。每个电池当前对应一个电气负载。

**跨进程联算。** [FMI 控制器、电池和水箱算例](physical-ai/coupled-process-example.json)声明 `execution: "process-isolated"`。由 `PANAI_FMI_PYTHON` 和 `PANAI_BATTERY_PYTHON` 选择各自的本机运行环境，FMI 模型仍通过 `PANAI_FMI_REGISTRY` 登记。引擎通过有大小和时限约束的本机管道协调模型。控制器发出许可，电池提供供电，两者同时满足才给水泵供电。

初始状态和每个已完成的名义窗口都会原子发布联合恢复点。求解器进程失败时作业标为失败，并通过节点的 `recoveryArtifact` 和 `recovery` 公布最近可恢复的时刻和摘要。续算在同一项目与世界版本内提交，工况填入 `resumeFrom: {"jobId":"失败作业ID","nodeId":"失败节点ID"}`，水箱省略 `initial`，外部工况只填写剩余窗口。引擎核对拓扑、运行环境、模型摘要及各参与者状态后从该边界继续。

**从同一检查点分支推演。** 用 `client.submitBranchRun(request, key)` 引用已完成的 `coupled-world` 节点，或引用带联合恢复点的失败节点。每批可提交 2 到 8 个分支，统一指定未来步数和对照分支。每个分支按参与者名提供全部水箱的外部工况。引擎固定原世界版本、源检查点摘要、模型、接线、求解环境、通信步长和守恒规则。同一请求键重复提交会返回原作业。

```ts
const branchRun = await client.submitBranchRun({
  source: { jobId: checkpointJob.id, nodeId: 'joint' },
  worldRevision: checkpointJob.worldRevision!,
  steps: 10,
  baseline: 'normal',
  branches: [
    { id: 'normal', forcing: { 'pump-tank': [{ steps: 10, inflowM3PerHour: 0, demandM3PerHour: 30 }] } },
    { id: 'peak', forcing: { 'pump-tank': [{ steps: 10, inflowM3PerHour: 0, demandM3PerHour: 50 }] } },
  ],
}, branchRequestKey)
await client.waitForJob(branchRun.id)
const comparison = await client.branchComparison(branchRun.id)
```

对照报告列出每个分支的实际供水、缺水、泵耗电、电池供电、未供电和本时段欠压事件，并给出与对照分支的差值和输入、结果摘要。若其中一个分支在该时段没有欠压事件，事件时刻差为 `null`。REST 路径为 `POST /api/v1/branch-runs` 和 `GET /api/v1/jobs/{jobId}/branch-comparison`。

**按物理约束搜索方案。** `client.submitBranchSearch(request, key)` 从同一检查点枚举明确给定的值或等距网格。每批最多 16 个候选。请求使用分支推演的 `source`、`worldRevision`、`steps` 和一份完整的 `forcing` 模板，再增加变量、硬约束及一个最小化或最大化目标。

```ts
const search = await client.submitBranchSearch({
  source: { jobId: checkpointJob.id, nodeId: 'joint' },
  worldRevision: checkpointJob.worldRevision!,
  steps: 10,
  forcing: { 'pump-tank': [{ steps: 10, inflowM3PerHour: 0, demandM3PerHour: 30 }] },
  variables: [{
    id: 'supplement', participant: 'pump-tank', periodIndex: 0,
    field: 'inflowM3PerHour', unit: 'm3/h', values: { minimum: 0, maximum: 30, step: 6 },
  }],
  constraints: [
    { id: 'minimum-level', metric: 'tank-minimum-level', target: 'tank-a', unit: 'm', operator: '>=', value: 0.75 },
    { id: 'unmet-limit', metric: 'water-unmet', target: 'tank-a', unit: 'm3', operator: '<=', value: 0.2 },
    { id: 'power-limit', metric: 'maximum-window-power', target: 'pump-bus', unit: 'W', operator: '<=', value: 850 },
    { id: 'inflow-budget', metric: 'water-inflow', target: 'tank-a', unit: 'm3', operator: '<=', value: 2.1 },
  ],
  objective: { metric: 'pump-energy', target: 'tank-a', unit: 'Wh', direction: 'minimize' },
}, searchRequestKey)
await client.waitForJob(search.id)
const ranked = await client.branchSearchResults(search.id)
```

`branchSearchMetrics` 在能力接口公开指标的单位、目标类型和统计语义。最低水位计入原生泵启停点，最大供电功率采用已提交窗口的平均功率。报告为每条硬约束提供实际值、限值和有符号余量，并保留候选原始输入和结果摘要。只有全部候选完成且存在可行方案时才给出 `winnerId`。结果仅覆盖声明的离散网格。REST 路径为 `POST /api/v1/branch-searches` 和 `GET /api/v1/jobs/{jobId}/branch-search`。

**观测对齐与校准。** `client.replayObservations({ jobId, worldRevision, originUtc, observations })` 接收有来源的观测，也可用 `observationIds` 引用同一世界中的原始记录。点观测匹配原生采样时刻。附带 `intervalStart` 时，`observedAt` 为区间结束，必须匹配原生累计区间的两个边界。建筑以 `spaceGlobalId` 选择 IFC 空间，设计日另填 `designDay`。米制长度和焦耳、瓦时等能量单位在同量纲内显式换算。报告保留缺测、时钟不符、单位不符以及预测减观测的残差。

`client.calibrateObservations({ searchJobId, worldRevision, originUtc, observations, trainingIds, validationIds })` 从已完成的原生搜索中挑选满足物理约束的候选。训练集按 RMSE 排序，留出时段严格在训练之后，分别报告获选候选和基准的误差。原始观测、候选输入及状态产物摘要进入回执。实测数据需要可核对的原生 UTC 或当地标准时钟；无原生时钟的相对算例只允许以显式起点对齐合成数据。每次分析最多 64 条观测，内容摘要作为回执 ID。REST 路径为 `POST /api/v1/observation-replays`、`POST /api/v1/calibrations` 和 `GET /api/v1/projects/{projectId}/analysis/{receiptId}`。

**不确定性传播。** `client.submitRobustForecast(request, key)` 引用已归档的 `calibrationId`。以 `fitTolerance: { unit: "m", maximumAbsoluteResidual: 0.15 }` 筛选训练观测的逐条残差，保留同时满足原搜索物理约束的候选。每个候选从其已完成的历史末态检查点出发。新增的未来步数和基础 `forcing` 对所有候选相同。

每个校准变量须声明如何延续。例如 `{ variable: "inflow", mode: "add-to-inflow", periodIndices: [0] }` 把校准的背景入流加到同一未来补水计划。阀门变量可显式替换选定期间的阀门开度，`state-only` 仅保留它对初始状态的影响。回执保留基础计划、各候选的实际工况和起点摘要。

`client.robustForecastResults(jobId)` 返回所选指标的最小与最大值、每条硬约束的最不利候选和余量。所有保留候选都完成后才给出稳健可行性。该范围覆盖已保留的离散候选。REST 路径为 `POST /api/v1/robust-forecasts` 和 `GET /api/v1/jobs/{jobId}/robust-forecast`。

**稳健方案搜索。** 在稳健预测请求上增加 `actionVariables` 和 `objective`，调用 `client.submitRobustSearch(request, key)`。变量定义沿用离散搜索的字段、单位及取值范围。每个操作计划都在全部保留的校准候选上求解，计划数乘以保留候选数最多为 32。校准的背景入流仍可加到由搜索选择的补水计划。被校准传递直接替换的阀门槽位不允许同时作为操作变量。

`client.robustSearchResults(jobId)` 先按全部硬约束筛选计划，再按最坏目标值排序。最小化取各候选中的最大值，最大化取最小值。报告保留每个计划和候选的工况、检查点、约束余量及原生结果摘要。候选未完成时不宣布最优；所有组合完成且没有可行计划时返回 `infeasible`。REST 路径为 `POST /api/v1/robust-searches` 和 `GET /api/v1/jobs/{jobId}/robust-search`。

**注册原生求解器决策。** 求解器清单的 `decision` 声明允许修改的输入路径、取值单位、时间类型和标准指标产物。用 `submitRobustSearch` 提交 `solver`、`projectId`、`worldRevision`、已完成的 `sources: [{jobId, nodeId}]`、变量、指标、约束和目标。引擎复用同一套网格、硬约束与最坏目标排序。源作业须共享模型摘要、UTC 窗口和分段布局，候选只修改登记的输入。SDK 的 `nativeDecisionResults` 读取同一个结果端点。

建筑热泵在 `heatPumps.powerLimits` 中按 `electricalWindow` 列出 `[{ "hours": 2, "capW": 250 }, { "hours": 2, "capW": 400 }]`。搜索变量用 `{ id: "morning-cap", variable: "heat-pump-power-cap", periodIndex: 0, unit: "W", values: [150, 250, 400] }` 指定分段。限额覆盖热泵压缩机和待机用电；建筑照明及设备用电沿用 EnergyPlus 原生值。派发模型基于逐小时理想冷热负荷和热泵性能表，限电时按压缩机份额减少冷热交付并记录未满足量。登记指标包括 `unserved-heating`、`delivered-heating`、`heat-pump-electricity` 和 `heat-pump-peak`，可从求解器能力中发现单位与时间语义。

**SUMO 道路交通。** 将 `PANAI_SUMO_PYTHON` 指向含 `eclipse-sumo` 的 Python 环境。节点使用本地平面米制坐标，路段声明起终节点、限速及车道数，车辆声明出发时间及连续路段路径。信号灯节点使用 SUMO 生成的默认信号配时。 [示例场景](physical-ai/traffic-example.json) · [SUMO 上游](https://github.com/eclipse-sumo/sumo)

```sh
./panai-physical-world-engine physical-ai sumo --traffic-json "$(cat physical-ai/traffic-example.json)"
```

`traffic-state.jsonl` 记录车辆 ID、前保险杠中点位置、速度、航向和车道；航向以 +Y 为零度并顺时针增加。原生路网、行程、汇总 XML、请求和 SHA-256 随作业保存。

**复用同一场景。** 在工作台下游节点的「复用节点输入」中选择上游节点即可。REST 和 SDK 使用 `inputFrom` 指定来源节点，并将其列入 `dependsOn`。系统核对两个节点的输入格式标识与 SHA-256，并记录来源作业产物路径。同一刚体场景可通过此方式分别交给 Newton 和 Genesis World 运行。

### 道路驾驶循环与车辆电耗

在 SUMO 节点载入[起伏路段算例](physical-ai/traffic-energy-example.json)。`driveCycleVehicles` 选择需要归档原生坡度和速度的车辆，可用节点 `zM` 指定高程。回放使用 1 秒步长，车辆以 `departSpeedMps: 0` 从静止起步。在工作台绑定同名 `vehicle`、`electric-vehicle` 或 `car` 资产，载入[车辆工况](physical-ai/vehicle-energy-example.json)，并将 `PANAI_VEHICLE_ENERGY_PYTHON` 指向含 FASTSim 3.1.0 的环境。 [SUMO FCD](https://sumo.dlr.de/docs/Simulation/Output/FCDOutput.html) · [FASTSim 驾驶循环](https://natlabrockies.github.io/fastsim/drive-cycle/)

```json
{"node":"roads","port":"driveCycles","adapter":"drive-cycle-to-vehicle","parameters":{}}
```

回放采用 FASTSim 随包电动车配置及其默认初始荷电状态。输出目标与实际速度、坡度、荷电状态、端功率及累计电能，区分电池取电与回收，并保留原始仿真首帧和到达状态。到达记录与最后一帧有各自的原生时间，回放覆盖可用的车辆轨迹。 [FASTSim 车型与原生模型](https://natlabrockies.github.io/fastsim/loading-vehicles/)

### 到站充电与配电负载

[到站道路算例](physical-ai/traffic-charging-example.json)把道路终点 `facilityId` 设为充电站资产 ID。每辆车通过同一个 SUMO 节点得到驾驶循环，经各自 FASTSim 节点发布到站状态与净耗电。工作台绑定 `charging-station` 或 `ev-station` 资产，载入[充电工况](physical-ai/ev-charging-example.json)，并将各个 `energy` 端口填入结果绑定数组。 [SUMO 到站时间](https://sumo.dlr.de/docs/Simulation/Output/TripInfo.html)

```json
[
  {"node":"ev-first","port":"energy","adapter":"vehicle-arrival-to-charging","parameters":{"maxInputW":7200}},
  {"node":"ev-second","port":"energy","adapter":"vehicle-arrival-to-charging","parameters":{"maxInputW":7200}}
]
```

充电模型补足车辆电池端净耗电。确认到站的车辆从下一个可用调度时刻进入顺序队列，站内按照车端与连接器限额公平分配站点输入功率，按给定效率折算入电池能量。结果保留等待、未完成和未确认到站的会话。站点 `startAt` 对应道路模拟的零时刻，`electricalLoad` 可按相同的起点、时间步及区间数绑定配电母线。

要按配电容量重放，增加一个同站点的「电动车到站与充电排程」节点，输入仅需 `{"schemaVersion":1,"stationId":"office-station"}`，并绑定下方端口。配电先满足同母线其他需求，再为原计划的充电需求划分已供功率。重放沿用原计划的到站与设备输入，并报告实际完成、剩余电量和未消纳的可供电量。原计划没有提出充电需求的时段可供额度为零，延迟完成需要在后续工况重新申报用电。

```json
{"node":"grid","port":"chargingSupply","adapter":"grid-supply-to-charging","parameters":{}}
```

### 城市雨洪与道路通行

将 `PANAI_SWMM_LIBRARY` 指向工作台数据目录之外的 EPA SWMM 5.2.4 动态库。版本对应 GitHub 提交 `7952ca837988b1c32f791812eccc9fd64547e093`。工作台绑定 `stormwater-network` 或 `drainage-network` 资产，载入[道路排水算例](physical-ai/stormwater-example.json)。输入包括逐分钟降雨强度、汇水区、检查井、圆管和出水口。原生求解使用动态波、固定 0.25 秒路由步长和 Horton 入渗。算例中的地表糙率和入渗系数由适配器给定。结果提供原生报告、逐步水深及各采样时段的最大井口积水深度。径流与管网水量误差分别记录，绝对值超过 2% 时作业失败。 [EPA SWMM 5.2.4 源码](https://github.com/USEPA/Stormwater-Management-Model/releases/tag/v5.2.4)

将 SUMO 节点绑定到雨洪节点的 `ponding`。为每条受影响道路指定对应检查井、触发深度和降速目标。达到触发值的相邻采样时段合并为限速窗口，两侧时钟从零起算并按仿真步长对齐。检查井积水的路段关联和阈值由工况输入，二维漫流和道路可通行性需要单独评估。 [SUMO 可变限速](https://sumo.dlr.de/docs/Simulation/Variable_Speed_Signs.html)

```json
{"node":"storm","port":"ponding","adapter":"stormwater-to-road-speed","parameters":{"networkId":"street-drainage","roads":[{"roadId":"access-road","junctionId":"sag-inlet","minimumPondedM":0.1,"speedMps":4}]}}
```

**排水井溢流 → 地表网格 → 道路。** 在 SWMM 工况把向地表输水的井设为 `pondedAreaM2: 0`，使相应溢流只进入地表模型。为「二维地表漫流」绑定 `terrain-grid` 或 `flood-domain` 资产，载入[地表算例](physical-ai/surface-flood-example.json)。`inlets[].id` 与排水井 ID 一致，各进水点和道路监测点用从零起算的行列指定。将上游 `overflow` 端口交给地表节点。

```json
{"node":"storm","port":"overflow","adapter":"stormwater-overflow-to-surface","parameters":{"networkId":"street-drainage"}}
```

SWMM 原生各路由步的溢流按体积汇入对应网格时段。地表使用相邻单元水面差及 Manning 阻力推进守恒漫流，输出各格最大水深、末端水深和体积闭合。道路节点复用上面的限速绑定，将 `node` 改成地表节点、`networkId` 改成地表资产 ID、`junctionId` 改成道路监测点 ID。该单向工作流把溢流按时段均匀分配，采用摩阻占优近似。 [USACE 扩散波方程](https://www.hec.usace.army.mil/confluence/rasdocs/hecras/latest/technical-reference/hydraulic-equations/diffusive-wave-equation)

**管网与地表双向联算。** SWMM 工况可添加 `surfaceCoupling`，其中包含 `cellSizeM`、`terrainM`、`manningN`、`links` 和 `monitors`，可选 `initialDepthM`。每个 `links` 条目填写 SWMM 井 ID、`row`、`column`、`widthM`、`flowCoefficient` 和 `maxCaptureM3S`。所有 `pondedAreaM2: 0` 的井各映射到一个独立网格，格面高程与井口高程使用同一基准。监测点填写 `id`、`row`、`column`。

在每个原生路由步，地表先从可用网格储量计算允许回流，写入 SWMM 井的外部侧向入流。刚报告向地表出水的井暂停吸水一个步长。交换账本分别保存两向体积，道路可从 `surfacePonding` 读取监测点时序。双向工况使用封闭地表和显式分步。 [USACE 管网与地表流边界](https://www.hec.usace.army.mil/confluence/rasdocs/hecras/latest/technical-reference/hydraulic-equations/pipe-network-surface-flow-boundaries)

默认的 `exchangeMode: "native-overflow"` 按原生井口溢流量给地表补水。要计算积水顶托，将 `surfaceCoupling.exchangeMode` 设为 `native-weir`，并为每个连接井指定 `surchargeDepthM`（高于井口的允许承压水深）。PanAI 为该井生成 SWMM 原生横堰及固定水位出水口，每步把地表水位写到出水口并原生回读，再按堰实际流量向地表补水。回流水量仍以地表库存为上限。若水位超过所设承压上限并发生旁路溢流，作业会拒绝发布地表结果。 [EPA SWMM 原生接口](https://github.com/USEPA/Stormwater-Management-Model/blob/v5.2.4/src/solver/include/swmm5.h)

**投影地形下的双向联算。** SWMM 节点可从 GDAL 高程节点接收 `dem-to-stormwater` 绑定，例如 `{"node":"dem","port":"elevations","adapter":"dem-to-stormwater","parameters":{"terrainId":"street-elevations"}}`。此时 `surfaceCoupling` 省略 `terrainM` 和 `cellSizeM`，填写 `locationCrs` 及与排水高程一致的 `verticalDatum`。连接井、监测点、外排边界使用 `eastingM`、`northingM`。在同一节可配置 `outlets` 和 `infiltrationMmHour`，格式与独立地表节点一致。`coupled-surface-budget.csv` 分时记录管网交换、边界进出水、入渗和储量。采用 GeoTIFF 时另导出带 WGS84 坐标的水深 GeoJSON。

**出流与入渗。** 网格默认封闭。在 `outlets` 可为外侧网格边指定自由出流口，填写 `id`、`side`（`north`、`south`、`west` 或 `east`）、位置、`crestDepthM`、`widthM` 和 `flowCoefficient`。位置与进水、监测点采用同一种行列或投影坐标。堰顶以该像元地表为基准，单向流量按堰宽和堰上水头的 1.5 次方计算。`infiltrationMmHour` 是与地形同维的逐格入渗上限，每步仅从当时可用的地表水中扣除。分时水量 CSV 分别记录溢流来水、各出流口、入渗量、留存量和闭合误差。 [USACE 自由堰流](https://www.hec.usace.army.mil/confluence/rasdocs/ras1dtechref/6.0/modeling-gated-spillways-weirs-and-drop-structures/hydraulic-computations-through-gated-spillways/overflow-gates)

**尾水顶托与倒灌。** SWMM 出水口可配置 `stageSeriesM`（`[经过秒数, 水位高程]` 序列，从零覆盖至工况结束），由原生求解器线性插值。设置 `flapGate: true` 启用原生防倒流闸。报告保存每根管道的有向流量与反向水量。 [EPA SWMM 出水口时序](https://nepis.epa.gov/Exe/ZyPURL.cgi?Dockey=P10145M6.TXT)

地表边界可配置 `tailwaterStageM`，每个采样时段填写一个与地形同基准的高程。使用尖顶堰的 Villemonte 淹没修正，水位较高的一侧为来水侧。`allowReverse: false` 时关闭倒灌。分时账本分别记录各边界的倒灌量和排出量。当前尾水由输入给定，管网出水口与外部水体的水位不做双向联算。 [USACE 淹没修正](https://www.hec.usace.army.mil/confluence/rasdocs/ras1dtechref/latest/modeling-pipe-networks/pipe-network-surface-flow-boundaries)

**GeoTIFF 高程接入。** 将 `PANAI_TERRAIN_DEM_PYTHON` 指向含 GDAL Python 绑定和 NumPy 的环境，`PANAI_TERRAIN_DEM_REGISTRY` 指向工作台数据目录之外的注册文件。每个 DEM 登记相对文件路径、`sha256`、`verticalDatum` 和 `verticalUnit: "m"`。高程节点绑定 `elevation-raster` 资产，提交 `terrainId`、`demId` 和从零起算的 `window`。窗口包含起始 `row`、`column` 及 `rows`、`columns`，每个方向支持 2 到 24 个像元。按原生分辨率读取北向、米制投影、方形像元的单波段 GeoTIFF。窗口含 NoData 时作业失败。 [GDAL 栅格坐标](https://gdal.org/en/stable/tutorials/geotransforms_tut.html)

数字高程与原生溢流可同时绑定到「二维地表漫流」。省略地表工况的 `terrainM`、`cellSizeM` 和 `inflowsM3`；`locationCrs` 使用高程的 EPSG，进水和监测点填 `eastingM`、`northingM`。以下是两条 `resultsFrom` 绑定。

```json
[
  {"node":"storm","port":"overflow","adapter":"stormwater-overflow-to-surface","parameters":{"networkId":"street-drainage"}},
  {"node":"dem","port":"elevations","adapter":"dem-to-surface","parameters":{"terrainId":"street-elevations"}}
]
```

网格水深表带像元中心的投影坐标，报告保留高程文件摘要和垂直基准标签。工作台可下载 `surface-flood-map.geojson`，其中每个像元是一个带峰值和末端水深的 WGS84 多边形。输入使用同一投影和既有垂直基准，地图导出范围须位于反经线同侧。

**排涝泵与电力。** 独立「二维地表漫流」节点可添加 `pumping`。其中填写 UTC 的 `startAt` 和 `pumps` 数组；每台泵声明独立进水像元、`dischargeStageM`、`additionalHeadM`、`minimumIntakeDepthM`、`efficiency`，以及按扬程递增排列的 `headFlowCurve`（每项为 `[扬程米, 流量立方米每秒]`，末项流量为零）。模型由吸水位和排水位计算扬程，按曲线求流量，按整体效率计算电功率。抽水量受像元可用水量限制，并作为地表水量账本的独立出项。 [DOE 泵系统功率](https://www.energy.gov/eere/iedo/articles/pumping-system-assessment-tool-user-manual)

配电节点用 `electrical-load-to-grid` 接收地表节点的 `powerReservation`，各时段按峰值申请容量。可设置 `pumping.reservationFloorW`，给延后抽水留出容量。重放节点绑定同一地表资产，工况只填写 `schemaVersion` 和 `surfaceId`，并依赖配电节点。

```json
{"node":"supply","port":"surfacePumpSupply","adapter":"grid-supply-to-surface-pumps","parameters":{}}
```

工作台从原始高程和进水快照重算积水。共享供电不足时，各泵按同一比例降低该子步的抽水速率。泵排向模型域外，采用给定排放水位和附加扬程，运行点之外的电机与调速过程属于独立模型。

同一排涝泵配置也可放进 SWMM 的 `surfaceCoupling.pumping`。泵抽水参与地表每步水量更新，更新后的水位再作用于下一步的原生井口堰。配电节点读取该 SWMM 节点的 `powerReservation`；重放节点与原 SWMM 节点绑定同一排水网络，工况填写 `schemaVersion` 和 `networkId`。使用 `stormwaterPumpSupply` 端口及 `grid-supply-to-stormwater-pumps` 适配器。SUMO 可读取重放节点的 `surfacePonding`。工作台保留原始地形和供电结果摘要。

### 道路运输与到站作业

在[货运工况](physical-ai/traffic-freight-example.json)中，货车提供 `cargoMassGrams`，路线的末端道路须连到带 `facilityId` 的路网节点。SUMO 的 `arrivals` 端口按原生 TripInfo 到达时间发布毫秒时刻，货量按工况中申报的装载量核算。货运工况关闭超时传送，碰撞移除的车辆与仿真结束仍未到站的车辆均不会生成到站时刻。 [SUMO TripInfo](https://sumo.dlr.de/docs/Simulation/Output/TripInfo.html)

在工作台为「生产与救援流程」节点选择目的设施资产。工况需填写同一个 `facilityId`、作业时窗和工位，手工 `jobs` 留空或省略。在「跨域结果绑定 JSON」填入以下内容，将 `roads` 换成实际交通节点 ID。

```json
{"node":"roads","port":"arrivals","adapter":"arrivals-to-operations","parameters":{"recipe":[{"station":"dock","durationSeconds":8},{"station":"inspection","durationSeconds":1}]}}
```

道路和设施共享从零起算的时钟。到站时间原样进入 SimPy，装卸和检验按工位容量排队。回执分别记录计划、按时释放、超出设施窗口及无确认到站的货量。设施回执另记已完成和未完成货量。 [SimPy 资源队列](https://simpy.readthedocs.io/en/latest/topical_guides/resources.html)

### 道路救援与现场作业

在 SUMO 节点载入[道路救援工况](physical-ai/rescue-traffic-example.json)。救援车辆的 `rescue` 指定事件编号和接报时刻，`departSeconds` 指定计划发车时刻，路线末端的 `facilityId` 对应现场资产。原生 TripInfo 给出实际出发和到场证据，引擎记录未出发、在途、中途移除和已到场，以及从接报到到场的时间。工况中的路线和计划发车时刻由场景提供，车辆使用 SUMO 的应急车辆类别和常规交通规则。 [SUMO 应急车辆](https://sumo.dlr.de/docs/Simulation/Emergency.html) · [SUMO TripInfo](https://sumo.dlr.de/docs/Simulation/Output/TripInfo.html)

为「生产与救援流程」节点绑定 `road-incident` 资产 `roadside-a`，用以下作业配置和结果绑定。道路与现场作业使用同一个相对时钟。原生到场且仍在作业窗口内的车辆按实际时刻入队，每辆车生成一张工单。工作台提供响应清单和工单明细，超出现场窗口或未确认到场的车辆保留在响应清单中。 [SimPy 资源队列](https://simpy.readthedocs.io/en/latest/topical_guides/resources.html)

```json
{"schemaVersion":1,"facilityId":"roadside-a","horizonSeconds":32,"stations":[{"id":"safety-check","capacity":1}]}
```

```json
{"node":"roads","port":"rescueResponses","adapter":"rescue-to-operations","parameters":{"recipe":[{"station":"safety-check","durationSeconds":8}]}}
```

同一路段可配置多段 `speedWindows` 模拟临时交通管制。窗口起止需对齐仿真步长且互不重叠，限速应用于该路段全部车道，窗口结束后恢复原限速。比如在算例的 `access-road` 加入 `"speedWindows":[{"startSeconds":0,"endSeconds":24,"speedMps":6.25}]`，重新运行并比较响应清单。生成的 SUMO 控制文件保存在 `road-speed-control.add.xml`。 [SUMO 可变限速](https://sumo.dlr.de/docs/Simulation/Variable_Speed_Signs.html)

### 远洋航程与泊位作业

将 `PANAI_MARINE_VOYAGE_PYTHON` 指向含 GeographicLib 2.1 的 Python 环境。在 WGS84 世界中登记船舶 `ship` 或 `vessel` 与泊位，工作台选择「船舶航程、海流与能耗」，载入[跨经度 ±180° 航程](physical-ai/marine-voyage-example.json)。每艘船提供资产、经纬度航路点、目的设施、申报货量和离港时间。每段可指定东西、南北海流和阻力倍率。引擎沿椭球测地线积分，从速度–轴功率表内插，在最大轴功率约束下求航向、对地航速和推进能耗。海流在各指定航段内为给定常量。[GeographicLib](https://github.com/geographiclib/geographiclib-python)

`marine-track.csv` 保存各积分步状态，`marine-arrivals.json` 保存 UTC 起点及相对毫秒时刻。工作台的「生产与救援流程」节点绑定与工况 `facilityId` 一致的目的资产，在其工况设置 `quay` 工位、容量和共享时窗。将 `sea` 替换为实际航程节点 ID，使用以下绑定让完成航程的船舶进入泊位队列。

```json
{"node":"sea","port":"arrivals","adapter":"voyage-to-berth","parameters":{"recipe":[{"station":"quay","durationSeconds":1200}]}}
```

回执分别计入按时进入泊位、晚于设施时窗及未确认到港的货量。船舶无法抵消横流、缺乏沿航线前进速度或者在仿真时窗内未完成时，货物保留在运输账中。

需要模拟海况变化时，可在每段 `legs` 中加入 `seaState`。各段按航程共享时钟给出 `startSeconds`、`significantWaveHeightM`、`peakPeriodSeconds` 与 `waveFromDeg`。时间序列从零开始，水平海流可随海况分段覆盖。波向以波浪来向计，相对于求解得到的船首方向算入阻力。船舶的 `waveResponse` 提供 `speedMps`、`periodSeconds`、`relativeWaveFromDeg` 三轴与按此顺序展开的 `addedResistanceKNPerM2`。表值单位为 kN/m²，乘以显著波高平方得到平均附加阻力。表值可来自船模试验或工程响应表。

引擎在空间步和海况切换点上分段积分，用 `propulsiveEfficiency` 把波浪阻力换成附加轴功率，再按总轴功率上限求可行航速。航迹附带波高、波向、海流与附加功率，泊位读取求得的到港时刻。当前模型采用已给定的方向对称阻力响应，需为波浪期、航速和船首相对角提供覆盖范围。 [ITTC 风浪中船速计算参考](https://ittc.info/media/11900/75-02-07-028.pdf)

### 港口潮窗与吃水

`port-tide` 读取同一海图基准下的平均潮位、可选恒定增水和分潮。每个分潮给出振幅、周期以及仿真起点的相位 `phaseAtStartDeg`，采用余弦正相位约定。引擎输出潮位时序及线性插值误差上界。潮位计算使用已给定的谐波系数，不另推算天文相位修正。 [NOAA 分潮参考](https://tidesandcurrents.noaa.gov/about_harmonic_constituents)

在船舶航程加入 `draftM`，港口作业使用 `resultsFrom` 同时接收 `voyage-to-berth` 与 `tide-to-berth`。港口、潮位和航程需共享 UTC 起点，海图水深与潮位需共享基准。潮窗按海图水深加上潮位下界，再扣除吃水和设定的富余水深确定。指定的 `maneuverSeconds` 必须完整落在潮窗内，并算入泊位工序时长。船舶只在符合潮窗时请求泊位，等待到窗口关闭会重新评估。结果分别记录到港时刻、等潮时长、综合等待和获准靠泊时刻。

### 泊位岸电与备用发电

在港口作业声明 `startAt`，并用 `publishStation` 发布泊位服务时间。将 `stationService` 通过 `station-service-to-shore-power` 传给绑定同一港口资产的 `shore-power` 节点。岸电工况与作业时窗使用同一 UTC 起点和总时长。为每个航次或工单 ID 声明船舶用电、岸电与船载电源额定功率、接驳和拆线时间。潮窗作业的接驳从操纵阶段结束后开始计时。船舶未入泊位的时段属于独立的锚地能耗场景。 [美国 EPA 岸电技术报告](https://www.epa.gov/ports-initiative/shore-power-technology-assessment-us-ports)

```json
{"vessels":{"lead":{"hotelLoadKW":500,"maxShoreKW":500,"onboardCapacityKW":200,"connectionSeconds":100,"disconnectionSeconds":60}}}
```

网侧通过 `electrical-load-to-grid` 接收 `powerReservation`，再将 `shoreSupply` 用 `grid-supply-to-shore-power` 传回同一岸电资产。重放根据实际接驳区间执行供电上限。多船同时接驳时按请求功率比例分配，船载电源承担其额定容量内的差额，其余计为未满足用电。实际岸电和设备功率预留分别按平均耗电和分时峰值输出。

### 岸桥机械功与堆场交接

将 `quay-crane` 绑定岸桥资产，由 `station-service-to-quay-crane` 接收泊位服务时间。工况使用与港口一致的 UTC 时钟，并给出港口、泊位工位、接收堆场、设备参数和每个航次的 `moveCounts`。船货按每个航次的搬运次数平均分配到各吊次，并核对额定起重量。单台岸桥按作业窗口先后执行起升、平移、下降和空载返回。

起升使用载荷重力、实际速度和传动效率计算功率。下降再生电先抵扣岸桥辅助用电，剩余计入制动耗散。将 `powerReservation` 送入 PyPSA，再用 `grid-supply-to-quay-crane` 重放。限供时岸桥可降低起升速度或等待，规划器仅开始能在窗口内完成的吊次。使用 `crane-cargo-to-yard` 把 `cargoRelease` 送入堆场，按每个航次最后一吊落地时刻发布已完成批次。该模型使用给定匀速动作、已知供电时窗和单台岸桥。 [港口起重机能量实测研究](https://researchportal.port.ac.uk/files/6578539/Manuscript.word.pdf)

在岸桥 `equipment` 内加入 `dcStorage` 可回收剩余的下降再生电。容量及变流器功率受限，储能满充后继续计入制动耗散。馈线不足时，储能支持起升或平移等动作；放空时再按馈线上限求解。记录逐段储能电量、充放电功率、变流损耗及制动耗散。储能只由下降再生充电，并供本机使用。 [港口岸桥直流储能研究](https://www.mdpi.com/1996-1073/9/3/175)

```json
{"dcStorage":{"capacityKWh":1,"initialKWh":0,"maximumChargeKW":150,"maximumDischargeKW":150,"chargeEfficiency":0.95,"dischargeEfficiency":0.92}}
```

### 港区共享馈线

PyPSA 节点可在 `resultsFrom` 中多次使用 `electrical-load-to-shared-grid`，为每项负荷声明 `busId` 与 `priority`。配电先求原生母线送电和缺供量，各母线优先保障其本地固定负荷，剩余供电按进口负荷优先级分配，数值越小优先级越高。同一优先级按请求功率比例分配。优先级在同一母线上分配原生调度结果。

输出 `sharedSupply` 可由原有的岸电、岸桥、食品、制冷和泵组等限供适配器读取。回放节点按同一资产及原始负荷 SHA-256 选取可供功率。使用峰值预留的负荷在整个配电时段内占用其份额，实际用电由各领域求解器回算。

共享负荷可选 `priorityWindows`，用于在部分时段覆盖默认优先级。窗口按配电 UTC 起点的相对秒数定义，起止必须对齐配电时段、有序且互不重叠。结束时刻起恢复默认优先级。分配回执保留实际生效的优先级序列，领域回放核对同一序列及负荷来源。

### 港区货运列车

在堆场作业设置 `publishStation` 和 UTC 起点 `startAt`。使用 `station-service-to-rail-loading` 将 `stationService` 传给绑定列车资产的 `rail` 节点。指定货物批次、载荷上限、装车时长及接收设施。列车模板的 `vehicle.massKg` 表示空车质量。引擎把已完成的批次质量加到空车质量上，并按实际备货和装车时间向上对齐 SUMO 发车步长。堆场与铁路可有各自的 UTC 起点。

列车完成线路后，`freightDelivery` 给出各批货物的原生到达时刻。通过 `rail-freight-to-operations` 可交给与铁路使用同一 UTC 起点的接收设施。未完成线路的货物留在运输账中。 [SUMO 列车动力学](https://sumo.dlr.de/userdoc/Simulation/Railways.html)

在 `rail` 或 `rail-fleet` 中配置 `tractionSupply`，包含 UTC 起点 `startAt`、与 SUMO 步长对齐的配电时段 `stepSeconds`、供电效率 `supplyEfficiency` 和再生电传输效率 `regenerationTransferEfficiency`。列车组还需通过 `feederId` 指定同一世界中的牵引变电资产。引擎在每个原生步按同一供电区计算同时发生的牵引取电与制动回用，余下的再生电单独入账。平均负荷 `electricalLoad` 和峰值 `powerReservation` 可交给 PyPSA 评估供电。馈线缺供结果用于评估给定运行图，尚未反馈控制列车。 [SUMO 逐步能耗输出](https://sumo.dlr.de/docs/Simulation/Output/EmissionOutput.html)

`tractionSupply` 可选 `waysideStorage`。同一供电区先把再生电供给正在牵引的列车，剩余部分按容量和变流器功率充入路旁储能。可用 `gridDischargeTargetKW` 指定释放储能的网侧功率目标，目标为零时对剩余牵引需求放电。功率和储能容量共同限制实际放电量，参数不能保证网侧始终达到目标。模型逐步计算储能余量、变流损耗和未利用制动电。 [美国 FTA 路旁储能实测](https://www.transit.dot.gov/sites/fta.dot.gov/files/docs/FTA_Report_No._0086.pdf)

```json
{"waysideStorage":{"capacityKWh":10,"initialKWh":0,"maximumChargeKW":2000,"maximumDischargeKW":1500,"chargeEfficiency":0.95,"dischargeEfficiency":0.92,"gridDischargeTargetKW":500}}
```

单列车可用 `rail-power-replay` 评估馈线限制下的可行运行方案。在原始 `rail` 工况加入 `tractionReplayPolicy.candidates`，为每个候选给出 `delaySeconds` 与原额定牵引功率的 `powerFraction`。若候选可能延后发车，可用 `tractionSupply.reservationFloorW` 为可能出现牵引需求的时段保留电力。

将原始 `powerReservation` 交给 PyPSA，再通过 `grid-supply-to-rail` 把 `railSupply` 传给绑定同一列车的回放节点。回放输入只需 `schemaVersion` 与 `trainId`。引擎按每个候选的固定额定功率原生重跑 SUMO，将每个原生步的网侧峰值与对应配电上限比较。在完成线路的可行候选中选最早到达者，到达时刻相同时选网侧取电较低者。没有可行候选时只发布回放报告。 [SUMO 原生牵引模型](https://sumo.dlr.de/userdoc/Simulation/Railways.html)

多列车使用 `rail-fleet-power-replay`，绑定原来的牵引馈线资产。候选的 `trains` 中可按列车 ID 分别设置 `delaySeconds` 与 `powerFraction`。配电通过 `grid-supply-to-rail-fleet` 提供 `railFleetSupply`。引擎用同一份 SUMO 闭塞图验证全队完成、零碰撞、零闭塞重叠及合计取电上限，在可行候选中选最后一列车最早到达者。被选方案的车站时刻可继续交给作业系统。

### 站台客流与停站回放

用 `rail-fleet-to-crowd` 给 JuPedSim 提供列车到站和指定人数，模型按实际入场及离开选定区域的时间统计各列车的客流清空。通过 `crowd-clearance-to-rail-dwell` 将 `clearance` 传回使用同一原始运行图和列车资产的 `rail-fleet` 节点。停站时间取原停站时长和观测清空时长加余量的较大值，并向上对齐原生步长。客流波次未完成时拒绝生成新运行图。

该回放用于比较给定站台边界下的客流与运行图。修改后的运行图可重新输出牵引负荷，进入 PyPSA 和 `rail-fleet-power-replay`，再用选中方案的车站事件复算 JuPedSim。客流回执保留各波次发车前已离开的人数和最小时间余量。发车未观测到或有客流波次超出时窗时，报告不确认清空。普通运行图和已受馈线约束的运行方案使用各自的回放入口。

```json
{"busId":"shore-bus","priority":20,"priorityWindows":[{"startSeconds":5160,"endSeconds":5340,"priority":0}]}
```

### 民用飞机动力学

将 `PANAI_FLIGHT_DYNAMICS_PYTHON` 指向含 JSBSim 1.3.3 及 NumPy 的 Python 环境。在 WGS84 世界中登记 `aircraft` 或 `airplane` 资产，选择「JSBSim 民用飞机动力学」，绑定飞机并载入 [Cessna 172P 侧风工况](physical-ai/flight-example.json)。输入指定起始经纬度、JSBSim 海平面基准高度、校准空速与真航向。求解器从静风水平配平出发，按 50 Hz 积分。风速用北、东、向下三个分量，样本间线性插值，最后一个样本保持到作业结束。当前机型使用 JSBSim 随包提供的 `c172p`。[JSBSim](https://github.com/JSBSim-Team/jsbsim)

在项目产物中可读取 `flight-track.csv` 的位置、姿态、空速、地速、风速和燃油。类型化的 `finalState` 端口记录 UTC 起点、飞机 ID、配平状态、终态、耗油和结束原因。若原生模型报告地面接触，工况保留接触时刻并结束积分。

机场场景可在相同 WGS84 世界中登记 `airport` 资产，在飞行输入的 `runway` 中填写 `airportId`、入口经纬度 `thresholdLatitudeDeg` / `thresholdLongitudeDeg`、真方向 `headingDeg`、跑道平面标高 `elevationM`、长度 `lengthM` 和宽度 `widthM`。在 `initial.flightPathDeg` 指定初始下降角。原生轮载触发时，飞行作业记录首次接地及跑道局部坐标。矩形边界与航迹角同时满足时，`airportArrival` 端口给出接地时间。地面流程绑定同一机场及同一 UTC 起点，通过 `flight-arrival-to-airport` 接入，在接地时间进入站点工序队列。用 `resultsFrom` 将多架飞机接入同一条队列，按地面站点容量调度。跑道外接地、超出航迹角门限和未发生接地的工况各保留源结果，且各自释放零个地面工单。

[Cessna 172P 跑道接地工况](physical-ai/airport-approach-example.json) 可作为地面流程的起点。将机位设为 `publishStation`，从 `stationService` 端口把实际机位占用时段通过 `airport-stand-to-grid` 送入 PyPSA 电网作业。参数指定机场 `airportId`、机位 `stationId`、母线 `busId` 和单机地面供电功率 `powerPerAircraftKW`。机位和电网共用 UTC 起点及仿真窗口。适配器按毫秒重叠计算各电网步长内的平均功率，并保留累计飞机占用时间与需求电量。电网回执列出需求、供应与限电电量，`airportStandSupply` 产物记录分步的所需和可供功率。

### 数字林业材积与木质碳储量

在工作台登记 `forest-stand` 或 `forest-plot` 资产，选择「USFS FSvolLib 林分材积与地上碳」，载入[样木与林分工况](physical-ai/forest-stock-example.json)。输入包括林分面积、调查日期、FIA 管理区域与生态区、样木胸径、总高和可选扩展系数。模型使用美国林务局 NSVB 估算有明确 FIA 树种码的单干活立木。样木结果使用米制，林分以扩展系数加权，并提供每公顷结果。木质地上干生物量与木质碳不含叶，叶干重单列。

Linux 构建时通过 `PANAI_FSVOLLIB_INCLUDE_DIR` 和 `PANAI_FSVOLLIB_LIBRARY` 指定已审核的头文件与静态库。开发使用 FSvolLib 提交 `affbec2de9286a1ca2215aff9c5599444ba7b6c4`，采用 CC0 1.0。为该提交应用 [Linux 兼容与 FIA 查表补丁](physical-ai/fsvol-lib-linux.patch) 后，从上游 `src/` 以 CMake 构建 `FSvolLib`，关闭 `BUILD_TESTING` 与 `BUILD_INTEROP`，并给 GCC 传入 `-include cmath -include algorithm`。运行时自动发现同目录的原生适配器，可用 `PANAI_FOREST_STOCK_NATIVE` 指定受信的绝对路径。工作台与 CLI `physical-ai forest-stock --forest-stock-json` 使用同一输入，产出逐样木 CSV 和 `stock` 林分结果。 [FSvolLib 源码](https://github.com/USDAForestService/FSvolLib) · [USFS NSVB 模型与区域说明](https://research.fs.usda.gov/programs/fia/nsvb)

两期清查均绑定同一林分，使用 `forest-opening-stock` 和 `forest-closing-stock` 把各自的 `stock` 产物送入 `forest-stock-change`，输入只需 `schemaVersion` 和 `standId`。作业核对面积、FIA 参数和时间先后，并按样木 ID 记录持续记录、新进入清查和退出清查各自的材积及碳变化。持续记录的树种和扩展系数须一致。结果反映清查间存量变化，进入和退出的成因由独立调查记录提供。

[采收、装车与木材运输工况](physical-ai/forest-timber-logistics-example.json) 用 `forest-stock-to-timber-loading` 将同一林分的 `stock` 传给装车设施。按样木 ID 显式选择模拟采收数量，数量受样木代表株数约束。FSvolLib 提供去皮商品材体积，工况按绿材积绝干密度和干基含水率换算净重。分车按整数克和净载荷上限核算。装车节点发布最后一道装车工位的 `stationService`，随后用 `station-service-to-road-freight` 将已装完的批次按时发往 SUMO 道路。接收设施用 `arrivals-to-operations` 处理已确认抵达的批次。三个阶段使用同一 UTC 起点，并保留未完成装车、超出道路窗口及未确认到达的质量。各批次的 `woodDryMassGrams` 随装车、运抵和接收产物保留，水分质量等于湿材净重减干木质量。 [USDA 木材干基含水率](https://www.fpl.fs.usda.gov/documnts/fplgtr/fplgtr190/chapter_13.pdf)

锯木厂使用 [锯切工况](physical-ai/sawmill-example.json) 与 `station-service-to-sawmill` 读取相同锯木厂、卸载工位和 UTC 时钟的 `stationService`。截止时刻前已完成卸载的批次按原木规格求解。每批输入原木根数、小头径、大头径、长度，以及板厚、锯缝、最小板宽与板宽步进。求解将原木视为圆台，逐个搜索锯栅偏移，以小头截面限定全长板宽，计入主锯与修边锯缝，分别核算板材、边料与锯屑。各产品按绿色体积比例分配干木与水分，整数克收支闭合。输出包括板宽清单、各产品体积和质量。该工况采用均匀圆台几何和平行锯切。 [USDA LORCAT 锯切参数参考](https://research.fs.usda.gov/treesearch/69793)

[板材窑干工况](physical-ai/wood-kiln-example.json) 通过 `sawmill-recovery-to-kiln` 读取原锯木厂的 `recovery`。进入窑干的板材保留批次 ID、板厚和干木及水分质量。窑干按板厚做一维有限体积扩散，板芯使用对称边界，板面按有效交换系数与窑内温湿度对应的平衡含水率交换。分阶段指定有效扩散率和表面交换系数。结果记录板芯与板面含水率、质量平衡和达标批次。蒸发热量依据输入的单位蒸发热估算，设备耗电和窑体热损需要独立设备模型。 [USDA 平衡含水率公式](https://research.fs.usda.gov/download/treesearch/37428.pdf)

启用 [电热窑与馈线工况](physical-ai/wood-kiln-power-example.json) 时，将其中的 `heater` 并入窑干输入。额定电功率、效率、环境温度、围护结构热损及通风量定义准稳态供热预算。若可供功率够维持设定温度，模型按剩余蒸发热预算重新求解板面交换；若不足以维持设定温度，该步暂停板面交换，板内继续扩散。该设备模型采用指定气相相对湿度、分阶段有效扩散率及空气显热，窑体热容和湿空气排出所带的其他焓项留待进一步建模。

用 `electrical-load-to-grid` 将窑干 `electricalLoad` 送入同一 UTC 时钟的 PyPSA 电网。用 `woodKilnSupply` 或 `sharedSupply` 通过 `grid-supply-to-wood-kiln` 重放，重放输入只填写 `schemaVersion`、`facilityId`。工作台核对原始板材、工况与需电产物的摘要。每步输出可供与实际使用功率、围护结构和通风显热、蒸发热及实际板材含水率。 [PyPSA 配电优化接口](https://docs.pypsa.org/latest/api/networks/optimize/)

重放适配器可传入 `minimumDryingTemperatureC`。当配电实供不足时，控制器在该下限至可达设定温度间逐步比较 9 个候选，在同一电力预算内选取当步蒸发量最大的温度和表面交换系数。实际温度、热量分配和候选控制启用时段均写入回执。此控制按步决策，适用于比较约束工况的含水率变化。

### 数字果园物候与霜冻

登记 `orchard` 或 `orchard-block` 资产及果树物种，使用 [果园工况](physical-ai/orchard-example.json) 的 `model`。输入显式给定品种 ID、解除休眠所需低温小时、积温基准与上限、进入各阶段所需积温，以及各阶段的低温和严重低温阈值。顺序模型先累计 0–7.2 °C 低温时长，解除休眠后累计封顶有效积温。每段温度从采样点保持到下一时段，阈值可以在时段内部触发。算例缩短了冷量和积温要求，便于复跑。 [chillR 低温小时方法](https://cran.r-project.org/web/packages/chillR/refman/chillR.html)

`site-weather-to-orchard` 使用 SciPy 气象网格中同名果园采样点。多窗口作业同时以 `orchard-state-resume` 读取原果园的 `checkpoint`。续作核对 UTC 连续性及品种、阶段参数摘要，将尚未结束的霜冻事件延续到下一窗口。霜冻报告给出阶段、温度最低值及持续时间等级，阈值可采用适用的品种或地区资料。算例中的分阶段温度采用公开资料；暴露等级是模型判定，损伤比例需要独立验证。 [MSU 果树阶段低温阈值](https://www.canr.msu.edu/fruit/uploads/files/TreeFruitCriticalTemperatures.pdf)

可将示例的 `windMachine` 并入使用合并气象窗口的果园作业。控制模型读取与气象严格同一 UTC 时钟的上层气温及冠层风速，在阶段低温阈值触发后检查逆温和风速，再用给定混合比例估计冠层增温。物候积累继续使用环境气温，霜冻评估使用混合后的冠层温度。结果记录运行时间、缺乏逆温和风速超限的时间、最大增温及预估电量。混合系数、气象和设备额定值由工况定义。 [FAO 风机与逆温资料](https://www.fao.org/4/y7223e/y7223e08.htm)

开启 `reserveGridPower` 时，通过 `powerReservation` 和 `electrical-load-to-grid` 将风机分时峰值请求交给示例的 PyPSA 电网。再以 `orchardWindSupply` 和 `grid-supply-to-orchard-wind` 重放同一果园，输入只填写 `schemaVersion` 与 `orchardId`。该定速设备模型要求实供至少达到额定功率才运行，并分别记录预留峰值、估算实际耗电及电力不足导致的停机时长。

### 果园根区水分

[果园根区工况](physical-ai/orchard-water-example.json) 将同一果园的 `fao56-weather` 日气象和 EPANET 实际出水通过 `daily-weather-to-orchard-root-zone` 与 `outlet-to-orchard-root-zone` 绑定给 `orchard-root-zone`。天气与供水均须覆盖请求窗口内每个完整 UTC 日。给定根深、田间持水量、萎蔫点、易利用储量比例、降雨径流与灌溉效率，逐日计算根区水分胁迫、分开的土壤蒸发和作物蒸腾、深层渗漏及收支。作物系数可整体给定或逐日输入。水量模型采用单根区，日内先入渗、后蒸散与排水。 [FAO-56 根区水量平衡](https://www.fao.org/4/X0490E/x0490e0e.htm)

使用 `phenology-to-orchard-root-zone` 时，省略手工 `coefficients`，用 `stageCoefficients` 示例为各阶段指定作物基础系数和土壤蒸发系数。工作台核对同一果园及完整 UTC 时段，按各阶段在每一天的实际时长计算日系数。根区报告逐日记录采用的系数。

规划时将示例的 `irrigationPlan` 并入根区输入。算法在逐日和总毛灌溉限额内搜索达到当日易利用水量阈值所需的最低毛灌溉量。用 `orchard-plan-to-outlet-demand` 将计划送入完整日步长的同一管网。目标出口的 `demandLps` 表示流量上限，省略该出口的 `demandFactors` 让计划填入。EPANET 回算压力约束下的交付量。由 `outlet-to-orchard-root-zone` 将实供量送入一份省略规划参数的根区作业，即可对照计划、提交和实供的差额。

### 近岸规则波传播

在本地米制世界登记 `coastal-transect` 资产，使用 `coastal-wave` 与 `--coastal-wave-json` 提交[近岸断面算例](physical-ai/coastal-wave-example.json)。节点根据有限水深色散关系计算波长和群速，按平行等深线进行折射及浅化，并以指定波高水深比限制破碎后的能流。结果含逐站波高、角度、沿断面能流与耗散。该模型适用于无流、规则波的一维断面工程算例，复杂地形与方向谱需要二维波浪模型。 [USACE 线性波浪色散参考](https://www.nap.usace.army.mil/Portals/39/docs/Civil/LBI/App-C-LEI-April-2016.pdf)

[潮位与近岸波浪联算](physical-ai/coastal-wave-tide-example.json) 使用 `tide-to-coastal-wave` 绑定港口节点的 `waterLevels`。断面基准水深向下为正，潮位以同一垂直基准向上为正，两者相加得到各站即时水深。工况要求相同的垂直基准和 UTC 起点。输出按潮位采样时刻记录波高、折射角、首个发生破碎耗散的离散站点和能流，断面计算止于首个水深低于 0.05 m 的站点。

[潮位、近岸波浪与泊位作业](physical-ai/coastal-wave-berth-example.json) 将 `port-tide` 的 `waterLevels` 和 `coastal-wave` 的 `tidalWave` 一起传入泊位作业的 `resultsFrom`。波况阈值针对断面最靠岸固定站的规则波高；相邻两个采样点均覆盖该站且均在阈值以内时，此段才进入候选窗口。作业取波况窗和吃水窗的交集，并要求整个操纵时段都能容纳，排队取得泊位后仍须满足这一条件。报告保留联合等待时间与每次准入的采样波高。该离散采样规则用于模拟作业排程，采样之间的实际波高峰值仍未知。

在 WGS84 世界中选择 `geodesic-coastal-wave`，断面各站给出 `latitudeDeg`、`longitudeDeg` 和相对海图基准的 `depthM`。GeographicLib 累加相邻站点的椭球距离，沿线传播仍采用平行等深线的近岸规则波模型。输出 CSV 携带站点经纬度。[船舶航程与港口潮浪工况](physical-ai/marine-coastal-berth-example.json) 让航程、潮位、地理断面及泊位使用同一世界版本，以实际模拟到港时刻、吃水和潮浪窗口共同决定工序开始时间。设置 `PANAI_GEODESIC_COASTAL_WAVE_PYTHON` 为含 GeographicLib 的 Python 解释器，可与航程求解器共用环境。

两个断面求解器都可用 `offshoreSpectrum` 替换 `offshoreWave`。[潮位与近岸波谱算例](physical-ai/coastal-spectrum-tide-example.json) 可直接提交到 `POST /api/v1/scenarios`。入射谱使用统一的带符号入射角，按频率递增排列 2 至 64 个互不重叠的频带。每带给出 `lowerHz`、`upperHz` 和 `densityM2PerHz`，求解以频带中心计算色散，以频带宽度积分方差。

断面表逐站给出谱显著波高、谱峰周期、谱峰分量相对岸向法线的传播角和沿断面能流。各频带的方差密度写入按频率编号的 `band1DensityM2PerHz` 等列，频带边界见摘要。显著波高为谱零阶矩平方根的四倍，谱峰按局部方差密度选取，同值时取最低频带。零能量时周期和角度为空。频带分别浅化与折射，触及设定的显著波高水深比上限时按同一比例衰减各频带能流。这是一维无流近似，破碎项采用统一缩放，适用于算例计算。[NOAA 波谱统计定义](https://www.ndbc.noaa.gov/faq/wavecalc.shtml)

潮位联算输出 `tidalSpectrum`，逐时摘要中的海况取自该时刻最后一个有效湿站，同时记录首个排除站和能流残差。现有泊位规则波阈值仍使用 `tidalWave`。

同一算例用 `coastal-spectrum-to-voyage` 将 WGS84 波谱接入指定船舶的指定航段。`legNumber` 从 1 开始，航段终点须落在断面固定岸端站，平台核对目的港、UTC 起点和完整运行时窗。海况在相邻采样点之间保持前值，岸端站缺测或出露时该绑定报错。输入的 `shorewardNormalBearingDeg` 从真北顺时针计，谱峰传播角以顺时针为正，两者相加再反转 180° 得到航程使用的波浪来向。选定航段使用船舶工况中声明的 `waveResponse`；算例中的波谱、潮位和响应表均为合成参数。

算例末端的泊位作业通过 `voyage-to-berth` 读取模拟到港时刻和吃水，再通过 `tide-to-berth` 使用同一港口的潮位，寻找满足龙骨下净空要求的 15 分钟连续操纵窗口。船舶在窗口允许且泊位可用时进泊，算例配置单泊位和 1 小时作业。波谱通过航程影响到港时刻，进泊准入由潮位和吃水决定。

### 民用卫星轨道与地面可见窗口

将 `PANAI_SATELLITE_ORBIT_PYTHON` 指向含 SGP4 与 Skyfield 的 Python 环境，在 WGS84 世界中登记 `satellite` 或 `spacecraft`。选择「SGP4 民用卫星轨道与地面可见窗口」，绑定卫星，再载入 [Vallado 公开基准工况](physical-ai/orbit-example.json)。在 `elements` 中填入 `tle` 两行元素，或在 `omm` 中填入 CelesTrak 风格的 OMM 字段对象。传播采用 WGS72 引力常量。起点以元素历元的相对秒指定，可计算最多 24 小时的单次窗口，起止均限制在历元前后七天内。 [Vallado 基准](https://celestrak.org/publications/AIAA/2006-6753/) · [OMM 字段](https://celestrak.org/NORAD/documentation/gp-data-formats.php)

在「结果对比」选择已完成作业，可下载 TEME 位置和速度 CSV、跨 ±180° 经线已切分的 WGS84 星下点 GeoJSON，以及地面可见窗口 JSON。窗口按指定站点、椭球高度和仰角门限计算，起止用时间样本之间的线性插值估计，边界截断单独标记。地面坐标和仰角使用 Skyfield 随包地球定向数据，适用于轨迹与几何可见性仿真。 [Skyfield 坐标与卫星接口](https://rhodesmill.org/skyfield/earth-satellites.html)

[卫星地影与阵列功率算例](physical-ai/orbit-illumination-example.json) 同时计算日照。将 `PANAI_ORBIT_EPHEMERIS` 指向绝对路径的本地 JPL SPK，`solarIllumination.ephemerisSha256` 需与该文件匹配。计算按球形地球和表观太阳圆盘部分遮挡，逐帧输出可见太阳比例、辐照度及本影窗口。可选的理想朝日阵列按面积和给定效率输出直流功率并积分可用电量。结果窗口边界由角度采样线性插值估计。 [JPL DE421 数据](https://naif.jpl.nasa.gov/pub/naif/generic_kernels/spk/planets/a_old_versions/de421.bsp) · [NASA 太阳辐照度](https://nssdc.gsfc.nasa.gov/planetary/factsheet/earthfact.html)

在同一世界登记电池包，从已配置阵列的轨道节点绑定 `arrayPower` 到 `battery`。电池模板省略 `periods`，并使用 `periodSeconds` 选择最多 128 个定功率区间。算法跨源采样边界按分段线性曲线积分，保留最后不足一个区间的时段。阵列功率按母线效率折算，再与常值或逐区间 `loadW` 求差。负载超过太阳输入时由电池放电，反之充电。 [PyBaMM 定功率工况](https://docs.pybamm.org/en/stable/source/api/experiment/experiment_steps.html#pybamm.step.power)

```json
{"node":"orbit","port":"arrayPower","adapter":"orbit-array-to-battery","parameters":{"satelliteId":"satellite-a","periodSeconds":300,"loadW":70,"solarBusEfficiency":1}}
```

[航天器在轨热响应工况](physical-ai/spacecraft-thermal-example.json) 使用 `spacecraft-thermal` 节点。设置 `PANAI_SPACECRAFT_THERMAL_PYTHON` 为含 SciPy 和 NumPy 的 Python 环境，节点绑定与轨道相同的卫星资产。轨道日照按能量守恒折算为每个热时段的平均辐照度，输出温度、吸收短波、内部热、其他环境热、净长波辐射及热量残差。模型用单一集中热容、给定的有效面积和辐射热沉，其他环境热可作为给定输入。 [NASA 航天器热平衡](https://www.nasa.gov/wp-content/uploads/2025/02/7-soa-thermal-2024.pdf)

```json
{"node":"orbit","port":"irradiance","adapter":"orbit-irradiance-to-thermal","parameters":{"periodSeconds":10}}
```

在热工况中添加 `thermostat`，给出 `startAtOrBelowK`、`stopAtOrAboveK`、`ratedElectricalPowerW` 与 `thermalEfficiency`。开关按温度事件求解，输出每次切换的时间、温度以及对应的负载时序。电池节点可绑定 `heaterLoad`，按母线效率与可选的 `basePowerW` 计算端功率并检查全时段可供电量。

```json
{"node":"thermal","port":"heaterLoad","adapter":"spacecraft-heater-to-battery","parameters":{"satelliteId":"satellite-a","busEfficiency":0.95,"basePowerW":20}}
```

将电池作业的 `supply` 绑定到另一个 `spacecraft-thermal` 节点可回放供电。回放模板仅提交 `schemaVersion` 和 `satelliteId`。工作台核对原热工况、加热负载、电池端功率和供电回执，在欠压事件时刻停止实际加热，继续求解温度与恒温器需求，并输出实际加热量和欠供量。

```json
{"node":"heater-pack","port":"supply","adapter":"spacecraft-cutoff-to-thermal","parameters":{}}
```

共用母线的电池节点用 `resultsFrom` 同时引用同一轨道节点的 `arrayPower` 和由该轨道辐照度驱动的热控节点的 `heaterLoad`。工作台核对卫星、星历及两份源摘要。时段边界保留原加热开关，阵列按区间积分，电池净功率为基础和加热负载折算值减去阵列送入母线的功率。电池回执按计划报告供电、充电和停止时刻。当前的欠压热回放适用于独立电池供热工况。

同一组 `resultsFrom` 也可提交至 `battery-sizing`。输入中使用 `parallelCandidates` 和 `minimumPackVoltageV`，由 PyBaMM 按同一净功率计划逐个求解候选并联数，输出最小可行组合与各候选失败原因。

选型完成后，可将 `selectedPack` 绑定到同一个电池资产的 `battery` 节点。复算输入只需 `schemaVersion` 和 `batteryId`，功率时序、初始条件及端电压下限均从选型结果读取。工作台核对选型输入与报告摘要，并对比最低端电压、停止时刻和供电结果。导出的 `selected-battery.json` 同样包含电压下限。

```json
{"node":"sizing","port":"selectedPack","adapter":"battery-selection-to-battery","parameters":{}}
```

```json
[
  {"node":"orbit","port":"arrayPower","adapter":"orbit-array-to-shared-bus","parameters":{"satelliteId":"satellite-a","periodSeconds":300,"basePowerW":70,"solarBusEfficiency":0.95,"loadBusEfficiency":0.95}},
  {"node":"thermal","port":"heaterLoad","adapter":"spacecraft-heater-to-shared-bus","parameters":{"satelliteId":"satellite-a"}}
]
```

### IFC 建筑热区与逐时负荷

配置含 IfcOpenShell、NumPy 和 Shapely 的 `PANAI_BUILDING_THERMAL_PYTHON`，设置 `PANAI_ENERGYPLUS_EXECUTABLE` 为 EnergyPlus 26.2 的绝对路径，再把 `PANAI_BUILDING_THERMAL_REGISTRY` 指向[算例模型登记表](physical-ai/building-thermal-registry.json)的绝对路径。登记表按相对路径和 SHA-256 锁定 [IFC 算例](physical-ai/building-thermal-example.ifc)。在工作台选择「IFC 建筑热区与 EnergyPlus 负荷」，绑定 `building` 或 `facility` 资产并载入[设计日工况](physical-ai/building-thermal-example.json)。 [EnergyPlus epJSON](https://energyplus.readthedocs.io/en/stable/schema.html)

热区取自明确提供几何的 IFC 空间边界。被选空间需要闭合的平面宿主围护。工况按关联构件 GlobalId 指定由外至内的热阻或实体材料，室内相邻面需有几何吻合的双向对应关系。设计日按指定站点、气象和温控条件运行。输出为理想系统的逐时供暖和制冷热负荷，涵盖围护、地面和太阳传热，并可加入运行工况。 [IFC 空间边界](https://standards.buildingsmart.org/IFC/RELEASE/IFC4/ADD2_TC1/HTML/schema/ifcproductextension/lexical/ifcrelspaceboundary.htm)

[含窗工况](physical-ai/building-window-example.json)使用 `IfcWindow` 的外部空间边界与 `ParentBoundary` 关联宿主围护。窗为共面的凸三角形或四边形，宿主若含内环，其几何须与各窗对应。按窗构件 GlobalId 提供 `windowGlazing` 中的整窗 U 值、太阳得热系数和可选可见光透射率。求解支持设计日与全年。「结果对比」提供逐窗太阳辐射透射量及窗口总得热、总失热的独立 CSV，窗口总得热已包含透射太阳辐射。 [IFC 二级空间边界](https://standards.buildingsmart.org/IFC/RELEASE/IFC4/ADD2_TC1/HTML/schema/ifcproductextension/lexical/ifcrelspaceboundary2ndlevel.htm) · [EnergyPlus 窗输出](https://energyplus.readthedocs.io/en/v26.2.0/guides/input-output-reference/1.10-group-thermal-zone-descriptiongeometry.html)

全年模式使用 [EPW 工况](physical-ai/building-annual-example.json)。在同一个登记表增加 `golden-tmy3`，其 `file` 填写 EnergyPlus 26.2 随带的 `USA_CO_Golden-NREL.724666_TMY3.epw` 在登记表目录下的相对路径，`sha256` 填写 `65041e11615dac66cfac8b2e3f83ea0297f42f20fc90ef3723a8241153a62e0b`。替换天气时登记相应的文件和摘要。模拟使用 EPW 的站点与时区，要求单个完整的逐时全年。闰年需要文件声明并包含 2 月 29 日，输出以当地标准时间的小时结束点标记，另列 UTC 偏移。 [EnergyPlus 天气格式](https://energyplus.readthedocs.io/en/v26.2.0/guides/interface-developer/6-weather-data.html) · [EnergyPlus 26.2 发布包](https://github.com/NatLabRockies/EnergyPlus/releases/tag/v26.2.0)

在「结果对比」可下载逐时负荷、IFC 实体映射、热负荷汇总和生成的 epJSON。全年汇总包含逐月与年度热量、各热区峰值及全楼同小时峰值。项目产物同时保存 EnergyPlus 的 SQLite 和求解日志。

[建筑运行工况](physical-ai/building-operations-example.json)通过 `operations.zones` 按空间 GlobalId 绑定人员和活动功率、照明、设备、渗风换气次数及送入理想空调系统的标准密度新风量。`operations.schedules` 指定各时段末小时与 0–1 运行比例，覆盖全天。冬夏设计日未单独配置时沿用工作日，假日沿用周末。设计日和全年均可下载逐时使用与通风 CSV。人员热量、照明与设备电耗、渗风和新风量单独计量，供暖制冷仍按理想系统热负荷报告。 [EnergyPlus 内部热源](https://energyplus.readthedocs.io/en/stable/guides/input-output-reference/1.14-group-internal-gains-people-lights-other-internal-zone-equipment.html) · [渗风与通风](https://energyplus.readthedocs.io/en/v26.2.0/guides/engineering-reference/8.3-infiltrationventilation.html)

#### 热泵耗电与电池供电

[热泵工况](physical-ai/building-heat-pump-example.json)在 `heatPumps.zones` 按 IFC 空间指定设备，每个设备提供供暖与制冷模式的室外温度、输出容量和 COP 性能表。逐时回放在表内线性内插，超出范围的对应模式不供热或供冷。可逆设备在同一小时分配运行时间，分别报告实际交付与未满足的冷热量、用电和待机能耗。照明和设备电耗取自原生运行条件。当前模型回放理想热负荷，设备性能由给定表决定，未满足负荷会留在账中。 [EnergyPlus 热泵性能参考](https://energyplus.readthedocs.io/en/v26.2.0/guides/engineering-reference/16.6-plant-loop-heat-pumps.html)

可选的 `electricalWindow` 将最多 128 个连续小时发布到 `electricalLoad` 结果端口。设计日指定 `designDay` 和代表该设计日零点的 UTC `startAt`，全年模式按 EPW 时区从年份起点计算。`startHour` 从零起算，`hours` 指定长度。工作台电池节点绑定目标电池，工况省略手写 `periods`，并使用以下结果绑定。电池回放计算供电量、端电压和截止时刻。

```json
{"node":"building","port":"electricalLoad","adapter":"electrical-load-to-battery","parameters":{"busEfficiency":0.94}}
```

### 配电网络与储能调度

将 `PANAI_POWER_GRID_PYTHON` 指向含 PyPSA 和 HiGHS 的环境。在工作台绑定 `power-grid`、`electrical-network` 或 `microgrid` 资产并载入[馈线算例](physical-ai/power-grid-example.json)。输入母线标称电压、馈线电抗和容量、发电成本与可用量、负荷及储能充放电效率，支持可选末端荷电量。模型采用线性有功潮流与逐区间成本优化，单列未供电量。 [PyPSA 线性调度](https://docs.pypsa.org/stable/api/networks/optimize/) · [储能模型](https://docs.pypsa.org/latest/user-guide/components/storage-units/)

配电节点可使用建筑热泵或泵站的 `electricalLoad`，在工作台将结果绑定至指定母线。两端 UTC 起点、持续时间和区间边界须一致。结果中可下载逐区间母线平衡、线路有功、发电和储能状态。

```json
{"node":"building","port":"electricalLoad","adapter":"electrical-load-to-grid","parameters":{"busId":"office"}}
```

[交流回算工况](physical-ai/power-grid-ac-example.json)通过 `acReplay` 配置单个平衡电源、带负荷母线的滞后功率因数和电压上下限，并逐条线路声明 `apparentCapacityKVA`。PyPSA 对线性调度决定的已供负荷与设备功率做平衡三相非线性交流回算，另报电压、无功、网损和平衡电源变化及越限。交流结果用于诊断既有调度方案，重新调度需另行求解。 [PyPSA 交流潮流](https://docs.pypsa.org/v1.4.0/user-guide/power-flow/)

### 工业换热与余热回收

将 `PANAI_HEAT_EXCHANGER_PYTHON` 指向含 CoolProp 和 NumPy 的环境，在工作台绑定 `heat-exchanger` 或 `process-equipment` 资产并载入[换热工况](physical-ai/heat-exchanger-example.json)。可选逆流 `counterflow` 或同向 `parallel`，按两侧流体、入口温度、压力及质量流量给定工况。用 `uaWPerK` 求出出口，或用 `targetColdOutletK` 反算所需传热能力。 [CoolProp 物性接口](https://coolprop.org/coolprop/HighLevelAPI.html)

目前支持恒压、稳态的单相水、空气与氮气。两侧焓差独立核对能量闭合。温度曲线以热侧累计换热量占比为坐标，并保留采样最小温差和进出口状态，可在「结果对比」下载 CSV 与摘要。相变和压降需要专门模型。 [换热基础公式](https://engineering.purdue.edu/ME/Graduate/OnCampus/Exams/Heat_Transfer_Area_Exam_Equation_Sheet.pdf)

串联设备时，将上游 `outlets` 绑定到下游的 `stream-to-hot-inlet` 或 `stream-to-cold-inlet`，例如 `{"node":"recovery","port":"outlets","adapter":"stream-to-hot-inlet","parameters":{"outlet":"cold"}}`。下游工况省略该侧入口并绑定另一台换热器。作业按已归档的出口状态传递流体、温度、压力和质量流量，并记录来源摘要。

[流股分流、旁通和汇流工况](physical-ai/fluid-manifold-example.json) 以现有换热器的温水出口为起点。`PANAI_FLUID_MANIFOLD_PYTHON` 可使用与换热器相同的 CoolProp 和 NumPy 环境。使用 `exchanger-outlet-to-manifold` 将上游冷侧或热侧出口送入 `fluid-manifold`。分流器按比例分配质量流量，并保持各支路的温度、压力及比焓。下一设备可通过 `manifold-branch-to-hot-inlet` 或 `manifold-branch-to-cold-inlet` 取流。汇流器用多结果绑定接收经过换热的支路和旁通支路，分别选择 `exchanger-outlet-to-manifold` 或 `manifold-branch-to-inlet`。同一汇流器的入口名称及源出口均须唯一。

汇流按绝热、无轴功、同流体单相求解，出口压力由工况给定且不高于任一入口压力。CoolProp 以质量加权比焓及压力反算温度，回执逐项记录流量、焓流与残差。分配的流量、给定的压力与设备路径作为稳态工况边界。 [CoolProp 焓与压力物性求值](https://coolprop.org/coolprop/HighLevelAPI.html)

同一流股接口支持 `pump` 和 `throttle`。水泵用进口熵和目标压力求等熵焓升，再按等熵效率与电机效率核算轴功、电功和电机损耗。单相节流使用给定较低出口压力与进口比焓反算下游状态。泵和节流分别发布 `pumped`、`throttled` 流股，可继续送入换热作业。

泵工况可设置 `maximumElectricalPowerW`。在给定质量流量下，求解器按电功上限反算可达到的出口压力，并报告与目标压力的差额。

在泵输入中加入 [配电工况](physical-ai/fluid-pump-power-example.json) 的 `pumpClock`，由 `electricalLoad` 给同一 UTC 时钟的 PyPSA 电网提交分时需电。重放节点以 `grid-supply-to-fluid-pump` 读取 `fluidPumpSupply` 或 `sharedSupply`；输入仅给 `schemaVersion`、`manifoldId`，工作台按摘要恢复原泵及原始入口。重放结果 `pumpProfile` 保存每个窗的实耗电功、可达压力及比焓。下游换热输入使用 `pump-window-to-hot-inlet` 或 `pump-window-to-cold-inlet`，显式选择操作窗及最低进口压力。压力不足的流股在换热执行前被拒绝。固定流量模型的零电功窗口代表保持进口压力的流股边界。

[实际出水与分时换热工况](physical-ai/hydraulic-heat-example.json) 使用 EPANET 管网、水泵曲线和 PyPSA 供电重放。在已有 `outlets` 中选择 `processOutlets`，逐个原生事件发布偏移、持续时间、有效供水时间、压力水头和体积。通过 `hydraulic-process-to-heat` 将指定网络、出口及可选时间片送入 `hydraulic-heat`。给定进水温度、现场参考气压和另一侧工况，按水头换算绝对压力，并用 CoolProp 密度把实际出水换算成质量流量。没有供水、压力或流量不足的时段只记录状态。满足入口要求的时段由 CoolProp 计算换热，能量按实际供水时长累计。管网与换热按单向、分段稳态耦合。 [EPANET 水头与流量单位](https://usepa.github.io/EPANET2.2/back_matter.html)

在 `hydraulic-heat` 的 `heat` 端口选定有服务的时段，通过 `hydraulic-heat-interval-to-hot-inlet` 或 `hydraulic-heat-interval-to-cold-inlet` 接入另一台换热器。传递的字段包含源时段、有效供水时间、压力、流量和比焓。没有服务的时段无法成为下游入口。

[余热蓄热工况](physical-ai/thermal-buffer-example.json) 通过 `hydraulic-heat-to-buffer` 接入 `hydraulic-heat` 的冷侧放热资源。适配器只在有效供水时段使用给定回收比例和冷侧出口温度。水箱使用集中热容、充放热侧换热能力、最小充热温差、最高水温和环境散热参数。负荷逐段给定所需热功率与最低送热温度。求解器在温度跨越换热限制时分段解析推进，分别记录蓄热、放热、未接收余热、未满足负荷及环境换热。停泵时仅依此前存热和当前环境边界供热。水箱采用充分混合模型。 [EnergyPlus 混合水箱能量方程](https://bigladdersoftware.com/epx/docs/26-1/engineering-reference/water-thermal-tanks-includes-water-heaters.html)

将示例的 `sizing` 并入水箱作业，可在所列候选热容中搜索满足总缺供和断热时段缺供上限的最小档位。各方案使用相同初温、温度上限、换热能力及工况。回执给出所有候选的缺供量。在均不满足条件时，回执标为不可行，并保留偏离约束最小的试算。

水箱可用 `thermal-buffer-resume` 读取同一资产的 `checkpoint`，并与下一段 `hydraulic-heat-to-buffer` 绑定一起提交。续算输入省略 `tank.initialK` 和 `sizing`。工作台及求解器核对水箱身份、时间连续性和物理参数摘要，恢复上一窗末温。

[辅助电热工况](physical-ai/auxiliary-heat-example.json) 使用较小水箱作为缺供案例，在水箱作业打开 `publishShortfall`。用 `buffer-shortfall-to-auxiliary-heat` 把 `heatShortfall` 送至辅助电热设备。求解器保存水箱原始分段解析的缺热曲线，并在同一 UTC 电力时钟上按窗取峰值，结合效率和额定电功率预留。通过 `electrical-load-to-grid` 将 `powerReservation` 交给 PyPSA，使用 `grid-supply-to-auxiliary-heat` 按实供重放，重放输入只填写 `schemaVersion`、`heaterId`。每个物理时刻补热受瞬时缺口、额定功率和实供约束，结果区分峰值预留、实际耗电、转换热损和剩余缺供。辅热直供负荷。 [PyPSA 分时配电](https://docs.pypsa.org/latest/api/networks/optimize/)

电热设备的 `maximumDeliveryK` 定义它能提供的最高送热温度。若负荷所需最低温度更高，该段缺口计入 `temperatureBlockedJ`，无需申报电功。

### 矿石磨矿与闭路分级

在工作台绑定 `ore-concentrator` 或 `mineral-processing-plant` 资产，载入[双组分矿石算例](physical-ai/mineral-processing-example.json)。粒径区间以微米为单位，由细到粗排列。各组分的给矿质量分数合计为 1。磨矿矩阵的每一行表示该母粒径档在一次通过磨机后的质量分配，按细档到本档排列，行内合计为 1。分级机按各粒径档的返回比例把粗料送回磨机。求解逐档计算磨机给料、排料、返料和产品，并分别闭合各组分的固体质量。 [Metso 磨矿分级系统](https://www.metso.com/portfolio/grinding-classification-system/)

工况输入各时段的计划给矿，以及磨机和分级机允许通过的总固体量。返料占用处理能力，超出能力的新矿量单独列出。回执给出给矿 F80、产品 P80 和各组分产量，粒径百分位数在档内按对数插值。若提供 Bond 功指数，可计算适用粒径范围内的基准比能耗。实际仿真负载按工况输入的每吨设备通过量电耗及辅助功率计算。 [GMG Bond 能效指南](https://gmggroup.org/wp-content/uploads/2024/07/GUIDELINE__Determining-the-Bond-Efficiency-of-Industrial-Grinding-Circuits_2021.pdf)

**湿法工况。** [湿法选矿算例](physical-ai/mineral-wet-example.json)按磨机内的固体质量分数求循环水量，分别计算分级回水、产品脱水回水、产品带出水和外部补水。外部补水不足时降低当期给矿量，以保持给定的矿浆浓度。补水泵电耗可按每立方米计入负载。模型采用干基给矿、各时段稳态的固体循环和固定脱水回收比例。 [Metso 浓密与回水](https://www.metso.com/insights/blog/mining-and-metals/beginners-guide-to-thickeners/)

**延迟回水与库存。** [回水池算例](physical-ai/mineral-buffer-example.json)在 `water.buffer` 设置水池容量 `capacityM3`、期初库存 `initialM3` 和脱水延迟 `returnDelaySteps`。脱水出水在指定时段后到账，先进入有容量限制的回水池。每时段优先使用池水，再从外部补水；超出池容的到账水单独计为溢流。`mineral-water-balance.csv` 保存库存、到账、取水、溢流和在途水。期末未到账水计入余额。配电重放从同一期初库存计算，减产会减少后续到账水。该工况把脱水滞后表示为固定时段延迟，浮选回收率需要独立模型。

**回水池续算。** 工作流可把上一工况的 `returnBuffer` 传给同一选矿线的下一工况。下一工况的 UTC 起点使用上一工况的结束时刻，步长、池容和回水延迟保持一致。`water.buffer` 只填写 `capacityM3` 和 `returnDelaySteps`，期初库存和逐时段在途水由上游回执提供。

```json
{"node":"grind","port":"returnBuffer","adapter":"mineral-buffer-resume","parameters":{}}
```

`mineral-return-buffer.json` 保存期末库存和按到账时段排列的在途水。队列第一项在下一工况首时段到账。工作台保存回执摘要，时钟重叠或断开时拒绝续算。

**矿井抽排水供选矿。** 在 MODFLOW 上游工况配置抽水井及 `dewateringPower`，选矿节点使用同一 UTC 起点和总时长，并省略 `water.makeupAvailableM3h`。按选定井的原生抽水预算设置可用比例，工作台据此下发每时段补水上限并记录来源。示例的 75% 是工况给定的可用比例，水质与处理工艺需要另行评估。 [MODFLOW 井流量预算](https://modflow6.readthedocs.io/en/latest/_mf6io/gwf-wel.html)

```json
{"node":"wells","port":"balance","adapter":"dewatering-to-mineral","parameters":{"domainId":"mine-aquifer","wellIds":["west-extraction"],"usableFraction":0.75}}
```

**供电约束重放。** 电网节点使用相同 UTC 起点、时段长度和时段数。先用 `{"node":"grind","port":"electricalLoad","adapter":"electrical-load-to-grid","parameters":{"busId":"plant"}}` 接收选矿负载，再新增一个依赖电网节点、绑定原选矿线的磨矿节点。该节点的工况填写 `{"schemaVersion":1,"plantId":"concentrator-a"}`，结果绑定使用以下配置。

```json
{"node":"grid","port":"mineralSupply","adapter":"grid-supply-to-mineral","parameters":{}}
```

工作台读取原工况快照和时段配电额度，依次限制机械通过量、外部补水和用电，同时报告各约束造成的未处理矿量。时段可供功率低于辅助功率时，选矿线当期停产。粒径转移系数保持工况给定值。 [PyPSA 调度](https://docs.pypsa.org/latest/user-guide/network-optimization/)

### 地层与裂隙渗流

将 `PANAI_GROUNDWATER_PYTHON` 指向含 FloPy 和 NumPy 的环境，并将 `PANAI_MODFLOW6_EXECUTABLE` 指向 MODFLOW 6 的绝对路径。在工作台绑定 `aquifer`、`groundwater-domain` 或 `subsurface-domain` 资产，载入[承压含水层工况](physical-ai/groundwater-example.json)。工况使用米、秒和立方米，输入各地层厚度、三向导水率、侧边定水头及可选抽注水井。井单元从零开始，以层、行、列定位，负流量表示抽排。未指定的边界为无流边界。 [MODFLOW 6 地下水流动包](https://modflow6.readthedocs.io/en/6.8.1/_mf6io/gwf-npf.html)

水平裂隙在指定层的矩形单元范围内，按平行板立方律折算沿层导水能力，并保留基质垂向导水率。当前模型求解稳态全饱和承压渗流。工作台可下载水头、孔隙水表压、达西比流量和各边界的水量预算，并保留 MODFLOW 原生二进制水头和预算。 [USGS 裂隙渗流](https://pubs.usgs.gov/publication/70012048)

钻孔建模使用[钻孔地层算例](physical-ai/borehole-geology-example.json)。将 `PANAI_BOREHOLE_GEOLOGY_PYTHON` 指向含 SciPy 和 NumPy 的运行环境，在工作台绑定 `geological-model` 资产。输入采用共同的顶到底层序，钻孔记录孔口高程及各层底板距孔口的深度。当前以网格西南角为局部坐标原点，拒绝凸包之外的网格和交叉层序。

下游 MODFLOW 工况沿用相同平面网格和层序 ID，保留三向导水率，省略 `grid.topM` 及各层 `thicknessM`。使用下方绑定将各列的地表与层底传给原生求解器，工作台按产物摘要记录来源。模型采用钻孔凸包内的线性分片插值。 [SciPy 三角网插值](https://docs.scipy.org/doc/scipy/reference/generated/scipy.interpolate.LinearNDInterpolator.html)

```json
{"node":"geology","port":"layerGrid","adapter":"geology-grid-to-groundwater","parameters":{}}
```

在[矿井抽排算例](physical-ai/groundwater-pumping-example.json)中，`dewateringPower` 为每口抽排井指定排放水头、附加水头损失、泵效率和电机效率。泵耗取自 MODFLOW 原生井流量与井单元水头，外推到给定持续时间，作为单区间稳态功率发布。工作台可将 `electricalLoad` 绑定配电母线或电池，配电起点和总持续时间应与抽排窗口一致。当前计算使用井单元水头，井损可作为附加水头损失输入。 [美国能源部泵系统手册](https://www.energy.gov/sites/prod/files/2014/05/f16/pump.pdf)

### PhysicsNeMo 地下水代理

脚本 [train-groundwater-fno.py](scripts/train-groundwater-fno.py) 通过 PanAI 调用 MODFLOW 6 生成训练与留出工况，用 PhysicsNeMo 2.3 的 FNO 训练。调用格式为 `python scripts/train-groundwater-fno.py ENGINE OUTPUT`。输出目录包含按 SHA-256 登记的权重以及留出误差和线性基线。同一网格支持单层稳态承压流、东西两侧定水头及其余边界无流。

设置 `PANAI_PHYSICSNEMO_GROUNDWATER_PYTHON` 指向 PhysicsNeMo 环境，设置 `PANAI_PHYSICSNEMO_GROUNDWATER_REGISTRY` 指向生成的 `registry.json`。将 `groundwater` 的 `headReference` 端口绑定到同一世界资产上的 `physicsnemo-groundwater` 节点。预测输入为导水率和边界条件，MODFLOW 原生水头用于评估。工作台归档水头场、米制误差、原生来源和模型摘要，并拒绝训练集内的评估工况或超过给定 RMSE 的结果。 [PhysicsNeMo FNO](https://docs.nvidia.com/physicsnemo/latest/physicsnemo/examples/cfd/darcy_fno/README.html)

```json
{"node":"native-flow","port":"headReference","adapter":"groundwater-head-to-physicsnemo","parameters":{}}
```

下游 `--groundwater-fno-json` 模板包含 `schemaVersion`、`domainId`、`modelId` 和 `maximumRmseM`。

### KiCad 与 ngspice 电路瞬态

将 `PANAI_NGSPICE_EXECUTABLE` 指向 ngspice 的绝对路径。在工作台绑定 `circuit` 或 `electronic-board` 资产，载入[RC 滤波算例](physical-ai/circuit-example.json)。目前支持电阻、电容、电感，以及直流或分段线性的独立电压源与电流源。全部输入值使用 SI 单位，固定采样上限由求解工况给定，输出保留 ngspice 自适应时间点。 [ngspice 用户手册](https://ngspice.sourceforge.io/docs/ngspice-manual.pdf)

KiCad 入口使用 `kicad-cli sch export netlist --format kicadxml` 生成 XML，并以相对路径和 SHA-256 登记在 `PANAI_CIRCUIT_REGISTRY` 指定的 JSON 中，例如 `{"logic":{"file":"logic.xml","sha256":"…"}}`。工况的 `kicadNetlistId` 选择待导入的 R、C、L 器件，`groundNet`、电源和探针可按原网名引用。工作台可下载电压与电压源电流波形、生成的 SPICE 网表与原生日志。 [KiCad CLI](https://docs.kicad.org/master/en/cli/cli.html)

[交流扫频工况](physical-ai/circuit-ac-example.json)用 `acSweep` 选择线性、每十倍频程或每倍频程取样。独立源可分别给定直流偏置、小信号幅值和相位。输出包含各电压与电流的实部、虚部、幅值及相位，零幅值的相位留空。[二极管工况](physical-ai/circuit-diode-example.json)展示显式输入的饱和电流、理想因子、串联电阻与结电容。 [ngspice 手册](https://ngspice.sourceforge.io/docs/ngspice-manual.pdf)

### 器件与电路板温升

[电路板温升工况](physical-ai/board-thermal-example.json) 在 ngspice 瞬态输入中用 `heatLoads` 选择定值电阻及热交换步长。求解归档器件两端的原生电压，在每个交换窗内按线性电压插值积分 (V^2/R)。用 `circuit-heat-to-board` 将 `resistorHeat` 绑定至同一板资产的 `board-thermal`，在 `nodesByResistor` 指定器件与热节点的映射。板级求解器使用 NumPy 推进热容、节点间导热和对环境散热，输出温度时序、按采样时刻估计的最高温度以及热量收支。该链路采用窗内平均功率与给定集中参数模型。 [ngspice 电阻与瞬态参考](https://ngspice.sourceforge.io/docs/ngspice-manual.pdf)

`board-temperature-to-circuit` 可将末端采样温度送回同一板的 ngspice 作业。为指定电阻提供热节点、参考温度和线性温度系数，回放按 (R=R_{mathrm{ref}}[1+alpha(T-T_{mathrm{ref}})]) 生成运行时网表。KiCad 登记原件仍保留，回执记录参考阻值、修正阻值及依赖产物摘要。本回放在整个电路工况内使用固定温度快照。

将示例的 `interlockStudy.policy` 作为热作业的 `interlock`，并为传感器节点设定散热能力。达到跳闸温度时，下一时间窗停止 `gatedSourceIds` 的热输入，导热和散热继续。自动模式要求冷却到复位温度并满足最短停机窗数，锁定模式保留停机状态。再通过 `thermal-interlock-to-circuit` 读取同一板的 `interlock`，重新计算电流、器件热和温升。默认回放把指定直流源设定值归零；配置 `seriesSwitch` 时，ngspice 在电压源供电路径上串联有限通断电阻的开关，保留电容放电及余热。此回放采用已归档的开关时序。 [热保护滞回机制示例](https://www.ti.com/product/TPS65287) · [ngspice 分段线性源与开关](https://ngspice.sourceforge.io/docs/ngspice-manual.pdf)

在瞬态输入加入 `"threshold":{"probe":"output","risingV":3.3,"fallingV":1.7,"initialState":0}`，即可按滞回门限从原生电压样本取得阈值事件。越过时刻用相邻样本线性插值，向上量化到皮秒。将 `PANAI_VERILATOR_EXECUTABLE` 指向本机 Verilator，在工作台绑定 `digital-logic` 或 `controller` 资产并载入[数字输入工况](physical-ai/digital-input-example.json)。数字节点按固定周期采样，并原生执行随引擎交付的两级同步和去抖模块。当前按理想时钟采样，结果保留输入、同步值和滤波输出。 [Verilator 模型接口](https://verilator.org/guide/latest/connecting.html)

```json
{"node":"analog","port":"thresholds","adapter":"thresholds-to-logic","parameters":{}}
```

### 纺织批次干燥

将 `PANAI_TEXTILE_DRYING_PYTHON` 指向含 CoolProp 和 NumPy 的环境，绑定 `textile-dryer` 或 `process-equipment` 资产，并载入[布料干燥算例](physical-ai/textile-drying-example.json)。干基含水率为水质量除以干布质量。输入包括布料质量与热容、初始和目标含水率、进风温湿度、干空气质量流量及设备传热和功耗参数。 [CoolProp 湿空气物性](https://coolprop.org/fluid_properties/HumidAir.html)

[布片悬垂与接触工况](physical-ai/cloth-example.json) 使用 MuJoCo 原生二维弹性体。将 `PANAI_MUJOCO_CLOTH_PYTHON` 指向含 MuJoCo 4.0.1 和 NumPy 的环境，绑定本地笛卡尔世界中的 `cloth-panel`、`textile-panel` 或 `garment-panel`。工况给定长度、宽度、面密度、厚度、杨氏模量、泊松比、阻尼和固定边；地面与固定箱体可作为接触边界。轨迹输出包括原生拓扑、顶点状态、边长应变、夹具法向接触力和末态 OBJ。当前使用各向同性弹性壳，报告极值按采样窗统计。 [MuJoCo 柔性体、接触和固定节点接口](https://mujoco.readthedocs.io/en/stable/XMLreference.html)

使用 `textile-batch-to-cloth` 时，将干燥工况的 `batch.destinationFacilityId` 设为目标布片资产 ID，布片输入省略 `panel.arealDensityKgM2`。适配器只接收已放行的批次，通过 `batchId` 与显式的 `dryPanelMassKg` 核对样片质量，再按批次干基含水率和布片面积计算湿态面密度。湿度效应在本工况中通过质量传递，弹性与阻尼使用布片材料输入。

[布片位移拉伸工况](physical-ai/cloth-tensile-example.json) 用 `grip` 在未固定的边施加线性位移，达到指定位置后保持。MuJoCo 使用运动学夹具及原生连接约束求反力。轨迹分别给出指令位移、边缘实际位移、跟踪误差、反力和边长应变。工况用 `gravityMps2: 0` 单独观察位移拉伸。 [MuJoCo 运动学夹具与约束](https://mujoco.readthedocs.io/en/stable/XMLreference.html)

[裁片缝合工况](physical-ai/garment-example.json) 在同一 MuJoCo 环境运行 `mujoco-garment`。将 `PANAI_MUJOCO_GARMENT_PYTHON` 指向含 MuJoCo 4.0.1 和 NumPy 的环境，在本地笛卡尔世界绑定 `garment` 或 `textile-assembly`。各裁片分别提供三角网格、材料、固定点；每条缝线使用两条按顺序对应的边界节点链，验证初始摆位间距。MuJoCo 用原生站点连接约束计算缝线反力。可单独指定裁片间接触、裁片自接触和地面接触。模型产物包括可重读的 native MJCF、逐裁片拓扑、缝隙和反力时序以及分组 OBJ。 [MuJoCo 原生柔性网格与连接约束](https://mujoco.readthedocs.io/en/latest/XMLreference.html)

[GarmentCode 曲边版型工况](physical-ai/garment-pattern-example.json) 可直接提交到同一求解器的 `--garment-json`。使用 `garmentCode.specification` 提供原始版型 JSON，再指定米制采样间距、逐裁片材料、原始固定角点和允许的初始缝距。版型导入需要求解器 Python 环境可加载 Shapely 2.1+ 和 GEOS 3.10+。当前支持 1 至 8 块单轮廓裁片，每块轮廓可以包含直线、圆弧和二次或三次贝塞尔曲线。引擎将 Y 向上的摆位转换为工作台 Z 向上，按两边弧长采样并保留原始边与缝线编号。`garment-rest-mesh.json` 的 `importedPattern` 提供映射。 [GarmentCode](https://github.com/maria-korosteleva/GarmentCode) · [Shapely 约束三角化](https://shapely.readthedocs.io/en/stable/reference/shapely.constrained_delaunay_triangles.html)

[静态人台悬垂工况](physical-ai/garment-drape-example.json) 通过 `fixtures` 组合椭球、胶囊和箱体。椭球及箱体由米制中心、半轴或半尺寸及可选 WXYZ 单位四元数定义。胶囊由米制两端点和半径定义。轨迹记录各部件的逐帧接触和法向力，摘要汇总接触帧数及峰值采样力，静止网格带有原始部件参数。可使用同一人台比较版型、缝线与材料变化。

在工作台「结果对比」打开「裁片应变图」，选择裁片及拉伸或压缩。颜色显示末态在参考裁片平面上的分布，描边标出采样时序的峰值三角形。峰值附时刻、三维重心及与三角形共享边的缝线和源版型边编号。结果端口 `strain` 的 `garment-strain.json` 和 `garment-state.jsonl` 的 `membraneStrain` 均按同一裁片拓扑排列，字段依次为最大和最小 Green–Lagrange 面内主应变及当前面积与参考面积之比。 [有限变形和 Green–Lagrange 应变](https://ocw.mit.edu/courses/res-2-002-finite-element-procedures-for-solids-and-structures-spring-2010/resources/lecture-3-1/)

使用[样衣质检规程示例](physical-ai/garment-inspection-example.json) 添加 `garment-inspection` 节点。节点依赖 `mujoco-garment`，两者绑定同一服装资产并通过下面的 `resultFrom` 传递摘要及其 SHA-256。配置包含全局拉伸和压缩主应变上限、末态缝距上限与采样峰值缝线反力上限，可针对裁片或缝线覆盖，并声明必需缝线、仿真时长与采样间隔要求。门限包含边界值。示例门限用于演示仿真判定。

```json
{"node":"drape","port":"garment","adapter":"garment-to-inspection","parameters":{}}
```

工作台「结果对比」展示规程版本、判定及超限和缺项。JSON 保留逐项数值和位置，CSV 便于汇总。判定为不合格时节点仍发布结果供设计返修。

使用[样衣产线模板](physical-ai/garment-production-example.json) 添加 `operations` 节点并绑定产线设施。适配器 `garment-inspection-to-production` 读取质检节点的 `inspection` 端口，按判定选取通过或返修工序。每个样衣实例使用独立 `sampleId`。`readyAtSeconds` 是产线的相对时钟，工单和逐工序事件在 SimPy 模拟中生成。

```json
{"node":"quality","port":"inspection","adapter":"garment-inspection-to-production","parameters":{"garmentId":"garment-pattern-demo","sampleId":"sample-001","readyAtSeconds":15,"passRecipe":[{"station":"finish","durationSeconds":20},{"station":"pack","durationSeconds":10}],"failRecipe":[{"station":"repair","durationSeconds":40},{"station":"reinspect","durationSeconds":15}]}}
```

将[基准悬垂](physical-ai/garment-drape-example.json)和[返修版悬垂](physical-ai/garment-drape-rework-example.json)分别求解，并使用同一[质检规程](physical-ai/garment-inspection-example.json)完成两个质检节点。向 `garment-revision` 节点提交[版号配置](physical-ai/garment-revision-example.json)，绑定同一服装资产并在 `resultsFrom` 指定两份质检。比较要求同一规程、人台、支撑、接触设置、求解器与采样条件。JSON 和 CSV 输出逐项数值变化和判定变化，JSON 还记录裁片几何、缝线和材料变更。工作台可回查两份原始质检。

```json
[
  {"node":"before-check","port":"inspection","adapter":"garment-baseline-inspection","parameters":{}},
  {"node":"after-check","port":"inspection","adapter":"garment-candidate-inspection","parameters":{}}
]
```

需要将比较后的候选版排入样衣线时，将 `garment-revision` 的 `revision` 端口以 `garment-revision-to-production` 绑定到 `operations`。在样衣工单参数中增加 `candidateRevision`，值必须等于比较报告的候选版号。排程前工作台重读比较报告及两份原始质检、核对 SHA-256，并按候选判定选择通过或返修工序。`operations-garment-orders.json` 保留两版版号、三份证据摘要、计划工序及实际模拟开始和结束事件。

### 肌骨工程仿真

使用[六肌肉肘关节工况](physical-ai/myohub-elbow-example.json)运行 `myohub-elbow`。先执行 `python3 physical-ai/myohub_elbow.py --fetch /绝对路径/新模型目录` 下载并验证固定版本模型，将 `PANAI_MYOHUB_ELBOW_MODEL_ROOT` 指向该目录，`PANAI_MYOHUB_ELBOW_PYTHON` 指向装有 MuJoCo 4.0.1 和 NumPy 的解释器。工作台在本地笛卡尔世界中绑定 `musculoskeletal-elbow` 资产，提交 `--myohub-elbow-json` 工况。运行时从本地已验证的模型数据加载。 [固定版本 MyoHub 模型](https://github.com/MyoHub/myo_sim/blob/5cd36ee4d823bced6cbd7c02424458ed0fefb2b2/myo_sim/models/legacy/elbow/myoelbow_1dof6muscles.xml)

各段按原生步长给定恒定肌肉输入和可选外加关节力矩，省略的肌肉输入取零。结果提供关节角度、角速度、肌肉力矩与平衡残差，以及各肌肉的激活、张力、路径长度和关节力矩贡献。段切换时，状态仍对应原生时间，输出标记此后生效的控制段。模型用于工程与研究算例。 [MuJoCo 动力学与驱动器](https://mujoco.readthedocs.io/en/latest/computation/index.html)

[肘关节逆动力学工况](physical-ai/myohub-elbow-inverse-example.json) 可通过 `myohub-elbow-inverse` 和 `--myohub-elbow-inverse-json` 提交，使用同一模型与 Python 环境。可提交逐点 `samples` 或带采样周期的 `waypoints`。后者采用五次插值，在每个段内检查角度、速度、加速度极值。每个点按给定状态计算所需净力矩，并输出扣除该姿态肌肉力矩后需施加的外力矩。可选的 `activations` 是各点共同使用的固定激活值。报告提供瞬时外力功率，以及将外力矩输入正向求解时的加速度回代误差。 [MuJoCo 逆动力学 API](https://mujoco.readthedocs.io/en/latest/APIreference/APIfunctions.html#mj-inverse)

同一世界资产可在工作台直接复算正向结果。逆向节点仅提交 `schemaVersion` 与 `elbowId`，在 `dependsOn` 加入正向节点，并用以下 `resultFrom` 绑定。轨迹有超过 128 帧时，用零起始的 `firstFrame` 与不超过 128 的 `frameCount` 选择窗口。复算保留原时间、控制和实际激活，逐帧输出恢复的外力矩与原始值之差，并记录源轨迹 SHA-256。模型文件清单和 MuJoCo 版本须一致。

```json
{"node":"forward","port":"kinematics","adapter":"elbow-forward-to-inverse","parameters":{}}
```

### 食用菌房热湿与通风

[食用菌房工况](physical-ai/mushroom-room-example.json) 使用 `mushroom-room` 与 `--mushroom-room-json`。把 `PANAI_MUSHROOM_ROOM_PYTHON` 指向已有 CoolProp 环境，在工作台绑定 `mushroom-room` 或 `indoor-farm-room`。批次按区间声明已知的热、水汽和二氧化碳负荷，物种可标识平菇和木耳。每个室外时段可指定自然渗风、风机用电上限和有符号的设备显热。单区均匀空气模型输出逐时收支、凝水、末态环境及风机用电时序。示例使用合成设施输入。 [EnergyPlus 区域热湿平衡](https://energyplus.net/assets/nrel_custom/pdfs/pdfs_v25.1.0/EngineeringReference.pdf)

计算在每个区间内先推进热和水汽，再按区间末态饱和条件计算凝水及潜热回流。逐时 CSV 的水、热和 CO₂ 残差对应这套离散模型。供电上限按指定风机压差及效率换算成可提供的风量。

配电作业可用 `electrical-load-to-grid` 绑定菌房的 `electricalLoad`，将模拟风机用电写入指定母线。两个节点使用相同的 UTC 起点和区间时钟。

菌房限供回放节点提交 `{"schemaVersion":1,"facilityId":"edible-room-a"}`，绑定同一菌房资产并依赖产生供电结果的配电节点。工作台以经过校验的原工况重算温度、湿度、CO₂ 和凝水。共享馈线也可使用 `sharedSupply`，按菌房资产取对应分配。

```json
{"node":"grid","port":"mushroomRoomSupply","adapter":"grid-supply-to-mushroom-room","parameters":{}}
```

相邻时段可通过 `mushroom-room-state-resume` 绑定前一菌房作业的 `state`。后段省略 `initial`，`startAt` 取前段的 `nextStartAt`。工作台校验同一菌房资产、干空气质量、热容和压力，直接继承温度、含湿量与 CO₂。后段可提交新天气、批次时段和风机计划。

```json
{"node":"first-window","port":"state","adapter":"mushroom-room-state-resume","parameters":{}}
```

区域气象的 `siteWeather` 也可绑定到菌房。气象站样点使用菌房资产 ID 和世界水平坐标，`frameId` 与世界原点一致。每个菌房区间从同长度的气象起始采样读取室外温度及相对湿度，`solarGainAreaM2` 将短波辐射折算为室内显热。使用气象绑定时省略区间内手填温湿度及太阳得热，CO₂ 和风机安排仍按区间给定。需同时继承状态时将两条绑定放入 `resultsFrom`。

```json
{"node":"weather","port":"siteWeather","adapter":"site-weather-to-mushroom-room","parameters":{"solarGainAreaM2":0.2}}
```

[菌房、屋面光伏与配电联算](physical-ai/mushroom-room-solar-grid-example.json) 提供可直接提交的 `world` 和 `workflow`。将 `world` 保存到项目，提交 `workflow` 时填写该项目的 `projectId` 和保存返回的 `worldRevision`。菌房和光伏使用同一份气象归档。菌房以区间起点保持室外边界，光伏积分每个区间的可用出力。馈线同时接收风机需求与光伏可用量，最后一个节点把按区间实际分配的供电回写到原菌房工况。该示例使用合成天气与本地馈线。

要模拟凝水收集，将菌房的 `condensate` 绑定到 `tank-loop` 节点。水箱模板同一 UTC 起点和区间长度，水箱时窗要覆盖最后一个收集时段，每段省略 `inflowM3PerHour`。凝水在生成区间结束后计入下一时段的入流。同一源分给多个水箱时，总捕集比例不得超过 100%。回执保留凝水总量、捕集量、未捕集量和换算后的体积。

```json
{"node":"room","port":"condensate","adapter":"mushroom-condensate-to-tank","parameters":{"facilityId":"edible-room-a","captureFraction":0.8,"liquidDensityKgM3":998}}
```

### 三维软体压入

[弹性样块压入工况](physical-ai/soft-indentation-example.json) 使用 `soft-indentation` 和 `--soft-indentation-json`。设置 `PANAI_SOFT_INDENTATION_PYTHON` 指向 MuJoCo 4.0.1 与 NumPy 环境，在本地笛卡尔世界绑定 `soft-material-sample` 或 `elastic-test-specimen`。样块为底面固定的规则三维四面体网格。球头或平端圆柱由位移驱动，正压入量以样块初始顶面为零点，负值表示间隙。每段可加载、保持或卸载。 [MuJoCo 原生柔性体](https://mujoco.readthedocs.io/en/latest/XMLreference.html#body-flexcomp)

结果提供力–位移曲线、固定节点、参考与当前四面体体积比、节点位移和接触点反力。工作台「结果对比」可展开力–位移图。摘要给出末态接触数、末态残余位移，以及按输出采样计算的压头功。结果适用于指定材料、网格和接触条件下的合成样块工程算例。 [MuJoCo 接触力 API](https://mujoco.readthedocs.io/en/latest/APIreference/APIfunctions.html#mj-contactforce)

通过「世界资产场量查询」读取软体内部参考点的位移。点资产的米制 `position`、世界 `origin` 和样块输入使用同一参考构形。查询保留四面体编号及重心权重，输出位移、变形后坐标、单元体积比及网格和场的 SHA-256。省略 `frameWindow` 时查询所有归档帧，也可填写零起始的 `firstFrame` 和正数 `frameCount`。位于参考网格外的点报错。

```json
{"id":"probes","solver":"field-probe","dependsOn":["indent"],"fieldProbe":{"fromNode":"indent","field":"displacement","meshOrigin":"material-bench","assetIds":["below-tip","anchored"]}}
```

### 纺织干燥与后整理

当前采用单程送排风与均匀布温的批次模型，临界含水率以下按给定平衡含水率进入降速段。工作台可读回布料含水率、排风状态、耗电量和停机原因。每批独立核对布料失水与排风带水，也核对加热、排风、壁面及布料蓄热。模型参数按工况给定。 [ORNL 干燥过程参考](https://www.energy.gov/sites/default/files/2017/04/f34/6_32226b_Gluesenkamp_031317-1630.pdf)

要把批次送往[检验与包装线](physical-ai/textile-finishing-example.json)，在干燥输入中加入 `"batch":{"id":"lot-a","destinationFacilityId":"textile-finishing","startSeconds":0}`，开工时刻采用产线相对时钟。绑定 `processing-line` 或 `facility` 资产，并将干燥节点的 `batchRelease` 传给产线。下游按干布质量记账，含水率超过工序门限、干燥未完成和超出窗口的批次分别留账。多批次可通过结果绑定数组进入同一资源队列。 [SimPy 资源队列](https://simpy.readthedocs.io/en/stable/topical_guides/resources.html)

```json
{"node":"dryer-a","port":"batchRelease","adapter":"textile-batch-to-finishing","parameters":{"maximumMoisture":0.08,"recipe":[{"station":"inspection","durationSeconds":60},{"station":"packaging","durationSeconds":30}]}}
```

### 罐装固态食品的加热与冷却

将 `PANAI_FOOD_THERMAL_PYTHON` 指向含 SciPy 和 NumPy 的环境。工作台绑定 `food-batch` 或 `packed-food` 资产，载入[圆柱罐算例](physical-ai/food-thermal-example.json)。缸体半径和高度以米计，各阶段分别声明介质温度、侧壁及端面换热系数。食品密度、比热、导热率和罐壁热阻由工况提供。 [圆柱食品传热模型](https://academic.oup.com/ijfst/article/46/4/811/7866663)

引擎用轴对称有限体积法计算径向与轴向温度，逐步核对边界传热与储热变化。工作台提供中心附近温度、各时段温差、每阶段吸放热量和末端温度场。模型采用均质静止固态介质和定常物性，罐壁按热阻计，液体对流与相变需使用其他模型。

可选 `powerClock` 把产品吸放热按加热效率和制冷 COP 换算为电量，并叠加辅助功率。加入下列 `bath` 配置后，各阶段的 `bathTemperatureC` 成为槽液目标温度。引擎使用槽液热容量、环境换热、罐体热流和加热制冷功率同步计算实际槽温。槽液采用均匀温度模型，辅助设备优先用电。

```json
{"bath":{"initialTemperatureC":20,"heatCapacityJK":160000,"ambientTemperatureC":20,"ambientConductanceWK":40,"maximumHeaterW":18000,"maximumChillerW":12000,"reservationFloorW":5000}}
```

将原批次的 `powerReservation` 用 `electrical-load-to-grid` 传给时钟一致的 PyPSA 节点，并将电网节点的 `foodThermalSupply` 用 `grid-supply-to-food-thermal` 传回绑定同一批次的重放节点。重放节点的输入只写 `schemaVersion` 与 `batchId`，其罐体、槽液及工艺参数由原始输入快照恢复。预留功率取每个电网时段内的需求峰值与可选预留下限的较大值。重放按每个求解步执行配电上限，时序 CSV 给出目标槽温、实际槽温、请求功率、实耗功率和供电上限。实际电量以 `electricalLoad` 为准。

将原批次或重放批次的 `thermal` 通过 `food-thermal-to-cold-storage` 传给冷库，可在同一相对工艺时钟上续算。适配器按热工工期加转运时延生成到货时间，保留求解所得质量、比热和末端平均温度作为入库状态。转运期间的散热由工况假定为零，冷库按入库后的等效货物温度和开门工况求解。

```json
{"node":"replay","port":"thermal","adapter":"food-thermal-to-cold-storage","parameters":{"transferDelaySeconds":120,"doorOpenSeconds":30,"doorDryAirKgS":0.27,"airToCargoWKPerKg":0.8,"reportAboveK":279.15}}
```

### 食品冷链热工

将 `PANAI_COLD_STORAGE_PYTHON` 指向含 CoolProp 和 NumPy 的环境，绑定 `cold-store`、`cold-room` 或 `cold-chain-container` 资产，并载入[冷库算例](physical-ai/cold-storage-example.json)。冷库与各批货物各有热容量，阶段输入包含环境温湿度、开门干空气流量和制冷可用状态。库内相对湿度为给定边界，开门热负荷按湿空气焓差计算。 [CoolProp 湿空气物性](https://coolprop.org/fluid_properties/HumidAir.html) · [EnergyPlus 冷库负荷](https://energyplus.readthedocs.io/en/latest/guides/engineering-reference/18.2-refrigeration-equipment.html)

模型按制冷容量、温控回差和 COP 计算耗电，输出库温、货温、按工况设定门限统计的超温时长，以及传热、制冷与蓄热能量账。货物采用恒定热容的等效温度模型，未建模相变和货物内部温差。

可把 `cold-storage` 绑定到冷藏运输箱 `cold-chain-container`。运输箱和接收冷库都设置 `scenarioStartMs`，相对于食品加热开始计时。运输箱接收食品批次后，按各路段对应的环境和制冷状态计算箱内、货物温度与电耗。仓库通过 `cold-cargo-to-storage` 绑定运输箱的 `temperatures` 端口，沿用食品入库参数并加上 `originStoreId` 与 `cargoId`。以运输结束时间加转运时延作为到货时刻，按冷库自己的时钟入库。接收回执保留同批质量、比热、到货温度、公共时钟与当地入库时刻。

给运输箱输入加上 `"exportBatteryLoad":true`，即可通过 `batteryLoad` 和 `cold-load-to-battery` 把压缩机与待机功率序列交给 PyBaMM。适配器按 `busEfficiency` 折算电池端功率，相邻等功率段合并，最多 128 段且每段至少 0.1 秒。用 `battery-supply-to-cold-storage` 把电池的 `supply` 传回同一运输箱，重放输入只需 `schemaVersion` 和 `storeId`。引擎从原始运行快照恢复装载与工况，在欠压时分割当前传热步并关闭此后全部制冷和待机负荷。断电后仍计算箱体与货物间换热，重放的到货温度可继续传给冷库。模型采用固定母线效率，欠压后保持断开直至该趟运输结束。

运输箱可从 SUMO 的 `driveCycles` 接收道路热边界。通过 `resultsFrom` 同时绑定食品批次的 `thermal` 和选定车辆的 `driveCycles`。路段分别声明 `ambientK`、`ambientRH`、`solarAbsorbedW` 和可选的 `speedExchangeWKPerMps`。SUMO 帧为该路段提供车速，速度增量按线性系数折算为附加换热。出发前使用运输箱的基础工况，内部路口沿用驶入路段的热边界，到达后结束运输。运输模板的阶段总长须覆盖实际到达时刻，定义终点设施 ID 时须与接收冷库相符。结果包含实际出发和到达时刻、低速停车时长、逐步道路标签和辐射热账。

`weather-grid` 用 SciPy 在线性规则网格上按时间和两个空间坐标插值。用 `PANAI_WEATHER_GRID_PYTHON` 指向含 SciPy 的环境，给出投影坐标系 `frameId`、UTC 起点 `startAt` 和数据来源。网格的 `values` 按时间、北向坐标、东向坐标展开，每个网格点依次为温度 K、相对湿度比例和短波辐照 W/m²。使用 `sampleClock` 的 `firstOffsetMs`、`stepMs`、`count` 采样 `sites` 中的具名地点。

将 `siteWeather` 通过 `road-weather-to-cold-storage` 加入运输箱的 `resultsFrom`，为每条路指定 `siteId` 和有效吸收面积 `effectiveSolarAreaM2`。运输箱和接收仓库的 `scenarioOriginAt` 需与食品批次及气象网格的 UTC 起点相同。食品批次使用 `powerClock.startAt`，也可显式声明 `scenarioOriginAt`。运输箱按天气采样边界切分热工步，样本之间保持该段天气值。沿途道路的天气必须覆盖到达时刻。

### 光伏与配电联算

将 `PANAI_SOLAR_PV_PYTHON` 指向含 SciPy 的环境。把 `solar-pv` 绑定到 `solar-pv` 或 `photovoltaic-array` 资产，通过 `weather-to-solar-pv` 选择气象采样的站点及投影坐标系。工况包含 `startAt`、`stepSeconds`、`steps` 和 `array`。模型应用 PVWatts 的直流温度修正，采用工况给定的电池片升温系数和固定逆变效率。组件水平安装，短波输入是水平面辐照。计算逐时段可发电量和逆变器削顶量。 [NREL PVWatts 技术说明](https://www.nrel.gov/docs/fy14osti/62641.pdf)

```json
{"dcNameplateKW":12,"inverterCapacityKW":6,"dcTemperatureCoefficientPerK":-0.004,"cellHeatingKPerKWm2":28,"inverterEfficiency":0.96}
```

将 `generation` 通过 `pv-generation-to-grid` 传给发电机额定功率相同、时钟一致的配电网。网内可用 `resultsFrom` 同时接入多台光伏的供给和一份工艺负载，继续把馈线的可供功率传回该工序。配电网输出逐时段光伏可供、实发和弃电量。

### 风电与配电联算

气象网格可选 `grid.wind`，包含测量高度 `heightM` 和按同一网格顺序排列的 `values`，每个网格点依次为向东风速、向北风速和气压，单位为 m/s、m/s 和 Pa。将 `wind-power` 绑定风机资产，通过 `weather-to-wind-power` 选取气象站点。风机模型使用幂律风切变、样点温压估算的干空气密度、等效速度与设备功率曲线，并按实际轮毂风速执行独立的停机和重启阈值。风控制在气象采样时刻更新，样点之间保持输入值。 [windpowerlib 功率曲线参考](https://windpowerlib.readthedocs.io/en/stable/temp/windpowerlib.power_output.power_curve.html)

```json
{"capacityKW":3,"hubHeightM":25,"shearExponent":0.18,"powerCurve":[[0,0],[3,0],[9,1.5],[13,3]],"cutOutMps":25,"restartMps":17}
```

通过 `wind-generation-to-grid` 将可用功率传给额定值和时钟一致的配电发电机。风电、光伏和工艺负载可在同一个 `resultsFrom` 调度。风电结果保留停机及重启时间，电网另记风电可用、实发和弃电。

在冷库工况中加入 `"electricalClock":{"startAt":"2025-07-21T17:00:00Z","stepSeconds":300}`，可按 UTC 调度区间发布 `electricalLoad`，再用 `electrical-load-to-grid` 绑定配电母线。配电采用区间平均功率，工作台另列仿真步内的峰值供功率核对。两个工况使用同一 UTC 起点、总时长和步长，累计电量按热工原始时间步守恒汇总。 [PyPSA 调度时段](https://docs.pypsa.org/v1.4.0/user-guide/design/)

限供重放节点绑定同一个冷库资产，输入仅需 `{"schemaVersion":1,"storeId":"produce-cold-room"}`，并消费配电节点的 `coldStorageSupply`。引擎回读原热工输入快照，再逐时段施加配给的电量，可选 `maxInputW` 限制瞬时输入功率。每个时段的额度优先用于待机，再用于制冷，余量不会滚入下一时段。结果保留货温、超温时长和已用及剩余电量。

```json
{"node":"grid","port":"coldStorageSupply","adapter":"grid-supply-to-cold-storage","parameters":{"maxInputW":1600}}
```

运输到货可沿用 SUMO 货运及设施到站绑定。设施节点载入[收货工位工况](physical-ai/cold-receiving-example.json)，用 `publishStation` 发布指定卸货工位的开始和结束时刻。冷库绑定其 `stationService` 端口后，按实际卸货占用驱动开门换气。货物仅在卸完并仍处于冷库时窗内才进入热平衡，未卸完货物单独留账。冷库现有货物由 `cargo` 提供，未入库的动态货物在温度表中留空。

```json
{"node":"receiving","port":"stationService","adapter":"station-service-to-cold-storage","parameters":{"facilityId":"warehouse-a","stationId":"dock","doorDryAirKgS":0.27,"cargo":{"initialK":282.15,"cpJKgK":3600,"airToCargoWKPerKg":1.5,"reportAboveK":279.15}}}
```

### 电气化铁路运行与站务

将 `PANAI_RAIL_PYTHON` 指向已有 SUMO 环境。工作台选择「SUMO 铁路运行与能耗」，绑定 `train` 或 `rolling-stock` 资产并载入[地铁工况](physical-ai/rail-example.json)。轨道用米制三维节点、区间限速和有向连接描述。列车输入质量、牵引功率、阻力、制动和辅助用电，车站输入站台位置和停留时长。轨迹及车辆端逐步电量保存在 `rail-state.csv`。 [SUMO 铁路模型](https://sumo.dlr.de/docs/Simulation/Railways.html) · [车辆能量模型](https://sumo.dlr.de/docs/Models/Electric.html)

若要在车站到发后创建站务工单，在世界中登记同名 `rail-station`，在「生产与救援流程」节点绑定该车站并提供工位与工单时窗。以下传递按实际发车时刻释放检验工单。

```json
{"node":"rail","port":"stationEvents","adapter":"rail-stop-to-operations","parameters":{"releaseOn":"departure","recipe":[{"station":"inspection","durationSeconds":30}]}}
```

到发时刻由原生停站记录给出，未确认和超出站务时窗的事件保留状态。再生电量是车辆端估算，线路受电能力由独立供电模型处理。 [SUMO 停站输出](https://sumo.dlr.de/docs/Simulation/Output/StopOutput.html)

「SUMO 多列车闭塞运行」读取[三列车工况](physical-ai/rail-fleet-example.json)，将 `PANAI_RAIL_FLEET_PYTHON` 指向 SUMO 环境。工况配置同一有向线路上的闭塞节点，逐车填写世界资产、计划发车时刻以及可选的停站时长和车辆参数覆盖。结果记录各车实际发车、到站、离站、车辆端电量，以及同一车站相邻列车的到发间隔。`rail-block-intervals.json` 保存各信号闭塞的进入退出，回执给出重叠次数和原生碰撞数。 [SUMO 闭塞信号和占用输出](https://sumo.dlr.de/docs/Simulation/Railways.html#rail-signals)

将站务绑定的适配器改为 `rail-fleet-to-operations`，即按每列车的同站到发事件分别释放工单。每列车尚未发生的事件或晚于设施时窗的事件分别计数。当前车队模型使用同一路径和停站集合，支持每车停留差异。

### 车站客流与列车下客

将 `PANAI_STATION_CROWD_PYTHON` 指向装有 JuPedSim 的环境。在同一世界版本中绑定车站资产并加载[站台工况](physical-ai/station-crowd-example.json)。工况描述单层可行走边界、障碍、入口位置、出口和乘客波次。JuPedSim 计算行人运动，入口按照占用情况分批放行。输出 `crowd-events.csv` 和 `crowd-state.csv`，包含入口等待、在场和离开计数及时序。 [JuPedSim 原生模型](https://www.jupedsim.org/)

要由列车到达生成乘客波次，省略或清空 `waves` 并填入下列跨域结果绑定。若来源为单车，用 `rail-to-crowd` 并填写实际列车 ID。下车人数按工况配置，波次在实际到站时刻加下车延迟后，于下一个仿真步放行。没有确认到站或超过站内仿真时窗的需求在回执单独计数。

```json
{"node":"rail","port":"stationEvents","adapter":"rail-fleet-to-crowd","parameters":{"entranceId":"platform","exitId":"street","passengersByTrain":{"lead":22,"follow":24,"last":20},"alightingDelaySeconds":0.275}}
```

### 项目世界与观测

在工作台「世界」页填写并保存 [资产与观测示例](physical-ai/project-world-example.json)。世界保存稳定资产 ID、名称、类型、可选位置，以及观测的量、单位、UTC 时间和来源。支持具名本地米制坐标或 WGS84 的经度、纬度、椭球高。位置按输入坐标框架保存。

`GET /api/v1/projects/{projectId}/world` 返回当前版本与世界内容。用 `PUT` 提交 `{baseRevision, world}`，首次保存的 `baseRevision` 为 `null`。并行更新改变基线时返回 HTTP 409，已有版本可按 SHA-256 从 `GET /api/v1/projects/{projectId}/world/{revision}` 读回。

田块、水体和设施作业在工作台可选择资产。REST 节点用 `assetId` 指定资产，作业使用 `worldRevision` 固定版本。溶氧节点可用 `observationsFrom: {"initialOxygenMgL":"pond-oxygen-start"}` 选择一条初始观测。系统检查资产、量和单位，使用该观测的 UTC 时间作为初始时刻，保留有效求解输入与来源记录。作业重试沿用原有版本。

- [作物工况](physical-ai/crop-example.json) 使用连续日气象和灌溉安排，输出水通量、土壤水分、作物生长和季节汇总。可用小麦、水稻、玉米、棉花、大豆、大麦、土豆和番茄的内置预设。水稻的可选 `paddy` 对象可设置 `bundHeightM` 和 `initialSurfaceWaterMm`。 [AquaCrop-OSPy](https://github.com/aquacropos/aquacrop)
- [养殖池溶氧工况](physical-ai/water-example.json) 使用各时段的换水、复氧和耗氧参数，输出浓度、氧质量和阈值统计。该模型采用恒容、充分混合和分段常系数，不包含空间水动力或鱼群生长。 [复氧项参考](https://www.epa.gov/system/files/documents/2023-09/WQEM_Modeling_Framework.pdf)
- [生产流程工况](physical-ai/operations-example.json) 使用工位容量、到达时间、非抢占优先级与工序时长，输出事件、工单完成状态和资源占用。设置 `facilityId` 后可绑定设施对象。 [SimPy 资源接口](https://simpy.readthedocs.io/en/latest/topical_guides/resources.html)

### 气象驱动的作物用水

选择「FAO-56 气象与参考蒸散」并绑定田块。按[气象算例](physical-ai/weather-example.json)提供纬度、海拔、风速测量高度，以及每日或连续多日的输入。湿度可用露点、最小和最大相对湿度或实际水汽压，辐射可用净辐射、短波辐射或日照时数。`weather-daily.csv` 按日保存辐射项、空气动力项、参考蒸散和降雨。 [FAO-56 气象数据与公式](https://www.fao.org/4/x0490e/x0490e07.htm) · [日尺度蒸散计算](https://www.fao.org/4/x0490e/x0490e08.htm)

下游 AquaCrop 节点选择同一田块，从作物模板省略 `weather` 并填写以下绑定。灌溉表可独立在该模板中填写。

```json
{"node":"weather","port":"cropWeather","adapter":"weather-to-aquacrop","parameters":{}}
```

引擎校验播种日期和连续日历，并保留源文件摘要。气象结果保留零参考蒸散；传给 AquaCrop 时按其现有输入范围将低于 0.1 mm/日的值提高到 0.1，并记录调整天数。输入气象来源随作业保存。

如果气象和灌溉分别由两个上游作业计算，从作物模板省略 `weather` 和 `irrigation`，在工作台的跨域绑定框填写以下数组。通过 REST 或 SDK 时使用 `resultsFrom` 并将两个来源列入 `dependsOn`。

```json
[
  {"node":"weather","port":"cropWeather","adapter":"weather-to-aquacrop","parameters":{}},
  {"node":"tank","port":"delivery","adapter":"daily-water-to-irrigation","parameters":{"areaM2":100}}
]
```

每个适配器只写入自己的字段，交换绑定顺序会生成相同的作物输入。联合运行时，气象源应按 UTC 日汇总并标记 `dayBoundary: "UTC"`，与水箱的 UTC 日供水对齐。两条来源及各自的文件摘要和转换记录列在 `resultBindings`。收获端口可以继续接到加工工单。

### 作物灌溉约束搜索

将 `PANAI_IRRIGATION_SEARCH_PYTHON` 指向 AquaCrop 环境，选择「作物灌溉约束搜索」并绑定田块。用[灌溉搜索工况](physical-ai/irrigation-search-example.json)设置候选日期和深度、最大季节用水、最低干产量。求解器在至多 64 个离散候选中筛选，优先选择达到产量约束且计划用水最少的方案。计划用水相同时优先选择模拟干产量更高的方案。

若使用水箱求解的日供水结果，把水箱适配器换为 `daily-water-to-irrigation-availability`，并省略模板中的 `irrigationAvailability`。留给搜索的水量按日约束，候选方案可以只分配其中一部分。使用气象绑定时也省略 `weather`。「结果对比」提供逐日计划、实际施用量、模拟干产量和淘汰原因。无可行方案时保留候选和约束记录。

### 压力相关管网供水

将 `PANAI_HYDRAULIC_NETWORK_PYTHON` 指向安装了 WNTR 的 Python 环境。已验证的 Linux 环境使用 WNTR 1.5.0、Python 3.13 和 `six` 1.17.0。选「EPANET 压力与管网供水」并绑定 `water-network` 或 `utility-network`，载入[管网工况](physical-ai/hydraulic-network-example.json)。工况使用米制水头、管径、长度和 L/s 节点需求，支持恒水头水源、管道、末端节点和逐步需水倍率。 [WNTR 水力模型](https://usepa.github.io/WNTR/hydraulics.html) · [EPANET 2.2](https://github.com/USEPA/EPANET2.2)

求解归档 EPANET 输入、节点压力、管道流量及节点守恒检查。将以下绑定与气象结果一并传入 AquaCrop，可把选定出口按 UTC 日积分的实际供水转成指定面积的灌溉深度。

```json
{"node":"network","port":"outletDelivery","adapter":"outlet-to-irrigation","parameters":{"junctionId":"field-outlet","areaM2":100}}
```

灌溉搜索可用 `outlet-to-irrigation-availability` 将出口供水作为逐日上限。当前管网按固定需求步分段求解，管道沿用 Hazen–Williams 水头损失模型。

[动态蓄水算例](physical-ai/hydraulic-storage-example.json)增加圆柱水箱、泵的流量–扬程曲线、效率、初始开关和高低液位控制。管道可设置 `checkValve` 单向止回。引擎按 EPANET 的实际水力事件推进，即使泵控触发落在固定需求步之间，也会从该事件开始更换流量与功率。`hydraulic-tanks.csv` 和 `hydraulic-pumps.csv` 保存库存、开关、流量与电功率。

耗电按泵的实际流量、增压和指定效率计算。断开供水的末端记为失供；EPANET 的整秒事件若将水箱库存修正到液位边界，回执单独记录数值修正与修正后的水量残差。 [EPANET 延时分析](https://wateranalytics.org/EPANET/toolkit-usage.html)

**收获量转加工批次。** AquaCrop 的 `harvest` 输出端口保存田块、收获日期和干产量。加工节点使用没有手工工单的设施模板，并在工作台填写「跨域结果绑定 JSON」，或在 REST／SDK 节点中提交 `resultFrom` 并将来源加入 `dependsOn`。

```json
{
  "node": "crop",
  "port": "harvest",
  "adapter": "harvest-batches",
  "parameters": {
    "seasonIndex": 0,
    "areaHa": 0.01,
    "batchCapacityKg": 25,
    "arrivalSeconds": 10,
    "recipe": [{"station": "machine", "durationSeconds": 12}]
  }
}
```

调度器校验上游端口的格式和 SHA-256，按面积换算干质量并取整到克，然后按容量分批。加工调度时间由 `arrivalSeconds` 明确给定。节点记录收获日期、来源、批次数和质量，回执分别报告计划、已完成和未完成质量。

### 物种目录与批次

工作台「物种」页与 `GET /api/v1/species` 共用 [物种目录](physical-ai/species.json)。世界资产可设置 `speciesId`，关联作物或动物求解时，系统核对工况物种是否与资产相同。

- 标记 `aquacrop` 的条目直接使用原生参数。作业的 `crop` 可填目录 ID、中文名或原有原生名称。
- 标记 `parameter-pack` 的条目可使用显式 `cropParameters: {source, version, values}`。其中 `values` 必须包含 [核心参数字段](physical-ai/crop.py)，物候时间依 `CalendarType` 分别用整日或积温表示。核心参数及来源随作业保留，其余模型项沿用 AquaCrop 的自定义作物默认项。青稞与普通大麦保留独立 ID。
- 标记 `cohort` 的鸡、猪、鸭、鱼、牛、羊、马可提交 [批次工况](physical-ai/cohort-example.json)。日增重和单头日给饲由工况提供，转出按当日原有批次均重核算，输出数量、质量与给饲时序。

[鱼群与池体溶氧工况](physical-ai/aquaculture-oxygen-example.json) 提供一个跨 UTC 午夜且发生转出的数字养殖场景。将 `cohort` 提交给 `animal-cohort`，将 `pond` 提交给 `water-oxygen`，以 `aquaticLoad` 端口和 `fish-cohort-to-oxygen` 适配器连接两者，绑定独立的鱼群与池体资产。批次按 `startDate` 发布每日转移后开端生物量、期末生物量和给饲质量。池体使用 UTC 对齐步长，可从批次覆盖的任意对齐时刻开始。

适配参数指定鱼体呼吸率、单位给饲的额外耗氧量和日内耗氧窗口。鱼体呼吸随日内插值后的生物量变化，投饲相关耗氧按窗口与求解步的重叠分配，原有池体耗氧仍作为背景项。两种鱼群耗氧量以克分别列入结果。示例参数用于复跑工况。水体采用恒容充分混合模型，批次日增重和给饲按工况给定。 [FAO 鱼塘氧收支](https://www.fao.org/4/X5744E/x5744e0m.htm)

可在池体工况增加 `aerationSearch`，指定溶氧下限 `minimumOxygenMgL` 与设备能提供的附加复氧上限 `maxAddedReaerationPerHour`。在固定饱和浓度、初态及进水浓度均不高于饱和浓度的条件下，模型二分搜索满足下限的最小恒定附加复氧系数。轨迹使用求得的系数。容量不足时保留按上限运行的轨迹，初态低于下限时单独标记。

使用示例的 `aeratorStudy` 时，把其中的 `aerationSearch` 与 `aerator` 并入池体输入。额定功率与额定复氧系数定义本工况的线性部分负荷关系。池体通过 `electricalLoad` 端口向同一 UTC 步长的 PyPSA 电网申请功率。再用 `pondAeratorSupply` 或 `sharedSupply` 端口和 `grid-supply-to-pond-aerator` 重放池体，重放输入只填写 `schemaVersion` 与 `waterBodyId`。工作台验证原始需求产物的摘要、同一池体及完整供电时序，再从归档工况恢复鱼群与池体输入。结果给出需电、实供、缺供、实际最低溶氧和低于阈值的分钟数。 [FAO 增氧设备](https://www.fao.org/fishery/docs/CDrom/FAO_Training/FAO_Training/General/x6709e/x6709e02.htm)

**批次 → 畜舍气候。** 将 `PANAI_BARN_CLIMATE_PYTHON` 指向现有 CoolProp 环境，在工作台绑定畜舍和动物批次，载入[禽舍工况](physical-ai/barn-climate-example.json)。下游的 `animalLoad.groupId` 与动物批次资产一致。第 5 天起算的结果绑定如下。

```json
{"node":"flock","port":"occupancy","adapter":"cohort-to-barn","parameters":{"dayOffset":4}}
```

畜舍使用各日转群之后、当日增重之前的批次状态。逐时段输入室外温湿度、换气率和太阳得热，按围护传热、空气交换与动物显热推进室内温度和含湿量。末端过饱和时计算凝结及潜热回到室内的影响。回执给出温湿度、凝结水和超限时段。该工况采用单区完全混合、固定产热产湿系数及给定换气条件，动物生产率响应、局部风场和表面结露位置仍需独立模型。 [明尼苏达大学农业推广部畜禽通风资料](https://extension.umn.edu/agriculture/animals-and-livestock/poultry/preventing-heat-stress-in-poultry)

**畜舍风机与配电重放。** `ventilationPower` 按目标风量、压升及效率计算耗电。将畜舍的 `electricalLoad` 端口绑定到同一 UTC 时钟的 PyPSA 节点，使用 `electrical-load-to-grid` 求得各时段可供功率。新增一个绑定同一畜舍的节点，工况只提交 `{"schemaVersion":1,"barnId":"poultry-barn"}`，并依赖电网节点。

```json
{"node":"supply","port":"barnSupply","adapter":"grid-supply-to-barn","parameters":{"fanModel":"fan-affinity"}}
```

重放使用原始工况快照。恒压模型 `constant-pressure` 的风量随可用功率比例变化，理想变速模型 `fan-affinity` 按功率比例的立方根计算。各时段可在天气项中加 `naturalAirChangesPerHour` 表示独立于风机供电的自然通风。两种模型使用给定参数，风机曲线实测和实时控制需要另案建模。 [DOE 风机相似定律](https://betterbuildingssolutioncenter.energy.gov/resources/fan-system-cheat-sheet)

可选 `airQuality` 包含 `initialCO2Ppm`、`animalCO2GramPerKgHour` 和 `maximumCO2Ppm`，同时在每个天气项提供 `outdoorCO2Ppm`。引擎按批次体重、动物源排放和实际换气推进单区 CO₂ 浓度。报告的超限时长使用工况阈值及步末读数。

**畜舍续算。** 携带 UTC 起点的作业发布 `barn-state.json`，其中保存期末温度、湿度比及可选 CO₂。下一节点绑定同一畜舍，使用上段结束时刻作为 `startAt` 或 `ventilationPower.startAt`，保持空气质量、热容和压力，省略 `initial`。继续计算 CO₂ 时也省略 `airQuality.initialCO2Ppm`。通过 `resultsFrom` 同时接收批次与状态。下例在批次第 5 天的第 22 小时起算。

```json
[
  {"node":"barn","port":"state","adapter":"barn-state-resume","parameters":{}},
  {"node":"flock","port":"occupancy","adapter":"cohort-to-barn","parameters":{"dayOffset":4,"dayStartSeconds":79200}}
]
```

工况时钟重叠、错开或畜舍储量参数变化时，续算绑定会失败。两份结果分别保留来源摘要。
- 标记 `specialized` 的果树、多年生植物、观赏植物和食用菌作为独立世界对象登记，生长与环境过程使用各自的专用模型。

### 泵阀、蓄水与电耗闭环

[水箱工况](physical-ai/tank-loop-example.json)定义定截面水箱、定流量泵、效率、静扬程以及两个水位阈值。控制器在低阈值开泵、高阈值停泵。每个通信步在实际触达阈值、空箱或满箱时拆分。可选 `outlet.ratedFlowM3PerHour` 与各时段 `valveOpenFraction` 限制可通过的出流。功率由流量、静扬程、液位和效率计算，在每个事件区间上积分。 [泵水力功率参考](https://www.energy.gov/sites/prod/files/2015/12/f27/Pumps%20Test%20Procedure%20Final%20Rule.pdf)

```sh
./panai-physical-world-engine physical-ai tank-loop --tank-json "$(cat physical-ai/tank-loop-example.json)"
```

- `tank-state.csv`、`tank-events.jsonl` 报告水位、流量、功率、开关时刻及累计水量。回执保存供水缺额、阀门限流、溢流、守恒残差和电耗。
- `tank-checkpoint.json` 保存模型摘要、时钟、体积、开关和累计量。续算节点使用 `resultFrom: {"node":"first","port":"checkpoint","adapter":"tank-resume","parameters":{}}`，与上游使用相同物理配置，目标请求给出后续工况。
- 设置 UTC `startAt` 后，`tank-delivery.json` 按自然日统计本段实际供水。作物节点用 `resultFrom: {"node":"tank","port":"delivery","adapter":"daily-water-to-irrigation","parameters":{"areaM2":100}}` 将水量换算为灌溉深度，再把收获结果交给加工节点。目标作物工况提交空灌溉表或省略 `irrigation`。

### 水箱与池体联合运行

在工作台的同一个世界版本里登记供水水箱和受水池体，添加「水系统联合运行」节点，选定两个资产并填入[联算工况](physical-ai/water-world-example.json)。提交 API 时，该例使用 `assetBindings: {"tank":"tank-a","pond":"pond-a"}`，两个 ID 必须与工况和世界版本一致。

每个固定时间窗开始时，池体溶氧决定是否要求增补。水箱按泵阀能力计算实际供水，池体按实际供水折算时段平均流量，推进溶氧并记录氧收支。工作流输出 `water-world-exchange.jsonl` 与联合检查点 `world-checkpoint.json`。

续算节点使用 `resultFrom: {"node":"first","port":"checkpoint","adapter":"water-world-resume","parameters":{}}`。节点保留相同的资产、静态参数和交换步长，省略两侧初始状态并提供下一段工况。

### 水系统约束方案搜索

在同一个世界版本中添加「水系统约束方案搜索」，绑定两个资产并载入[搜索工况](physical-ai/water-world-search-example.json)。`world` 是基准联算工况，`grid` 给出控制参数的候选值，`objective` 选择最小化电耗或供水量，`constraints` 对带单位的物理指标给出上下界。基准也参加比较。等值时保留基准或排序最靠前的候选。

引擎对每个有效候选运行同一物理模型，逐项记录约束、超限值和模型摘要。「结果对比」显示基准与选中方案，也可下载完整候选表及选中工况。全部超限时输出「无可行方案」并保留诊断。搜索最多接受 64 个网格组合，选中方案附带时序、交换记录及检查点，可用 `water-world` 独立复算。

### 电池组与水泵负载

在独立 Python 环境准备 PyBaMM，将 `PANAI_BATTERY_PYTHON` 指向该解释器。工作台添加「PyBaMM 电池与供电」并选择世界中的 `battery` 或 `battery-pack` 资产。使用[电池工况](physical-ai/battery-example.json)输入串并联数、初始荷电状态、恒温条件和分段端功率。正功率表示放电，负功率表示充电，零表示静置。 [PyBaMM](https://github.com/pybamm-team/PyBaMM)

要用上游水泵的实际模拟电耗，省略或留空电池模板里的 `periods`，并填写以下跨域结果绑定。

```json
{"node":"water","port":"pumpEnergy","adapter":"pump-energy-to-battery","parameters":{"busEfficiency":0.9,"windowsPerPeriod":2}}
```

水系统输出每个交换窗的泵耗电量，适配器依供电效率折算电池端平均功率，在每组窗口内保持能量等值。电池时钟从源段起点计时，最多接受 128 个负载段。回执记录实际供电、未供电量、端电压和求解终止事件。使用 Chen2020 参数的等温 SPM 或 SPMe 电芯模型，组内电芯一致且理想串并联。

要让断电改变水系统，选择「电池供水联合运行」，将 `PANAI_POWERED_WATER_PYTHON` 指向装有 PyBaMM 的解释器，在同一世界版本绑定水箱、池体和电池组，载入[欠压断开示例](physical-ai/powered-water-example.json)。`disconnectBelowCellVoltageV` 是单电芯门槛。每窗先试算泵和负载，原生电池事件可否决试算。否决后从该窗起点按零泵功率推进水量和溶氧，断路器保持断开至本次运行结束。

交换记录逐窗区分真实提交、欠压试算和断开后的状态，给出试算电压与事件时间。回执核对电池供电、损耗和泵用电，报告受影响的水量。欠压窗采用全窗保守断开，电池状态在断开后停在最后一次提交点。联算从新鲜的水系统和电池状态开始。 [PyBaMM 事件接口](https://docs.pybamm.org/en/stable/source/api/models/base_models/event.html)

[动态管网](physical-ai/hydraulic-storage-example.json)的 `electricalLoad` 结果端口保存所有泵合计的事件负载。电池仿真或「电池组容量约束搜索」可绑定以下来源。省略手填 `periods`，填写供电效率。连续相同功率可以合并，负载跳变时刻原样保留。

```json
{"node":"hydraulic","port":"electricalLoad","adapter":"electrical-load-to-battery","parameters":{"busEfficiency":0.92}}
```

容量搜索使用[电池组工况](physical-ai/battery-sizing-example.json)及 `PANAI_BATTERY_SIZING_PYTHON` 指定的 PyBaMM 解释器。固定串数、初始荷电状态和电芯参数，给出备选并联数和电压下限。每个候选必须供完整段负载，电压阈值通过原生事件检测。结果页可下载选中配置和所有候选。该流程按已求出的水泵用电进行评估，管网在这个流程中采用上游水力结果。

要比较电池欠压后的供水，在电池仿真工况加入 `minimumPackVoltageV`，再添加一个绑定同一资产、使用同一份水力工况的 EPANET 节点。重跑节点填写以下跨域绑定，并把电池节点加入依赖。

```json
{"node":"battery","port":"supply","adapter":"battery-cutoff-to-network","parameters":{}}
```

电池根据基线管网负载计算首个欠压事件。重跑保守地向下取整到原生水力秒，锁定该电气负载所含的全部水泵，继续计算水箱和出口供水。基线工况、实际负载、电池结果和重跑均可追溯。当前为一次性断开和单次水力重跑，模型保持断开至运行结束。孤立单水箱在原生事件间耗尽时，交付体积以可用库存为上限，并记录有效供水时长。 [EPANET 控制](https://usepa.github.io/EPANET2.2/3_network_model.html)

### 分时配电与管网供水

在 EPANET 基线的输入加入 `"pumpGridClock":{"stepSeconds":120,"reservationFloorW":6000}`。配电步长须为水力步长的整数倍，并覆盖整段运行。将 `powerReservation` 通过 `electrical-load-to-grid` 传入 PyPSA。每段预留采用原生事件间的泵组峰值和设定下限中的较大值，下限可为复电重启留出功率。配电网可同时接入光伏或风电。

用 `grid-supply-to-hydraulic` 把 `hydraulicSupply` 传回同一管网，重放输入只需 `schemaVersion` 和 `networkId`。每个水力事件先求出固定转速泵组的功率，若超过该时段上限，就在同一事件重新求解闭泵工况。解锁后恢复原有水位控制。重放仍计算水箱余量、管网压力和出口供水，输出每段供电上限、实耗、启停原因及原生水力结果。用 `outletDelivery` 可把实际水量继续传给灌溉模块。 [EPANET Toolkit 逐事件模拟](https://wateranalytics.org/EPANET/group___hydraulics.html)

对支持变频的泵组，在基线的 `pumpGridClock` 中设置 `minimumSpeedFraction`，范围为 0.20 至 0.99。限供时，引擎在最低允许转速到额定转速之间用 EPANET 原生曲线试算。泵组中受水位控制请求开启的泵采用共同的转速比例。只有原生流量为正、实测转速符合设定且总功率在上限以内的工况才会保留。找不到有流量的可行点时关泵，复电后恢复按正常水位控制运行。结果记录每个事件的 `speedFraction`、扬程、流量和功率。 [EPANET 变速泵曲线](https://usepa.github.io/EPANET2.2/3_network_model.html)

### 管网氯离子输送

在 EPANET 输入加入 `chloride`，为每个供水水源指定恒定氯离子浓度，并给出管网和水箱的初始值。可用 `initialNodeMgL` 覆盖个别非水源节点。引擎在水力仿真完成后沿同一水力轨迹运行 EPANET 的保守溶质模型，适用于常规供水、断电及变频重放。水箱按完全混合处理，氯离子按无反应输送。 [EPANET 水质模型](https://usepa.github.io/EPANET2.2/3_network_model.html)

```json
{"chloride":{"stepSeconds":5,"reservoirConcentrationMgL":{"ground-source":420},"defaultInitialMgL":75,"reportAboveMgL":100}}
```

`chlorideDelivery` 输出 UTC 日出口水量、氯离子质量、流量加权浓度和原生水质质量平衡比。时序 CSV 附带每个水质步的出口与水箱浓度，出口质量按有效供水时长累加。可选浓度门限仅用于统计工况中的超限水量。

### 灌溉氯离子与土壤淋洗

在 AquaCrop 工况中加入 `"soilChloride":{"initialConcentrationMgL":50,"rainChlorideMgL":5}`，通过 `chloride-to-irrigation` 绑定管网的 `chlorideDelivery`，参数为 `junctionId` 与 `areaM2`。适配器以地块面积把到田水量和氯离子质量换算为每日 `depthMm` 和 `chlorideKgM2`。也可直接给定带这两个字段的灌溉序列。

AquaCrop 提供日灌溉、径流、土层含水量与深层渗漏。氯离子采用全土壤剖面每日均匀混合，降雨与实际施用的灌溉水按比例分配给入渗和径流，底部渗漏带走剖面中的溶解氯离子。工作台输出留存、径流运移与淋洗质量、日浓度和闭合残差。水质结果适用于无积水且无地下水入流的剖面，目前独立于 AquaCrop 的作物产量计算。 [AquaCrop-OSPy 通量与土层输出](https://aquacropos.github.io/aquacrop/timestep/) · [美国农业部根区淋洗模型参考](https://www.ars.usda.gov/arsuserfiles/20361500/pdf_pubs/P2253.pdf)

### 土壤渗漏与地下水氯离子

将作物节点的 `soilChloride` 通过 `soil-chloride-to-groundwater` 传给承压含水层节点。指定 `fieldId`、`areaM2` 与顶层补给单元列表 `cells`，每个单元给出从零开始的 `row`、`column` 和分配比例 `fraction`。比例总和为 1。补给区域应避开定水头单元。含水层必须配置与土壤日报完全一致的日期窗口。

```json
{"chlorideTransport":{"startDate":"2025-05-01","days":125,"stepsPerDay":2,"porosity":0.3,"initialChlorideMgL":0,"boundaryChlorideMgL":0,"longitudinalDispersivityM":1,"transverseDispersivityM":0.1}}
```

MODFLOW 6 GWF 每日求解承压流场，GWT 用该流场计算瞬态平流和弥散。输入剖面底部渗漏当日到达含水层，采用单向补给和固定水密度。结果包含原生补给读回、逐日氯离子收支、末端浓度场与二进制结果。定水头边界只在入流时提供指定浓度，注入井须另给 `wellInjectionChlorideMgL`。 [USGS MODFLOW 6 溶质运移模型](https://pubs.usgs.gov/publication/tm6A61)

如需水头和蓄水量随时间变化，在 `chlorideTransport` 加入 `"hydraulicStorage":{"specificStoragePerM":[0.002,0.002],"initialHeadM":12.5}`。每层给出比贮水量，初始水头可为统一标量或按层、行、列展开的数组。定水头单元从其边界值起算。可用 `wellFlowDailyM3S` 给指定井逐日设置流量，负值表示抽取，正值表示注入，零表示停泵。可用 `observationCells` 添加具名井点，输出每日末水头与氯离子浓度。

引擎核对原生水体蓄存与水头差，也将移动孔隙中的氯离子库存变化和弹性蓄水对应的氯离子交换计入总收支。模型使用非转化承压层。 [USGS 承压储水模型](https://pubs.usgs.gov/tm/06/a55/tm6a55.pdf) · [MODFLOW 6 溶质储存方程](https://github.com/MODFLOW-ORG/modflow6/blob/6.8.2/src/Model/GroundWaterTransport/gwt-mst.f90)

### 合金相平衡与铸造凝固

将 `PANAI_CALPHAD_PYTHON` 指向装有 pycalphad 的独立环境，`PANAI_CALPHAD_REGISTRY` 指向工作台数据目录外的数据库清单。每个数据库 ID 对应相对 `file`、`sha256`、`source`、`license`、`temperatureRangeK` 和 `liquidPhases`。选择「CALPHAD 合金相平衡」并绑定材料资产，按[铝硅工况](physical-ai/alloy-example.json)提交元素摩尔分数、压力和温度网格。作业输出各相的摩尔分数、质量分数、相内成分、Gibbs 自由能和数据库来源。 [pycalphad](https://github.com/pycalphad/pycalphad) · [MatCalc 开放铝合金数据库](https://github.com/materialsgenomefoundation/2026-calphad-workshop/blob/4fda46686a24143850eb2d0d58d6e50eaf2c1bc9/pycalphad/databases/mc_al_v2.032.pycalphad.tdb)

当温度网格覆盖全固态到全液态，并在采样点上得到单调液相质量曲线时，可在 CPU 铸造热节点填写以下 `resultFrom`。命令行也支持 `--liquid-mass-curve casting-liquid-curve.txt`。

```json
{"node":"phase","port":"castingCurve","adapter":"calphad-liquid-curve","parameters":{"materialId":"al-si-batch-a"}}
```

铸造求解器在曲线节点之间插值液相质量分数，并分段反算温度和焓。密度、比热、导热系数和潜热仍由铸造材料工单提供。相变温度区间受采样网格分辨率限制，模型采用平衡相分数和恒密度。成果保留实际使用的曲线及上游文件摘要。

## 调用示例

下列命令在启用相应组件的构建目录下执行。

```sh
./panai-physical-world-engine ifc new-column column.ifc C1 200 300 3000
./panai-physical-world-engine ifc-preview opencascade column.ifc column.glb
./panai-physical-world-engine cad box 100 50 20 block.step
./panai-physical-world-engine usd-brep export block.step block.usdc
./panai-physical-world-engine vdb to-nano scan.vdb surface scan.nvdb
./panai-physical-world-engine sample-nvdb-batch scan.nvdb 0 1 < voxel-coordinates.txt
./panai-physical-world-engine register source.pcd target.pcd 0.5 --device cuda:0 --fuse 0.1 fused.npz
./panai-physical-world-engine register unaligned.ply target.ply 0.08 --global 0.16 --device cuda:0
./panai-physical-world-engine reconstruct photos reconstruction --device 0 --dense
./panai-physical-world-engine reconstruct align reconstruction/sparse/0 references.csv project-model --frame site-m --max-check-error-m 0.1
./panai-physical-world-engine simulate arm.usda 120 0 --joint /World/Arm/Hinge 20 trace.csv
./panai-physical-world-engine drop-cutter block.step 2 10 2 0.05 locations.csv
./panai-physical-world-engine casting mold-half casting.step 40 20 lower lower-mold.step
./panai-physical-world-engine casting mold-half casting.step 40 20 upper upper-mold.step
./panai-physical-world-engine casting mold-kit gross.step 40 20 mold_job --core core.step --gate gate.step --riser riser.step
./panai-physical-world-engine casting-mesh mold_job/metal.step 2 X 120 metal.msh --vent Z 80
./panai-physical-world-engine casting-fill metal.msh fill_job --foam-bin /path/to/openfoam/bin \
    --density 2300 --viscosity 5e-7 --surface-tension 0.8 --velocity -0.5 0 0 --duration 0.1 --step 0.0001
./panai-physical-world-engine casting-thermal metal.msh cool_job 3 1000 300 100 2 0.005 material.txt
./panai-physical-world-engine casting-calibrate metal.msh cool_job/niyama.gf inspection.csv calibration.json
./panai-physical-world-engine casting-study plan.json study_job
./panai-physical-world-engine casting-feedback record study_job inspection.json inspection_job
./panai-physical-world-engine casting-feedback reference /path/to/production-ct.json reference_job
./panai-physical-world-engine project init archive
./panai-physical-world-engine project checkin archive C1 0 column.ifc "Initial column"
./panai-physical-world-engine project release archive R1 C1 1
./panai-physical-world-engine project history archive C1
./panai-physical-world-engine project where-used archive C1 1 --recursive
./panai-physical-world-engine project verify archive C1 1
./panai-physical-world-engine vcs status design-workspace
./panai-physical-world-engine vcs stage design-workspace column.ifc
./panai-physical-world-engine vcs diff design-workspace --staged
./panai-physical-world-engine vcs commit design-workspace "Update column"
./panai-physical-world-engine hdl synopsys-vcs /path/to/vcs tb run_vcs dut.sv tb.sv
./panai-physical-world-engine hdl verilator /path/to/verilator tb run_verilator dut.sv tb.sv
./panai-physical-world-engine eda sch-erc logic.kicad_sch erc.json
./panai-physical-world-engine eda sch-bom logic.kicad_sch bom.csv
./panai-physical-world-engine eda sch-netlist logic.kicad_sch netlist.xml
./panai-physical-world-engine eda pcb-drc board.kicad_pcb drc.json
./panai-physical-world-engine eda pcb-step board.kicad_pcb board.step
```

配准的距离阈值、体素尺寸和点云坐标使用相同单位。未标定照片重建保留相似变换尺度。相机参考 CSV 的列为 `image,x_m,y_m,z_m,role`，角色为 `control` 或 `check`。控制坐标须在同一米制坐标系内，保留检核点即可独立核对配准误差。当地采集的精度结论需要当地测量数据。

`--global` 的体素尺寸用于 Open3D 的特征下采样。初始位姿由 CPU 上的 FPFH 和 RANSAC 估计。ICP 在所选设备上使用位置参数中的距离阈值精配准，回执分别标识初始化与精配准的后端。点云需要足够重叠且具有可辨识的几何特征。

多卡体素作业的标准输入为整数 XYZ 三元组。省略设备列表时使用进程可见的 GPU。使用官方 Open3D 0.20.0 CUDA SDK 在 SM 120 上首次配准时，驱动会即时编译 PTX。实测可复用驱动的 JIT 缓存。

铸造工单可用 `"cudaDevices": [0, 1]` 指定一台机器上的两张 CUDA 卡。构建时启用 `PANAI_BUILD_MFEM`、`PANAI_BUILD_CASTING_FILL` 和 `PANAI_BUILD_CASTING_CUDA`，将 `PANAI_OPENFOAM_ROOT` 指向带源码和 DP/Int32 运行库的 OpenFOAM Foundation 13 安装。S2 的 RTX 6000D 使用 `CMAKE_CUDA_ARCHITECTURES=120`。直接调用 `casting-fill`、`casting-thermal` 时可传入 `--cuda-devices 0,1`。

充型使用一个 OpenFOAM 进程，按固定网格的矩阵行分配设备。两卡计算压力 PCG 的矩阵乘积以及温度、金属体积分数线性方程的对称 Gauss–Seidel 扫描。CPU 完成组装、预条件、收敛判定和非线性界面输运。凝固阶段由 MFEM 组装，两卡按节点计算导热、边界散热、潜热演化和首次凝固时间。设备间需要的相邻值通过页锁定主机内存传递。充型回执和凝固回执分别给出各设备的 PCI 地址、节点或单元数、跨分区列数和实际内核计数。该路径支持非耦合边界的固定网格。省略设备选项时沿用原有 CPU 路径。配置 `PANAI_TEST_CASTING_CUDA_DEVICES=0,1` 和 `PANAI_OPENFOAM_BIN` 可运行 `panai-casting-cuda-work-order` 的 0.16 秒双炉回归。`python casting/check-cuda.py ENGINE FOAM_BIN 0,1 --long` 运行 1.3 秒工况，并逐场与同机 CPU 对照。

HDL 作业需要新建运行目录。引擎在其中保留 `compile.log`、`simulation.log` 和 `result.json`，并透传编译或仿真失败的退出码。Verilator 后端的运行路径须避免空白字符。提供 `PANAI_SYNOPSYS_VCS_EXECUTABLE` 或 `PANAI_VERILATOR_EXECUTABLE` 可为相应工具启用真机 CTest。当前接口执行源文件级功能仿真。

铸造输入以毫米计。完整模具包需要新输出目录，铸件输入为包含砂芯占位的一个毛坯实体。砂芯必须位于毛坯内且相互没有体积重叠。浇道和冒口按参数顺序与毛坯或前序供液实体相连，超出模坯的部分按模坯边界裁剪。上下型及其他 STEP 经回读校验后与 `result.json` 一并发布。该接口采用水平分型和矩形模坯，输入浇道、冒口与砂芯几何由工艺设计提供。

`casting-mesh` 需要匹配的 Gmsh C++ SDK 头文件和库，可用 `PANAI_GMSH_INCLUDE` 与 `PANAI_GMSH_LIBRARY` 指定。入口与排气口按轴向平面坐标标记。指定 `--core CORE.step` 时，由实际共享面识别砂芯接触区域并标为 `core-wall`（物理组 5）。输出使用 Gmsh 2.2 ASCII 格式，重开校验四面体数量和物理组。[Gmsh SDK](https://gmsh.info/doc/texinfo/gmsh.html)

- `PANAI_BUILD_CASTING_FILL=ON` 启用 `casting-fill`。使用已初始化的 OpenFOAM Foundation 13 环境，传入包含 `gmshToFoam`、`checkMesh`、`foamRun` 的目录。入口速度采用 m/s 并指向型腔内，金属运动黏度采用 m²/s，表面张力采用 N/m。需要 `inlet`、`vent` 和 `mold-wall` 三个边界组。输出最终金属体积分数字段、日志和 JSON 回执。回归可通过 `PANAI_OPENFOAM_BIN` 启用。[OpenFOAM Foundation](https://openfoam.org/version/13/)
- 在 `casting-fill` 后添加 `--phase-change MATERIAL INITIAL_K INLET_K WALL_K` 可启用 OpenFOAM 13 的 `compressibleVoF` 与 `VoFSolidificationMelting`。材料文件与冷却入口相同，密度须与充型参数一致。该模式采用固定壁温，与金属凝固耦合，并输出 `T` 和 `alpha.metal.solid`。网格中有砂芯壁面时须另外提供 `--core-wall-k`。[OpenFOAM 相变模型](https://cpp.openfoam.org/v13/classFoam_1_1fv_1_1VoFSolidificationMelting.html)
- `PANAI_BUILD_MFEM=ON` 在 Linux 提供 `casting-thermal`。冷却边界使用网格物理组编号，其他边界绝热。材料文件依次提供密度 kg/m³、比热 J/(kg·K)、导热系数 W/(m·K)、固相线 K、液相线 K、潜热 J/kg。返回温度和液相率场，以及第一次数值越过固相线的时间场，`-1` 表示计算时间内尚未凝固。模型采用 CPU、固定有效换热系数和线性糊状区，输出包含能量平衡与冷却历史。[MFEM 热计算参考](https://mfem.org/examples/)
- `casting-study` 执行模具、网格、充型和凝固并生成 `study.json`。手动工单可给出浇口、冒口、分型面和开口。自动设计工单的 `processDesign` 使用 `targetFillS`、`riserModulusRatio` 和 `heightOverDiameter` 生成圆柱浇口与冒口，并校验接触、网格体积和 CAD 体积。工单快照、最终字段及主要产物记录 SHA-256。示例工况参数用于复现工作流。[手动工单](casting/example-study.json) · [自动设计工单](casting/design-study.json)
- 带相变充型将各四面体单元的金属占比、金属温度和固相占比写入 `fill/cell-state.tsv`。凝固入口按四面体质心和体积匹配同一网格，检查传递前后的金属体积、固相体积和焓，保留未充满部分的体积。等温充型传递金属占比，初始温度取 `cooling.initialK`。
- 工单组件可从现有 CAD `path` 导入，也可用 `cylinder` 给出 `diameterMm`、`lengthMm`、三分量 `originMm` 和 `axis`。原生 OCCT 生成的组件与工单一同保留。砂芯换热独立使用 `cooling.coreWall.ambientK` 与 `heatTransfer`，充型相变使用 `fill.phaseChange.coreWallK`。
- `casting-thermal --niyama EVALUATION_K THRESHOLD` 在指定糊状区温度处计算温度梯度除以冷却速率平方根，输出 `niyama.gf` 和 `shrinkage-screen.gf`。指标与阈值采用 √(K·s)/m，`-1` 表示节点尚未评估。工单可用 `cooling.niyama` 指定 `evaluationK` 和 `threshold`。检验 CSV 为 `x_m,y_m,z_m,defect,split`，`defect` 用 0 或 1，`split` 取 `train` 或 `check`。标定在训练集选择阈值，并以独立检核集报告误报、漏报与平衡准确率。实际应用应使用与网格同坐标系的检测数据和相同的评估温度。[Niyama 判据研究](https://beckermann.lab.uiowa.edu/sites/beckermann.lab.uiowa.edu/files/2023-10/NiyamaCarlson.pdf)
- `cooling.porosityCurve` 接收按 Niyama 指标递增的 `niyama_sqrt_Ks_per_m,porosity_fraction` 两列 CSV。求解器只在标定范围内插值，输出 `predicted-porosity.gf`、标定覆盖率和覆盖区域的预测孔隙体积；未覆盖节点标记为 `-1`。
- `casting-feedback record` 校验 `workOrder` 的 `part`、`revision`、`lot`、`studySha256` 及归档产物。检验样本可提供三个轴向尺寸和毫米间距的 `uint8` 分割掩码，标签 `0`、`1`、`2` 分别表示区域外、金属和孔隙。也可提供 `inspectedVolumeMm3` 和 `poreVolumeMm3`。任一样本超过 `maxSamplePorosityFraction` 时标记待工艺复核。当检验记录含有效 `adjustment` 时，输出关联原批次的 `next-plan.json`，供下一批复算。`reference` 可独立读入已发表的试验数据。[公开检验样本](casting/reference)
- 安装后的 C++ SDK 提供 `<panai/casting.hpp>` 中的 `sizeFeeds` 和 `measuredPorosity`。`examples/cpp-sdk` 构建后可用 `volume-sample --casting` 核对浇口面积和孔隙率。

## 验收

### v0.3.0 求解器与工作台

以下图片取自 v0.3.0 的本地发行构建、浏览器实跑和求解输出。该配置通过 21 项 CTest 和 3 项浏览器 SDK 测试。[数值验收记录](verification/advanced-cae.md)

![浏览器工作台显示已成功的 Neo-Hookean 拉伸任务及位移、应力和迭代文件](docs/images/v030-cae-workbench.png)

在 Chrome 中提交轴向拉伸任务，等待任务成功后通过 HTTP 回读结果。自由端位移为 25.000 mm，与解析值一致。

![Neo-Hookean 杆的参考与变形后截面、轴向位移以及各载荷步的应变能](docs/images/v030-nonlinear-benchmark.png)

图中色带按有限元节点结果线性插值。四个加载步的最大相对残差为 9.36e-12，应变能取自求解器迭代日志。

![OpenFOAM 与 MFEM 流固耦合首步中，流向网格加密前后的界面位移和壁面压力](docs/images/v030-fsi-refinement.png)

流向从 4 个单元加密到 16 个单元后，界面位移和平均壁压相对一维对照值的误差均降至约 0.86%。

![Y 形浇道两个分支直径候选的附加体积和短时充型率](docs/images/v030-casting-optimization.png)

两个候选均完成 CAD、网格、充型与冷却计算。在短时充型基准的给定约束下，2.5 mm 分支的附加体积最小，为 87.660 mm³。

### 历史验收图版

以下截图和图表来自 [v0.2.2 全平台离线发布](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.2.2) 使用的样例或验收数据。

### 全平台离线验收

![全平台离线验收汇总，26 个子命令、21 项断网样例和两个 SDK](docs/images/platform-offline-validation.png)

最终归档解包后，回读 26 个子命令，21 项断网样例全部通过。C++ SDK 的两个示例可构建运行，浏览器 SDK 可离线安装调用。

### IFC 模型与 XR 查看器

![PanAI 空间查看器在 Chromium 中加载 IFC 样例生成的底板 GLB](docs/images/ifc-xr-preview.png)

使用离线包的 OpenCASCADE 后端将 [底板 IFC 样例](formats/fixtures/baseplate.ifc) 转换为 GLB，再用 Chromium WebGL2 打开并截图。

### COLMAP 稠密重建

![Sceaux 城堡稠密点云在两个主成分平面上的投影](docs/images/colmap-dense-points.png)

RTX 5090 上注册全部 11 张照片，生成 47,750 个稠密点。图中展示实际点云的两个正交投影，绘图时裁掉距中心最远的 0.5% 点。照片来源为 Pierre Moulon。[Sceaux Castle 数据集](https://github.com/openMVG/ImageDataset_SceauxCastle)

![COLMAP 2,386 个稀疏点的重投影误差分布](docs/images/colmap-reprojection-errors.png)

误差分布取自重建的稀疏模型。该次重建报告的平均重投影误差为 0.832 像素。

### PhysX 关节测试

![PhysX CUDA 关节角度在 2 秒内收敛至 20 度目标](docs/images/physx-hinge.png)

[转动关节样例](physics/hinge.usda)的目标角度为 20°，120 个求解步后回读为 19.9998°。曲线取自验收输出的 CSV。

### 反向建模与 STEP 回读

![五个输入点的位置和拟合平面的逐点残差](docs/images/step-plane-fit.png)

用五个点拟合平面并写出 STEP。重新读取后确认有一个面，拟合的 RMS 偏差为 0.004 mm。

### S2 双卡铸造

![S2 两个炉次的充型率与同机 CPU、双卡 CUDA 的实测耗时](docs/images/s2-two-lots.png)

A、B 炉均完成 1.3 秒充型及后续凝固，最终充型率分别为 99.4666% 和 98.2591%。图中耗时来自同机同工况验收。

![A、B 两炉充型后的平均温度与液相分数随时间变化](docs/images/casting-cooling-curves.png)

曲线来自凝固验收的两份 `cooling.csv`。充型后计算至 28 秒，两炉结束时的液相分数均为 0。

### MFEM 轴向弹性分析

![有限元轴向拉伸时试件的位移分布与节点结果](docs/images/mfem-axial-displacement.png)

[试件网格](cae/bar.mesh)长 100 mm，一端固定，另一端施加 10 MPa 轴向面力。CPU 求解回读自由端最大位移为 1.000 mm。

### KiCad 板体与 C++ SDK 原生 IFC

![KiCad 板体 STEP 经精确 CAD 后端重新读取](docs/images/kicad-step-readback.png)

KiCad 导出的板体 STEP 回读为一个实体，体积为 304 mm³。图中俯视和侧视轮廓取自重开后的实际模型。

![C++ SDK 生成的 200 × 300 × 3000 mm 原生 IFC 柱](docs/images/cpp-sdk-ifc-column.png)

独立 C++ SDK 示例创建 `IfcColumn`。重新解析 IFC 后，实测截面为 200 × 300 mm，柱高为 3000 mm。

### 跨模块工作流

**CAD → CAM**。实际带孔 STEP 工件产生 16 段共 200 个刀具接触点，图中箭头表示各段记录的采样顺序。

![带孔 STEP 工件与 CAM 刀具接触点](docs/images/cad-cam-contact-paths.png)

**刀位 → 三轴机床运动。** 两个命令共用毫米坐标。下例使用直径 2 mm 的球头刀和 [XYZ 机床参数](cam/machine-example.csv)。机床参数的行程上下限须换算到同一工件坐标系。本例的工件与夹具最高点填 4 mm，抬刀平面填 10 mm。首次进刀从第一段上方开始，最后退至抬刀平面。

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

![PDM 的两条工单基线、Git 提交与历史文件恢复](docs/images/pdm-git-baselines.png)

**CAD → USD-BREP → STEP**。带双孔的实体经 USD 场景引用装配后回导 STEP，原件和回导件均回读为一个实体。

![带双孔 STEP 经 USD-BREP 装配回导后保持一个实体和原有体积](docs/images/usd-brep-roundtrip.png)

**OpenVDB → NanoVDB**。图中是 GPU 实际读取的 Z=0 剖面，包含 289 个体素采样值。黑线表示零等值线，格点为实际采样位置。

![球形 NanoVDB 距离场剖面及 CUDA 采样位置](docs/images/nanovdb-gpu-slice.png)

**EDA 与 HDL**。KiCad 网表读回 `/SENSE` 两端，ERC 和 DRC 均无违规。Verilator 对同一验收工单分别回读 A 炉待复核和 B 炉限内。

![KiCad 网表、规则检查和 Verilator 仿真回执](docs/images/kicad-verilator-evidence.png)

0.2.0 的铸造、PDM、EDA、Git、HDL 和 SDK 读回见 [0.2.0 验收记录](verification/0.2.0.md)。原生几何、S2 双卡和实拍重建见[历史验收记录](verification/2026-11-25.md)。

`ctest --test-dir build --output-on-failure` 执行该配置的回归测试。指定 `PANAI_TEST_OPEN3D_CUDA=ON`、`PANAI_TEST_FEM_CUDA=ON` 可启用真卡测试。`PANAI_COLMAP_TEST_IMAGES` 接受有重叠的真实照片目录，测试稀疏与稠密输出、文件重开及已知项目变换恢复。`PANAI_PLAYWRIGHT_MODULE` 与 `PANAI_CHROMIUM_EXECUTABLE` 启用实际浏览器 GLB 加载测试。工程现场应用分别验收控制点精度、分析工况、设备配置和执行成果。
