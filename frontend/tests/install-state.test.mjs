import test from 'node:test'
import assert from 'node:assert/strict'
import {installBrowser, isStandalone} from '../src/pwa/install-state.ts'

const safari='Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 Version/18.5 Mobile/15E148 Safari/604.1'
test('standalone detects both standards and iOS without a persisted installation flag',()=>{
  assert.equal(isStandalone(false,false),false)
  assert.equal(isStandalone(true,false),true)
  assert.equal(isStandalone(false,true),true)
  assert.equal(isStandalone(true,true),true)
  assert.equal(isStandalone(false,undefined),false)
})
test('iPhone Safari and desktop-UA iPad support the Safari install flow',()=>{
  assert.equal(installBrowser(safari,'iPhone',5),'ios-safari')
  assert.equal(installBrowser('Mozilla/5.0 (Macintosh) AppleWebKit/605.1.15 Version/18.5 Safari/605.1.15','MacIntel',5),'ios-safari')
})
test('iOS alternative browsers and embedded browsers do not receive Safari instructions',()=>{
  for(const token of ['CriOS/130','FxiOS/130','EdgiOS/130','OPiOS/100','FBAV/1','Instagram 300','GSA/1','DuckDuckGo/1'])
    assert.equal(installBrowser(safari+' '+token,'iPhone',5),null,token)
})
test('Chromium gets its own browser flow; unsupported browsers do not get install instructions',()=>{
  assert.equal(installBrowser('Mozilla/5.0 Windows Chrome/143.0 Safari/537.36','Win32',0),'chromium')
  assert.equal(installBrowser('Mozilla/5.0 Windows Chrome/143.0 Edg/143.0','Win32',0),'chromium')
  assert.equal(installBrowser('Mozilla/5.0 Firefox/145.0','Win32',0),null)
  assert.equal(installBrowser('Mozilla/5.0 (Macintosh) Version/18.5 Safari/605.1.15','MacIntel',0),null)
})
