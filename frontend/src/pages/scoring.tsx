import { Calculator, UploadSimple } from '@phosphor-icons/react'
import { useRef, useState, type FormEvent } from 'react'
import { Feedback, LoadState, PageHeading, Panel, SelectField, State } from '@/components/common'
import { ScoringResult, scoringMetricLabel } from '@/components/scoring-result'
import { StatementScoring } from '@/components/statement-scoring'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import type { Schema } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { formatFilterValue, metricUnit, parseFilterValue } from '@/lib/screening'
import { useSession } from '@/lib/session'
import { parseFiscalYear, parseRatioImport } from '@/lib/statement-import'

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
  if (!supportsStatements && session?.user.role === 'viewer') {
    return <State title="Dự báo từ số liệu riêng đang tạm gián đoạn." />
  }
  const showStatements = supportsStatements && inputMode === 'statements'
  return <>
    {supportsStatements && <>
      <div className="segmented scoring-mode" role="group" aria-label="Cách nhập dữ liệu">
        <button type="button" aria-pressed={showStatements} onClick={() => setInputMode('statements')}>Số liệu báo cáo</button>
        <button type="button" aria-pressed={!showStatements} onClick={() => setInputMode('ratios')}>Chỉ số có sẵn</button>
      </div>
      <div hidden={!showStatements} className="scoring-workspace"><StatementScoring /></div>
    </>}
    <div hidden={showStatements} className="scoring-workspace"><RatioScoring key={model.data.model_version} model={model.data} /></div>
  </>
}

function RatioScoring({ model }: { model: Schema<'CompanyModelInfoResponse'> }) {
  const { api } = useSession()
  const featureNames = model.feature_names
  const baseNames = [...new Set(featureNames.map(key => key.replace(/_lag1$/, '')))]
  const hasPrevious = featureNames.some(key => key.endsWith('_lag1'))
  const [yearInput, setYearInput] = useState(String(new Date().getFullYear() - 1))
  const [entityType, setEntityType] = useState<Schema<'CompanyRatioScoringRequest'>['entity_type']>('non_financial')
  const year = model.statement_input_supported ? parseFiscalYear(yearInput) : null
  const [values, setValues] = useState<Record<string, string>>({})
  const [result, setResult] = useState<Schema<'ScoringResponse'> | Schema<'CompanyScoringResponse'> | null>(null)
  const [inputError, setInputError] = useState('')
  const [submitted, setSubmitted] = useState(false)
  const [importing, setImporting] = useState(false)
  const file = useRef<HTMLInputElement>(null)
  const task = useTask()

  function submit(event: FormEvent) {
    event.preventDefault()
    if (importing || task.busy || (model.statement_input_supported && entityType === 'financial')) return
    setSubmitted(false)
    if (model.statement_input_supported && !year) {
      setInputError('Nhập năm tài chính gần nhất đã kết thúc.'); return
    }
    const entries = featureNames.map(key => [key, parseFilterValue(key, values[key] ?? '')] as const)
    const invalid = entries.find(([, value]) => value === null)
    if (invalid) {
      setInputError('Kiểm tra số liệu ở mục ' + scoringMetricLabel(invalid[0]) + '.'); return
    }
    setInputError('')
    setResult(null)
    setSubmitted(true)
    void task.run(async () => {
      const features = Object.fromEntries(entries)
      if (year) {
        const body = { year, features, entity_type: entityType }
        setResult(await api<Schema<'CompanyScoringResponse'>>('/api/v1/inference/predict/company-ratios', { method: 'POST', body }))
      } else {
        setResult(await api<Schema<'ScoringResponse'>>('/api/v1/inference/predict', { method: 'POST', body: { features } }))
      }
    })
  }

  return <>
    <Panel title="Chỉ số tài chính" description="Nhập theo đơn vị ghi cạnh từng chỉ số.">
      <form className="form-stack" onSubmit={submit}>
        {model.statement_input_supported && <>
          <div className="scoring-setup">
            <label>Năm tài chính gần nhất
              <Input value={yearInput} inputMode="numeric" maxLength={4} required disabled={task.busy || importing}
                onChange={event => { setYearInput(event.target.value); setResult(null); setSubmitted(false); setInputError('') }} />
            </label>
            <label>Loại doanh nghiệp
              <SelectField label="Loại doanh nghiệp" value={entityType} disabled={task.busy || importing} onChange={event => {
                setEntityType(event.target.value === 'financial' ? 'financial' : 'non_financial')
                setResult(null); setSubmitted(false); setInputError('')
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
            setResult(null)
            setInputError('')
          } catch (reason) {
            setInputError(reason instanceof Error && !(reason instanceof SyntaxError) ? reason.message : 'Không đọc được tệp JSON.')
          }
          finally { setImporting(false) }
        }} />
        <Button className="desk-button scoring-import-ratios" type="button" variant="outline" disabled={task.busy || importing}
          onClick={() => file.current?.click()}><UploadSimple size={16} /> {importing ? 'Đang đọc…' : 'Nhập JSON'}</Button>
        <div className={'scoring-matrix scoring-columns' + (hasPrevious ? '' : ' scoring-single')} aria-hidden="true">
          <span>Chỉ số</span><span>{year ?? 'Kỳ gần nhất'}</span>{hasPrevious && <span>{year ? year - 1 : 'Kỳ liền trước'}</span>}
        </div>
        <fieldset className="scoring-period" aria-label="Bảng chỉ số">
          {baseNames.map(base => {
            const unit = metricUnit(base)
            const label = scoringMetricLabel(base) + (unit ? ' (' + unit + ')' : '')
            return <div key={base} className={'scoring-matrix scoring-line' + (hasPrevious ? '' : ' scoring-single')}>
              <span className="scoring-field-label">{label}</span>
              {(hasPrevious ? ['', '_lag1'] : ['']).map(suffix => {
                const name = base + suffix
                if (!featureNames.includes(name)) return <span key={name} />
                const period = suffix ? year ? year - 1 : 'kỳ liền trước' : year ?? 'kỳ gần nhất'
                return <Input key={name} aria-label={label + ' · ' + period} inputMode="decimal" value={values[name] ?? ''}
                  required disabled={task.busy || importing} onChange={event => {
                    const value = event.target.value
                    setValues(current => ({ ...current, [name]: value }))
                    setResult(null); setSubmitted(false); setInputError('')
                  }} />
              })}
            </div>
          })}
        </fieldset>
        <Feedback error={inputError || (submitted ? task.error : '')} success="" />
        {model.statement_input_supported && entityType === 'financial'
          && <Feedback error="Mô hình này chỉ áp dụng cho doanh nghiệp phi tài chính." success="" />}
        <div className="inline-actions">
          <Button className="desk-button" type="submit" disabled={task.busy || importing || (model.statement_input_supported && entityType === 'financial')}>
            <Calculator size={16} /> {task.busy ? 'Đang đánh giá…' : 'Xem dự báo'}
          </Button>
        </div>
      </form>
    </Panel>
    <div className="scoring-outcome" aria-live="polite">
      {result && ('scoring' in result ? <ScoringResult result={result.scoring} company={result} /> : <ScoringResult result={result} />)}
    </div>
  </>
}
