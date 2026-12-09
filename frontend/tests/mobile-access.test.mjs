import test from 'node:test'
import assert from 'node:assert/strict'
import { safeNext, membershipsFor } from '../src/lib/mobile-access.ts'

test('post-login destinations stay within known app routes', () => {
  for (const value of ['https://evil.test', '//evil.test', '/\\evil', '/login', '/unknown', '/companies/AAA%0a']) assert.equal(safeNext(value), '/')
  assert.equal(safeNext('/companies/AAA?tab=risk'), '/companies/AAA?tab=risk')
  assert.equal(safeNext('/watchlists/12'), '/watchlists/12')
  assert.equal(safeNext('/alerts'), '/alerts')
})
test('follow state includes only owned lists and each actual membership', () => {
  const lists = [{id:1, owner_id:7, items:[{ticker:'AAA',company_id:3}]}, {id:2,owner_id:8,items:[{ticker:'AAA',company_id:3}]}, {id:3,owner_id:7,items:[{ticker:'AAA',company_id:3}]}]
  assert.deepEqual(membershipsFor(lists, 7, 'AAA').map(x=>x.id), [1,3])
  lists[0].items=[]
  assert.equal(membershipsFor(lists, 7, 'AAA').length, 1)
  lists[2].items=[]
  assert.equal(membershipsFor(lists, 7, 'AAA').length, 0)
})
