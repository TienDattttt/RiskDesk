import test from 'node:test'
import assert from 'node:assert/strict'
import { previewApi } from '../src/pwa/preview-api.ts'
test('Vercel preview requires an explicit isolated HTTPS backend',()=>{
  for(const value of [undefined,'http://api.test','https://user:secret@api.test','https://api.test?token=x','https://production.test']) assert.throws(()=>previewApi(value,'https://production.test'))
  assert.equal(previewApi('https://preview-api.test/','https://production.test'),'https://preview-api.test')
})
