# 重型机械制造与算力芯片设计

## 矿用带式输送机驱动站总装

[整机建模入口](../casting/conveyor_drive.py)将 97 个命名零部件装入同一个 STEP 总装，保持各部件几何和材质标识。输送带宽 760 mm，两滚筒中心距 2,600 mm。总装包括床身与脚座、驱动和回程滚筒、轴承座与托辊、电机、联轴器、减速箱、闭合输送带及护栏。PanAI 重开总装 STEP，读回 97 个实体。

动图按床身装配、滚筒与轴承安装、驱动链装配、输送带安装和护栏装配五个阶段回放。几何表示名义总装；载荷、制造公差、干涉和实际产线节拍需要相应的工程输入才能验收。

```sh
python casting/conveyor_drive.py conveyor-drive
panai-physical-world-engine cad inspect conveyor-drive/conveyor-drive.step
python scripts/gallery/conveyor_render.py conveyor-drive panai-conveyor-drive.gif
```

建模需要 CadQuery。动图读取导出的 STEP 部件及清单，还需要支持 EGL 的 VTK、NumPy、Pillow 与 DejaVu Sans。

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
