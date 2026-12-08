import assert from 'node:assert/strict'
import {readFileSync,existsSync} from 'node:fs'
import {fileURLToPath} from 'node:url'
import {resolve} from 'node:path'

const root=fileURLToPath(new URL('../dist/',import.meta.url))
const manifest=JSON.parse(readFileSync(resolve(root,'manifest.webmanifest'),'utf8'))
assert.equal(manifest.display,'standalone')
assert.equal(manifest.start_url,'/')
assert.equal(manifest.scope,'/')
for(const icon of [...manifest.icons,{src:'/icons/apple-touch-icon.png',sizes:'180x180'}]){
  const png=readFileSync(resolve(root,icon.src.slice(1)))
  assert.equal(png.subarray(1,4).toString(),'PNG')
  assert.equal(`${png.readUInt32BE(16)}x${png.readUInt32BE(20)}`,icon.sizes)
  assert.equal(png[25],2,'Home Screen icons must be opaque RGB')
}
const worker=readFileSync(resolve(root,'sw.js'),'utf8')
assert.ok(!worker.includes('__BUILD_VERSION__')&&!worker.includes('__PRECACHE__'))
const paths=JSON.parse(worker.match(/const PRECACHE = (\[.*?\])/)[1])
for(const path of paths){
  assert.ok(path.startsWith('/')&&!path.includes('/api/'),'Only explicit static resources can be precached')
  assert.ok(existsSync(resolve(root,path.slice(1))),`Precache resource was removed from final build: ${path}`)
}
assert.ok(paths.includes('/index.html'))
console.log(`PWA build verified: standalone manifest, opaque icons, ${paths.length} existing static cache resources.`)
