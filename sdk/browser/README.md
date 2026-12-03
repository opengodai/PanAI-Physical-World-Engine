# PanAI Physical World Engine SDK

浏览器同源 TypeScript／JavaScript SDK，适用于已登录的 BIM 工作区。首版封装生产的 `GET /api/panai-engine` 和 `POST /api/panai-engine`，浏览器会沿用工作区的登录会话。

## 安装与使用

本 SDK 为专有软件。自有代码保留全部权利，使用范围以权利人的书面授权为准。 [专有授权声明](LICENSE.md)

```bash
npm install ./panai-physical-world-engine-sdk-0.8.0.tgz
```

`measuredCastingPorosity(inspectedVolumeMm3, poreVolumeMm3)` 可离线计算三维检测区域的孔隙体积分数。例如检测 50 mm³，其中孔隙 0.25 mm³，返回 0.005（0.5%）。

```ts
import { PanAIEngineClient, PanAIEngineError } from '@panai/physical-world-engine-sdk'
import type { IndexedTriangleMesh } from '@panai/physical-world-engine-sdk'

const engine = new PanAIEngineClient()

async function subtract(a: IndexedTriangleMesh, b: IndexedTriangleMesh, signal?: AbortSignal) {
  try {
    const capabilities = await engine.capabilities({ signal })
    if (capabilities.meshBoolean !== 'cpu') throw new Error('当前后端不可用')
    const result = await engine.meshBoolean('subtract', a, b, { signal })
    return result
  } catch (error) {
    if (error instanceof PanAIEngineError && error.status === 401) {
      // 在 BIM 工作区提示重新登录。
    }
    throw error
  }
}
```

- 操作支持 `union`、`intersection`、`subtract`。输入为两个闭合、方向一致的三角网格。每三个 `positions` 数字代表一个顶点，每三个 `indices` 数字代表一个三角面。索引从 0 开始。
- 返回网格、体积、亏格、实际后端与输入／输出 SHA-256。建议在同一项目坐标和单位下传入两个网格。
- 两种调用都接受 `AbortSignal`。SDK 抛出带 HTTP 状态的 `PanAIEngineError`，便于区分登录过期、请求无效和服务繁忙。
- 生产网格布尔当前使用 CPU。桌面程序或服务间调用需要服务支持的独立认证方式。此包以工作区同源浏览器调用为使用范围。

## 统一项目与工作流服务

`PanAIPlatformClient` 覆盖版本化 `/api/v1`：项目、模型树、全部已配置命令、DAG
提交、异步任务、取消、重试和 WebSocket 进度事件。服务由
`panai-physical-world-engine serve --data PROJECT_DATA` 启动。

在项目目录内准备工况和网格，按 `capabilities().solvers` 的可用状态提交具名求解器。

```ts
import { PanAIPlatformClient } from '@panai/physical-world-engine-sdk'
const platform = new PanAIPlatformClient()
const job = await platform.submit(projectId, '拉伸', [
  { id: 'stretch', solver: 'nonlinear', args: ['tension.case', 'artifacts/stretch'] },
])
// 任务成功后从同源服务下载位移场。
const displacement = platform.artifactUrl(job.projectId, 'stretch/displacement.gf')
```

## 世界状态与决策

使用同版本的 PanAI 工作流服务。通过 `capabilities()` 查看当前部署可用的求解器。

- `advanceWorld()` 基于已归档的原生状态推进世界时间，重复提交同一请求时沿用原幂等键。
- `worldAdvanceResult()` 读取推进结果和下一次可用的状态来源 `nextSource`。
- SDK 同时提供世界分支、观测回放与校准、稳健预测与决策，以及原生求解结果查询。

## 文件

- `dist/index.js` 提供 ESM JavaScript。
- `dist/index.d.ts` 提供 TypeScript 类型。
