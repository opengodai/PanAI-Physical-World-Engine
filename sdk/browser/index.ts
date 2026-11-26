/** Pore volume divided by the inspected 3D region, both expressed in mm³. */
export function measuredCastingPorosity(inspectedVolumeMm3: number, poreVolumeMm3: number): number {
  if (!Number.isFinite(inspectedVolumeMm3) || inspectedVolumeMm3 <= 0 ||
      !Number.isFinite(poreVolumeMm3) || poreVolumeMm3 < 0 || poreVolumeMm3 > inspectedVolumeMm3) {
    throw new RangeError('Pore volume must fit a finite positive inspected volume')
  }
  return poreVolumeMm3 / inspectedVolumeMm3
}

export interface IndexedTriangleMesh {
  readonly positions: readonly number[]
  readonly indices: readonly number[]
}

export type MeshBooleanOperation = 'union' | 'intersection' | 'subtract'
export type BackendAvailability = 'cpu' | 'cuda' | 'unavailable'
export type JobState = 'queued' | 'running' | 'cancelling' | 'succeeded' | 'failed' | 'cancelled' | 'blocked'

export type SolverId = 'linear-elasticity' | 'casting-thermal' | 'rigid-body-dynamics' | 'nonlinear' |
  'contact' | 'structural-dynamics' | 'fatigue' | 'fracture' | 'multiphysics' | 'fluid-structure' | 'casting-optimization'

export interface WorkflowNode {
  readonly id: string
  readonly command: string
  readonly solver?: SolverId
  readonly args?: readonly string[]
  readonly dependsOn?: readonly string[]
}

export type WorkflowNodeSpec = WorkflowNode |
  (Omit<WorkflowNode, 'command' | 'solver'> & { readonly solver: SolverId; readonly command?: never })

export interface WorkflowJob {
  readonly id: string
  readonly projectId: string
  readonly name: string
  readonly state: JobState
  readonly progress: number
  readonly createdAt: number
  readonly retryOf?: string | null
  readonly nodes: readonly (WorkflowNode & { readonly state: JobState; readonly exitCode: number | null })[]
}

export interface PlatformCapabilities {
  readonly version: string
  readonly commands: readonly string[]
  readonly transports: readonly ('rest' | 'websocket')[]
  readonly solvers: readonly { id: SolverId; command: string | null; maturity: 'production' | 'experimental' | 'adapter-required'; available: boolean }[]
}

export interface EngineCapabilities {
  engine: 'PanAI Physical World Engine'
  version: string
  meshBoolean: BackendAvailability
  sparseVolumeQuery: BackendAvailability
}

export interface MeshBooleanResult {
  engine: 'PanAI Physical World Engine'
  version: string
  backend: 'cpu'
  operation: MeshBooleanOperation
  mesh: IndexedTriangleMesh
  volume: number
  genus: number
  inputSha256: readonly [string, string]
  outputSha256: string
}

export class PanAIEngineError extends Error {
  constructor(message: string, readonly status?: number, options?: ErrorOptions) {
    super(message, options)
    this.name = 'PanAIEngineError'
  }
}

const endpoint = '/api/panai-engine'
const engineName = 'PanAI Physical World Engine'
const sha256 = /^[0-9a-f]{64}$/

function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function signature(value: unknown): value is string {
  return typeof value === 'string' && sha256.test(value)
}

function backend(value: unknown): value is BackendAvailability {
  return value === 'cpu' || value === 'cuda' || value === 'unavailable'
}

function validMesh(value: unknown): value is IndexedTriangleMesh {
  if (!record(value)) return false
  const { positions, indices } = value
  return Array.isArray(positions) && Array.isArray(indices) &&
    (positions.length === 0) === (indices.length === 0) &&
    positions.length % 3 === 0 && indices.length % 3 === 0 &&
    positions.every(Number.isFinite) &&
    indices.every(i => Number.isSafeInteger(i) && i >= 0 && i < positions.length / 3)
}

export class PanAIEngineClient {
  constructor(private readonly fetcher: typeof fetch = globalThis.fetch.bind(globalThis)) {}

  private async request(init: RequestInit): Promise<Record<string, unknown>> {
    let response: Response
    try {
      response = await this.fetcher(endpoint, {
        ...init, credentials: 'same-origin', cache: 'no-store', redirect: 'error',
      })
    } catch (error) {
      if (init.signal?.aborted) throw init.signal.reason ?? error
      throw new PanAIEngineError('PanAI Engine 请求未完成', undefined, { cause: error })
    }
    const data: unknown = await response.json().catch(() => undefined)
    if (init.signal?.aborted) throw init.signal.reason ?? new DOMException('Aborted', 'AbortError')
    if (!response.ok) {
      const reason = record(data) && typeof data.error === 'string'
        ? data.error : 'PanAI Engine 请求未完成'
      throw new PanAIEngineError(reason, response.status)
    }
    if (!record(data) || data.engine !== engineName || typeof data.version !== 'string')
      throw new PanAIEngineError('PanAI Engine 响应格式无效', response.status)
    return data
  }

