# PanAI Physical World Engine v0.8.8.1

本版是 v0.8.8 的发行可重复性修复。

- 物理 AI Python 运行时已迁入 Platform `platform/physical-ai/`。
- 工作台/决策 Python 模块已迁入 Platform `platform/workbench/`。
- Engine 源树保留 C++ 核心、SDK、CMake 和薄启动器。
- 修复 `building_wall.py`、`building_thermal_bridge.py`、`building_energy_model.py`、`building_thermal.py`、`building_heat_pump.py` 的发行别名生成，源码重建不再需要手工补文件。
- `PlatformApplications.sha256` 扩展为 277 条，覆盖新迁入的 Platform 源文件。
- 全量 ctest：62/62；Platform 聚合 ctest：12/12。

本发行仍为 Linux x86_64 软件验收，不包含第二台物理设备、现场测量、Windows 或 macOS 包。
