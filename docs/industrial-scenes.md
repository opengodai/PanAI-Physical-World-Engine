# 重型机械制造与算力芯片设计

## 单台六轴机器人雕刻 PanAI

工件固定在夹具上，一台 C12-C1401 参考机械臂携一根电主轴和一把直径 12 mm 的球头刀。PanAI 将字形映射到半径 360 mm 的球冠上，以曲面法线确定刀轴方向，以局部切线确定腕部绕刀轴的姿态。每笔沿法线进刀至 2.5 mm 深，换笔时抬刀。动图从球头位置记录计算材料去除后的表面。

曲面参数坐标采用对称加减速。刻线进给上限为 120 mm/s，换笔沿法线抬刀 12 mm，加速度上限为 650 mm/s²。接近至撤离的模拟周期为 30.66 s。4,942 个位姿均通过正运动学回读和采样关节速度检查。全深刻线时刀轴相对竖直方向的倾角为 2.9°–35.7°。切削载荷、真实节拍及全机碰撞仍待独立验证。

动图加速回放走刀，成品段以侧光绕视球头切出的圆弧槽。刻深按仿真几何原尺度显示。

```sh
python physical-ai/robot_engraving.py cut.json
blender --background --factory-startup --python-exit-code 1 \
  --python scripts/gallery/epson_reference_render.py -- cut.json engraving-frames
ffmpeg -framerate 12 -i engraving-frames/frame-%03d.png \
  -lavfi 'split [a][b];[a] palettegen=stats_mode=diff [p];[b][p] paletteuse=dither=bayer:bayer_scale=4' \
  -loop 0 panai-c12-engraving.gif
```

独立机床的 XYZ+ABC 浮雕算例见[六轴机床仿真](../cam/six-axis-demo.py)。

### 加工动力学与轮廓误差

执行 `python physical-ai/robot_engraving.py --dynamics dynamics.json`，对同一台机械臂、一根电主轴和一把球头刀运行四种工况。求解按不大于 5 ms 的时间步计算重力、刚体惯性、切削反力和六轴驱动扭矩，用关节刚度估算切削额外引起的曲面法向偏移。结果保留逐轴超扭矩、超速及全深刻线超过 0.20 mm 轮廓误差限值的采样数。

| 离线工况 | 轨迹用时 | 峰值切削力 | 全深刻线最大法向偏移 | 超限采样 |
| --- | ---: | ---: | ---: | ---: |
| 360 mm 球冠、基准轨迹 | 30.66 s | 337.86 N | 3.573 mm | 4,939 |
| 360 mm 球冠、轨迹倍速 | 15.33 s | 675.27 N | 7.145 mm | 3,873 |
| 280 mm 球冠、基准进给 | 30.66 s | 337.16 N | 3.658 mm | 5,059 |
| 360 mm 球冠、有效切削参与系数 0.05 | 30.66 s | 16.89 N | 0.179 mm | 0 |

连杆质量、惯量、刚度、扭矩限值和切削参数均是数值工况设定。轻切削工况可以单独检查低载下的轮廓误差。高载工况超出线性柔度可用于解释刻槽形状的范围，表中偏移用于判定超限。静止姿态的关节重力矩与独立势能差分对照，最大绝对误差低于 **2×10⁻⁸ N·m**。

#### Pinocchio 独立逆动力学复算

复用现有 Isaac 专用环境中的 Pinocchio 4.1.0 RNEA，按六个关节的 Z–Y–Y–X–Y–X 轴序、连杆质心、惯量及 TCP 偏置独立建立刚体链。以归档的两条来源轨迹、各工况速度倍率及切削参与系数重建相同关节状态与切削外载。将世界坐标 TCP 力和力偶变换到末关节坐标并补偿力臂，比较全部 41,226 个时间样本。

| 工况 | 样本数 | 全六轴最大力矩差 |
| --- | ---: | ---: |
| 基准 | 11,073 | 0.001017 N·m |
| 倍速 | 8,007 | 0.011681 N·m |
| 高曲率 | 11,073 | 0.001210 N·m |
| 轻切削 | 11,073 | 0.001017 N·m |

四工况逐轴 RMSE ≤ 0.05 N·m、最大绝对误差 ≤ 0.20 N·m 的门限均通过。静止重力矩、已知 TCP 力与力偶、空载动态段和反转外力的反例也通过。报告包含每一轴最差时刻的关节角、速度、加速度和 TCP 外载，见 `verification/engraving-pinocchio-20261205.json`。本轮为同参数数值模型验证，实际设备载荷与位移盲测仍待数据。

