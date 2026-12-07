# 多房间与围护结构热联算

新增民用建筑能耗建模入口，复用现有原生 thermal-network 求解。输入多个房间的初始温度、等效热容、通风热损失系数、围护墙构造和分时热输入。房间与墙体热节点在同一时间窗中联合求解。内隔墙连接两个房间，外墙连接房间与室外天气边界；室内表面温度不再依赖预先指定的固定室温。

输入中的 `outsideRoom` 为相邻房间 ID 时生成内隔墙连接，为 null 时生成室外边界。已有墙体建材、几何、SI 单位与分层热阻逻辑保持共用。房间采用集中热容，墙体采用一维分层离散。

```sh
python3 physical-ai/building_energy_model.py physical-ai/building-energy-example.json /tmp/panai-building.json
build-v085-core/panai-physical-world-engine physical-ai thermal-network --thermal-network-json "$(cat /tmp/panai-building.json)"
python3 verification/check_building_energy_model.py build-v085-core/physical-ai
```

开发验收覆盖封闭双房间的能量交换、外墙及分时室内热输入、独立矩阵求解对照和非法房间关联拒绝。[结构化验收记录](building-energy-model-20261207.json)。本接口限于现有集中参数建筑热网络，尚不包含房间内空气流场或湿迁移。
