# PanAI Physical World Engine

面向 CAD、BIM、实景重建、仿真和机器人应用的独立 C++ 引擎。独立构建产出 `PanAI::PhysicalWorldEngine` 静态库和 CLI，可在现有应用之外运行。

## 构建

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel
ctest --test-dir build --output-on-failure
build/panai-physical-world-engine capabilities
```

启用闭合网格布尔，配置时传入 `-DMANIFOLD_SOURCE_DIR=/path/to/manifold`。使用 [Manifold v3.5.5](https://github.com/elalish/manifold/tree/v3.5.5)。查询稀疏体素时，传入 [OpenVDB f28614d](https://github.com/AcademySoftwareFoundation/openvdb/tree/f28614d90ce02736865e5db1da10b931f78e67a3) 的 `nanovdb` 目录作为 `NANOVDB_INCLUDE_DIR`，并设置对应 GPU 的 `CMAKE_CUDA_ARCHITECTURES`。设备后端由运行时检测。

`capabilities` 返回可见 CUDA 设备数量。`sample-nvdb FILE X Y Z [CUDA_DEVICE]` 可按 CUDA 可见设备序号选卡。省略序号时使用当前设备。原生测试对每张可见设备分别执行同一组采样并与 CPU 对照。

将 `ARCHGPT_BUILD_OPEN3D` 或 `ARCHGPT_BUILD_OPENUSD` 设为 `ON`，并为 CMake 提供上游 SDK 的包路径。USD-BREP 工具从显式指定的上游源码构建，入口为 `ARCHGPT_USD_BREP_SOURCE`。构建和部署依赖独立管理。

将 `PANAI_BUILD_PHYSX` 设为 `ON` 可构建 PhysX CUDA 作业入口。已验证 NVIDIA OVPhysX 0.8.0 及其锁定的 OVStage 0.4.0 构建。通过 `ovphysx_DIR`、`CMAKE_PREFIX_PATH`、`CUDAToolkit_ROOT` 提供 SDK，`PANAI_PHYSX_SAMPLE_HEADERS` 指向 OVPhysX SDK 的 `samples/c_samples/common`。运行时按 NVIDIA SDK 要求设置 `PHYSX_USD_SCHEMAS_ROOT` 为 schema wheel 的解压目录。

```sh
build/physics/panai-physx-simulate physics/falling-cube.usda 30 0
```

入口接收本地可信 USD 物理场景、步数和 CUDA 可见设备序号，固定以 60 Hz 步进。读回指定 GPU 上的刚体位置，输出刚体数量和步进前后平均 Z 坐标。当前场景需要启用 DirectGPU。PhysX 测试验证单刚体自由落体。

```sh
build/formats/bim-open3d scan.pcd preview.glb
build/formats/panai-register source.pcd target.pcd 0.5
build/formats/bim-openusd scene.usda preview.glb
build/formats/panai-usd-assemble world.usda building.usdc survey.usda
```

点云配准使用 Open3D CPU ICP，从单位矩阵初始化，适用于已经粗对齐的点云。距离阈值使用点云自身单位。输出包括源到目标的行序矩阵、fitness 和 inlier RMSE。USD 预览处理自包含图层中的网格。

在 UNIX 上可用 `PanAI::UsdAssembly` 或 `panai-usd-assemble` 装配本地可信 USD 资产。每个源文件需要默认 Prim。装配结果通过相对路径引用原件，将 Y-up 和 Z-up 资产统一到 Z-up 米制场景。移动装配文件时需保留与源资产的相对目录结构。

在 UNIX 上可指定 `-DPANAI_IFCCONVERT_EXECUTABLE=/absolute/path/IfcConvert`，复用上游 C++ 转换器及其 OCCT、CGAL 几何插件。下面的命令用于本地可信 IFC 文件，输出写入新文件。

```sh
build/formats/panai-ifc-preview opencascade input.ifc preview.glb
build/formats/panai-ifc-preview cgal input.ifc preview-cgal.glb
```

## 接入范围

| 组件 | 独立引擎状态 |
|---|---|
| Manifold | C++ 网格并、交、差及结果体积和亏格 |
| OpenVDB / NanoVDB | NanoVDB CUDA 稀疏体素查询 |
| [Open3D](https://github.com/isl-org/Open3D) | 点云预览及 CPU 点到点 ICP。构建配置使用 Open3D 0.20.0 |
| [OpenUSD](https://github.com/PixarAnimationStudios/OpenUSD) | 自包含 USD 网格预览、多资产关联装配、单位及轴向转换、保存重开 |
| [USD-BREP](https://github.com/NVIDIA-Omniverse/usd-brep) | 上游双向转换工具构建入口。工程交付仍缺曲面和孔边界的有效性往返验收 |
| [IfcOpenShell](https://github.com/IfcOpenShell/IfcOpenShell) | 独立引擎复用 C++ IfcConvert 做 IFC → GLB 预览。BIM 原生 IFC 事务尚待接入 |
| [OCCT](https://github.com/Open-Cascade-SAS/OCCT) | IFC 预览内核之一。独立引擎尚缺精确实体编辑和回读 |
| [CGAL](https://github.com/CGAL/cgal) | IFC 预览内核之一。独立网格算法尚待接入 |
| [PhysX](https://github.com/NVIDIA-Omniverse/PhysX) | 独立 C++ CUDA 作业已支持 USD 场景刚体步进和位置读回。关节控制、训练接入、生产调度仍待验收 |
| [COLMAP](https://github.com/colmap/colmap) | 尚待接入和实景样本验收 |

生产计算部署、独立 SDK 发行以及 CAD/BIM/CAE/CAM/PLM/XR、航片重建与机器人应用的端到端验收仍待完成。
