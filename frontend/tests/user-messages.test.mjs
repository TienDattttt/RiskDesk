import assert from 'node:assert/strict'
import test from 'node:test'
import {httpErrorText,userErrorText} from '../src/lib/user-messages.ts'
import {ApiError,errorMessage,request} from '../src/lib/api.ts'
import {metricLabel} from '../src/lib/format.ts'
import {formatAuditPayloadEntries} from '../src/components/ops/helpers.ts'
import {bankruptcyFeatureLabel,bankruptcyLimitLabel} from '../src/lib/bankruptcy-input.ts'
import {readFileSync} from 'node:fs'

test('infrastructure details, stack traces, field names and unknown errors never become UI copy',()=>{
  for(const input of ['SQL Server localhost:1433: Traceback','Lỗi backend Redis cache','new_password value_error','TypeError: Cannot read properties of undefined','Lỗi tại https://example.test/api/v1/users']){
    const text=userErrorText(input)
    assert.match(text,/thử lại/)
    assert(!text.includes(input))
  }
  assert.match(errorMessage(new TypeError('Cannot read properties of undefined')),/thử lại/)
  assert.equal(userErrorText('Hãy nhập họ và tên.'),'Hãy nhập họ và tên.')
})
test('Vietnamese error prefixes cannot expose infrastructure vocabulary or absolute file locations',()=>{
  for(const word of ['API','endpoint','localhost','database','SQL Server','Redis','backend','frontend','server','Vercel','Git','commit','staging','production','cache','service worker','debug','TODO','máy chủ','cơ sở dữ liệu','bộ nhớ đệm','C:\\Users\\private','/opt/private/log','file:///private']){
    const result=userErrorText('Có lỗi tại '+word+'.')
    assert(!result.includes(word),word)
    assert.match(result,/thử lại/)
  }
})
test('HTTP errors preserve failure and give recovery, without exposing diagnostics',()=>{
  for(const status of [400,401,403,404,409,422,429,500,502,503,504]){
    const text=httpErrorText(status,'Redis SQL Server localhost exception')
    assert(!/Redis|SQL|localhost|exception/.test(text))
    assert(!/thành công|Hoàn tất/.test(text))
  }
  assert.match(httpErrorText(400,'Invalid or expired password reset token'),/gửi lại yêu cầu/)
  assert.match(httpErrorText(429,null,'45'),/45 giây/)
  assert(!httpErrorText(429,null,'<script>').includes('<script>'))
})
test('422 errors translate allowed field names and retain actionable validation',()=>{
  const result=httpErrorText(422,[{loc:['body','new_password'],type:'missing',msg:'Field required'},{loc:['body','full_name'],type:'string_too_short'}])
  assert.match(result,/mật khẩu mới/)
  assert.match(result,/Họ và tên/)
  assert(!/new_password|full_name|Field required|string_too_short/.test(result))
  assert.match(httpErrorText(422,['Email không hợp lệ']),/Email không hợp lệ/)
})
test('request method, body and auth are unchanged; failures retain status and internal detail',async()=>{
  const previous=globalThis.fetch
  let sent
  try{
    globalThis.fetch=async(url,options)=>{sent={url,options};return new Response(JSON.stringify({detail:'SQL Server diagnostic'}),{status:503,headers:{'X-Request-ID':'private-diagnostic-id'}})}
    await assert.rejects(()=>request('/api/v1/users/me','ui-only-token',{method:'PATCH',body:{full_name:'Minh'}}),error=>{
      assert(error instanceof ApiError)
      assert.equal(error.status,503)
      assert.equal(error.diagnostic,'SQL Server diagnostic')
      assert.equal(error.requestId,'private-diagnostic-id')
      assert(!/SQL|diagnostic/.test(error.message))
      return true
    })
    assert.equal(sent.options.method,'PATCH')
    assert.equal(sent.options.headers.get('Authorization'),'Bearer ui-only-token')
    assert.deepEqual(JSON.parse(sent.options.body),{full_name:'Minh'})
  }finally{globalThis.fetch=previous}
})
test('role labels and model feature names never fall back to raw identifiers',()=>{
  assert.equal(metricLabel('viewer'),'Thành viên')
  assert.equal(metricLabel('analyst'),'Thành viên')
  assert.equal(metricLabel('admin'),'Quản trị viên')
  assert.equal(metricLabel('unknown_internal_field'),'Chỉ tiêu chưa có tên')
  assert.match(metricLabel('missingindicator_roa_lag1'),/Thiếu dữ liệu:.*năm trước/)
})
test('translated audit conditions preserve which financial metric changed and have stable row keys',()=>{
  const rows=formatAuditPayloadEntries({before:{filters:{conditions:{debt_to_assets:{operator:'gt',value:0.6}}}},after:{filters:{conditions:{roa:{operator:'gt',value:0.6}}}}})
  assert.match(rows[0].value,/Nợ \/ Tổng tài sản/)
  assert.match(rows[0].value,/ROA/)
  assert.match(rows[0].value,/Lớn hơn/)
  assert.match(rows[0].value,/→/)
  assert(!/debt_to_assets|operator|conditions/.test(rows[0].value))
  const additional=formatAuditPayloadEntries({unknown_a:1,unknown_b:2})
  assert.equal(new Set(additional.map(row=>row.sourceKey)).size,2)
})
test('all current research limitations and input names have Vietnamese presentation without removing a warning',()=>{
  const metadata=JSON.parse(readFileSync(new URL('../../release/bankruptcy/metadata.json',import.meta.url),'utf8'))
  const contract=JSON.parse(readFileSync(new URL('../../release/bankruptcy/feature_contract.json',import.meta.url),'utf8'))
  const translated=metadata.limitations.map(bankruptcyLimitLabel)
  assert.equal(translated.length,metadata.limitations.length)
  for(const text of translated)assert.match(text,/[À-ỹĐđ]/)
  assert(translated.some(text=>/pháp lý/.test(text)))
  assert(translated.some(text=>/không phải kiểm định dự báo trước 12 tháng/.test(text)))
  assert(translated.some(text=>/tiền tệ/.test(text)))
  assert(translated.some(text=>/Việt Nam/.test(text)))
  for(const feature of contract.features)assert(!/^X\d+$/.test(bankruptcyFeatureLabel(feature.key)))
})

test('audit values never resolve inherited object properties',()=>{
  for (const value of ['constructor','__proto__','toString']) {
    const rows=formatAuditPayloadEntries({custom_field:value})
    assert.equal(rows.length,1)
    assert.equal(rows[0].value,value)
  }
})
