# 建筑热网络续算验收

建筑热网络新增 `panai.building-thermal-checkpoint.v1`。结果中的 `checkpoint` 与最终 `physicalState` 一起作为下一次请求的输入，下一次请求通过 `resumeCheckpoint` 显式声明续算。校验绑定网络定义、材料和几何描述、步长、状态及本机原生求解库摘要。模型、状态或二进制变更时拒绝继续使用旧检查点。此契约适用于当前建筑热网络实现，尚无跨版本迁移机制。

## 本机验收

- 128 节点、96 个十五分钟窗，共 24 小时的民用建筑集中热容计算。
- 对照统一温度初始条件下的独立解析离散瞬态解。
- 完整运行与两段连续运行的状态、检查点及逐窗能量账逐项一致。
- 错误模型、时钟和求解库摘要三项注入均被拒绝。
- 基础构建 CTest 11/11，浏览器 SDK 5/5；使用锁定宿主依赖路径重配置全量构建后，指定建筑热网络及世界状态测试 4/4。

[测量明细](building-thermal-checkpoint-20261207.json)中的时间为单次本机任务，包括验证与文件输出。RSS 为整个验证进程的峰值，包含后续分段及异常输入测试。该合成验证没有现场材料测量或大型真实建筑模型，不能代替实际工程验收或 GPU 性能结论。

复现命令（从仓库根目录，构建已配置的 physical-ai 目标后）：

```sh
python3 verification/check_building_thermal_checkpoint.py build-v085-core/physical-ai
ctest --test-dir build-v085-core --output-on-failure
```
