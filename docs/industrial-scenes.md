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
| 360 mm 球冠、基准轨迹 | 30.66 s | 337.86 N | 3.573 mm | 2,986 |
| 360 mm 球冠、轨迹倍速 | 15.33 s | 675.09 N | 7.145 mm | 1,591 |
| 280 mm 球冠、基准进给 | 30.66 s | 337.16 N | 3.658 mm | 2,995 |
| 360 mm 球冠、有效切削参与系数 0.05 | 30.66 s | 16.89 N | 0.179 mm | 0 |

连杆质量、惯量、刚度、扭矩限值和切削参数均是数值工况设定。轻切削工况可以单独检查低载下的轮廓误差。高载工况超出线性柔度可用于解释刻槽形状的范围，表中偏移用于判定超限。静止姿态的关节重力矩与独立势能差分对照，最大绝对误差低于 **2×10⁻⁸ N·m**。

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
