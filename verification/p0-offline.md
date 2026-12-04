# P0 离线系统验收

验收使用原始 IFC、公开 FMI 参考模型和可控的仿真工况。楼面算例与联算案例都可在本地重复运行。

## 完整二层楼面梁系

[![二层梁系竖向位移分布](../docs/images/panai-villa-floor-analysis.gif)](../cae/advanced/ifc_floor_grillage.py)

场景来自钢结构别墅 IFC2X3。梁轴放置标高为 3.050 m 和 3.245 m 的整层主梁、次梁及边梁共 99 根。原 IFC 将其中 54 根归在首层容器，45 根归在二层容器。场景范围排除两根室外入口后部挑梁。

PanAI 读取原工字形截面、原生放置链和 IFC 连接。148 条梁间连接和 204 条梁柱连接进入模型。另有一条梁柱关系因平面间距为 1.303 m、超过 0.30 m 匹配容差而保留在拒绝清单。99 根梁均有通向试验支承的载荷路径。结果以原 IFC GlobalId 为键归档，采样点保存项目坐标和竖向位移。只读复查使用 IfcOpenShell 的原生挤出几何，逐件核对 99 根梁的轴向端点。

本算例将楼面理想化为承受线弹性竖向弯扭的梁格。在平面内以刚性偏置连接相邻梁轴，在柱连接处设置固定支承，每根梁施加 1 kN/m 的向下均布试载。楼板、开孔、柱身柔度和螺栓或焊缝的局部应力未进入模型。结果适用于这组离线试载的流程验收。

| 指标 | 0.50 m 档 | 0.25 m 档 |
| --- | ---: | ---: |
| 梁单元数 | 1,020 | 1,792 |
| 参与分析的 IFC 梁 | 99 | 99 |
| 总试载 | 404.405 kN | 404.405 kN |
| 最大绝对位移 | 11.522 mm | 11.619 mm |
| 全局竖向力闭合误差 | 0.00000019 N | 0.00000030 N |

按相同构件和轴线位置比对，两档的最大位移差为 0.0504 mm。源 IFC 的 SHA-256 为 `051d78d5a6a3f095b6c34ed282303f96b40ac2c58f509b6169571899c9d4405a`。

## FMI、电池和水箱跨进程联算

用仓库的 [FMI 控制器、电池和水箱工况](../physical-ai/coupled-process-example.json)向本地工作台提交不中断基线。第二次使用同一个世界版本和工况。在出现已提交的联合恢复点后终止此次作业的电池子进程。工作台将作业标为失败，公开恢复点和 SHA-256，随后按该恢复点提交剩余时段。

本次从 90 s 恢复，续算到 360 s。保留下来的前缀和续算后缀共 13 段事务，逐段的时钟、水箱状态、电池输出和接口账本与不中断基线在数值容差内一致。欠压动作在两条轨迹中都于 110.541 s 生效。不中断基线的最大水量残差为 0 m³，最大电能接口残差为 1.11 × 10⁻¹⁶ Wh。

两条轨迹的最终可比较检查点状态一致。FMI 控制器的内部序列化数据仍有字节差异，复现脚本会单独报告该差异。所记录的恢复位置取决于测试发现并终止子进程的时刻。

## 复现

梁系入口需要安装 NumPy、SciPy 和 IfcOpenShell。跨进程验收还需要 PanAI 工作台、含 FMPy 的 Python 运行环境、登记 `reference-feedthrough` 的 FMI 注册表，以及含 PyBaMM 的 Python 运行环境。所有写入均位于新建的本地证据目录。

```sh
mkdir -p build-p0-offline

python cae/advanced/ifc_floor_grillage.py "$IFC" build-p0-offline/floor-050 \
  --axis-elevation-m 3.05 --axis-elevation-m 3.245 --exclude-prefix 入口后部 --mesh-m 0.50

python cae/advanced/ifc_floor_grillage.py "$IFC" build-p0-offline/floor-025 \
  --axis-elevation-m 3.05 --axis-elevation-m 3.245 --exclude-prefix 入口后部 --mesh-m 0.25

python verification/p0_offline_systems.py "$IFC" \
  build-p0-offline/floor-050 build-p0-offline/floor-025 \
  "$PANAI_ENGINE" "$FMI_PYTHON" "$FMI_REGISTRY" "$BATTERY_PYTHON" \
  build-p0-offline/acceptance
```

各梁系结果目录包含 `result.json` 和 `member-displacement.json`。联算验收在 `acceptance/p0-acceptance.json` 发布摘要，同时保留基线、失败和续算的本地工作台归档。

可从细网格结果生成整层梁系动图。渲染按每帧实际投影范围居中取景，用颜色显示位移绝对值，竖向形变按帧放大至 35 倍。渲染需要 Pillow、NumPy 和 DejaVu Sans 字体。

```sh
python scripts/gallery/villa_floor_render.py build-p0-offline/floor-025 panai-villa-floor-analysis.gif
```

对照动画并排显示 Arch-GPT 原完整建筑渲染和二层楼面求解。两个视角分别呈现建筑与计算范围。

```sh
python scripts/gallery/villa_context_render.py docs/images/panai-steel-villa.gif \
  docs/images/panai-villa-floor-analysis.gif panai-villa-context.gif
```

## 整栋钢骨架展示

建筑段直接从《钢结构IFC深化1.blend》的原场景取景。该文件以实体视图和材质色保存，动画使用 Blender Workbench 读取相同的材质色与可见集合，包含原位建筑、庭院、泳池、树木和车辆。文件未配置渲染相机，因此另设相机拍摄整栋建筑。骨架段在独立场景中按原位显示 387 个钢构件。爆炸视图固定钢柱，分层移动梁组、屋面构件和梯梁，展开距离仅用于展示装配关系。二层楼面试载结果见上方位移图。

```sh
blender --background --factory-startup --disable-autoexec "$VILLA_BLEND" \
  --python-exit-code 1 --python scripts/gallery/villa_skeleton.py -- villa-frames --frames 36
ffmpeg -framerate 7 -i villa-frames/frame-%03d.png \
  -lavfi 'split [a][b];[a] palettegen [p];[b][p] paletteuse=dither=bayer:bayer_scale=4' \
  -loop 0 panai-villa-skeleton.gif
```
