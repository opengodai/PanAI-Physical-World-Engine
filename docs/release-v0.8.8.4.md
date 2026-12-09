# PanAI Physical World Engine v0.8.8.4

本版完成纯原生 Engine 分仓。

- Engine 源树不再包含 Python、TypeScript、JavaScript、HTML 或 CSS 应用资源。
- Browser SDK 迁入 Platform `platform/browser-sdk/`。
- WebXR 查看器和工作台 Web 资源迁入 Platform `platform/xr/` 与 `platform/workbench/web/`。
- Engine 只保留 C++/CUDA 核心、C++ SDK、CMake 和薄分发。
- Platform 提供独立应用运行时和 Browser SDK 发行。
- Engine 全量 ctest：62/62。

本发行仍为 Linux x86_64 软件验收；Platform 应用运行时和 Browser SDK 需要单独安装。
