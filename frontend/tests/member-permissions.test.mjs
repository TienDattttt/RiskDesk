import test from 'node:test'
import assert from 'node:assert/strict'
import { routeAccess } from '../src/lib/access-policy.ts'
import { metricLabel } from '../src/lib/format.ts'

const business=['/analytics','/companies','/companies/AAA','/screening','/compare','/scoring','/bankruptcy','/watchlists','/watchlists/1','/alerts','/reports','/more']
test('guest navigation cannot open private pages, including deep links',()=>{
  for(const path of ['/','/install'])assert.equal(routeAccess(undefined,path),'public')
  for(const path of [...business,'/admin'])assert.equal(routeAccess(undefined,path),'login')
})
test('legacy role codes have identical member routes and never admin routes',()=>{
  for(const role of ['viewer','analyst']) {
    assert.equal(metricLabel(role),'Thành viên')
    for(const path of ['/',...business])assert.equal(routeAccess(role,path),'allowed')
    assert.equal(routeAccess(role,'/admin'),'forbidden')
    assert.equal(routeAccess(role,'/admin/users'),'forbidden')
  }
  assert.equal(routeAccess('admin','/admin'),'allowed')
  for(const path of business)assert.equal(routeAccess('admin',path),'allowed')
})
test('account routes remain available for existing sessions and malformed cached roles fail closed',()=>{
  for(const role of [undefined,'viewer','analyst','admin','superadmin']) {
    for(const path of ['/login','/register','/forgot-password','/reset-password','/activate'])assert.equal(routeAccess(role,path),'account')
  }
  for(const role of ['superadmin','member','ADMIN','',null]) {
    assert.equal(routeAccess(role,'/admin'),'login')
    assert.equal(routeAccess(role,'/companies'),'login')
  }
})
