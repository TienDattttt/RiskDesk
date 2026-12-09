import test from 'node:test'
import assert from 'node:assert/strict'
import { confirmUpdate } from '../src/pwa/update.ts'
test('every update requires consent, including work outside forms such as CSV imports',()=>{
  let asked=0,posted=0,armed=0
  const worker={postMessage:()=>posted++}
  confirmUpdate(worker,()=>{asked++;return false},()=>armed++)
  assert.deepEqual([asked,posted,armed],[1,0,0])
  confirmUpdate(worker,()=>{asked++;return true},()=>armed++)
  assert.deepEqual([asked,posted,armed],[2,1,1])
})
