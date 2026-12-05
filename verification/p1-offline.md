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


## v0.8.3 之后：刚体接触与 CPU 分段计时（2026-12-05）

两套原生后端使用同一组箱体尺寸、密度、初值、步长 2 ms、摩擦系数 0.5 和重力 9.81 m/s²。箱体质量为 16 kg，原生质量和三个主惯量逐个与长方体解析值核对，场景初态按物体 ID 比较。独立参考使用库仑摩擦停止距离与斜面切向加速度。斜面在验证适配器中显式旋转地面及初始箱体，不改变原 JSON 场景的默认水平地面。

| 指标 | 解析值 | Chrono 10.0.0 | Drake 1.59.0 |
| --- | ---: | ---: | ---: |
| 水平滑动距离 | 101.94 mm | 100.94 mm | 102.59 mm |
| 双层箱体最终中心距 | 200 mm | 200.00 mm | 183.82 mm |
| 15° 斜面终态下坡位移 | 0 mm | <0.001 mm | 4.77 mm |
| 35° 斜面下坡加速度 | 1.609 m/s² | 1.946 m/s² | 1.729 m/s² |

Drake 默认点接触配置的原始失败回执保存在 `rigid-contact-20261205.json`，修订使用 SAP 和显式点接触刚度 1e6 N/m、耗散参数 1.0。复验采用原定滑动距离误差小于 40 mm、堆叠中心距误差小于 20 mm、斜面位移小于 25 mm 或加速度误差小于 0.5 m/s² 的界限，全部通过。修订后 Drake 堆叠仍有约 16.2 mm 的中心距偏差，不能据此认定任意刚体接触精度已经满足工业要求。详细数据见 `rigid-contact-20261205-corrected.json`。

连续碰撞参考限定固定朝向的长方体在一个窗口内作线性平移。解析区间为 4.25–5.75 ms，两端状态均无相交。原生实算在 10 ms 和 1 ms 时均存在未处理的穿越。250 μs 时，Chrono 与 Drake 的薄件位移分别为 2.78 和 2.68 mm，且移动体发生速度变化。正式 Chrono/Drake 批次入口已接受 250 μs，另用两次原生归档作业核对 80 步、81 帧与末态。其他后端和持续会话仍使用既有 1 ms 下限。这是有限工况的步长验证，尚未引入通用曲面网格 CCD、旋转物体连续碰撞或者 IPC Toolkit。完整记录见 `rigid-ccd-20261205.json`。

CPU 分段性能使用 Intel Core Ultra 9 290HX Plus 单机，600 步、2 ms，每组五次常驻运行。固定每步输出完整位姿、速度和角速度，以相同 JSONL 序列化方式写入内存文件。表中各阶段分别取五次测量中位数，单位 ms。

| 后端 | 箱体数 | 总耗时 | 原生推进与读回 | JSON 序列化 | 归档写入 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Chrono | 16 | 127.62 | 89.50 | 36.13 | 1.13 |
| Drake | 16 | 123.37 | 105.20 | 15.33 | 1.20 |

原生推进与读回目前一起计量，不能区分这两项各自成本。归档写入使用 tmpfs，无持久化同步开销。全量 1、4、16 箱体五次样本及首次调用计时见 `rigid-world-profile-20261205.json`。

复现脚本位于仓库根目录的 `verification/`，各自按原生解释器运行。

```bash
cd /home/arch-gpt--notebook001/dev/repos/PanAI-Physical-World-Engine
out=$(mktemp -d /dev/shm/panai-contact-replay.XXXXXXXX)
chrono_python=/tmp/panai-v040-chrono/env/bin/python
drake_python=/tmp/panai-drake-world-run/env/bin/python
"$chrono_python" -B verification/check_rigid_contact.py chrono "$out/chrono.json"
"$drake_python" -B verification/check_rigid_contact.py drake "$out/drake.json"
"$chrono_python" -B verification/check_rigid_slope.py chrono
"$drake_python" -B verification/check_rigid_slope.py drake
"$chrono_python" -B verification/check_swept_box_contact.py --backend chrono
"$drake_python" -B verification/check_swept_box_contact.py --backend drake
"$chrono_python" -B verification/profile_rigid_world.py chrono "$out/chrono-profile.json"
"$drake_python" -B verification/profile_rigid_world.py drake "$out/drake-profile.json"
```

### OpenUSD 资产交换

`physical-ai/usd_physics.py` 新增显式 Prim 路径与资产 ID 的刚体箱体批次导出，保存原始文件 SHA-256、坐标轴及长度和质量单位。Chrono/Drake 批次接受 `frictionCoefficient`，原生回执新增碰撞尺寸、质量、主惯量和注册材质的静/动摩擦读回。

