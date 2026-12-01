# PanAI Physical World Engine

**面向工程与物理 AI 的世界引擎。** PanAI 将原生求解器接入版本化世界，推进状态、跨域联算并比较方案。每次运行保留资产、工况、求解器版本与结果来源。

[下载 v0.4.0](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.4.0) · [构建引擎](docs/engine-guide.md#构建和入口) · [调用示例](docs/workflow-guide.md#调用示例)

## 世界能力展示

<table>
  <tr>
    <td width="33%" valign="top">
      <a href="docs/engine-guide.md#用原生求解器推进世界"><img src="docs/images/panai-world-advance.png" alt="Drake 重放已归档的 40 ms，并应用速度动作推进至 90 ms"></a><br>
      <strong>推进世界状态</strong><br>
      Drake 重放已归档的刚体轨迹，核对一致后应用新动作。
    </td>
    <td width="33%" valign="top">
      <a href="physical-ai/coupled-process-example.json"><img src="docs/images/panai-coupled-world.png" alt="FMI 与 PyBaMM 联算的水箱液位，110.54 秒发生欠压"></a><br>
      <strong>多物理联合仿真</strong><br>
      FMI 水箱与 PyBaMM 电池从联合检查点续算，定位欠压事件。
    </td>
    <td width="33%" valign="top">
      <a href="docs/workflow-guide.md#热泵耗电与电池供电"><img src="docs/images/panai-energy-decision.png" alt="EnergyPlus 两个设计日下四种供热策略的耗电与缺口比较"></a><br>
      <strong>用物理结果做决策</strong><br>
      在两个 EnergyPlus 设计日中比较四种供热策略，并按约束选优。
    </td>
  </tr>
</table>

## 下载与安装

| 交付 | 版本与入口 |
|---|---|
| 浏览器 SDK | [v0.4.0 安装包](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/download/v0.4.0/panai-physical-world-engine-sdk-0.4.0.tgz) · [SHA-256 清单](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/download/v0.4.0/SHA256SUMS) |
| Linux 引擎、工作台与 C++ SDK | [v0.4.0 发行附件](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.4.0) · [全平台包说明](docs/engine-guide.md#全平台发布包) |

```sh
sha256sum --ignore-missing -c SHA256SUMS
npm install ./panai-physical-world-engine-sdk-0.4.0.tgz
```

浏览器端通过 `PanAIPlatformClient` 向同版本工作流服务提交作业和读回结果。 [SDK 用法](sdk/browser)

## 文档导航

| 想做什么 | 阅读入口 |
|---|---|
| 构建、安装和调用世界 API | [构建与接入手册](docs/engine-guide.md) |
| 查找求解器、工况及跨域示例 | [领域工作流手册](docs/workflow-guide.md) |
| 集成到应用 | [浏览器 SDK](sdk/browser/README.md) · [C++ SDK 示例](examples/cpp-sdk) |
| 阅读 CAE 工况与流固耦合说明 | [高级 CAE 手册](cae/advanced/README.md) |
| 查看设计与验证证据 | [世界引擎架构](docs/world-engine-architecture.md) · [验收记录与图版](docs/verification-guide.md) |