运行时依赖为已存在的 `pin` 和 `libpinocchio` 4.1.0，两者安装包元数据标为 BSD-3-Clause，附带 LICENSE 文本为 BSD 2-Clause。本次仅在现有独立环境中调用，没有引入新的发行依赖。 [Pinocchio 上游](https://github.com/stack-of-tasks/pinocchio)

```bash
cd /home/arch-gpt--notebook001/dev/repos/PanAI-Physical-World-Engine
out=$(mktemp -d /dev/shm/panai-arm-rnea.XXXXXXXX)
/home/arch-gpt--notebook001/.venvs/ai/bin/python -B physical-ai/robot_engraving.py --dynamics "$out/dynamics.json"
build-physical-ai/isaac-env/bin/python -B verification/check_engraving_pinocchio.py "$out/dynamics.json" "$out/pinocchio.json"
```

## 六轴工业机器人 C12-C1401 参考上下料

按《爱普生工业机器人产品型号及选件》六轴总览，以最大负载优先、同一机型系列选标准循环时间更短的版本，选定 **C12-C1401 标准型，配 RC800-A**。PDF 第 38 页（印刷第 73–74 页）给出了规格、外形尺寸和工作包络。 [爱普生 C 系列官方规格](https://www.epson.jp/products/robots/lineup/6axis/c/)

| 规格 | C12-C1401 |
| --- | ---: |
| 最大／额定负载 | 12 kg／3 kg |
| J1 至 J5 中心／J6 手腕法兰面 | 1,400.6 mm／1,480.6 mm |
| 重复定位精度 | ±0.05 mm |
| 标准循环时间 | 0.484 s |

厂商循环时间对应 1 kg 负载、水平 300 mm、垂直 25 mm 的往返拱形运动，以及最优行程和速度条件。PanAI 的算例采用独立的 **6.6 s** 演示轨迹，夹具和工件名义合计 **2.4 kg**。机器人按公开臂展和关节速度上限建立近似 6R 运动学模型，求解 67 个末端位姿，用独立正运动学回读校验位置与姿态，检查六关节采样速度。渲染使用项目自建三维几何，演示工件抬升、腕部转姿和放置。控制器调参、动力学、夹持力和碰撞认证需要独立验证。

```sh
python physical-ai/epson_reference_tending.py c12-cell.json
blender --background --factory-startup --python-exit-code 1 \
  --python scripts/gallery/epson_reference_render.py -- c12-cell.json c12-frames
ffmpeg -framerate 5 -i c12-frames/frame-%03d.png \
  -lavfi 'split [a][b];[a] palettegen=stats_mode=diff [p];[b][p] paletteuse=dither=bayer:bayer_scale=4' \
  -loop 0 panai-c12-machine-tending.gif
```

求解需要 NumPy 和 SciPy。渲染需要 Blender Cycles 和 FFmpeg，使用原始轨迹的隔帧样本。JSON 保存全部六关节角、各关节空间位置、夹具状态和工件位姿。

## 风机叶片过弯运输

OIA Global 在苏格兰亨特斯顿项目中报告了 **104 m 叶片**和单节 **330 吨塔筒**。本算例只采用叶片长度。车组构型、叶片截面和路线均为离线建模假设。 [项目原文](https://www.oiaglobal.com/zh/case-study/worlds-largest-wind-turbines/)

前支点沿两段直道和半径 76 m 的四分之一圆弧前进，后支点在同一条中心线上按 64 m 刚性跨距求解。道路总宽 28 m，叶片水平布置，根部位于前支点，尾部悬伸 40 m。叶片宽度按给定站点线性插值。每个位姿在纵向和横向采样叶片，计算每个采样点到中心线的最近距离。水平余量等于半路宽减去该位姿的最大距离，负值表示在平面投影上越出铺装边界。

直线段最小余量为 **11.35 m**，全程最小余量为 **−9.72 m**，对应叶尖横截面的外缘。纵向和行进采样步长从 0.50 m 加密到 0.25 m 后，极值在厘米精度下一致。动图的橙线是叶尖中心的轨迹，青绿色区域是叶片扫过的平面范围。本模型用于路线几何比较，不含路侧障碍物高度、轴荷、风载或叶片弹性变形。

```sh
python physical-ai/wind_blade_transport.py blade-route.json
blender -b --factory-startup --python-exit-code 1 \
  --python scripts/gallery/wind_blade_transport.py -- blade-route.json blade-frames
python scripts/gallery/wind_blade_transport.py blade-route.json blade-frames panai-wind-blade-transport.gif
```

求解使用 NumPy。Blender Cycles 根据同一轨迹渲染叶片和前后车组，Pillow 与 DejaVu Sans 用于合成动图。

## 矿用带式输送机驱动站总装

[整机建模入口](../casting/conveyor_drive.py)将 97 个命名零部件装入同一个 STEP 总装，保持各部件几何和材质标识。输送带宽 760 mm，两滚筒中心距 2,600 mm。总装包括床身与脚座、驱动和回程滚筒、轴承座与托辊、电机、联轴器、减速箱、闭合输送带及护栏。PanAI 重开总装 STEP，读回 97 个实体。

[输送机动图](images/panai-conveyor-drive.gif)直接读取 STEP 的 97 个实体。总览之后，带体、护栏、减速箱盖和盖板螺栓按组抬升，露出床身上的托辊和传动部件，最后回到原设计位置。分解位移用于说明装配关系，实际拆装路径、间隙和公差需另行校验。五阶段装配图仍可用原装配渲染脚本复现。

```sh
python casting/conveyor_drive.py conveyor-drive
panai-physical-world-engine cad inspect conveyor-drive/conveyor-drive.step
python scripts/gallery/conveyor_factory.py conveyor-drive conveyor-meshes.json
blender --background --factory-startup --python-exit-code 1 \
  --python scripts/gallery/conveyor_factory.py -- conveyor-meshes.json conveyor-frames --frames 40
ffmpeg -framerate 7 -i conveyor-frames/frame-%03d.png \
  -lavfi 'split [a][b];[a] palettegen=stats_mode=diff [p];[b][p] paletteuse=dither=bayer:bayer_scale=4' \
  -loop 0 panai-conveyor-drive.gif
```

建模与 STEP 网格转换需要 CadQuery。车间动图使用 Blender Cycles 与 FFmpeg，优先用 CUDA 渲染。可运行 `python scripts/gallery/conveyor_render.py conveyor-drive assembly-sequence.gif` 生成五阶段装配图，该脚本需要支持 EGL 的 VTK、NumPy、Pillow 与 DejaVu Sans。

## 重型减速箱壳体铸后冷却

[壳体算例](../casting/gearbox_housing.py)由轴承座、加强筋、安装脚、开口法兰及浇排口组成。PanAI 重开 STEP，读回 **1 个实体、135 个面**和 **23.07 L** 的实体体积。Gmsh 生成 **65,191 个四面体**，网格体积与 STEP 相差约 **0.052%**。

冷却工况将型腔设为初始满载、金属初温 1,520 K，采用 300 K 环境和 650 W/(m²·K) 的有效换热系数。材料参数是本算例的输入。动图显示 3 s、15 s 和 35 s 的原生温度场。35 s 时体积平均温度为 **1,382.7 K**，体积加权液相率为 **26.1%**。当前工况用于检验铸后温度与凝固演化，填充过程、材料标定和缩孔预测各有独立的验证要求。

```sh
python casting/gearbox_housing.py gearbox.step
panai-physical-world-engine cad inspect gearbox.step
panai-physical-world-engine casting-mesh gearbox.step 22 Y -260 gearbox.msh --vent Y 248
printf '%s\n' '7100 620 35 1400 1480 220000' > iron.txt
for time in 3 15 35; do
  panai-physical-world-engine casting-thermal gearbox.msh "cool-${time}s" \
    3 1520 300 650 "$time" .01 iron.txt
done
```

运行需要 CadQuery、OCCT、Gmsh 和已启用 MFEM 的 PanAI 引擎。每个冷却目录包含 `model.mesh`、`temperature.gf`、`liquid-fraction.gf` 和 `cooling.csv`。

在生成 STEP 和冷却结果的目录运行以下命令。将 `PANAI_SOURCE` 设置为仓库路径。渲染需要 CadQuery、支持 EGL 的 VTK、NumPy、Pillow 和 DejaVu Sans 字体。输出目录中的 `gearbox.gif` 为动图。

```sh
python "$PANAI_SOURCE/scripts/gallery/gearbox_render.py" gearbox.step . gearbox-frames
```

## Vera Rubin NVL72 机柜级推理仿真

本场景参考 NVIDIA 公布的 **36 颗 Vera CPU、72 颗 Rubin GPU**。模型采用官方标称的单 GPU **HBM4 19.2 TB/s**、**FP16/BF16 4 PFLOP/s（稠密）**和机柜级 **NVLink 216 TB/s** 作为速率上限。动图中的机柜是逻辑布局。 [NVIDIA NVL72 官方规格](https://www.nvidia.com/en-us/data-center/vera-rubin-nvl72/)

PanAI 把 72 个 GPU 工作者分成 9 组，每组 8 个，执行 3 波共 27 个合成解码批次。每组由一个主机调度队列提交，GPU 先读 HBM，再执行张量计算，最后经历组内 ring all-reduce。模型按端点收发量计算通信服务时间，同时施加单端点和整机柜带宽上限。集合通信在一条共享服务队列上串行处理，GPU 在本组通信结束后才接收下一批。输入工作量、串行队列、无计算通信重叠及作用域均为本算例假设。

| 同一合成负载 | 批次 P95 延迟 | 完成 27 批用时 |
| --- | ---: | ---: |
| 公开规格作为模型上限 | 2.22 ms | 2.45 ms |
| 仅 HBM 带宽减半 | 2.25 ms | 2.48 ms |
| 仅 NVLink 带宽减半 | 4.49 ms | 4.83 ms |

在参考工况中，共享通信服务队列忙碌率为 **97.2%**，72 个 GPU 工作者平均张量计算忙碌率为 **4.2%**。这组假设下的主要瓶颈是集合通信。改变批大小、分组或通信重叠方式会改变瓶颈。结果用于比较模型参数，真实系统性能需要原生硬件基准测量。

```sh
python physical-ai/rubin_rack.py rubin-rack.json
python scripts/gallery/rubin_rack_render.py rubin-rack.json panai-vera-rubin-rack.gif
```

仿真脚本使用 Python 标准库。渲染需要 Pillow 和 DejaVu Sans。JSON 保留每批的 HBM 读取量、通信端点收发量，以及各事件的就绪、开始和结束时间，单位分别为十进制 MB 和微秒。

### 推理负载、供电和液冷联算

执行 `python physical-ai/rubin_rack.py --thermal rubin-thermal.json` 运行 25 秒的合成负载，每 0.25 秒交换一次调度与热状态。中间 15 秒的输入为每秒 10,800 批。各组按 HBM 和张量执行时间计算 GPU 功耗，用一阶热阻与热容预测组内代表性 GPU 的结温。GPU 离散频率依据上一窗口的最高结温、当前排队和平均供电上限选择。控制器优先完成更多批次，完成量相同时保留较高频率。

| 离线工况 | 峰值结温 | 峰值窗口平均机柜功率 | 高负载期完成量 |
| --- | ---: | ---: | ---: |
| 26 °C 进液、1.25 kg/s | 30.51 °C | 14.50 kW | 10,800 批/s |
| 61 °C 进液、0.25 kg/s | 68.18 °C | 14.50 kW | 10,800 批/s |
| 26 °C 进液、1.25 kg/s、供电上限 11.6 kW | 29.24 °C | 11.59 kW | 7,668 批/s |

高进液温度与低流量工况有 42 个窗口按 70% 频率运行，积压为零。限电工况的积压峰值为 1,740 次负载回放，每次回放含 27 批。三个工况逐窗口核对输入能量等于散热量与储热变化之和，最大绝对闭合误差小于 **3×10⁻¹¹ J**。输出同时保留频率比、排队长度、冷却液出口温度和功率。回放内部 P95 只计一次回放中的批间排队，跨窗口的等待由积压单独记录。

热阻、热容、功率系数、进液条件和控制阈值是可审计的数值算例参数。CPU、通信和其他机柜部件在热模型中合用固定辅助功耗。供电约束按 0.25 秒窗口平均功率求解，适用于本算例的负载与冷却敏感性比较。

## CPU / GPU / TPU 算力架构

| 参考架构 | 功能 | 原生 RTL 验证 |
| --- | --- | --- |
| CPU | 32 位 RISC-V 指令子集，寄存器 ALU、加载、写入和分支 | 17 步程序轨迹核对程序计数器、寄存器写回、访存与停机，额外检查非法指令拒绝 |
| GPU | 8 通道 SIMT 运算单元，比较产生谓词，分支由通道掩码控制 | 6 次指令派发验证 48 个通道结果，检查掩码和停用通道保持值 |
| TPU 类张量单元 | 8×8 脉动阵列，INT8 数据输入、INT32 累加 | 22 拍、64 个单元，共 1,408 项有效位及部分和检查 |

[架构 RTL](../hdl/compute-architectures.sv)与[测试平台](../hdl/compute-architectures-tb.sv)通过 PanAI 调用 Verilator 执行。动图读取原生运行日志，并排显示三个独立测试序列。GPU 展示通道执行单元，TPU 类阵列展示矩阵计算数据流。本例属于架构功能验收，综合、布局布线、时序收敛与流片验证需要另行开展。

```sh
panai-physical-world-engine hdl verilator "$VERILATOR" tb compute-run \
  hdl/compute-architectures.sv hdl/systolic-int8.sv hdl/compute-architectures-tb.sv
python scripts/gallery/compute_render.py compute-run/simulation.log panai-cpu-gpu-tpu.gif
```

## 4×4 INT8 阵列回归

[RTL](../hdl/systolic-int8.sv)实现 4×4 脉动阵列。两组有符号 INT8 操作数分别从西侧和北侧输入，每拍经过一个处理单元。数据有效位随操作数传播，处理单元进行乘法和 INT32 累加。

PanAI 调用 Verilator 跑了 **4 组 4×4 矩阵乘法**，覆盖负数、INT8 边界、全零及单位矩阵。独立矩阵计算对 **640 个周期与单元组合**逐项核对累加值与有效位。动图读取同一作业的逐拍日志，描绘逻辑数据流与实际累加值。本例验收到 RTL 功能仿真，综合、物理版图和工艺指标另行验证。

```sh
panai-physical-world-engine hdl verilator "$VERILATOR" tb int8-run \
  hdl/systolic-int8.sv hdl/systolic-int8-tb.sv
```

运行目录保留 `compile.log`、`simulation.log` 和 `result.json`。逐拍记录以 `TILE` 开头，输入记录以 `INPUT` 开头。

从仓库根目录运行以下命令可用 Pillow、DejaVu Sans 字体和 FFmpeg 从日志生成动图。

```sh
python scripts/gallery/chip_render.py int8-run/simulation.log int8-frames
ffmpeg -framerate 4 -i int8-frames/chip-%02d.png \
  -lavfi 'split [a][b];[a] palettegen [p];[b][p] paletteuse=dither=bayer' \
  -loop 0 panai-int8-systolic.gif
```

## 车辆实验室的四轮过坎回放

在车辆实验室展开「Chrono 四轮过坎实验」，选择道路和时刻即可查看轮载、车身坐标系中的轮心垂向行程、俯仰与垂向加速度。该面板回放 PyChrono 10.0.0 随包 Sedan 和 TMeasy 轮胎的原生轨迹，质量为 1,683.967 kg。页面上方的 Gladiator 坡道工况使用自己的车型参数与载重设置。

三组滑行均从 4 m/s 开始，前进为 +X，左侧为 +Y，向上为 +Z。台阶长度 0.6 m、高度 35 mm。左侧道路上前后轮依次通过，验收取前轮轮心 X 介于 −0.25 和 0.8 m、后轮 X 小于 −0.65 m 的时窗。四轮载荷为轮胎作用力在世界 Z 方向的分量。悬架行程以独立静止工况末态为基准，单位为 mm，代表轮心相对车身的垂向位移。体感加速度采用车身质心的世界垂向运动加速度。轮次序为左前、右前、左后、右后。

在仓库根目录使用已登记的 Chrono 专用解释器运行下列命令。输出路径须为新文件。

```bash
cd /home/arch-gpt--notebook001/dev/repos/PanAI-Physical-World-Engine
out=$(mktemp -d)
"${PANAI_CHRONO_PYTHON:-/tmp/panai-v040-chrono/env/bin/python}" -B physical-ai/vehicle_bump.py "$out/ride.json"
/home/arch-gpt--notebook001/.venvs/ai/bin/python -B verification/check_vehicle_bump.py "$out/ride.json"
```

1 ms 原生步长、20 ms 采样下，静态轮载之和与车重相差 0.34%。平地、双侧台阶和左侧台阶的前轴峰值左右载荷差分别为 15、64、3,923 N。改用 0.5 ms 原生步长后分别为 9、42、4,024 N。不同步长的滑行速度略有差异，以上峰值按轴的位置选窗。

独立对照采用车身垂向、俯仰、侧倾及四个簧下质量共七个自由度，用同一总质量、静态轴荷分配、路面高度、时钟和原生轮轴纵向轨迹驱动。轮距 1.6 m、各簧下质量 40 kg、悬架弹簧和阻尼、轮胎刚度及转动惯量为对照算例设定。左侧过坎时独立模型前轴峰值左右差为 3,685 N。与 Chrono 对齐后，左前轮载 RMSE 为 288 N，左前行程 RMSE 为 10.0 mm，垂向加速度 RMSE 为 0.416 m/s²。该对照验证左右响应，车辆实测标定仍待完成。