`verification/check_usd_rigid_exchange.py` 生成真实厘米制、Y-up USD 文件并走同一个导出入口。两个显式 16 kg 的箱体被转换为 Z-up 的 0.4 × 0.4 × 0.2 m 刚体，位置 Z 分别为 0.1 和 0.3 m。两端均从实际碰撞几何读取尺寸与摩擦系数，再从原生刚体读取质量及三个主惯量 0.266667、0.266667、0.426667 kg·m²，保持资产 ID。不同静/动摩擦的反例被拒绝。第二组 USD 文件中，基座固定，臂杆以源 Z 轴为转轴，映射为世界 −Y；两端原生关节读回 ±30° 限位。重力下末态转角 Chrono −30.00027°、Drake −30.000002°，臂端绕 0.5 m 半径保持约束，驱动关节反例被拒绝。该导出范围为同 Prim 轴对齐箱体、共同静/动摩擦系数及被动固定/有限位转动关节树。关节转换与原 USD→Gazebo 会话共享。带驱动关节、非单位局部关节旋转、不同静/动摩擦和复合碰撞体的批次导入会被拒绝。 带 USD 关节的工况还在独立 CMake Release 构建上经工作台 HTTP 作业接口执行。Chrono 作业的原始工况作为 Drake 后续节点输入，两端 scene.json 摘要一致，各归档 151 帧并完成回执摘要核验。构建范围为 platform 和 physical-ai，现有发布包及开发服务未被替换。

```bash
cd /home/arch-gpt--notebook001/dev/repos/PanAI-Physical-World-Engine
out=$(mktemp -d /dev/shm/panai-usd-exchange.XXXXXXXX)
/home/arch-gpt--notebook001/.venvs/ai/bin/python -B verification/check_usd_rigid_exchange.py "$out/result" /tmp/panai-v040-chrono/env/bin/python /tmp/panai-drake-world-run/env/bin/python
```

### 当前 Newton 采样率复测

Newton 1.6.1 / Warp 1.19.0 使用 64 个并行双箱体世界、80 步、步长 10 ms，包含运动世界及静止对照世界。每个设备与采样频率五次暖运行；同一设备十次终态摘要一致。以下比较使用同一独立临时目录与内核缓存配置。峰值为五次测量的最大值（五样本最近秩 P95），单位 ms。

| 设备与采样间隔 | 作业中位数 | 暖运行最大值 | 轨迹字节数 |
| --- | ---: | ---: | ---: |
| CPU 每步 | 206.63 | 209.54 | 1,875,372 |
| CPU 每 10 步 | 170.91 | 172.77 | 206,321 |
| CUDA 每步 | 216.79 | 218.49 | 1,875,246 |
| CUDA 每 10 步 | 172.89 | 176.77 | 206,321 |

该次首次作业 CPU 14.10 s、CUDA 17.68 s，包含内核加载或编译。CUDA 进程通过 nvidia-smi 每 100 ms 左右采样，观察到 318 MiB 峰值进程显存（186 个有效样本）。最终源码上的已暖缓存 CPU/CUDA 对照保存完整终态，64 个世界的末态位置分量最大差为 4.66e-10 m，速度和姿态分量一致。最终源码五次暖运行中位数分别为 CPU 198.15/162.67 ms、CUDA 210.97/170.34 ms（每步/每十步采样）。首次作业在已有内核缓存下为 CPU 0.556 s、CUDA 0.681 s。轨迹字节减少约 89%，CPU 与 CUDA 暖运行中位耗时分别缩短约 17.3% 与 20.2%。采样降低会减少中间轨迹，不能直接作为完整输出工况的求解器提速。现有入口已经提供采样率控制，继续优先测冷启动和常驻运行。

原 CUDA 默认运行收到 SIGBUS；仅改变内核缓存目录后仍在编译阶段失败。用已存在的 Warp 1.17.0 专用环境复现失败后发现 /tmp inode 使用率 97%，将 CUDA 编译临时路径 TMPDIR 与 WARP_CACHE_PATH 同时指向独立 /dev/shm 目录，最小内核及完整 Newton CUDA 作业通过。后续 CMake 的 C++ 编译器探测也明确返回 /tmp 配额耗尽，在同类独立 TMPDIR 中完成构建。未改变依赖或宿主配置。原始记录与故障过程见 `newton-sampling-profile-20261205.json`。

```bash
cd /home/arch-gpt--notebook001/dev/repos/PanAI-Physical-World-Engine
out=$(mktemp -d /dev/shm/panai-newton-profile.XXXXXXXX)
mkdir "$out/tmp" "$out/cache"
TMPDIR="$out/tmp" WARP_CACHE_PATH="$out/cache" build-physical-ai/newton-env/bin/python -B verification/profile_newton_sampling.py cpu "$out/cpu.json"
TMPDIR="$out/tmp" WARP_CACHE_PATH="$out/cache" build-physical-ai/newton-env/bin/python -B verification/profile_newton_sampling.py cuda:0 "$out/cuda.json"
```
