import { strict as assert } from 'node:assert'
import { test } from 'node:test'
import { PanAIEngineClient, PanAIEngineError } from './dist/index.js'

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
