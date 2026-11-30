import { ArrowRight, ArrowCounterClockwise, ChartBar, CheckCircle, Flask, ShieldWarning, Sparkle } from '@phosphor-icons/react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { PageHeading, LoadState } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { BankruptcyFactors, BankruptcyScore } from '@/components/bankruptcy-charts'
import { useSession } from '@/lib/session'
import { useLoad } from '@/lib/async'
import { parseBankruptcyAmount, type BankruptcyInfo, type BankruptcyResult } from '@/lib/bankruptcy-input'
import '@/bankruptcy.css'

const groups = ['Tài sản', 'Nợ & lợi nhuận giữ lại', 'Hoạt động kinh doanh', 'Lợi nhuận & khấu hao', 'Vốn hóa thị trường']
const hints: Record<string, string> = {
  X3: 'Chi phí khấu hao tài sản hữu hình và vô hình trong kỳ.', X4: 'Lợi nhuận trước lãi vay, thuế và khấu hao.',
  X8: 'Vốn hóa thị trường cùng kỳ; không thay bằng vốn chủ sở hữu.', X12: 'Lợi nhuận trước lãi vay và thuế.',
  X15: 'Lợi nhuận giữ lại lũy kế; có thể âm.',
}
const format = (value: number) => value.toLocaleString('vi-VN', { maximumFractionDigits: 12 })

