# Net3 双水源供水管网

算例使用美国 EPA 发布的 Net3，含 92 个管网节点、117 段管道、2 个水源、2 台泵和 3 座水箱。场景使用 INP 文件自带的节点和管线坐标，泵的运行由原来的时刻表及水箱液位控制决定。 [EPA Net3 输入](https://github.com/USEPA/WNTR/blob/1.5.0/examples/networks/Net3.inp)

两组工况各运行 24 小时。基准组沿用原需水曲线，对照组将需水倍率升到 1.15。两组统一使用压力相关需水模型，最低供水水头为 0 m，额定供水水头为 20 m。管网按 EPANET 2.2 的原生水力事件推进，典型泵功率按 Net3 全局效率 75% 估算。

| 24 小时指标 | 基准 | 需水倍率 1.15 |
| --- | ---: | ---: |
| 原生水力事件（含终点） | 27 | 31 |
| 供水体积 | 59,675.8 m³ | 68,627.1 m³ |
| 335 号泵运行时间 | 6.90 h | 15.08 h |
| 水泵估算总耗电 | 3,004.3 kWh | 5,540.2 kWh |
| 最大节点流量守恒残差 | 0.0000364 L/s | 0.0000421 L/s |

动图左侧显示需水升高工况。节点颜色对应压力水头，管线粗细对应流量，箭头显示主要管段的原生流向。右侧同步比较 1 号水箱水位与泵组功率。图中位置取自基准文件的布局坐标，数值属于算例模拟。

在安装 WNTR 的环境中指定已安装的 PanAI 水力工作进程。以 WNTR 1.5.0 的 Net3 输入复现可得到上述数据，其输入 SHA-256 为 `ea3e825c4fef0b5cba47fb06301bc85253f18b6364dc96c44d9fb492c40faa52`。

```sh
python physical-ai/net3_water_demo.py Net3.inp \
  /path/to/panai/bin/physical_ai_hydraulic_network.py net3-result
```

结果目录包含管网拓扑、两组归一成 LPS 的 EPANET 工况、节点压力、管道流量、水箱水位、泵状态、泵功率和汇总。 [水力工作流](workflow-guide.md#压力相关管网供水) · [EPA EPANET](https://www.epa.gov/water-research/epanet)
