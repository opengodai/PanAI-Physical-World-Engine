# 民用建筑条带热桥验收

新增二维截面条带建模工具，复用既有建筑墙体层间热阻处理、热状态契约和原生热网络求解。各条带可以使用不同建材，厚度方向单元边界要求对齐，相邻条带通过半单元串联热阻建立横向导热连接。第三维按明确的墙高形成体积及换热面积，条带的外侧边界视为绝热。

复现入口：

```sh
python3 physical-ai/building_thermal_bridge.py physical-ai/building-thermal-bridge-example.json /tmp/panai-bridge.json
build-v085-core/panai-physical-world-engine physical-ai thermal-network --thermal-network-json "$(cat /tmp/panai-bridge.json)"
python3 verification/check_building_thermal_bridge.py build-v085-core/physical-ai
```

## 验收范围

- 两条带、8 个单元，4 个横向导热连接。
- 均质建筑墙体稳态温度与一维串联热阻解析解对照。
- 保温层与砌体条带组合，96 个时间窗，全量 768 个温度样本与独立矩阵求解对照。
- 验证横向半单元热阻、能量账及不对齐网格拒绝。
- 现有基础 CTest 14/14，示例 CLI 作业校验见 JSON。

[结构化验收数据](building-thermal-bridge-20261207.json)。本模型限于规则矩形条带和建筑集中热容离散；本次为合成算例，不代表通用二维/三维有限元热桥标准或实际建筑检测。复杂节点、规范标准算例及现场材料标定仍待独立验收。
