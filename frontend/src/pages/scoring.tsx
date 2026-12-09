import { Calculator, UploadSimple } from '@phosphor-icons/react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Feedback, LoadState, PageHeading, Panel, SelectField, State } from '@/components/common'
import { ScoringResult, scoringMetricLabel } from '@/components/scoring-result'
import { StatementScoring } from '@/components/statement-scoring'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import type { Schema } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { count } from '@/lib/format'
import { parseRatioInputValue } from '@/lib/number-input'
import { formatFilterValue, metricUnit } from '@/lib/screening'
import { useSession } from '@/lib/session'
import { parseFiscalYear, parseRatioImport } from '@/lib/statement-import'
import '@/styles/scoring.css'

export default function Scoring() {
  return <div className="page scoring-page">
    <PageHeading title="Dự báo cho doanh nghiệp của bạn" description="Dùng hai năm tài chính liên tiếp để đánh giá tín hiệu kiệt quệ tài chính." />
    <ScoringWorkspace />
  </div>
}

function ScoringWorkspace() {
  const { api, session } = useSession()
  const model = useLoad('active-model', signal => api<Schema<'CompanyModelInfoResponse'>>('/api/v1/inference/company/model-info', { signal }))
  const [inputMode, setInputMode] = useState<'statements' | 'ratios'>('statements')
  if (model.loading || model.error || !model.data) return <LoadState {...model} />
  const supportsStatements = model.data.statement_input_supported
  if (!supportsStatements && !session) {
    return (
      <State title="Chưa thể chấm điểm từ báo cáo tài chính trên mô hình hiện tại.">
        Mô hình hiện tại chỉ hỗ trợ nhập trực tiếp các tỷ số tài chính. Bạn cần đăng nhập để sử dụng cách nhập này.
      </State>
    )
  }
  const showStatements = supportsStatements && inputMode === 'statements'
  return <>
    {supportsStatements && <>
      <div className="segmented scoring-mode" role="group" aria-label="Cách nhập dữ liệu">
        <button type="button" aria-pressed={showStatements} onClick={() => setInputMode('statements')}>Số liệu báo cáo</button>
        <button type="button" aria-pressed={!showStatements} onClick={() => setInputMode('ratios')}>Chỉ số có sẵn</button>
      </div>
      <div hidden={!showStatements}><StatementScoring /></div>
    </>}
    <div hidden={showStatements}><RatioScoring key={model.data.model_version} model={model.data} /></div>
  </>
}

function ratioDraftKey(userId?: number) {
  return userId ? `riskdesk:draft:ratios:${userId}` : 'riskdesk:draft:ratios'
}

function loadRatioDraft(defaultYear: number, draftKey: string) {
  try {
    const raw = sessionStorage.getItem(draftKey)
    if (!raw) return null
    const parsed = JSON.parse(raw) as {
      yearInput?: string; entityType?: Schema<'CompanyRatioScoringRequest'>['entity_type']; values?: Record<string, string>
    }
    return {
      yearInput: typeof parsed.yearInput === 'string' ? parsed.yearInput : String(defaultYear),
      entityType: parsed.entityType === 'financial' ? 'financial' as const : 'non_financial' as const,
      values: parsed.values && typeof parsed.values === 'object' ? parsed.values : {},
    }
  } catch {
    return null
  }
}

function evaluateRatioChecks(values: Record<string, string>, featureNames: string[]) {
  const checks: Array<{ key: string; label: string; status: 'ok' | 'warn' | 'pending'; detail: string }> = []
  const parse = (name: string) => featureNames.includes(name)
    ? parseRatioInputValue(name, values[name] ?? '', metricUnit(name))
    : null

  const debt = parse('debt_to_assets')
  if (debt != null) {
    checks.push({
      key: 'debt',
      label: 'Nợ / Tổng tài sản ≥ 0%',
      status: debt >= 0 ? 'ok' : 'warn',
      detail: debt >= 0 ? 'Hợp lệ' : 'Không nên âm',
    })
  }
  const cr = parse('current_ratio')
  const qr = parse('quick_ratio')
  if (cr != null) {
    checks.push({
      key: 'cr',
      label: 'Thanh toán hiện hành ≥ 0',
      status: cr >= 0 ? 'ok' : 'warn',
      detail: cr >= 0 ? 'Hợp lệ' : 'Không nên âm',
    })
  }
  if (cr != null && qr != null) {
    checks.push({
      key: 'qr-cr',
      label: 'Thanh toán nhanh ≤ Hiện hành',
      status: qr <= cr ? 'ok' : 'warn',
      detail: qr <= cr ? 'Khớp' : 'Thanh toán nhanh lớn hơn thanh toán hiện hành',
    })
  }
  if (!checks.length) {
    checks.push({ key: 'pending', label: 'Kiểm tra tỷ số đầu vào', status: 'pending', detail: 'Chờ nhập số liệu' })
  }
  return checks
}

