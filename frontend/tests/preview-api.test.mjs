import test from 'node:test'
import assert from 'node:assert/strict'
import { previewApi, previewClientApi } from '../src/pwa/preview-api.ts'
test('Vercel preview requires an explicit isolated HTTPS backend',()=>{
  for(const value of [undefined,'http://api.test','https://user:secret@api.test','https://api.test?token=x','https://production.test']) assert.throws(()=>previewApi(value,'https://production.test'))
  assert.equal(previewApi('https://preview-api.test/','https://production.test'),'https://preview-api.test')
})
test('same-origin API is opt-in for Preview and still validates the isolated upstream',()=>{
  assert.equal(previewClientApi('preview','https://stage.test','https://prod.test','1'),'')
  assert.equal(previewClientApi('preview','https://stage.test','https://prod.test',undefined),'https://stage.test')
  assert.equal(previewClientApi('production','https://stage.test','https://prod.test','1'),undefined)
  assert.equal(previewClientApi(undefined,'https://stage.test','https://prod.test','1'),undefined)
  assert.throws(()=>previewClientApi('preview',undefined,'https://prod.test','1'))
  assert.throws(()=>previewClientApi('preview','https://prod.test','https://prod.test','1'))
})
