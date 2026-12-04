# P1 离线验收

验收使用数值工况和仿真运行时。设备接入和现场数据验证按项目范围暂缓。

## 地下水代理

PanAI 可从注册的 PhysicsNeMo FNO 模型直接预测单层承压含水层水头。输入包含模型标识、网格、东西边界水头和两个方向的导水系数。输出标记为临时预测，记录模型与工况摘要。现有参考解入口可对比 MODFLOW 水头，并在启用原生回退时选用已校验的 MODFLOW 场。

冻结模型使用 48 个训练工况。验收使用种子 1005–1016 的 12 个独立 MODFLOW 留出工况，均通过模型输入检查和 25 mm 的 RMSE 验收门槛。平均 RMSE 为 **2.26 mm**，最坏工况 RMSE 为 **4.14 mm**，同批线性水头基线平均 RMSE 为 **44.85 mm**。验证脚本检查参考场摘要、留出工况身份、东西两侧水头边界，也覆盖越域拒绝、误差超限拒绝和启用原生回退时选用完整参考场。

CPU 常驻推理的中位数为 **0.41 ms**，计入每次输入检查和预测计算，共 96 次。每请求独立启动 Python、加载模型并落盘时，中位数为 **9.29 s**，完整 MODFLOW 作业为 **1.82 s**。两条进程级路径分别测量。

已验收的数值工况适用域为 8×12 网格、10 m×10 m 单元、固定东西边界。模型准入检查导水系数的数值范围，留出工况与训练工况属于同一类数值场。

## 钢框架位移与板级温度的跨工况预测

[代理入口](../physical-ai/case_surrogate.py) 用 PanAI 的框架求解和板级热网络分别生成训练数据。结构模型拟合跨度、左右柱高和截面尺度变化下的位移响应，竖向和水平线荷载按线弹性叠加。板级模型从时序数据拟合热状态推进系数，每一步读取板尺寸、容量、对流及节点导热，并用当前热功率更新下一时刻温度。输入和输出沿用物理单位。预测回执标明数值的位置、分量或采样时钟。

| 数值范围 | 训练 / 留出工况 | 平均单工况最大误差 | 最坏工况最大误差 |
| --- | ---: | ---: | ---: |
| 固定柱脚门架，跨度、柱高、截面尺度及荷载变化 | 150 / 24 | 0.000156 mm | 0.000593 mm |
| 双节点板级瞬态热网络，板尺寸、环境温度、散热边界和脉冲热负载变化 | 64 / 24 | 5.10×10⁻¹¹ °C | 2.08×10⁻¹⁰ °C |

留出工况使用独立随机种子，并逐项核对工况摘要与训练集互斥。最大误差门限分别为 0.10 mm 与 0.05 °C。板级误差衡量已定义被动两节点模型的数值逼近精度。结构模型的结果适用于固定拓扑和固定柱脚门架。两个领域都验证了超范围拒绝、超范围回退及实算误差超限回退。

```sh
mkdir surrogate-run
python -B physical-ai/case_surrogate.py train surrogate-run/model.json
python -B physical-ai/case_surrogate.py verify surrogate-run/model.json surrogate-run/acceptance.json
```

`acceptance.json` 中的 `frame.cases` 与 `board.cases` 各包含 24 个可单独预测的输入。将其中一项保存为 `case.json` 后，使用 `python -B physical-ai/case_surrogate.py predict surrogate-run/model.json frame case.json surrogate-run/prediction.json --compare --fallback`，或将 `frame` 改为对应的 `board`。输出标明是否实算对比、容差、模型和工况摘要及所选结果。原地训练、核验和预测需要 NumPy、SciPy，生成结构参考结果还需 IfcOpenShell。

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
  "$RELEASE_DIR" "$NEWTON_PYTHON" \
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

两个验收脚本分别在各自的输出目录生成 `acceptance.json`。