  async capabilities(options: { signal?: AbortSignal } = {}): Promise<EngineCapabilities> {
    const data = await this.request({ method: 'GET', signal: options.signal })
    if (!backend(data.meshBoolean) || !backend(data.sparseVolumeQuery))
      throw new PanAIEngineError('引擎能力响应无效', 200)
    return {
      engine: engineName, version: data.version as string,
      meshBoolean: data.meshBoolean, sparseVolumeQuery: data.sparseVolumeQuery,
    }
  }

  async meshBoolean(
    operation: MeshBooleanOperation,
    a: IndexedTriangleMesh,
    b: IndexedTriangleMesh,
    options: { signal?: AbortSignal } = {},
  ): Promise<MeshBooleanResult> {
    if (operation !== 'union' && operation !== 'intersection' && operation !== 'subtract')
      throw new TypeError('unsupported mesh Boolean operation')
    const data = await this.request({
      method: 'POST', signal: options.signal,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ operation, backend: 'cpu', a, b }),
    })
    if (data.backend !== 'cpu' || data.operation !== operation || !validMesh(data.mesh) ||
        typeof data.volume !== 'number' || !Number.isFinite(data.volume) ||
        typeof data.genus !== 'number' || !Number.isSafeInteger(data.genus) ||
        !Array.isArray(data.inputSha256) || data.inputSha256.length !== 2 ||
        !signature(data.inputSha256[0]) || !signature(data.inputSha256[1]) ||
        !signature(data.outputSha256)) {
      throw new PanAIEngineError('网格成果回执无效', 200)
    }
    return {
      engine: engineName, version: data.version as string, backend: 'cpu', operation,
      mesh: data.mesh, volume: data.volume, genus: data.genus,
      inputSha256: [data.inputSha256[0], data.inputSha256[1]], outputSha256: data.outputSha256,
    }
  }
}

/** Client for the project/workflow service started by `panai-physical-world-engine serve`. */
export class PanAIPlatformClient {
  constructor(
    private readonly baseUrl = '/api/v1',
    private readonly fetcher: typeof fetch = globalThis.fetch.bind(globalThis),
  ) {}

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    let response: Response
    try {
      response = await this.fetcher(this.baseUrl + path, {
        ...init, credentials: 'same-origin', cache: 'no-store', redirect: 'error',
        headers: { 'Content-Type': 'application/json', ...init.headers },
      })
    } catch (error) {
      if (init.signal?.aborted) throw init.signal.reason ?? error
      throw new PanAIEngineError('PanAI Platform 请求未完成', undefined, { cause: error })
    }
    const data: unknown = await response.json().catch(() => undefined)
    if (!response.ok) {
      const reason = record(data) && typeof data.error === 'string' ? data.error : 'PanAI Platform 请求未完成'
      throw new PanAIEngineError(reason, response.status)
    }
    return data as T
  }

  capabilities(options: { signal?: AbortSignal } = {}): Promise<PlatformCapabilities> {
    return this.request('/capabilities', { signal: options.signal })
  }
  projects(options: { signal?: AbortSignal } = {}): Promise<{ projects: readonly { id: string; name: string }[] }> {
    return this.request('/projects', { signal: options.signal })
  }
  createProject(name: string, options: { id?: string; signal?: AbortSignal } = {}) {
    return this.request<{ id: string; name: string }>('/projects', {
      method: 'POST', signal: options.signal, body: JSON.stringify({ id: options.id, name }),
    })
  }
  jobs(options: { signal?: AbortSignal } = {}): Promise<{ jobs: readonly WorkflowJob[] }> {
    return this.request('/jobs', { signal: options.signal })
  }
  artifactUrl(projectId: string, artifactPath: string): string {
    const encoded = artifactPath.split('/').filter(Boolean).map(encodeURIComponent).join('/')
    return `${this.baseUrl}/projects/${encodeURIComponent(projectId)}/artifacts/${encoded}`
  }
  submit(projectId: string, name: string, nodes: readonly WorkflowNodeSpec[], options: { signal?: AbortSignal } = {}) {
    return this.request<WorkflowJob>('/jobs', {
      method: 'POST', signal: options.signal, body: JSON.stringify({ projectId, name, nodes }),
    })
  }
  cancel(jobId: string, options: { signal?: AbortSignal } = {}) {
    return this.request<WorkflowJob>(`/jobs/${encodeURIComponent(jobId)}/cancel`, { method: 'POST', signal: options.signal })
  }
  retry(jobId: string, options: { signal?: AbortSignal } = {}) {
    return this.request<WorkflowJob>(`/jobs/${encodeURIComponent(jobId)}/retry`, { method: 'POST', signal: options.signal })
  }
  events(origin = globalThis.location?.origin): WebSocket {
    if (!origin) throw new PanAIEngineError('WebSocket origin is required')
    const url = new URL('/ws', origin); url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
    return new WebSocket(url)
  }
}
