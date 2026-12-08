import { userErrorText } from '@/lib/user-messages'
import {
  ArrowCounterClockwise, ArrowRight, ChartBar, CheckCircle, ClockCounterClockwise, DownloadSimple, FilePdf,
  Flask, ShieldWarning, Sparkle, Trash, UploadSimple,
} from '@phosphor-icons/react'
import { useEffect, useRef, useState, type ChangeEvent, type FormEvent, type KeyboardEvent } from 'react'
import { DataTable, Feedback, KpiStrip, LoadState, PageHeading, Pagination, Segmented, State, type KpiStripItem } from '@/components/common'
import {
  AltmanComponentWaterfall,
  AltmanZGauge,
  BankruptcyFactors,
  BankruptcyScore,
  BatchScatterChart,
  EvaluationByYearChart,
} from '@/components/bankruptcy-charts'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useLoad, useTask } from '@/lib/async'
import {
  BANKRUPTCY_FEATURE_KEYS,
  bankruptcyFeatureLabel,
  bankruptcyLimitLabel,
  bankruptcyCsvTemplate,
  parseBankruptcyAmount,
  parseBankruptcyCsv,
  validateBankruptcyFeatures,
  type AltmanUSResult,
  type BankruptcyAssessmentDetail,
  type BankruptcyAssessmentPage,
  type BankruptcyBatchResponse,
  type BankruptcyInfo,
  type BankruptcyResult,
  type ParsedBankruptcyCsvRow,
} from '@/lib/bankruptcy-input'
import { count, date, downloadBlob, number, percent, score } from '@/lib/format'
import { useRoute } from '@/lib/navigation'
import { toCsv } from '@/lib/risk'
import { useSession } from '@/lib/session'
import '@/bankruptcy.css'

type Tab = 'single' | 'batch' | 'history'
type HistoryFilter = 'all' | 'above' | 'below'

const groups = ['Tài sản', 'Nợ & lợi nhuận giữ lại', 'Hoạt động kinh doanh', 'Lợi nhuận & khấu hao', 'Vốn hóa thị trường']
const hints: Record<string, string> = {
  X1: 'Tài sản ngắn hạn; không vượt quá tổng tài sản.',
  X3: 'Chi phí khấu hao tài sản hữu hình và vô hình trong kỳ (≥ 0).',
  X4: 'Lợi nhuận trước lãi vay, thuế và khấu hao.',
  X5: 'Hàng tồn kho (≥ 0); không vượt quá tài sản ngắn hạn.',
  X8: 'Vốn hóa thị trường cùng kỳ (≥ 0); không thay bằng vốn chủ sở hữu.',
  X10: 'Tổng tài sản (> 0).',
  X12: 'Lợi nhuận trước lãi vay và thuế.',
  X14: 'Nợ ngắn hạn (≥ 0); không vượt quá tổng nợ phải trả.',
  X15: 'Lợi nhuận giữ lại lũy kế; có thể âm.',
  X17: 'Tổng nợ phải trả (≥ 0).',
}
const formatViInput = (value: number) => value.toLocaleString('vi-VN', { maximumFractionDigits: 12 })
const zoneNames: Record<string, string> = { distress: 'Vùng nguy hiểm', grey: 'Vùng xám', safe: 'Vùng an toàn' }
const zoneClass = (zone?: string | null) => zone === 'distress' ? 'distress' : zone === 'grey' ? 'grey' : 'safe'

