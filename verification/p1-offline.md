# P1 离线验收

本轮使用数值工况和本机仿真运行时，设备接入和现场数据验证按现阶段约定暂缓。

## 地下水代理

PanAI 可从注册的 PhysicsNeMo FNO 模型直接预测单层承压含水层水头。输入包含模型标识、网格、东西边界水头和两个方向的导水系数。输出标记为临时预测，记录模型与工况摘要。现有参考解入口可对比 MODFLOW 水头，并在启用原生回退时选用已校验的 MODFLOW 场。

本次用既有 48 个训练工况的冻结模型，新增种子 1005–1016 的 12 个独立 MODFLOW 工况。12 个均通过模型输入检查和 25 mm 的 RMSE 验收门槛。平均 RMSE 为 **2.26 mm**，最坏工况 RMSE 为 **4.14 mm**，同批线性水头基线平均 RMSE 为 **44.85 mm**。验证脚本检查参考场摘要、留出工况身份、东西两侧水头边界，也覆盖越域拒绝、误差超限拒绝和启用原生回退时选用完整参考场。

CPU 常驻推理的中位数为 **0.41 ms**，计入每次输入检查和预测计算，共 96 次。每请求独立启动 Python、加载模型并落盘时，中位数为 **9.29 s**，完整 MODFLOW 作业为 **1.82 s**。两条进程级路径分别测量。

实测模型适用域为 8×12 网格、10 m×10 m 单元、固定东西边界。模型准入检查导水系数的数值范围，留出证据来自和训练案例同族的新数值场。

## v0.7.0 发行包回放

校验本地发行目录的 5 项 SHA-256 摘要，从源提交 `779712fe4232f1e1e96926e134a28e43360a2dc8` 的平台归档解压到新目录，以空用户目录及无继承动态库搜索路径启动。命令列表返回 36 项。Newton 使用显式指定的既有 Python 运行时。

| 后端 | 并行世界数 | 作业中位数 / 最大值（s） | 推进与归档（环境步/s） | 主机峰值 RSS（MiB） |
| --- | ---: | ---: | ---: | ---: |
| CPU | 8 | 3.18 / 3.23 | 5,347 | 405 |
| CPU | 64 | 2.92 / 2.93 | 43,952 | 403 |
| CPU | 256 | 3.03 / 3.13 | 147,492 | 404 |
| CUDA | 8 | 3.07 / 3.17 | 5,082 | 516 |
| CUDA | 64 | 3.03 / 3.17 | 40,655 | 517 |
| CUDA | 256 | 3.13 / 3.23 | 153,597 | 519 |

本机使用 Intel Core Ultra 9 290HX Plus 和 RTX 5090 Laptop GPU。每个组合先预热一次，再运行三次，均记录独立进程的完整作业时间。每个世界两轮、每轮 80 步，最大工况共 40,960 环境步。每组的三次轨迹 SHA-256 一致。检查同时覆盖接触后的目标运动、静止对照世界和轨迹摘要。表中 RSS 为主机内存，GPU 显存另待量化。

发行清单将 OCCT 列为宿主依赖。空环境直接运行 CAD 返回 127，缺少 `libTKDESTEP.so.8.0`。显式加载本机现有 OCCT 8.0.1 后，平台归档内的 `cad box` 写出 STEP，`cad inspect` 重开并读回 **1 个实体、6 个面、1,600 mm³**。这次回放核验了命令入口、Newton 和 STEP 读写，其余发行清单中的宿主依赖仍按能力分别验收。

## 复现

在仓库根目录执行，输出目录使用新的路径。运行前准备与发行包兼容的本地运行时及已校验的冻结权重。

```bash
python -I -B verification/p1_release.py \
  build-v070-release/release build-physical-ai/newton-env/bin/python \
  build-p1-offline/release-replay
```

```bash
PYTHONPATH="$PHYSICSNEMO_SITE" \
PANAI_GROUNDWATER_PYTHON="$GROUNDWATER_PYTHON" \
PANAI_MODFLOW6_EXECUTABLE="$MODFLOW6_EXECUTABLE" \
WARP_CACHE_PATH="$PWD/build-p1-offline/warp-fno" \
OPENBLAS_NUM_THREADS=1 \
"$PHYSICSNEMO_PYTHON" -B verification/p1_groundwater.py \
  "$PANAI_ENGINE" "$PHYSICSNEMO_REGISTRY" build-p1-offline/groundwater-replay
```

单独运行预测时，用模型环境执行 `python physical-ai/groundwater_fno.py INPUT OUTPUT`，以 `PANAI_PHYSICSNEMO_GROUNDWATER_REGISTRY` 指定注册表。验收脚本生成的 `prediction-input.json` 可作为输入样例。

本轮输出位于 `build-p1-offline/groundwater-verified/acceptance.json` 和 `build-p1-offline/release/acceptance.json`。
