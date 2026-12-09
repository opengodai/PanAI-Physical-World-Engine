# PanAI Physical World Engine v0.8.8.3

本版完成 Engine 原生发行与 Platform 应用运行时的运行时拆分。

- Engine 安装不再包含 `physical-ai`、workbench 或任何 Python worker/fixture。
- Engine 的 `panai` 启动器对 `physical-ai` 和 `serve` 通过 `PANAI_PLATFORM_ENV` 调用 Platform 应用运行时。
- Platform 单独安装 `platform/physical-ai` 与 `platform/workbench`，提供 `panai-physical-ai`、`panai-platform` 和 `platform-env.sh`。
- Engine 安装检查：`.py` 文件数为 0。
- Engine 全量 ctest：62/62。

本发行仍为 Linux x86_64 软件验收；Platform 应用运行时需要单独安装。