export default function Bankruptcy() {
  const { api } = useSession()
  const model = useLoad('bankruptcy-model', signal => api<BankruptcyInfo>('/api/v1/bankruptcy/model-info', { signal }))
  const [inputs, setInputs] = useState<Record<string, string>>({})
  const [name, setName] = useState('')
  const [year, setYear] = useState(String(new Date().getFullYear() - 1))
  const [market, setMarket] = useState('US')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [result, setResult] = useState<BankruptcyResult | null>(null)
  const [submitted, setSubmitted] = useState<Record<string, string>>({})
  const [pending, setPending] = useState(false)
  const [failure, setFailure] = useState('')
  const [sample, setSample] = useState(false)
  const [revision, setRevision] = useState(0)
  const [resultRevision, setResultRevision] = useState(-1)
  const controller = useRef<AbortController | null>(null)
  const generation = useRef(0)
  const sampleIndex = useRef(0)
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => () => { controller.current?.abort() }, [])
  function changed() {
    generation.current += 1
    controller.current?.abort()
    setPending(false); setRevision(v => v + 1); setFailure(''); setSample(false)
  }
  function example() {
    const examples = model.data?.examples ?? []
    const entry = examples[sampleIndex.current++ % examples.length]
    if (!entry) return
    changed(); setInputs(Object.fromEntries(Object.entries(entry.features).map(([key, value]) => [key, format(value)])))
    setYear(String(entry.report_year)); setName(entry.name); setMarket('US'); setErrors({}); setSample(true)
  }
  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!model.data) return
    const next: Record<string, string> = {}; const features: Record<string, number> = {}
    for (const field of model.data.features) {
      const value = parseBankruptcyAmount(inputs[field.key] ?? '')
      if (value === null) next[field.key] = 'Nhập số hợp lệ, ví dụ 1.234,56; không để trống.'
      else features[field.key] = value
    }
    const reportYear = Number(year)
    if (!/^\d{4}$/.test(year) || reportYear < 1999 || reportYear > new Date().getFullYear()) next.year = 'Kiểm tra năm báo cáo.'
    setErrors(next)
    if (Object.keys(next).length) {
      requestAnimationFrame(() => document.getElementById('bk-' + Object.keys(next)[0])?.focus())
      return
    }
    controller.current?.abort(); const abort = new AbortController(); controller.current = abort
    const id = ++generation.current; const sentRevision = revision
    setPending(true); setFailure('')
    try {
      const response = await api<BankruptcyResult>('/api/v1/bankruptcy/predict', { method: 'POST', signal: abort.signal,
        body: { features, report_year: reportYear, market, display_name: name, input_unit: model.data.input_unit } })
      if (generation.current !== id || abort.signal.aborted) return
      setResult(response); setSubmitted({ ...inputs }); setResultRevision(sentRevision)
      requestAnimationFrame(() => { if (generation.current === id) heading.current?.focus() })
    } catch (error) {
      if (generation.current === id && !abort.signal.aborted) setFailure(error instanceof Error ? error.message : 'Không thể dự báo. Vui lòng thử lại.')
    } finally { if (generation.current === id) setPending(false) }
  }
  const data = model.data
  const complete = data?.features.filter(f => parseBankruptcyAmount(inputs[f.key] ?? '') !== null).length ?? 0
  const stale = !!result && resultRevision !== revision
  return <div className="page bankruptcy-page">
    <PageHeading title="Dự báo rủi ro phá sản" description="Khám phá tín hiệu tài chính qua mô hình học từ dữ liệu doanh nghiệp Mỹ." />
    <LoadState {...model} />
    {data && <>
      <div className="bk-research-banner"><Flask size={22} aria-hidden /><div><strong>Không gian nghiên cứu</strong><p>{data.unit_notice} Nhãn năm tiếp theo được tái dựng theo quy ước dữ liệu, chưa xác minh sự kiện từng công ty.</p></div><span className="bk-pill">Nghiên cứu</span></div>
      <div className="bk-workspace">
        <form className="bk-form" onSubmit={submit} noValidate>
          <section className="bk-card">
            <div className="bk-section-heading"><div><span className="bk-eyebrow">01 / HỒ SƠ PHÂN TÍCH</span><h2>Thông tin doanh nghiệp</h2></div><button type="button" className="bk-sample" onClick={example}><Sparkle size={16} />Điền mẫu</button></div>
            <div className="bk-fields">
              <label className="bk-wide">Tên hồ sơ <span className="bk-optional">Tùy chọn</span><Input value={name} maxLength={120} placeholder="Ví dụ: Hồ sơ phân tích A" onChange={e => { changed(); setName(e.target.value) }} /></label>
              <label>Năm báo cáo<Input id="bk-year" inputMode="numeric" value={year} aria-invalid={!!errors.year} onChange={e => { changed(); setYear(e.target.value) }} />{errors.year && <small className="bk-error">{errors.year}</small>}</label>
              <label>Thị trường<select value={market} onChange={e => { changed(); setMarket(e.target.value) }}><option value="US">Hoa Kỳ</option><option value="VN">Việt Nam · thử nghiệm</option><option value="other">Thị trường khác</option></select></label>
            </div>
            <p className="bk-field-note">Đơn vị: {data.unit_label}. Dùng dấu phẩy cho phần thập phân, dấu chấm để phân nhóm nghìn.</p>
            {market !== 'US' && <p className="bk-market-note">Mô hình chưa được kiểm chứng tại thị trường này. Kết quả chỉ phục vụ thử nghiệm.</p>}
          </section>
          <section className="bk-card">
            <div className="bk-section-heading"><div><span className="bk-eyebrow">02 / SỐ LIỆU TÀI CHÍNH</span><h2>Một năm, 18 chỉ tiêu</h2></div><span className="bk-completion">{complete}<small>/18</small></span></div>
            <div className="bk-progress" aria-label={`Đã nhập ${complete} trên 18 chỉ tiêu`}><i style={{ width: `${complete / 18 * 100}%` }} /></div>
            {groups.map((group, index) => <fieldset key={group} className="bk-field-group"><legend><span>{String(index + 1).padStart(2, '0')}</span>{group}</legend><div className="bk-fields">{data.features.filter(f => f.group === index).map(field => <label key={field.key} htmlFor={'bk-' + field.key}>{field.label}<Input id={'bk-' + field.key} inputMode="decimal" autoComplete="off" placeholder="0,00" value={inputs[field.key] ?? ''} aria-invalid={!!errors[field.key]} aria-describedby={'bk-help-' + field.key} onChange={e => { changed(); setInputs(v => ({ ...v, [field.key]: e.target.value })); setErrors(v => ({ ...v, [field.key]: '' })) }} /><small id={'bk-help-' + field.key} className={errors[field.key] ? 'bk-error' : 'bk-hint'}>{errors[field.key] || hints[field.key] || `${field.key} · ${data.unit_label}`}</small></label>)}</div></fieldset>)}
          </section>
          <div className="bk-submit-bar"><div><strong>{sample ? 'Đang sử dụng dữ liệu minh họa' : 'Sẵn sàng phân tích?'}</strong><small>Điểm và diễn giải được tính khi bạn gửi số liệu.</small></div><Button type="submit" disabled={pending} className="bk-submit">{pending ? 'Đang phân tích…' : 'Phân tích rủi ro'}<ArrowRight size={17} /></Button></div>
          <button type="button" className="bk-reset" onClick={() => { if (window.confirm('Xóa số liệu đang nhập?')) { changed(); setInputs({}); setResult(null); setErrors({}) } }}><ArrowCounterClockwise size={15} />Xóa số liệu</button>
          {failure && <p role="alert" className="bk-error bk-card">{failure}</p>}
        </form>
        <aside className="bk-results" aria-busy={pending}>
          {!result ? <div className="bk-card bk-welcome"><div className="bk-orbit"><ChartBar size={35} weight="duotone" /></div><span className="bk-eyebrow">TỪ SỐ LIỆU ĐẾN GÓC NHÌN</span><h2>Hiểu điểm số.<br />Nhìn rõ yếu tố ảnh hưởng.</h2><p>Nhập chỉ tiêu hoặc điền mẫu để khám phá kết quả của mô hình.</p><ol><li><CheckCircle size={19} />Kiểm tra dữ liệu đầu vào</li><li><ChartBar size={19} />Đọc điểm so với ngưỡng</li><li><Sparkle size={19} />Khám phá yếu tố tăng và giảm điểm</li></ol><div className="bk-welcome-footer">Không thay thế việc thẩm định doanh nghiệp.</div></div> : <>
            {stale && <div className="bk-stale" role="status">Số liệu đã thay đổi. Kết quả bên dưới thuộc lần phân tích trước; hãy dự báo lại.</div>}
            <section className={'bk-card bk-result-card ' + (result.prediction ? 'alert' : 'below')}>
              <span className="bk-eyebrow">KẾT QUẢ PHÂN TÍCH {stale ? 'TRƯỚC' : ''}</span>
              <h2 ref={heading} tabIndex={-1}>{result.prediction ? <ShieldWarning size={26} weight="duotone" /> : <CheckCircle size={26} weight="duotone" />}{result.prediction ? 'Vượt ngưỡng cảnh báo' : 'Dưới ngưỡng cảnh báo'}</h2>
              <p>{result.prediction ? 'Hồ sơ có điểm đạt ngưỡng cảnh báo của mô hình. Cần xem xét kỹ các yếu tố tài chính liên quan.' : 'Điểm chưa đạt ngưỡng cảnh báo. Điều này không đồng nghĩa doanh nghiệp không có rủi ro.'}</p>
              <BankruptcyScore result={result} />
              <div className="bk-result-meta"><span>Năm mục tiêu theo dataset <strong>{result.target_year}</strong></span><span>Phạm vi <strong>Nghiên cứu hồi cứu</strong></span></div>
              <p className="bk-chart-note">{result.scope_warning}</p>
              {!!result.data_warnings.length && <details className="bk-details"><summary>Lưu ý về phạm vi số liệu ({result.data_warnings.length})</summary><ul>{result.data_warnings.map(item => <li key={item} className="bk-chart-note">{item}</li>)}</ul><p className="bk-chart-note">Kiểm tra lại chỉ tiêu và đơn vị. Ngoài phạm vi không có nghĩa số liệu chắc chắn sai.</p></details>}
            </section>
            <section className="bk-card"><div className="bk-section-heading"><div><span className="bk-eyebrow">ĐẰNG SAU ĐIỂM SỐ</span><h2>Yếu tố ảnh hưởng</h2></div><ChartBar size={22} /></div><BankruptcyFactors result={result} /></section>
            <details className="bk-card bk-details"><summary>Số liệu đã dùng & phiên bản mô hình</summary><p className="bk-chart-note">{result.model_version}</p><div className="bk-table-wrap"><table><tbody>{data.features.map(f => <tr key={f.key}><th>{f.label}</th><td>{submitted[f.key]}</td></tr>)}</tbody></table></div></details>
          </>}
          <details className="bk-card bk-details"><summary>Mô hình được đánh giá thế nào?</summary><p className="bk-chart-note">Huấn luyện đến năm mục tiêu {data.split.train.target_max}; kiểm thử các năm {data.split.test.target_min}–{data.split.test.target_max} trên {data.metrics.n.toLocaleString('vi-VN')} hồ sơ, gồm {data.metrics.positives} mẫu dương. Đây không phải độ tin cậy riêng của hồ sơ vừa nhập, cũng chưa chứng minh hiệu quả ở giai đoạn hiện tại.</p><div className="bk-evaluation"><div><strong>{(data.metrics.recall * 100).toFixed(1)}%</strong><span>Mẫu dương được phát hiện</span></div><div><strong>{(data.metrics.precision * 100).toFixed(1)}%</strong><span>Cảnh báo khớp nhãn</span></div></div><p className="bk-chart-note">AP {data.metrics.AP.toFixed(3)} · ROC-AUC {data.metrics.ROC_AUC.toFixed(3)} · F2 {data.metrics.F2.toFixed(3)}. Mô hình {data.winner.replaceAll('_', ' ')}. Chưa kiểm chứng trên doanh nghiệp Việt Nam.</p></details>
        </aside>
      </div>
    </>}
  </div>
}