function RatioScoring({ model }: { model: Schema<'CompanyModelInfoResponse'> }) {
  const { api, session } = useSession()
  const draftKey = ratioDraftKey(session?.user.id)
  const featureNames = model.feature_names
  const baseNames = [...new Set(featureNames.map(key => key.replace(/_lag1$/, '')))]
  const hasPrevious = featureNames.some(key => key.endsWith('_lag1'))
  const defaultYear = new Date().getFullYear() - 1
  const [draft] = useState(() => loadRatioDraft(defaultYear, draftKey))
  const [yearInput, setYearInput] = useState(draft?.yearInput ?? String(defaultYear))
  const [entityType, setEntityType] = useState<Schema<'CompanyRatioScoringRequest'>['entity_type']>(draft?.entityType ?? 'non_financial')
  const year = model.statement_input_supported ? parseFiscalYear(yearInput) : null
  const [values, setValues] = useState<Record<string, string>>(draft?.values ?? {})
  const [result, setResult] = useState<Schema<'ScoringResponse'> | Schema<'CompanyScoringResponse'> | null>(null)
  const [submittedFeatures, setSubmittedFeatures] = useState<Record<string, number> | undefined>(undefined)
  const [previousScore, setPreviousScore] = useState<number | null>(null)
  const [scenarioCompared, setScenarioCompared] = useState(false)
  const [revision, setRevision] = useState(0)
  const [resultRevision, setResultRevision] = useState(-1)
  const [inputError, setInputError] = useState('')
  const [invalidField, setInvalidField] = useState<string | null>(null)
  const [submitted, setSubmitted] = useState(false)
  const [importing, setImporting] = useState(false)
  const file = useRef<HTMLInputElement>(null)
  const yearInputRef = useRef<HTMLInputElement>(null)
  const firstInput = useRef<HTMLInputElement>(null)
  const task = useTask()

  useEffect(() => {
    try {
      sessionStorage.setItem(draftKey, JSON.stringify({ yearInput, entityType, values }))
    } catch { /* sessionStorage optional */ }
  }, [draftKey, yearInput, entityType, values])

  function markEdited() {
    setRevision(v => v + 1)
    setSubmitted(false)
    setInputError('')
    setInvalidField(null)
  }

  function clearDraft() {
    setYearInput(String(defaultYear))
    setEntityType('non_financial')
    setValues({})
    setResult(null)
    setSubmittedFeatures(undefined)
    setPreviousScore(null)
    setScenarioCompared(false)
    setResultRevision(-1)
    setRevision(v => v + 1)
    setSubmitted(false)
    setInputError('')
    setInvalidField(null)
    try { sessionStorage.removeItem(draftKey) } catch { /* noop */ }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (importing || task.busy || (model.statement_input_supported && entityType === 'financial')) return
    setSubmitted(false)
    if (model.statement_input_supported && !year) {
      setInvalidField('year')
      setInputError('Nhập năm tài chính gần nhất đã kết thúc.')
      yearInputRef.current?.focus()
      return
    }
    const entries = featureNames.map(key => [key, parseRatioInputValue(key, values[key] ?? '', metricUnit(key))] as const)
    const invalid = entries.find(([, value]) => value === null)
    if (invalid) {
      setInvalidField(invalid[0])
      setInputError('Kiểm tra số liệu ở mục ' + scoringMetricLabel(invalid[0]) + '.')
      const element = event.currentTarget.elements.namedItem(invalid[0])
      if (element instanceof HTMLElement) element.focus()
      return
    }
    setInvalidField(null)
    setInputError('')
    const sentRevision = revision
    setSubmitted(true)
    void task.run(async () => {
      const features = Object.fromEntries(entries) as Record<string, number>
      if (year) {
        const body = { year, features, entity_type: entityType }
        const response = await api<Schema<'CompanyScoringResponse'>>('/api/v1/inference/predict/company-ratios', { method: 'POST', body })
        setResult(response)
      } else {
        const response = await api<Schema<'ScoringResponse'>>('/api/v1/inference/predict', { method: 'POST', body: { features } })
        setResult(response)
      }
      setSubmittedFeatures(features)
      setResultRevision(sentRevision)
      if (previousScore != null) setScenarioCompared(true)
    })
  }

  const completedCount = featureNames.filter(key => parseRatioInputValue(key, values[key] ?? '', metricUnit(key)) !== null).length
  const completionPct = featureNames.length ? Math.round((completedCount / featureNames.length) * 100) : 0
  const checks = evaluateRatioChecks(values, featureNames)
  const stale = !!result && resultRevision !== revision
  const scoringPayload = result ? ('scoring' in result ? result.scoring : result) : null
  const companyPayload = result && 'scoring' in result ? result : undefined

  return <div className="scoring-workspace scoring-workspace--two-col">
    <div className="scoring-form-col">
      <Panel title="Chỉ số tài chính" description="Nhập theo đơn vị ghi cạnh từng chỉ số.">
        <form className="form-stack" noValidate onSubmit={submit}>
          <div className="scoring-progress-wrap">
            <div className="scoring-progress-head">
              <span>Tiến độ chỉ số bắt buộc</span>
              <strong>{count(completedCount)}/{count(featureNames.length)} ({completionPct}%)</strong>
            </div>
            <div
              className="scoring-progress-track"
              role="progressbar"
              aria-label={`Hoàn thành ${completedCount} trên ${featureNames.length} tỷ số`}
              aria-valuenow={completedCount}
              aria-valuemin={0}
              aria-valuemax={featureNames.length}
            >
              <span className="scoring-progress-fill" style={{ width: `${completionPct}%` }} />
            </div>
          </div>

          {model.statement_input_supported && <>
            <div className="scoring-setup">
              <label>Năm tài chính gần nhất
                <Input ref={yearInputRef} name="fiscal_year" value={yearInput} inputMode="numeric" maxLength={4} aria-invalid={invalidField === 'year'} disabled={task.busy || importing}
                  onChange={event => { setYearInput(event.target.value); markEdited() }} />
              </label>
              <label>Loại doanh nghiệp
                <SelectField label="Loại doanh nghiệp" value={entityType} disabled={task.busy || importing} onChange={event => {
                  setEntityType(event.target.value === 'financial' ? 'financial' : 'non_financial')
                  markEdited()
                }}>
                  <option value="non_financial">Phi tài chính</option>
                  <option value="financial">Ngân hàng, bảo hiểm, chứng khoán</option>
                </SelectField>
              </label>
            </div>
            <p className="scoring-note">Dùng hai năm cùng phạm vi báo cáo. Các tỷ số trên tài sản lấy tổng tài sản cuối năm.
              Hệ số thanh toán nhanh dùng tài sản ngắn hạn trừ hàng tồn kho ròng.</p>
          </>}
          <input ref={file} type="file" accept=".json,application/json" className="sr-only" tabIndex={-1} aria-label="Tệp JSON tỷ số đầu vào" onChange={async event => {
            const selected = event.target.files?.[0]
            event.target.value = ''
            if (!selected || task.busy || importing) return
            setImporting(true)
            setSubmitted(false)
            setInputError('')
            try {
              if (selected.size > 64 * 1024) throw new Error('Chọn tệp JSON tỷ số có dung lượng tối đa 64 KB.')
              const { ratios, year, entityType } = parseRatioImport(await selected.text(), featureNames, model.statement_input_supported)
              setValues(Object.fromEntries(featureNames.map(key => [key, formatFilterValue(key, ratios[key])])))
              if (year) setYearInput(String(year))
              if (entityType) setEntityType(entityType)
              setRevision(v => v + 1)
              setInputError('')
            } catch (reason) {
              setInputError(reason instanceof Error && !(reason instanceof SyntaxError) ? reason.message : 'Không đọc được tệp JSON.')
            }
            finally { setImporting(false) }
          }} />
          <Button className="desk-button scoring-import-ratios" type="button" variant="outline" disabled={task.busy || importing}
            onClick={() => file.current?.click()}><UploadSimple size={16} /> {importing ? 'Đang đọc…' : 'Nhập tỷ số từ tệp JSON'}</Button>
          <div className={'scoring-matrix scoring-columns' + (hasPrevious ? '' : ' scoring-single')} aria-hidden="true">
            <span>Chỉ số</span><span>{year ?? 'Kỳ gần nhất'}</span>{hasPrevious && <span>{year ? year - 1 : 'Kỳ liền trước'}</span>}
          </div>
          <fieldset className="scoring-period" aria-label="Bảng chỉ số">
            {baseNames.map((base, baseIndex) => {
              const unit = metricUnit(base)
              const label = scoringMetricLabel(base) + (unit ? ' (' + unit + ')' : '')
              return <div key={base} className={'scoring-matrix scoring-line' + (hasPrevious ? '' : ' scoring-single')}>
                <span className="scoring-field-label">{label}</span>
                {(hasPrevious ? ['', '_lag1'] : ['']).map((suffix, colIndex) => {
                  const name = base + suffix
                  if (!featureNames.includes(name)) return <span key={name} />
                  const period = suffix ? year ? year - 1 : 'kỳ liền trước' : year ?? 'kỳ gần nhất'
                  return <Input
                    key={name}
                    ref={baseIndex === 0 && colIndex === 0 ? firstInput : undefined}
                    name={name}
                    aria-label={label + ' · ' + period}
                    aria-invalid={invalidField === name}
                    inputMode="decimal"
                    value={values[name] ?? ''}
                    disabled={task.busy || importing}
                    onChange={event => {
                      const value = event.target.value
                      setValues(current => ({ ...current, [name]: value }))
                      markEdited()
                    }}
                  />
                })}
              </div>
            })}
          </fieldset>
          <Feedback error={inputError || (submitted ? task.error : '')} success="" />
          {model.statement_input_supported && entityType === 'financial'
            && <Feedback error="Mô hình này chỉ áp dụng cho doanh nghiệp phi tài chính." success="" />}
          <div className="inline-actions wrap">
            <Button className="desk-button" type="submit" disabled={task.busy || importing || (model.statement_input_supported && entityType === 'financial')}>
              <Calculator size={16} /> {task.busy ? 'Đang đánh giá…' : 'Xem dự báo'}
            </Button>
            <Button className="desk-button" type="button" variant="ghost" disabled={task.busy || importing} onClick={clearDraft}>Xóa nháp</Button>
          </div>
        </form>
      </Panel>
    </div>

    <aside className="scoring-outcome scoring-outcome-side sticky-side" aria-live="polite">
      {scoringPayload ? <ScoringResult
        result={scoringPayload}
        company={companyPayload}
        features={submittedFeatures}
        stale={stale}
        previousScore={previousScore}
        scenarioCompared={scenarioCompared}
        onCompareScenario={() => {
          setPreviousScore(scoringPayload.score)
          setScenarioCompared(false)
          firstInput.current?.focus()
        }}
        onClearScenario={() => {
          setPreviousScore(null)
          setScenarioCompared(false)
        }}
      /> : <Panel title="Trạng thái & kiểm tra tỷ số" description={`Mô hình ${model.model_version}`}>
        <div className="form-stack">
          <div className="scoring-checks">
            <span className="scoring-checks-title">Kiểm tra sơ bộ tỷ số</span>
            <ul className="scoring-checks-list">
              {checks.map(item => <li key={item.key} className={item.status}>
                <span>{item.label}</span>
                <span>{item.detail}</span>
              </li>)}
            </ul>
          </div>
          <div className="scoring-boundary-box">
            <strong>Phạm vi mô hình HOSE/HNX</strong>
            <span>
              Điểm mô hình trên thang 0–1 phản ánh dấu hiệu kiệt quệ tài chính được xác định từ số liệu kế toán quá khứ (lợi nhuận trước lãi vay và thuế — EBIT — thấp hơn chi phí lãi vay trong 2 năm liên tiếp) ở doanh nghiệp phi tài chính. Điểm chưa được hiệu chuẩn thành xác suất vỡ nợ và không phải khuyến nghị đầu tư.
            </span>
          </div>
        </div>
      </Panel>}
    </aside>
  </div>
}
