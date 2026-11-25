# PanAI Physical World Engine SDK

浏览器同源 TypeScript／JavaScript SDK，适用于已登录的 BIM 工作区。首版封装生产的 `GET /api/panai-engine` 和 `POST /api/panai-engine`，浏览器会沿用工作区的登录会话。

## 安装与使用

```bash
npm install ./panai-physical-world-engine-sdk-0.2.0.tgz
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

## 文件

- `dist/index.js` 提供 ESM JavaScript。
- `dist/index.d.ts` 提供 TypeScript 类型。
