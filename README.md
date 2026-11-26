# PanAI Physical World Engine

PanAI Physical World Engine 提供独立 C++ 核心、CUDA 计算、Linux 命令行和 Web 客户端。CAD 保留精确 BRep，BIM 保留 IFC 实体和关系，OpenUSD 负责场景引用、装配和坐标变换。点云、照片和仿真各自使用上游原生库。计算结果写入新的文件或修订。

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

## 全平台发布包

全量构建安装 `EngineRuntime` 和 `EngineSDK` 后，分别把当前提交 SHA 写入安装根下的 `share/panai/SOURCE-COMMIT`。从同一提交构建浏览器 SDK，并在包内 `package.json` 记录 `gitHead`。用 `scripts/package-platform.py REPO RUNTIME CPP_SDK BROWSER_TGZ OUTPUT --label VERSION` 生成全平台 Linux x86_64 程序包、两个 SDK、源码和校验清单。可用 `--casting-runtime` 携带独立铸造运行包。打包器要求全量 CLI、CUDA 铸造插件和 XR 查看器均已安装。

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
| 加工 | `PANAI_BUILD_CAM=ON` 与 OCCT 接入 [OpenCAMLib](https://github.com/aewallin/opencamlib/tree/2023.01.11)。`drop-cutter` 从精确零件生成球头刀接触轨迹，按扫描行和断开接触分段，输出毫米制刀位 CSV。设备后处理、毛坯、夹具和机床运动学由加工系统处理。 |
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
