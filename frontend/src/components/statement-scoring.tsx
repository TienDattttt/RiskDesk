import { Calculator, DownloadSimple, UploadSimple } from '@phosphor-icons/react'
import { useRef, useState, type ChangeEvent, type FormEvent } from 'react'
import { Feedback, Panel, SelectField } from '@/components/common'
import { ScoringResult } from '@/components/scoring-result'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import type { Schema } from '@/lib/api'
import { useTask } from '@/lib/async'
import { downloadBlob } from '@/lib/format'
import { useSession } from '@/lib/session'
import { parseFiscalYear, parseStatementAmount, parseStatementCsv, statementFields, statementGroups, statementTemplate } from '@/lib/statement-import'

type Request = Schema<'StatementScoringRequest'>
const previousSuffix = '_lag1'
const nonnegative = new Set(['liabilities', 'current_assets', 'current_liabilities', 'inventories', 'cash', 'interest_expense'])

export function StatementScoring() {
  const { api } = useSession()
  const initialYear = new Date().getFullYear() - 1
  const [yearInput, setYear] = useState(String(initialYear))
  const year = parseFiscalYear(yearInput)
  const [scope, setScope] = useState<Request['report_scope']>('consolidated')
  const [entityType, setEntityType] = useState<Request['entity_type']>('non_financial')
  const [values, setValues] = useState<Record<string, string>>({})
  const [result, setResult] = useState<Schema<'StatementScoringResponse'> | null>(null)
  const [error, setError] = useState('')
  const [csvStatus, setCsvStatus] = useState('')
  const [importing, setImporting] = useState(false)
  const [submitted, setSubmitted] = useState(false)
  const file = useRef<HTMLInputElement>(null)
  const task = useTask()
  const disabled = importing || task.busy

  function resetFeedback() {
    setSubmitted(false)
    setResult(null)
    setError('')
    setCsvStatus('')
  }

  async function importCsv(event: ChangeEvent<HTMLInputElement>) {
    const selected = event.target.files?.[0]
    event.target.value = ''
    if (!selected || disabled) return
    setImporting(true)
    setSubmitted(false)
    setError('')
    setCsvStatus('')
    try {
      if (selected.size > 64 * 1024) throw new Error('Chọn tệp CSV theo mẫu, dung lượng tối đa 64 KB.')
      const imported = parseStatementCsv(await selected.text())
      const separateInterest = 'separate_noncontrolling_interest'
      if (scope === 'standalone' && [separateInterest, separateInterest + previousSuffix]
        .some(key => !!parseStatementAmount(imported.values[key] ?? ''))) {
        throw new Error('CSV có lợi ích cổ đông không kiểm soát. Kiểm tra phạm vi báo cáo trước khi nhập.')
      }
      setYear(String(imported.year))
      setValues(imported.values)
      setResult(null)
      setCsvStatus('Đã điền số liệu từ CSV. Kiểm tra lại biểu mẫu trước khi dự báo.')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Không đọc được tệp CSV.')
    } finally {
      setImporting(false)
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (disabled || entityType === 'financial') return
    resetFeedback()
    if (!year) {
      setError('Nhập năm tài chính gần nhất đã kết thúc.')
      return
    }
    const periods = [{ year, suffix: '' }, { year: year - 1, suffix: previousSuffix }]
    const statements: Schema<'AnnualStatement'>[] = []
    for (const period of periods) {
      const entries: [string, number][] = []
      for (const field of statementFields) {
        if (field.key === 'separate_noncontrolling_interest' && scope === 'standalone') continue
        const name = field.key + period.suffix
        const value = parseStatementAmount(values[name] ?? '')
        const invalid = value === null ? field.required
          : !Number.isFinite(value) || (field.key === 'total_assets' && value <= 0) || (nonnegative.has(field.key) && value < 0)
        if (invalid) {
          setError('Kiểm tra ' + field.label.toLowerCase() + ' năm ' + period.year + '.')
          const element = event.currentTarget.elements.namedItem(name)
          if (element instanceof HTMLElement) element.focus()
          return
        }
        if (value !== null) entries.push([field.key, value])
      }
      statements.push({ year: period.year, ...Object.fromEntries(entries) } as Schema<'AnnualStatement'>)
    }
    const [current, previous] = statements
    const body: Request = { current, previous, entity_type: entityType, report_scope: scope }
    setSubmitted(true)
    void task.run(async () => {
      setResult(await api<Schema<'StatementScoringResponse'>>('/api/v1/inference/predict/statements', { method: 'POST', body }))
    })
  }

  return <>
    <Panel title="Số liệu báo cáo tài chính năm">
      <form className="form-stack" onSubmit={submit}>
        <div className="scoring-setup">
          <label>Năm tài chính gần nhất
            <Input value={yearInput} inputMode="numeric" maxLength={4} required disabled={disabled}
              onChange={event => { setYear(event.target.value); resetFeedback() }} />
          </label>
          <label>Phạm vi báo cáo
            <SelectField label="Phạm vi báo cáo" value={scope} disabled={disabled} onChange={event => {
              setScope(event.target.value === 'standalone' ? 'standalone' : 'consolidated'); resetFeedback()
            }}>
              <option value="consolidated">Hợp nhất</option>
              <option value="standalone">Riêng lẻ</option>
            </SelectField>
          </label>
          <label>Loại doanh nghiệp
            <SelectField label="Loại doanh nghiệp" value={entityType} disabled={disabled} onChange={event => {
              setEntityType(event.target.value === 'financial' ? 'financial' : 'non_financial'); resetFeedback()
            }}>
              <option value="non_financial">Phi tài chính</option>
              <option value="financial">Ngân hàng, bảo hiểm, chứng khoán</option>
            </SelectField>
          </label>
        </div>
        {entityType === 'financial' ? <Feedback error="Mô hình này chỉ áp dụng cho doanh nghiệp phi tài chính." success="" /> : <>
          <div className="scoring-tools">
            <p>Dùng hai năm đã kết thúc, cùng phạm vi báo cáo. Trong mỗi năm, dùng cùng đơn vị tiền tệ và thang số.</p>
            <div className="inline-actions">
              <Button type="button" variant="outline" className="desk-button" disabled={disabled} onClick={() =>
                downloadBlob(new Blob([statementTemplate(year ?? initialYear)], { type: 'text/csv;charset=utf-8' }), 'mau-so-lieu-bctc.csv')
              }><DownloadSimple size={16} /> Mẫu CSV</Button>
              <Button type="button" variant="outline" className="desk-button" disabled={disabled} onClick={() => file.current?.click()}>
                <UploadSimple size={16} /> {importing ? 'Đang đọc…' : 'Nhập CSV'}
              </Button>
              <input ref={file} type="file" accept=".csv,text/csv" className="sr-only" tabIndex={-1}
                aria-label="Tệp CSV số liệu báo cáo" onChange={event => void importCsv(event)} />
            </div>
          </div>
          <p className="scoring-note">* Bắt buộc. Dùng dấu phẩy thập phân, ví dụ 1.234,5. Điền 0 cho khoản mục bằng 0 và để trống khi thiếu số liệu.</p>
          <div className="scoring-matrix scoring-columns" aria-hidden="true">
            <span>Chỉ tiêu</span><span>{year ?? 'Năm gần nhất'}</span><span>{year ? year - 1 : 'Năm liền trước'}</span>
          </div>
          {statementGroups.map(group => <fieldset className="scoring-period" key={group.label}>
            <legend>{group.label}</legend>
            {group.fields.filter(field => scope === 'consolidated' || field.key !== 'separate_noncontrolling_interest').map(field =>
              <div className="scoring-matrix scoring-line" key={field.key}>
                <div className="scoring-field-label">
                  {field.label}{field.required && ' *'}
                  {'hint' in field && <small id={'statement-hint-' + field.key}>{field.hint}</small>}
                </div>
                {['', previousSuffix].map(suffix => {
                  const column = suffix ? year ? year - 1 : 'năm liền trước' : year ?? 'năm gần nhất'
                  const name = field.key + suffix
                  return <Input key={name} name={name} aria-label={field.label + ' · ' + column}
                    aria-describedby={'hint' in field ? 'statement-hint-' + field.key : undefined}
                    inputMode="decimal" required={field.required} value={values[name] ?? ''} disabled={disabled}
                    onChange={event => {
                      const value = event.target.value
                      setValues(current => ({ ...current, [name]: value })); resetFeedback()
                    }} />
                })}
              </div>,
            )}
          </fieldset>)}
          <Feedback error={error || (submitted ? task.error : '')} success={csvStatus} />
          <div className="inline-actions">
            <Button className="desk-button" type="submit" disabled={disabled}>
              <Calculator size={16} /> {task.busy ? 'Đang đánh giá…' : 'Xem dự báo'}
            </Button>
          </div>
        </>}
      </form>
    </Panel>
    <div className="scoring-outcome" aria-live="polite">
      {result && <ScoringResult result={result.scoring} company={result} features={result.features} />}
    </div>
  </>
}
