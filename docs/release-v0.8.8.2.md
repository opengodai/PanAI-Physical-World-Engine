# PanAI Physical World Engine v0.8.8.2

本版完成 Engine/Platform 应用层彻底分仓。

- Engine 源树 `.py` 文件数为 0。
- 物理 AI 运行时、工作台决策模块、验收脚本、CAE/铸造/CAM 工具和开发脚本全部由 Platform 拥有。
- Engine 的 CMake 测试路径、状态契约和源锁全部改为从 Platform 读取。
- `PlatformApplications.sha256` 覆盖 360 个 Platform 源文件。
- 全量 ctest：62/62。
- Platform 聚合 ctest：12/12。

本发行仍为 Linux x86_64 软件验收，不包含第二台物理设备、现场测量、Windows 或 macOS 包。
