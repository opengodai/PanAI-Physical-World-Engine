# 建筑天气边界及观测对比验收

建筑热网络请求新增可选的 `ambientKByWindow`。其长度必须与 `forcingW` 一致，每个十五分钟或其他已声明时间窗均须给出全部房间的环境温度（K）。未提供时沿用原节点的固定环境温度。重新开始一段续算时，应提供对应下一段时钟的天气和供热数据。

本次合成民用建筑算例使用 12 个房间、672 个十五分钟窗，连续运行 7 天并完成 6 次检查点续算。每窗温度与独立矩阵解对照，共 8,064 个样本。完整数据见 [验收 JSON](building-weather-20261207.json)。该算例的天气、负荷、材料参数均为合成输入，尚未完成现场测量标定。

## 现场温度比对入口

将合法取得的建筑温度观测转换为 CSV，列为 `originUtc,timeSeconds,assetId,temperatureK`。时间相对求解任务的 UTC 起点，温度统一为 K；观测 ID 与求解输出一一对应。使用原作业输出进行对比：

```sh
python3 verification/compare_building_temperature.py \
  thermal-network-state.csv observed.csv thermal-network-result.json
```

工具检查时钟起点、样本重复、数值范围、最终时刻和精确时间/资产匹配，输出偏差、MAE、RMSE 和最大绝对误差。不得将错位样本、不同单位或不同设施的数据混合比较。观测覆盖范围由匹配样本数和仿真样本数报告。

验收中的模拟观测偏差为 ±0.5 K，工具读回 RMSE 0.5 K，拒绝错误时钟起点。此结果验证对比工具行为，不代表真实建筑的实测误差。