export default function Bankruptcy() {
  const { api, downloadReport, session } = useSession()
  const route = useRoute()
  const routeTab = route.params.get('tab')
  const routeAssessmentRaw = route.params.get('assessment')
  const routeAssessmentId = routeAssessmentRaw && /^\d+$/.test(routeAssessmentRaw) ? Number(routeAssessmentRaw) : null
  const model = useLoad('bankruptcy-model', signal => api<BankruptcyInfo>('/api/v1/bankruptcy/model-info', { signal }))
  const [tab, setTab] = useState<Tab>(() =>
    routeTab === 'history' || routeTab === 'batch' || routeTab === 'single' ? routeTab : 'single',
  )
  const [inputs, setInputs] = useState<Record<string, string>>({})
  const [name, setName] = useState('')
  const [year, setYear] = useState(String(new Date().getFullYear() - 1))
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [result, setResult] = useState<BankruptcyResult | null>(null)
  const [submitted, setSubmitted] = useState<Record<string, string>>({})
  const [pending, setPending] = useState(false)
  const [failure, setFailure] = useState('')
  const [sample, setSample] = useState(false)
  const [revision, setRevision] = useState(0)
  const [resultRevision, setResultRevision] = useState(-1)

  const [csvRows, setCsvRows] = useState<ParsedBankruptcyCsvRow[]>([])
  const [csvHeaderError, setCsvHeaderError] = useState('')
  const [batchResult, setBatchResult] = useState<BankruptcyBatchResponse | null>(null)
  const [historyPage, setHistoryPage] = useState(1)
  const [historyFilter, setHistoryFilter] = useState<HistoryFilter>('all')
  const [selectedDetail, setSelectedDetail] = useState<BankruptcyAssessmentDetail | null>(null)

  const pdfTask = useTask()
  const batchTask = useTask()
  const historyTask = useTask()
  const history = useLoad<BankruptcyAssessmentPage>(
    `bankruptcy-history-${tab === 'history' ? 'active' : 'idle'}-${historyPage}`,
    signal => tab === 'history'
      ? api<BankruptcyAssessmentPage>(`/api/v1/bankruptcy/assessments?page=${historyPage}&page_size=20`, { signal })
      : Promise.resolve({ items: [], total: 0, page: historyPage, page_size: 20 }),
  )

  const controller = useRef<AbortController | null>(null)
  const generation = useRef(0)
  const sampleIndex = useRef(0)
  const heading = useRef<HTMLHeadingElement>(null)
  const detailHeading = useRef<HTMLHeadingElement>(null)
  const tabRefs = useRef<Partial<Record<Tab, HTMLButtonElement | null>>>({})
  const csvFileInput = useRef<HTMLInputElement>(null)
  const loadedDeepLinkId = useRef<number | null>(null)
  useEffect(() => () => { controller.current?.abort() }, [])

  useEffect(() => {
    if (routeTab === 'history' || routeTab === 'batch' || routeTab === 'single') {
      setTab(routeTab)
    }
    if (routeTab === 'history' && routeAssessmentId && routeAssessmentId !== loadedDeepLinkId.current) {
      loadedDeepLinkId.current = routeAssessmentId
      void historyTask.run(async () => {
        const detail = await api<BankruptcyAssessmentDetail>(`/api/v1/bankruptcy/assessments/${routeAssessmentId}`)
        setSelectedDetail(detail)
        requestAnimationFrame(() => {
          detailHeading.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
          detailHeading.current?.focus()
        })
      })
    }
  }, [api, routeTab, routeAssessmentId])

  const tabOrder: Tab[] = ['single', 'batch', 'history']
  function handleTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, current: Tab) {
    const idx = tabOrder.indexOf(current)
    let nextIdx: number | null = null
    if (event.key === 'ArrowRight') nextIdx = (idx + 1) % tabOrder.length
    else if (event.key === 'ArrowLeft') nextIdx = (idx - 1 + tabOrder.length) % tabOrder.length
    else if (event.key === 'Home') nextIdx = 0
    else if (event.key === 'End') nextIdx = tabOrder.length - 1
    if (nextIdx == null) return
    event.preventDefault()
    const nextTab = tabOrder[nextIdx]
    setTab(nextTab)
    tabRefs.current[nextTab]?.focus()
  }

  function changed() {
    generation.current += 1
    controller.current?.abort()
    setPending(false)
    setRevision(v => v + 1)
    setFailure('')
    setSample(false)
  }

  function example() {
    const examples = model.data?.examples ?? []
    const entry = examples[sampleIndex.current++ % examples.length]
    if (!entry) return
    changed()
    setInputs(Object.fromEntries(Object.entries(entry.features).map(([key, value]) => [key, formatViInput(value)])))
    setYear(String(entry.report_year))
    setName(entry.name)
    setErrors({})
    setSample(true)
  }

  async function submitSingle(event: FormEvent) {
    event.preventDefault()
    if (!model.data) return
    const parsed: Partial<Record<string, number>> = {}
    for (const field of model.data.features) {
      const value = parseBankruptcyAmount(inputs[field.key] ?? '')
      if (value !== null) parsed[field.key] = value
    }
    const reportYear = /^\d{4}$/.test(year) ? Number(year) : null
    const nextErrors = validateBankruptcyFeatures(parsed, reportYear)
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length) {
      const firstKey = Object.keys(nextErrors)[0]
      requestAnimationFrame(() => document.getElementById('bk-' + firstKey)?.focus())
      return
    }
    const features = parsed as Record<string, number>
    controller.current?.abort()
    const abort = new AbortController()
    controller.current = abort
    const id = ++generation.current
    const sentRevision = revision
    setPending(true)
    setFailure('')
    try {
      const response = await api<BankruptcyResult>('/api/v1/bankruptcy/predict', {
        method: 'POST',
        signal: abort.signal,
        body: {
          features,
          report_year: reportYear!,
          market: 'US',
          display_name: name.trim(),
          input_unit: model.data.input_unit,
          save_history: true,
        },
      })
      if (generation.current !== id || abort.signal.aborted) return
      setResult(response)
      setSubmitted({ ...inputs })
      setResultRevision(sentRevision)
      requestAnimationFrame(() => { if (generation.current === id) heading.current?.focus() })
    } catch (error) {
      if (generation.current === id && !abort.signal.aborted) {
        setFailure(error instanceof Error ? error.message : 'Không thể dự báo. Vui lòng thử lại.')
      }
    } finally {
      if (generation.current === id) setPending(false)
    }
  }

  function handleCsvChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    if (file.size > 1024 * 1024) {
      setBatchResult(null)
      setCsvRows([])
      setCsvHeaderError('Chọn tệp CSV có dung lượng tối đa 1 MB.')
      return
    }
    void file.text().then(text => {
      const parsed = parseBankruptcyCsv(text)
      setBatchResult(null)
      if (parsed.headerError) {
        setCsvRows([])
        setCsvHeaderError(parsed.headerError)
      } else {
        setCsvHeaderError('')
        setCsvRows(parsed.rows)
      }
    }).catch(() => {
      setBatchResult(null)
      setCsvRows([])
      setCsvHeaderError('Không đọc được tệp CSV. Kiểm tra định dạng hoặc mã hóa UTF-8 của tệp.')
    })
  }

  function submitBatch() {
    if (!csvRows.length || !model.data) return
    void batchTask.run(async () => {
      const sendableRows = csvRows.filter(
        (row): row is ParsedBankruptcyCsvRow & { reportYear: number } => row.reportYear != null,
      )
      if (!sendableRows.length) {
        throw new Error('Không có hồ sơ nào có năm báo cáo hợp lệ (1999–năm hiện tại) để gửi chấm điểm.')
      }
      const payload = {
        save_history: true,
        rows: sendableRows.map(row => ({
          row_id: row.rowId,
          display_name: row.displayName,
          report_year: row.reportYear,
          market: 'US',
          input_unit: model.data!.input_unit,
          features: row.features,
        })),
      }
      const response = await api<BankruptcyBatchResponse>('/api/v1/bankruptcy/predict/batch', {
        method: 'POST',
        body: payload,
      })
      if (sendableRows.length === csvRows.length) {
        setBatchResult(response)
        return
      }
      const apiByRowId = new Map(response.items.map(item => [item.row_id, item]))
      const mergedItems: BankruptcyBatchResponse['items'] = csvRows.map(row => {
        const existing = apiByRowId.get(row.rowId)
        if (existing) return existing
        return {
          row_id: row.rowId,
          display_name: row.displayName,
          status: 'error',
          result: null,
          error: row.error ?? 'Thiếu hoặc sai năm báo cáo hợp lệ (1999–năm hiện tại).',
        }
      })
      const succeeded = mergedItems.filter(item => item.status === 'ok').length
      setBatchResult({
        total: mergedItems.length,
        succeeded,
        failed: mergedItems.length - succeeded,
        items: mergedItems,
      })
    })
  }

  function exportBatchCsv() {
    if (!batchResult) return
    const header = ['Mã dòng', 'Tên hồ sơ', 'Trạng thái', 'Điểm mô hình (0–1)', 'Ngưỡng mô hình', 'Kết luận mô hình', 'Altman Z (1968)', 'Vùng Altman Z', 'Lỗi']
    const rows = batchResult.items.map(item => [
      item.row_id,
      item.display_name || item.row_id,
      item.status === 'ok' ? 'Thành công' : 'Lỗi',
      item.result ? score(item.result.score) : '',
      item.result ? score(item.result.threshold_used) : '',
      item.result ? (item.result.prediction ? 'Vượt ngưỡng cảnh báo' : 'Dưới ngưỡng cảnh báo') : '',
      item.result?.altman_z_1968.value != null ? number(item.result.altman_z_1968.value) : '',
      item.result?.altman_z_1968.zone ? (zoneNames[item.result.altman_z_1968.zone] ?? item.result.altman_z_1968.zone) : '',
      item.error ?? '',
    ])
    downloadBlob(
      new Blob(['\uFEFF' + toCsv([header, ...rows])], { type: 'text/csv;charset=utf-8' }),
      'ket-qua-lo-pha-san-us.csv',
    )
  }

  function exportAssessmentPdf(assessmentId: number) {
    void pdfTask.run(async () => {
      const created = await api<{ report_id: number }>(`/api/v1/reports/bankruptcy/${assessmentId}`, { method: 'POST' })
      await downloadReport(created.report_id)
    }, 'Đã tải báo cáo PDF phá sản US.')
  }

  const data = model.data
  const complete = data?.features.filter(f => parseBankruptcyAmount(inputs[f.key] ?? '') !== null).length ?? 0
  const stale = !!result && resultRevision !== revision

  const batchSummaryItems: KpiStripItem[] = batchResult ? (() => {
    const okItems = batchResult.items.filter(item => item.status === 'ok' && item.result)
    const mlAbove = okItems.filter(item => item.result!.prediction === 1).length
    const zDistress = okItems.filter(item => item.result!.altman_z_1968.zone === 'distress').length
    const disagreements = okItems.filter(item => {
      const zone = item.result!.altman_z_1968.zone
      if (zone !== 'distress' && zone !== 'safe') return false
      return (item.result!.prediction === 1) !== (zone === 'distress')
    }).length
    return [
      { key: 'ok', label: 'Thành công / Tổng', value: `${count(batchResult.succeeded)} / ${count(batchResult.total)}`, detail: 'Hồ sơ đã chấm điểm' },
      { key: 'err', label: 'Lỗi kiểm tra', value: count(batchResult.failed), detail: batchResult.failed > 0 ? 'Xem cột trạng thái' : 'Không có lỗi' },
      { key: 'ml', label: 'Điểm mô hình vượt ngưỡng', value: count(mlAbove), detail: okItems.length ? `${percent((mlAbove / okItems.length) * 100)} hồ sơ hợp lệ` : undefined },
      { key: 'z', label: 'Altman Z nguy hiểm', value: count(zDistress), detail: '< 1,81 theo công thức 1968' },
      { key: 'disagree', label: 'Mô hình và Altman Z trái chiều', value: count(disagreements), detail: 'Khác biệt với vùng an toàn/nguy hiểm' },
    ]
  })() : []

  const historyItems = history.data?.items ?? []
  const filteredHistoryItems = historyItems.filter(item => {
    if (historyFilter === 'above') return item.prediction
    if (historyFilter === 'below') return !item.prediction
    return true
  })

  return <div className="page bankruptcy-page">
    <PageHeading
      title="Dự báo rủi ro phá sản (Hoa Kỳ)"
      description="Mô hình đánh giá doanh nghiệp niêm yết Hoa Kỳ (NYSE/NASDAQ, theo chuẩn kế toán Hoa Kỳ — US GAAP), đối chứng song song với Altman Z (1968)."
    />
    <LoadState {...model} />
    {data && <>
      <div className="bk-research-banner" role="note" aria-label="Phạm vi mô hình nghiên cứu Hoa Kỳ">
        <Flask size={22} aria-hidden />
        <div>
          <strong>Lưu ý trước khi nhập số liệu Hoa Kỳ</strong>
          <p>
            {data.unit_notice} Điểm mô hình thang 0–1 chưa hiệu chuẩn xác suất phá sản và không phải dự báo 12 tháng từ thời điểm nhập.{' '}
            Với doanh nghiệp niêm yết tại Việt Nam (HOSE/HNX · Chuẩn VAS), vui lòng chuyển sang{' '}
            <a className="text-link" href="#/scoring">Dự báo từ số liệu Việt Nam</a>.
          </p>
          {!!data.limitations?.length&&<details className="bk-details"><summary>Giới hạn cần biết về mô hình</summary><ul>{data.limitations.map(item=><li key={item}>{bankruptcyLimitLabel(item)}</li>)}</ul></details>}
        </div>
        <div className="bk-research-badges">
          {data.research_only && <span className="bk-research-tag">Mô hình nghiên cứu</span>}
        </div>
      </div>

      <div className="bk-tabs" role="tablist" aria-label="Chế độ phân tích phá sản Hoa Kỳ">
        <button
          id="bk-tab-single"
          ref={el => { tabRefs.current.single = el }}
          type="button"
          role="tab"
          aria-selected={tab === 'single'}
          aria-controls="bk-panel-single"
          tabIndex={tab === 'single' ? 0 : -1}
          className={tab === 'single' ? 'active' : ''}
          onClick={() => setTab('single')}
          onKeyDown={e => handleTabKeyDown(e, 'single')}
        >
          Nhập đơn lẻ
        </button>
        <button
          id="bk-tab-batch"
          ref={el => { tabRefs.current.batch = el }}
          type="button"
          role="tab"
          aria-selected={tab === 'batch'}
          aria-controls="bk-panel-batch"
          tabIndex={tab === 'batch' ? 0 : -1}
          className={tab === 'batch' ? 'active' : ''}
          onClick={() => setTab('batch')}
          onKeyDown={e => handleTabKeyDown(e, 'batch')}
        >
          Nhập CSV hàng loạt (≤ 200 hồ sơ)
        </button>
        <button
          id="bk-tab-history"
          ref={el => { tabRefs.current.history = el }}
          type="button"
          role="tab"
          aria-selected={tab === 'history'}
          aria-controls="bk-panel-history"
          tabIndex={tab === 'history' ? 0 : -1}
          className={tab === 'history' ? 'active' : ''}
          onClick={() => setTab('history')}
          onKeyDown={e => handleTabKeyDown(e, 'history')}
        >
          <ClockCounterClockwise size={15} /> Lịch sử đã phân tích
        </button>
      </div>

      {tab === 'single' && <div id="bk-panel-single" role="tabpanel" aria-labelledby="bk-tab-single" className="bk-workspace">
        <form className="bk-form" onSubmit={submitSingle} noValidate>
          <section className="bk-card">
            <div className="bk-section-heading">
              <div><span className="bk-eyebrow">01 / HỒ SƠ PHÂN TÍCH</span><h2>Thông tin doanh nghiệp Hoa Kỳ</h2></div>
              <button type="button" className="bk-sample" onClick={example}><Sparkle size={16} />Điền mẫu</button>
            </div>
            <div className="bk-fields">
              <label className="bk-wide">Tên hồ sơ <span className="bk-optional">Tùy chọn</span>
                <Input value={name} maxLength={120} placeholder="Ví dụ: Hồ sơ doanh nghiệp Hoa Kỳ A" onChange={e => { changed(); setName(e.target.value) }} />
              </label>
              <label>Năm báo cáo
                <Input id="bk-year" inputMode="numeric" value={year} aria-invalid={!!errors.year} onChange={e => { changed(); setYear(e.target.value); setErrors(v => ({ ...v, year: '' })) }} />
                {errors.year && <small className="bk-error">{errors.year}</small>}
              </label>
              <label>Thị trường áp dụng
                <Input value="Hoa Kỳ (NYSE/NASDAQ · US GAAP)" readOnly aria-readonly="true" />
              </label>
            </div>
            <p className="bk-field-note">Đơn vị: {data.unit_label}. Dùng dấu phẩy cho phần thập phân (ví dụ 1.234,56). Chỉ tiêu có chú thích ≥ 0 không chấp nhận số âm.</p>
          </section>

          <section className="bk-card">
            <div className="bk-section-heading">
              <div><span className="bk-eyebrow">02 / SỐ LIỆU TÀI CHÍNH</span><h2>Một năm, 18 chỉ tiêu</h2></div>
              <span className="bk-completion">{complete}<small>/18</small></span>
            </div>
            <div
              className="bk-progress"
              role="progressbar"
              aria-label={`Đã nhập ${complete} trên 18 chỉ tiêu`}
              aria-valuenow={complete}
              aria-valuemin={0}
              aria-valuemax={18}
            >
              <i style={{ width: `${complete / 18 * 100}%` }} />
            </div>
            {groups.map((group, index) => <fieldset key={group} className="bk-field-group">
              <legend><span>{String(index + 1).padStart(2, '0')}</span>{group}</legend>
              <div className="bk-fields">
                {data.features.filter(f => f.group === index).map(field => <label key={field.key} htmlFor={'bk-' + field.key}>
                  {field.key === 'X10' ? `${bankruptcyFeatureLabel(field.label)} (> 0)` : `${bankruptcyFeatureLabel(field.label)}${field.nonnegative ? ' (≥ 0)' : ''}`}
                  <Input
                    id={'bk-' + field.key}
                    inputMode="decimal"
                    autoComplete="off"
                    placeholder="0,00"
                    value={inputs[field.key] ?? ''}
                    aria-invalid={!!errors[field.key]}
                    aria-describedby={'bk-help-' + field.key}
                    onChange={e => {
                      changed()
                      setInputs(v => ({ ...v, [field.key]: e.target.value }))
                      setErrors(v => ({ ...v, [field.key]: '' }))
                    }}
                  />
                  <small id={'bk-help-' + field.key} className={errors[field.key] ? 'bk-error' : 'bk-hint'}>
                    {errors[field.key] || hints[field.key] || data.unit_label}
                  </small>
                </label>)}
              </div>
            </fieldset>)}
          </section>

          <div className="bk-submit-bar">
            <div><strong>{sample ? 'Đang sử dụng dữ liệu minh họa' : 'Sẵn sàng phân tích?'}</strong><small>Điểm từ mô hình học máy, Altman Z (1968) và phần giải thích yếu tố ảnh hưởng được lưu vào lịch sử.</small></div>
            <Button type="submit" disabled={pending} className="bk-submit">{pending ? 'Đang phân tích…' : 'Phân tích rủi ro'}<ArrowRight size={17} /></Button>
          </div>
          <button type="button" className="bk-reset" onClick={() => { if (window.confirm('Xóa số liệu đang nhập?')) { changed(); setInputs({}); setResult(null); setErrors({}) } }}>
            <ArrowCounterClockwise size={15} />Xóa số liệu
          </button>
          <Feedback error={failure} success="" />
        </form>

        <aside className="bk-results" aria-live="polite" aria-busy={pending}>
          {pending && <div className="bk-card"><State title="Đang phân tích hồ sơ bằng mô hình học máy và Altman Z (1968)…" tone="loading" /></div>}
          {!result && !pending ? <div className="bk-card bk-welcome">
            <div className="bk-orbit"><ChartBar size={30} weight="duotone" /></div>
            <span className="bk-eyebrow">TỪ SỐ LIỆU ĐẾN GÓC NHÌN</span>
            <h2>Hiểu điểm số.<br />Đối chứng Altman Z (1968).</h2>
            <p>Nhập chỉ tiêu hoặc điền mẫu để đánh giá đồng thời bằng mô hình học máy nghiên cứu và công thức Altman Z (1968).</p>
            <ol>
              <li><CheckCircle size={18} /><span>Kiểm tra quan hệ giữa các chỉ tiêu theo chuẩn kế toán Hoa Kỳ (US GAAP), dùng đơn vị gốc của bộ dữ liệu nghiên cứu, không tự quy đổi VND↔USD</span></li>
              <li><ChartBar size={18} /><span>Đối chiếu điểm mô hình thang 0–1 (chưa hiệu chuẩn xác suất phá sản) và Altman Z (1968)</span></li>
              <li><Sparkle size={18} /><span>Sự kiện phá sản được xác định theo bộ dữ liệu nghiên cứu — không phải dự báo 12 tháng từ thời điểm nhập</span></li>
            </ol>
            <div className="bk-welcome-footer">Mô hình nghiên cứu · Không thay thế việc thẩm định doanh nghiệp.</div>
          </div> : result ? <>
            {stale && <div className="bk-stale" role="status">Số liệu đã thay đổi. Kết quả bên dưới thuộc lần phân tích trước; hãy phân tích lại.</div>}
            <section className={'bk-card bk-result-card ' + (result.prediction ? 'alert' : 'below')}>
              <div className="bk-section-heading">
                <div>
                  <span className="bk-eyebrow">KẾT QUẢ PHÂN TÍCH {stale ? 'TRƯỚC' : ''}</span>
                  <h2 ref={heading} tabIndex={-1}>
                    {result.prediction ? <ShieldWarning size={24} weight="duotone" /> : <CheckCircle size={24} weight="duotone" />}
                    {result.prediction ? 'Vượt ngưỡng cảnh báo' : 'Dưới ngưỡng cảnh báo'}
                  </h2>
                </div>
                {result.assessment_id != null && <Button type="button" variant="outline" className="desk-button" disabled={pdfTask.busy} onClick={() => exportAssessmentPdf(result.assessment_id!)}>
                  <FilePdf size={16} /> Xuất báo cáo PDF
                </Button>}
              </div>
              <Feedback error={pdfTask.error} success={pdfTask.success} />
              <p>{result.prediction ? 'Hồ sơ có điểm đạt ngưỡng cảnh báo của mô hình. Cần xem xét kỹ các yếu tố tài chính liên quan.' : 'Điểm chưa đạt ngưỡng cảnh báo. Điều này không đồng nghĩa doanh nghiệp không có rủi ro.'}</p>
              <BankruptcyScore result={result} />
              <AltmanUSPanel altman={result.altman_z_1968} />
              <div className="bk-result-meta">
                <span>Năm mục tiêu theo bộ dữ liệu nghiên cứu <strong>{result.target_year}</strong></span>
                <span>Phiên bản mô hình <strong>{result.model_version}</strong></span>
              </div>
              <p className="bk-chart-note">{result.scope_warning}</p>
              {!!(result.data_warnings?.length) && <details className="bk-details">
                <summary>Lưu ý về phạm vi số liệu ({result.data_warnings.length})</summary>
                <ul>{result.data_warnings.map(item => <li key={item} className="bk-chart-note">{item}</li>)}</ul>
              </details>}
            </section>
            <section className="bk-card">
              <div className="bk-section-heading"><div><span className="bk-eyebrow">ĐẰNG SAU ĐIỂM SỐ</span><h2>Đóng góp vào điểm số (SHAP)</h2></div><ChartBar size={20} /></div>
              <BankruptcyFactors result={result} />
            </section>
            <details className="bk-card bk-details">
              <summary>Số liệu đã dùng &amp; phiên bản mô hình</summary>
              <p className="bk-chart-note mono">Phiên bản mô hình: {result.model_version}</p>
              <DataTable
                items={data.features}
                rowKey={f => f.key}
                caption="Bảng số liệu đã nhập"
                columns={[
                  { key: 'label', label: 'Chỉ tiêu', cell: f => bankruptcyFeatureLabel(f.label) },
                  { key: 'value', label: 'Giá trị', className: 'numeric', cell: f => submitted[f.key] ?? '—' },
                ]}
              />
            </details>
          </> : null}
          <EvaluationDisclosure data={data} />
        </aside>
      </div>}

      {tab === 'batch' && <div id="bk-panel-batch" role="tabpanel" aria-labelledby="bk-tab-batch" className="bk-stack">
        <section className="bk-card">
          <div className="bk-section-heading">
            <div>
              <span className="bk-eyebrow">PHÂN TÍCH HÀNG LOẠT · US GAAP</span>
              <h2>Tải tệp CSV (tối đa 200 hồ sơ)</h2>
            </div>
            <div className="inline-actions wrap">
              <Button type="button" variant="outline" className="desk-button" onClick={() =>
                downloadBlob(new Blob([bankruptcyCsvTemplate(data.examples)], { type: 'text/csv;charset=utf-8' }), 'mau-pha-san-us.csv')
              }><DownloadSimple size={16} /> Mẫu CSV</Button>
              <Button type="button" variant="outline" className="desk-button" onClick={() => csvFileInput.current?.click()}>
                <UploadSimple size={16} /> Chọn tệp CSV
              </Button>
              <input ref={csvFileInput} type="file" accept=".csv,text/csv" className="sr-only" aria-label="Tệp CSV hồ sơ phá sản Hoa Kỳ" onChange={handleCsvChange} />
            </div>
          </div>
          <p className="bk-field-note">Tải mẫu CSV và giữ nguyên tên cột trong tệp mẫu. Điền tên hồ sơ, năm báo cáo và 18 chỉ tiêu; dùng dấu phẩy cho phần thập phân, theo đơn vị gốc của bộ dữ liệu nghiên cứu. Không tự động quy đổi VND↔USD. Các dòng có lỗi được báo riêng; các dòng hợp lệ vẫn được phân tích.</p>
          <Feedback error={csvHeaderError} success="" />
          {!!csvRows.length && <>
            <div className="bk-submit-bar bk-batch-bar">
              <div>
                <strong>Đã đọc {count(csvRows.length)} hồ sơ từ CSV</strong>
                <small>{count(csvRows.filter(r => !r.error).length)} hợp lệ · {count(csvRows.filter(r => r.error).length)} dòng có cảnh báo kiểm tra sơ bộ</small>
              </div>
              <Button type="button" className="bk-submit" disabled={batchTask.busy} onClick={submitBatch}>
                {batchTask.busy ? 'Đang chấm điểm…' : 'Chạy chấm điểm lô'} <ArrowRight size={17} />
              </Button>
            </div>
            <Feedback error={batchTask.error} success="" />
            <DataTable
              items={csvRows}
              rowKey={row => row.rowId}
              caption="Danh sách hồ sơ đọc từ tệp CSV"
              columns={[
                { key: 'line', label: 'Dòng', className: 'numeric', cell: row => row.lineNumber },
                { key: 'name', label: 'Hồ sơ', cell: row => row.displayName || row.rowId },
                { key: 'year', label: 'Năm', className: 'numeric', cell: row => row.reportYear ?? '—' },
                { key: 'check', label: 'Kiểm tra sơ bộ', cell: row => row.error ? <span className="bk-error">{row.error}</span> : 'Hợp lệ' },
              ]}
            />
          </>}
          {batchResult && <div className="bk-batch-results">
            <div className="bk-section-heading">
              <div>
                <span className="bk-eyebrow">KẾT QUẢ LÔ CSV</span>
                <h2>{count(batchResult.succeeded)}/{count(batchResult.total)} hồ sơ thành công · {count(batchResult.failed)} lỗi</h2>
              </div>
              <Button type="button" variant="outline" className="desk-button" onClick={exportBatchCsv}>
                <DownloadSimple size={16} /> Tải CSV kết quả lô
              </Button>
            </div>
            <div className="bk-scope-notice" role="note">
              <strong>{data.research_only ? 'Mô hình nghiên cứu' : 'Phạm vi mô hình'}:</strong>{' '}
              {batchResult.items.find(i => i.status === 'ok' && i.result?.scope_warning)?.result?.scope_warning
                ?? 'Áp dụng cho doanh nghiệp niêm yết Hoa Kỳ (NYSE/NASDAQ · US GAAP · đơn vị gốc của bộ dữ liệu nghiên cứu). Nhãn sự kiện được tái dựng theo bộ dữ liệu nghiên cứu; không phải dự báo 12 tháng từ thời điểm nhập.'}{' '}
              Điểm mô hình thang 0–1 chưa hiệu chuẩn xác suất phá sản và không tự động quy đổi VND↔USD.
            </div>
            <Feedback error={pdfTask.error} success={pdfTask.success} />
            <KpiStrip items={batchSummaryItems} label="Tóm tắt kết quả chấm điểm lô CSV" />
            <div className="bk-card">
              <div className="bk-section-heading">
                <div>
                  <span className="bk-eyebrow">ĐỐI CHIẾU LÔ</span>
                  <h2>Phân bố điểm mô hình và Altman Z (1968)</h2>
                </div>
              </div>
              <BatchScatterChart items={batchResult.items} />
            </div>
            <DataTable
              items={batchResult.items}
              rowKey={item => item.row_id}
              caption="Kết quả chấm điểm lô CSV"
              columns={[
                { key: 'name', label: 'Hồ sơ', cell: item => item.display_name || item.row_id },
                {
                  key: 'status',
                  label: 'Trạng thái',
                  cell: item => item.status === 'ok'
                    ? (item.result?.prediction
                        ? <span className="bk-zone-pill distress"><i aria-hidden />Vượt ngưỡng cảnh báo</span>
                        : <span className="bk-zone-pill safe"><i aria-hidden />Dưới ngưỡng cảnh báo</span>)
                    : <span className="bk-error">{userErrorText(item.error, 'Dòng số liệu này chưa thể xử lý. Kiểm tra số liệu và thử lại.')}</span>,
                },
                { key: 'score', label: 'Điểm mô hình (0–1)', className: 'numeric', cell: item => item.result ? score(item.result.score) : '—' },
                {
                  key: 'altman',
                  label: 'Altman Z (1968)',
                  className: 'numeric',
                  cell: item => item.result?.altman_z_1968.value != null
                    ? `${number(item.result.altman_z_1968.value)} (${zoneNames[item.result.altman_z_1968.zone ?? ''] ?? '—'})`
                    : '—',
                },
                {
                  key: 'pdf',
                  label: 'Báo cáo',
                  cell: item => item.result?.assessment_id != null && <Button
                    type="button"
                    variant="outline"
                    className="desk-button"
                    disabled={pdfTask.busy}
                    onClick={() => exportAssessmentPdf(item.result!.assessment_id!)}
                  >
                    <FilePdf size={15} /> PDF
                  </Button>,
                },
              ]}
            />
          </div>}
        </section>
      </div>}

      {tab === 'history' && <div id="bk-panel-history" role="tabpanel" aria-labelledby="bk-tab-history" className="bk-stack">
        <section className="bk-card">
          <div className="bk-section-heading">
            <div>
              <span className="bk-eyebrow">LỊCH SỬ ĐÁNH GIÁ US</span>
              <h2>Các hồ sơ đã lưu</h2>
              <p className="bk-chart-note bk-note-flush">Bộ lọc trạng thái áp dụng trên các hồ sơ ở trang hiện tại.</p>
            </div>
            <div className="inline-actions wrap">
              <Segmented
                label="Lọc theo trạng thái ngưỡng trên trang hiện tại"
                value={historyFilter}
                options={[
                  { value: 'all', label: `Tất cả trang này (${count(historyItems.length)})` },
                  { value: 'above', label: `Vượt ngưỡng (${count(historyItems.filter(i => i.prediction).length)})` },
                  { value: 'below', label: `Dưới ngưỡng (${count(historyItems.filter(i => !i.prediction).length)})` },
                ]}
                onChange={setHistoryFilter}
              />
              <Button type="button" variant="outline" className="desk-button" onClick={() => history.reload()}>Làm mới</Button>
            </div>
          </div>
          <Feedback error={historyTask.error || pdfTask.error} success={historyTask.success || pdfTask.success} />
          {history.loading || history.error ? <LoadState {...history} /> : !historyItems.length ? <State title="Chưa có hồ sơ phân tích nào được lưu." /> : <>
            <DataTable
              items={filteredHistoryItems}
              rowKey={item => item.id}
              caption="Lịch sử hồ sơ đánh giá phá sản US"
              empty="Không có hồ sơ phù hợp bộ lọc ngưỡng trên trang hiện tại."
              columns={[
                { key: 'name', label: 'Hồ sơ', cell: item => item.display_name || `Hồ sơ Hoa Kỳ #${item.id}` },
                { key: 'year', label: 'Năm báo cáo', className: 'numeric', cell: item => `${item.report_year} → ${item.target_year}` },
                {
                  key: 'score',
                  label: 'Điểm mô hình',
                  className: 'numeric',
                  cell: item => <>
                    <strong>{score(item.score)}</strong>{' '}
                    <span className={'bk-zone-pill ' + (item.prediction ? 'distress' : 'safe')}>
                      <i aria-hidden />{item.prediction ? 'Vượt ngưỡng cảnh báo' : 'Dưới ngưỡng cảnh báo'}
                    </span>
                  </>,
                },
                {
                  key: 'altman',
                  label: 'Altman Z (1968)',
                  className: 'numeric',
                  cell: item => item.altman_z != null ? `${number(item.altman_z)} (${zoneNames[item.altman_zone ?? ''] ?? '—'})` : '—',
                },
                { key: 'created', label: 'Ngày tạo', cell: item => date(item.created_at) },
                {
                  key: 'actions',
                  label: 'Thao tác',
                  cell: item => <div className="inline-actions">
                    <Button
                      type="button"
                      variant="outline"
                      className="desk-button"
                      disabled={historyTask.busy}
                      onClick={() => void historyTask.run(async () => {
                        const detail = await api<BankruptcyAssessmentDetail>(`/api/v1/bankruptcy/assessments/${item.id}`)
                        setSelectedDetail(detail)
                        requestAnimationFrame(() => {
                          detailHeading.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
                          detailHeading.current?.focus()
                        })
                      })}
                    >
                      Chi tiết
                    </Button>
                    {item.user_id === session?.user.id && <>
                      <Button type="button" variant="outline" className="desk-button" disabled={pdfTask.busy} onClick={() => exportAssessmentPdf(item.id)}>
                        <FilePdf size={15} /> PDF
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        className="icon-button"
                        disabled={historyTask.busy}
                        aria-label={'Xóa ' + (item.display_name || `#${item.id}`)}
                        onClick={() => {
                          if (!window.confirm('Xóa hồ sơ phân tích này?')) return
                          void historyTask.run(async () => {
                            await api(`/api/v1/bankruptcy/assessments/${item.id}`, { method: 'DELETE' })
                            if (selectedDetail?.id === item.id) setSelectedDetail(null)
                            if (historyPage > 1 && historyItems.length === 1) setHistoryPage(p => p - 1)
                            else history.reload()
                          }, 'Đã xóa hồ sơ phân tích.')
                        }}
                      >
                        <Trash size={15} />
                      </Button>
                    </>}
                  </div>,
                },
              ]}
            />
            {history.data && <Pagination page={historyPage} pageSize={20} total={history.data.total} onPage={setHistoryPage} />}
          </>}
        </section>

        {selectedDetail && <section className="bk-card">
          <div className="bk-section-heading">
            <div>
              <span className="bk-eyebrow">CHI TIẾT HỒ SƠ #{selectedDetail.id}</span>
              <h2 ref={detailHeading} tabIndex={-1}>{selectedDetail.display_name || `Hồ sơ Hoa Kỳ #${selectedDetail.id}`}</h2>
            </div>
            <div className="inline-actions wrap">
              <span className={'bk-zone-pill ' + (selectedDetail.prediction ? 'distress' : 'safe')}>
                <i aria-hidden />{selectedDetail.prediction ? 'Vượt ngưỡng cảnh báo' : 'Dưới ngưỡng cảnh báo'}
              </span>
              {selectedDetail.user_id === session?.user.id && <Button
                type="button"
                variant="outline"
                className="desk-button"
                disabled={pdfTask.busy}
                onClick={() => exportAssessmentPdf(selectedDetail.id)}
              >
                <FilePdf size={16} /> Xuất báo cáo PDF
              </Button>}
            </div>
          </div>

          <div className="bk-result-meta bk-detail-meta">
            <span>Năm báo cáo → Mục tiêu <strong>{selectedDetail.report_year} → {selectedDetail.target_year}</strong></span>
            <span>Phiên bản mô hình <strong>{selectedDetail.model_version}</strong></span>
          </div>

          <div className="bk-scope-notice bk-detail-meta" role="note">
            <strong>{data.research_only ? 'Mô hình nghiên cứu' : 'Phạm vi mô hình'}:</strong>{' '}
            Điểm mô hình thang 0–1 ({selectedDetail.calibrated ? 'đã hiệu chuẩn' : 'chưa hiệu chuẩn xác suất phá sản'}), áp dụng cho doanh nghiệp Hoa Kỳ
            ({selectedDetail.market} · {selectedDetail.input_unit === 'dataset_native' ? 'đơn vị gốc của bộ dữ liệu nghiên cứu' : selectedDetail.input_unit}, không tự động quy đổi VND↔USD) theo năm mục tiêu của bộ dữ liệu nghiên cứu {selectedDetail.target_year} — không phải dự báo 12 tháng từ thời điểm nhập.
          </div>

          {!!(selectedDetail.data_warnings?.length) && <details className="bk-details">
            <summary>Lưu ý về phạm vi số liệu ({selectedDetail.data_warnings.length})</summary>
            <ul>{selectedDetail.data_warnings.map(item => <li key={item} className="bk-chart-note">{item}</li>)}</ul>
          </details>}

          <div className="bk-detail-grid">
            <div>
              <BankruptcyScore result={selectedDetail} />
              <AltmanUSPanel altman={selectedDetail.altman_z_1968} />
            </div>
            <div>
              <div className="bk-section-heading">
                <div><span className="bk-eyebrow">GIẢI THÍCH MÔ HÌNH</span><h2>Đóng góp vào điểm số (SHAP)</h2></div>
              </div>
              <BankruptcyFactors result={selectedDetail} />
            </div>
          </div>

          <div className="bk-detail-inputs">
            <div className="bk-section-heading">
              <div><span className="bk-eyebrow">ĐẦU VÀO US GAAP</span><h2>Bảng 18 chỉ tiêu tài chính</h2></div>
            </div>
            <DataTable
              items={BANKRUPTCY_FEATURE_KEYS.map(key => {
                const info = data.features.find(f => f.key === key)
                return {
                  key,
                  label: info ? bankruptcyFeatureLabel(info.label) : 'Chỉ tiêu tài chính',
                  value: selectedDetail.features[key],
                }
              })}
              rowKey={row => row.key}
              caption="Số liệu tài chính của hồ sơ đã lưu"
              columns={[
                { key: 'label', label: 'Chỉ tiêu', cell: row => row.label },
                { key: 'value', label: `Giá trị (${data.unit_label})`, className: 'numeric', cell: row => number(row.value) },
              ]}
            />
          </div>
        </section>}
      </div>}
    </>}
  </div>
}

