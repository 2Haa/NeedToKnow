import assert from 'node:assert/strict'
import {test} from 'node:test'
import {api} from '../src/api.ts'

test('read is same-origin and has no mutation token', async t => {
  t.mock.method(globalThis, 'fetch', async (path, options) => {
    assert.equal(path, '/api/history')
    assert.equal(options.method, 'GET')
    assert.equal(options.credentials, 'same-origin')
    assert.equal(options.cache, 'no-store')
    assert.equal(options.redirect, 'error')
    assert.deepEqual(options.headers, {'X-MedShield-UI': '1'})
    return Response.json({items: []})
  })
  assert.deepEqual(await api('/history'), {items: []})
})

test('explicit confirmation carries only the web CSRF token', async t => {
  t.mock.method(globalThis, 'fetch', async (_, options) => {
    assert.equal(options.method, 'POST')
    assert.equal(options.headers['X-MedShield-CSRF'], 'browser-token')
    assert.equal(options.headers.Authorization, undefined)
    assert.deepEqual(JSON.parse(options.body), {confirmed: true})
    return Response.json({task: {status: 'NOT_RELEASED'}, results: {}})
  })
  assert.deepEqual((await api('/plans/id/confirm', 'browser-token', {confirmed: true})).results, {})
})

test('transport failures never surface browser exception details', async t => {
  t.mock.method(globalThis, 'fetch', async () => { throw new Error('RAW_INTERNAL_TRANSPORT_DETAIL') })
  await assert.rejects(api('/session'), error => !error.message.includes('RAW_INTERNAL_TRANSPORT_DETAIL') && /本地网页服务/.test(error.message))
})
