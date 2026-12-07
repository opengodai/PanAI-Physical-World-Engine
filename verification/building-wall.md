# 民用建筑墙体层间导热与收敛验收

新增建筑围护结构一维分层建模工具。输入明确的建筑墙体面积、构造层厚度、密度、比热、导热系数、内外表面换热系数和分时温度，生成既有 thermal-network 求解器的标准请求。各离散单元保留材料、体积及 SI 热状态，容量采用原有材料—几何推导。模型假设为平面一维导热与表面换热，尚未包含二维热桥、湿迁移或现场测得的材料参数。

从仓库根目录复现：

```sh
python3 physical-ai/building_wall.py physical-ai/building-wall-example.json /tmp/panai-wall-job.json
build-v085-core/panai-physical-world-engine physical-ai thermal-network --thermal-network-json "$(cat /tmp/panai-wall-job.json)"
python3 verification/check_building_wall.py build-v085-core/physical-ai
```

## 实测验收

- 14 单元双层建筑墙体，包含内外表面换热阻，与独立串联热阻稳态解比较。
- 8、16、32、64 单元均质墙体余弦温度瞬态解析对照，固定时间步缩小网格。
- 固定空间网格、60、30、15、5 秒时间步对照独立半离散解析解。
- 检查绝热工况整体热量守恒及三种非法输入拒绝。
- 基础构建 CTest 13/13。

结构化数据：[building-wall-20261207.json](building-wall-20261207.json)。全部参数和对照来自合成建筑工况的解析解；现场热流计、传感器和材料试验仍是实际工程验收的待补证据。
