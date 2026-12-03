# PanAI 构建与接入手册

[项目首页](../README.md) · [领域工作流](workflow-guide.md) · [验收记录](verification-guide.md)

## 引擎架构

| 层 | 代码与职责 |
|---|---|
| 原生计算 | C++17 提供核心与 CLI，CUDA 加速已接入的计算路径。CAD 保留精确 BRep，BIM 保留 IFC 实体和关系，OpenUSD 处理场景引用、装配与坐标变换。 [C++ 接口](../include/panai) · [原生示例](../examples/cpp-sdk) |
| 世界与工作流 | Python 管理世界版本、资产查询、原生求解器适配、调度和结果归档。 [工作流服务](../platform) · [后端清单](../physical-ai/backends.json) |
| 应用接入 | TypeScript SDK 提供浏览器端接口，工作台查看运行及产物。 [浏览器 SDK](../sdk/browser) |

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

`cmake --install build --component EngineSDK --prefix /path/to/prefix` 安装 C++ 静态库、头文件和 CMake 包。应用通过 `find_package(PanAIPhysicalWorldEngine CONFIG REQUIRED)` 导入并链接 `PanAI::PhysicalWorldEngine`。如果该库启用了 Manifold 或 CUDA，应用的 CMake 环境须能找到对应开发包。按需指定 `COMPONENTS ExactCAD IfcDocument UsdAssembly UsdBrep`，即可链接同名的 `PanAI::` 目标。相应上游开发包也须可发现。[独立 C++ 调用示例](../examples/cpp-sdk)

### 自动提交完整场景

本地工作台提供 `POST /api/v1/scenarios`。请求体可直接使用仓库中的 `{world, workflow}` 场景，例如[船舶到港与潮浪准入](../physical-ai/marine-coastal-berth-example.json)或[菌房与屋面光伏](../physical-ai/mushroom-room-solar-grid-example.json)。提交时指定 `Idempotency-Key`。服务为这次运行创建独立项目，先检查世界和工作流，再发布世界版本并排队执行。响应给出 `projectId`、`worldRevision` 和作业 `id`。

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

将[合成水箱工况](../physical-ai/tank-loop-example.json)作为 `--tank-json` 的输入提交到 `tank-loop` 节点，并在项目世界中将该节点绑定到 `tank-a`。作业完成后，查询运行锁定的世界版本和仿真第 300 秒的水位。

```ts
const waterLevel = await client.assetState(job.id, 'tank-a', {
  worldRevision: job.worldRevision!,
  quantity: 'water-level',
  timeSeconds: 300,
})
```

REST 入口为 `GET /api/v1/jobs/{jobId}/assets/{assetId}/state`，查询参数与 SDK 相同。命中原生时序采样点时返回水位、单位 `m`、采样秒数和来源文件的 SHA-256。覆盖内无采样点时返回 `missing`，超出覆盖时返回 `out-of-range`。多节点为同一资产提供同一种物理量时，可用 `nodeId` 指定来源。

[建筑热区设计日工况](../physical-ai/building-thermal-example.json)使用同一入口。查询指定 IFC 空间和设计日，返回覆盖请求时刻的整小时供暖量或制冷量。此处 `heating-energy` 查询冬季设计日的第 300 秒。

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

全量构建安装 `EngineRuntime` 和 `EngineSDK` 后，分别把当前提交 SHA 写入安装根下的 `share/panai/SOURCE-COMMIT`。从同一提交构建浏览器 SDK，并在包内 `package.json` 记录 `gitHead`。用 `scripts/package-platform.py REPO RUNTIME CPP_SDK BROWSER_TGZ OUTPUT --label VERSION` 生成全平台 Linux x86_64 程序包、两个 SDK、源码和校验清单。可用 `--casting-runtime` 携带独立铸造运行包。打包器要求全量 CLI、CUDA 铸造插件、XR 查看器和 Open3D Gaussian 渲染器均已安装。构建发行版时启用 `PANAI_BUILD_GAUSSIAN_OBSERVATION`，运行时通过 `PANAI_OPEN3D_RESOURCE_DIR` 配置宿主 Open3D 渲染资源。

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

Linux 启用 MFEM 4.10 后，`advanced-cae` 提供有限变形、J2 塑性、单侧接触与摩擦、结构动力、疲劳、相场断裂和双向热弹耦合。指定 OpenFOAM Foundation 13 的 `PANAI_OPENFOAM_BIN` 可启用 `fluid-structure` 双向移动网格流固联算。完整铸造构建另有 `casting-optimize`，逐个评估分支浇道候选。工作台和 SDK 可按求解器名称提交作业。[工况格式、单位和运行示例](../cae/advanced/README.md) · [数值验收记录](../verification/advanced-cae.md)

同一 `fluid-structure` 工况可通过 `couplingMethod: "precice"` 使用 preCICE 3.5 交换界面力和位移，归档窗口收敛、回滚与原生检查点。 [流固工况和运行环境](../cae/advanced/README.md#双向流固耦合)
