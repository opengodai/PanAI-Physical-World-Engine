import { strict as assert } from 'node:assert'
import { test } from 'node:test'
import { PanAIEngineClient, PanAIEngineError, PanAIPlatformClient, measuredCastingPorosity } from './dist/index.js'

test('world save retains the typed physical state and common clock', async () => {
  const world = {schemaVersion:1, referenceFrame:{type:'local-cartesian',origin:'building'},
    assets:[{id:'buffer',kind:'thermal-buffer',label:'Buffer'}], observations:[],
    physicalState:{schemaVersion:1,clock:{originUtc:'2026-12-07T00:00:00Z',elapsedSeconds:60},
      materials:[],geometry:[],objects:[{id:'buffer',state:[{quantity:'temperature',unit:'K',value:300}]}]}}
  const client = new PanAIPlatformClient('/api/v1', async (_url, request) => {
    const body=JSON.parse(request.body)
    assert.deepEqual(body.world,world)
    assert.equal(body.baseRevision,null)
    return Response.json({revision:'1'.repeat(64),world})
  })
  assert.deepEqual((await client.saveWorld('project',world,null)).world,world)
})

test('measured casting porosity uses the inspected volume and rejects invalid measurements', () => {
  assert.equal(measuredCastingPorosity(50, 0.25), 0.005)
  assert.equal(measuredCastingPorosity(50, 0), 0)
  for (const inputs of [[0, 0], [10, 12], [Infinity, 1], [1, NaN]]) {
    assert.throws(() => measuredCastingPorosity(...inputs), RangeError)
  }
})

test('capability lookup uses the BIM session and preserves authentication errors', async () => {
  const engine = new PanAIEngineClient(async (url, request) => {
    assert.equal(url, '/api/panai-engine')
    assert.equal(request.credentials, 'same-origin')
    assert.equal(request.redirect, 'error')
    return Response.json({ error: 'Login required' }, { status: 401 })
  })
  await assert.rejects(engine.capabilities(), error => error instanceof PanAIEngineError && error.status === 401)
})

test('a partially empty mesh cannot masquerade as a valid Boolean result', async () => {
  const mesh = {positions: [0, 0, 0], indices: []}
  const sha = '1'.repeat(64)
  const client = new PanAIEngineClient(async () => Response.json({
    engine: 'PanAI Physical World Engine', version: '0.1.0', backend: 'cpu', operation: 'union',
    mesh, volume: 0, genus: 0, inputSha256: [sha, sha], outputSha256: sha,
  }))
  await assert.rejects(client.meshBoolean('union', mesh, mesh), PanAIEngineError)
})

test('world advance submits an idempotent request and reads the next source', async () => {
  const request = {
    source: { jobId: 'source-job', nodeId: 'solver' },
    worldRevision: 'revision',
    steps: 1,
    actions: { kind: 'rigid-velocity', commands: [] },
  }
  const nextSource = { jobId: 'advanced/job', nodeId: 'solver', sha256: 'a'.repeat(64) }
  const client = new PanAIPlatformClient('/api/v1', async (url, init) => {
    if (init.method === 'POST') {
      assert.equal(url, '/api/v1/world-advances')
      assert.equal(init.headers['Idempotency-Key'], 'advance-key')
      assert.deepEqual(JSON.parse(init.body), request)
      return Response.json({ id: nextSource.jobId, state: 'queued' }, { status: 202 })
    }
    assert.equal(url, '/api/v1/jobs/advanced%2Fjob/world-advance')
    return Response.json({ nextSource })
  })
  const job = await client.advanceWorld(request, 'advance-key')
  assert.deepEqual((await client.worldAdvanceResult(job.id)).nextSource, nextSource)
})