function AltmanUSPanel({ altman }: { altman: AltmanUSResult }) {
  return <div className="bk-altman-box">
    <div className="bk-section-heading bk-altman-head">
      <div><span className="bk-eyebrow">ĐỐI CHỨNG KẾ TOÁN CỔ ĐIỂN</span><h3>Altman Z (1968)</h3></div>
      {altman.status === 'ok' && altman.value != null
        ? <div className="inline-actions">
            <strong className="mono">{number(altman.value)}</strong>
            <span className={'bk-zone-pill ' + zoneClass(altman.zone)}>
              <i aria-hidden />{zoneNames[altman.zone ?? ''] ?? '—'}
            </span>
          </div>
        : <span>Không đủ dữ liệu</span>}
    </div>
    {altman.status === 'ok' && <>
      <AltmanZGauge altman={altman} />
      <p className="bk-chart-note bk-note-flush">
        Phân vùng: <strong>{zoneNames[altman.zone ?? ''] ?? '—'}</strong> · Ngưỡng tham chiếu &lt; {number(altman.distress_below ?? 1.81)} (nguy hiểm) / &gt; {number(altman.safe_above ?? 2.99)} (an toàn).
        {altman.flags?.includes('near_zero_liabilities') && ' Cảnh báo: Tổng nợ phải trả thấp hơn 1% tổng tài sản, làm tỷ số vốn hóa thị trường trên tổng nợ tăng mạnh.'}
      </p>
      <AltmanComponentWaterfall altman={altman} />
      <DataTable
        items={altman.components ?? []}
        rowKey={comp => comp.key}
        caption="Các thành phần công thức Altman Z 1968"
        columns={[
          { key: 'label', label: 'Thành phần', cell: comp => comp.label },
          { key: 'ratio', label: 'Tỷ số', className: 'numeric', cell: comp => number(comp.ratio) },
          { key: 'weight', label: 'Trọng số', className: 'numeric', cell: comp => number(comp.weight) },
          { key: 'contribution', label: 'Đóng góp', className: 'numeric', cell: comp => number(comp.contribution) },
        ]}
      />
    </>}
  </div>
}

