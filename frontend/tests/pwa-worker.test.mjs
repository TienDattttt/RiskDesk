import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import vm from 'node:vm'

function worker(network = true) {
  const handlers={}, entries=new Map(), stored=[]
  const cache={addAll:async urls=>urls.forEach(url=>entries.set(url,new Response('cached '+url))),match:async key=>entries.get(typeof key==='string'?key:new URL(key.url).pathname),put:async(key,value)=>{stored.push(key);entries.set(key,value)}}
  const self={location:{origin:'https://riskdesk.test'},addEventListener:(type,fn)=>handlers[type]=fn,skipWaiting:()=>stored.push('activated'),clients:{claim:async()=>{}}}
  vm.runInNewContext(fs.readFileSync(new URL('../src/pwa/service-worker.js',import.meta.url),'utf8').replaceAll('__BUILD_VERSION__','test').replace('/*__PRECACHE__*/[]',JSON.stringify(['/index.html','/assets/app.js'])),{self,URL,Request,Response,caches:{open:async()=>cache,keys:async()=>[],delete:async()=>{}},fetch:async()=>{if(!network)throw new Error('offline');return new Response('network')}})
  return {handlers,stored}
}
test('worker bypasses private APIs, Authorization, cross-origin and writes',()=>{
  const {handlers}=worker()
  for(const [path,options] of [['/api/v1/alerts',{}],['/api/v1/public/overview',{}],['/assets/app.js',{headers:{Authorization:'Bearer secret'}}],['https://other.test/app.js',{}],['/assets/app.js',{method:'POST'}],['/ready',{}]]){
    let intercepted=false
    handlers.fetch({request:new Request(new URL(path,'https://riskdesk.test'),options),respondWith:()=>intercepted=true})
    assert.equal(intercepted,false,path)
  }
})
test('offline navigations use shell; waiting worker needs explicit activation',async()=>{
  const {handlers,stored}=worker(false)
  await new Promise(resolve=>handlers.install({waitUntil:promise=>promise.then(resolve)}))
  let response
  handlers.fetch({request:{url:'https://riskdesk.test/',method:'GET',mode:'navigate',headers:new Headers()},respondWith:promise=>response=promise})
  assert.equal(await (await response).text(),'cached /index.html')
  assert.equal(stored.includes('activated'),false)
  handlers.message({data:{type:'SKIP_WAITING'}})
  assert.equal(stored.includes('activated'),true)
})
