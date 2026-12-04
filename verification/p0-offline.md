# P0 离线系统验收

验收使用原始 IFC、公开 FMI 参考模型和可控的仿真工况。楼面算例与联算案例都可在本地重复运行。

## 三维梁柱框架

[三维框架入口](../cae/advanced/ifc_building_frame.py) 从 IFC 的梁、柱和杆件读取直线挤出轴线与截面。框架同时计算轴向、双向弯曲和扭转，按原 IFC 连接关系传递力和力矩。输入指定柱脚标高、连接容差和世界坐标下的线荷载。可按一个或多个标高选取水平受载构件，也可向全部梁与杆件加载。结果按 GlobalId 记录节点位移、柱脚反力、源 IFC 摘要以及荷载与反力的平衡误差。

采用线弹性钢材与刚性连接，支持锐角对称工字形和矩形空心截面。显式工况支持逐支座约束世界坐标的六个自由度。软件会拒绝缺少支承路径或包含不支持截面的框架。距离超限的 IFC 连接单独记录，支座力矩以回执中的支座坐标为参考点。

[两层 IFC 回归](check_ifc_building_frame.py) 生成两段连续柱及两根不同标高的梁。上层单独加载时，柱脚竖向反力为 **2,000 N**，柱顶轴向短缩与解析值一致。两层同时施加竖向和侧向线荷载时，柱脚反力为 **4,000 N** 竖向与 **−600 N** 侧向，最大力矩平衡误差小于 **0.000001 N·m**。此回归验收三维框架入口。原别墅 IFC 的全楼结果仍待验证。

```sh
python -B verification/check_ifc_building_frame.py build-villa-frame-check
```

原 Blender 文件保存的 IFC 引用已找到，文件名为《钢结构别墅.ifc》，SHA-256 与下文两档楼面结果相同。源模型含 269 根 IfcBeam、53 根 IfcColumn、212 个 IfcMember 和 9 个 IfcFooting。梁、柱或杆件与基础之间有 9 条实体连接。IfcStructuralAnalysisModel、IfcStructuralLoad 和 IfcBoundaryCondition 的记录数均为零，整栋验收仍需原设计构件范围、支座自由度和荷载表。

按原骨架渲染脚本的名称规则预检 375 个候选构件。两件相减后的布尔实体通过原生 IFC 几何核验，完整保留 16.099 m 梁轴跨度和 4.032818 m 柱轴跨度。采用 0.30 m 轴距容差及 10 nm 浮点比较容差时，898 条源连接进入预检，一条轴距为 1.303 m 的连接超限。另有四根梁的不同轴线位置因自动连接归并而指向同一计算节点。356 个构件在最大的连通组，其余 19 个构件分属屋面、楼梯、边梁和柱等独立组。计算建模时必须复核这些连接或独立支承。

显式工况通过 `--engineering-case case.json` 读取。文件采用 `panai.ifc-building-frame-case.v1`，用 `sourceSha256` 绑定原件。 `members` 列出审定的构件 GlobalId，`supports` 为每个支座给出端点分数（0 或 1）及平移 X/Y/Z、转动 X/Y/Z 的六项约束，`loads` 为各受载构件给出世界坐标下的三分量线荷载（N/m）。两层测试用两处不同约束分担同一 2,000 N 竖向荷载，固定柱脚和仅限竖向的梁端支座分别返回 **1,021.27 N** 和 **978.73 N**，另验证了原件摘要不匹配时拒绝计算。测试目录保存完整工况与回执。

经工程复核的布尔构件可在 `grossSectionMembers` 中列出，入口核验原生布尔实体的轴向跨度后采用相减前的名义截面。经复核的连接位置可在 `jointStations` 中按 `ifcRelationId` 给出 `relatingStation` 和 `relatedStation`，两者按原 IFC 关系方向记录构件轴线上的比例。回归检查覆盖显式连接位置、布尔截面审批和缺少审批时的拒绝。

框架求解在对自由刚度矩阵作对角缩放后检查分解主元。两层回归仅保留柱脚三个平移约束时，整体转动机构会在计算位移前被拒绝。原约束工况的 2,000 N 支座反力闭合复验通过。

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

联算从 90 s 恢复，续算到 360 s。保留的前缀和续算后缀共 13 段事务，逐段的时钟、水箱状态、电池输出和接口账本与不中断基线在数值容差内一致。欠压动作在两条轨迹中都于 110.541 s 生效。不中断基线的最大水量残差为 0 m³，最大电能接口残差为 1.11 × 10⁻¹⁶ Wh。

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