function EvaluationDisclosure({ data }: { data: BankruptcyInfo }) {
  const unseen = data.metrics.unseen_companies
  const overlap = data.metrics.seen_company_overlap_ratio
  const overlapText = overlap != null ? percent(overlap * 100) : '—'

  const rows = [
    {
      metric: 'Quan sát / Trường hợp phá sản',
      all: `${count(data.metrics.n)} / ${count(data.metrics.positives)}`,
      unseen: unseen ? `${count(unseen.rows)} / ${count(unseen.positives)}` : '—',
    },
    { metric: 'Độ chính xác trung bình (AP)', all: score(data.metrics.AP), unseen: unseen?.metrics ? score(unseen.metrics.AP) : '—' },
    { metric: 'Tỷ lệ cảnh báo đúng (Precision)', all: percent(data.metrics.precision * 100), unseen: unseen?.metrics ? percent(unseen.metrics.precision * 100) : '—' },
    { metric: 'Tỷ lệ phát hiện (Recall)', all: percent(data.metrics.recall * 100), unseen: unseen?.metrics ? percent(unseen.metrics.recall * 100) : '—' },
    { metric: 'Chỉ số F2 (ưu tiên phát hiện)', all: score(data.metrics.F2), unseen: unseen?.metrics ? score(unseen.metrics.F2) : '—' },
    { metric: 'Khả năng phân biệt (ROC-AUC)', all: score(data.metrics.ROC_AUC), unseen: unseen?.metrics ? score(unseen.metrics.ROC_AUC) : '—' },
  ]

  return <section className="bk-card bk-details">
    <span className="bk-eyebrow">KIỂM ĐỊNH NGOÀI THỜI GIAN ({data.split.test.target_min}–{data.split.test.target_max})</span>
    <h2>Kiểm định trên toàn bộ mẫu và doanh nghiệp chưa xuất hiện khi huấn luyện</h2>
    <p className="bk-chart-note">
      Huấn luyện đến năm mục tiêu {data.split.train.target_max}. Trong {count(data.metrics.n)} quan sát kiểm định có{' '}
      <strong>{overlapText} dòng thuộc doanh nghiệp từng xuất hiện</strong> và {unseen ? count(unseen.rows) : '0'} dòng thuộc <strong>doanh nghiệp chưa xuất hiện khi huấn luyện</strong>.
    </p>
    <EvaluationByYearChart byTargetYear={data.metrics.by_target_year} />
    <div className="bk-eval-table">
      <DataTable
        items={rows}
        rowKey={row => row.metric}
        caption="So sánh kiểm định toàn bộ mẫu và doanh nghiệp chưa xuất hiện khi huấn luyện"
        columns={[
          { key: 'metric', label: 'Chỉ số', cell: row => <strong>{row.metric}</strong> },
          { key: 'all', label: `Toàn bộ mẫu (${overlapText} số dòng thuộc doanh nghiệp đã xuất hiện khi huấn luyện)`, className: 'numeric', cell: row => row.all },
          { key: 'unseen', label: 'doanh nghiệp chưa xuất hiện khi huấn luyện', className: 'numeric', cell: row => row.unseen },
        ]}
      />
    </div>
  </section>
}
