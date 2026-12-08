import { Calculator, DownloadSimple, UploadSimple } from '@phosphor-icons/react'
import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from 'react'
import { Feedback, Panel, SelectField } from '@/components/common'
import { ScoringResult } from '@/components/scoring-result'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import type { Schema } from '@/lib/api'
import { useTask } from '@/lib/async'
import { count, downloadBlob } from '@/lib/format'
import { useSession } from '@/lib/session'
import { parseFiscalYear, parseStatementAmount, parseStatementCsv, statementFields, statementGroups, statementTemplate } from '@/lib/statement-import'

type Request = Schema<'StatementScoringRequest'>
const previousSuffix = '_lag1'
const nonnegative = new Set(['liabilities', 'current_assets', 'current_liabilities', 'inventories', 'cash', 'interest_expense'])
const requiredStatementFields = statementFields.filter(field => field.required)

function statementDraftKey(userId?: number) {
  return userId ? `riskdesk:draft:statements:${userId}` : 'riskdesk:draft:statements'
}

function loadStatementDraft(defaultYear: number, draftKey: string) {
  try {
    const raw = sessionStorage.getItem(draftKey)
    if (!raw) return null
    const parsed = JSON.parse(raw) as {
      yearInput?: string; scope?: Request['report_scope']; entityType?: Request['entity_type']; values?: Record<string, string>
    }
    return {
      yearInput: typeof parsed.yearInput === 'string' ? parsed.yearInput : String(defaultYear),
      scope: parsed.scope === 'standalone' ? 'standalone' as const : 'consolidated' as const,
      entityType: parsed.entityType === 'financial' ? 'financial' as const : 'non_financial' as const,
      values: parsed.values && typeof parsed.values === 'object' ? parsed.values : {},
    }
  } catch {
    return null
  }
}

type CheckItem = { key: string; label: string; status: 'ok' | 'warn' | 'pending'; detail: string }

function evaluateStatementChecks(
  values: Record<string, string>,
  year: number | null,
  scope: Request['report_scope'],
): CheckItem[] {
  const curYear = year ?? 't'
  const prevYear = year ? year - 1 : 't−1'
  const checks: CheckItem[] = []

  const num = (key: string) => {
    const parsed = parseStatementAmount(values[key] ?? '')
    return parsed != null && Number.isFinite(parsed) ? parsed : null
  }

  for (const [labelYear, suffix] of [[curYear, ''], [prevYear, previousSuffix]] as const) {
    const ta = num('total_assets' + suffix)
    const ca = num('current_assets' + suffix)
    const liab = num('liabilities' + suffix)
    const cl = num('current_liabilities' + suffix)
    const inv = num('inventories' + suffix)
    const cash = num('cash' + suffix)
    const eq = num('equity' + suffix)
    const nci = scope === 'consolidated' ? (num('separate_noncontrolling_interest' + suffix) ?? 0) : 0

    if (ta == null) {
      checks.push({ key: `ta-${labelYear}`, label: `Tổng tài sản (${labelYear}) > 0`, status: 'pending', detail: 'Chờ nhập' })
    } else {
      checks.push({
        key: `ta-${labelYear}`,
        label: `Tổng tài sản (${labelYear}) > 0`,
        status: ta > 0 ? 'ok' : 'warn',
        detail: ta > 0 ? 'Hợp lệ' : 'Phải > 0',
      })
    }

    if (ca != null && ta != null) {
      checks.push({
        key: `ca-${labelYear}`,
        label: `Tài sản NH ≤ Tổng TS (${labelYear})`,
        status: ca <= ta ? 'ok' : 'warn',
        detail: ca <= ta ? 'Khớp' : 'Vượt tổng TS',
      })
    }

    if (cl != null && liab != null) {
      checks.push({
        key: `cl-${labelYear}`,
        label: `Nợ NH ≤ Tổng nợ (${labelYear})`,
        status: cl <= liab ? 'ok' : 'warn',
        detail: cl <= liab ? 'Khớp' : 'Vượt tổng nợ',
      })
    }

    if (inv != null && ca != null) {
      checks.push({
        key: `inv-${labelYear}`,
        label: `Tồn kho ≤ Tài sản NH (${labelYear})`,
        status: inv <= ca ? 'ok' : 'warn',
        detail: inv <= ca ? 'Khớp' : 'Vượt TS ngắn hạn',
      })
    }

    if (cash != null && ca != null) {
      checks.push({
        key: `cash-${labelYear}`,
        label: `Tiền ≤ Tài sản NH (${labelYear})`,
        status: cash <= ca ? 'ok' : 'warn',
        detail: cash <= ca ? 'Khớp' : 'Vượt TS ngắn hạn',
      })
    }

    if (cash != null && inv != null && ca != null) {
      checks.push({
        key: `cash-inv-${labelYear}`,
        label: `Tiền + Tồn kho ≤ Tài sản NH (${labelYear})`,
        status: cash + inv <= ca ? 'ok' : 'warn',
        detail: cash + inv <= ca ? 'Khớp' : 'Vượt TS ngắn hạn',
      })
    }

    if (ta != null && ta > 0 && liab != null && eq != null) {
      const diffRatio = Math.abs(ta - (liab + eq + nci)) / ta
      checks.push({
        key: `bal-${labelYear}`,
        label: `Cân đối TS = Nợ + VCSH (${labelYear})`,
        status: diffRatio <= 0.01 ? 'ok' : 'warn',
        detail: diffRatio <= 0.01 ? 'Cân đối' : `Lệch ${(diffRatio * 100).toLocaleString('vi-VN', { maximumFractionDigits: 1 })}%`,
      })
    }
  }

  const ebitCur = num('ebit')
  const intCur = num('interest_expense')
  if (ebitCur != null && intCur != null) {
    const shortfall = ebitCur < intCur
    checks.push({
      key: 'shortfall-cur',
      label: `Khả năng trả lãi (${curYear})`,
      status: shortfall ? 'warn' : 'ok',
      detail: shortfall ? 'EBIT < Lãi vay' : 'EBIT ≥ Lãi vay',
    })
  } else {
    checks.push({
      key: 'shortfall-cur',
      label: `Khả năng trả lãi (${curYear})`,
      status: 'pending',
      detail: 'Chờ EBIT & Lãi vay',
    })
  }

  return checks
}

export function StatementScoring() {
  const { api, session } = useSession()
  const draftKey = statementDraftKey(session?.user.id)
  const initialYear = new Date().getFullYear() - 1
  const [initialDraft] = useState(() => loadStatementDraft(initialYear, draftKey))
  const [yearInput, setYear] = useState(initialDraft?.yearInput ?? String(initialYear))
  const year = parseFiscalYear(yearInput)
  const [scope, setScope] = useState<Request['report_scope']>(initialDraft?.scope ?? 'consolidated')
  const [entityType, setEntityType] = useState<Request['entity_type']>(initialDraft?.entityType ?? 'non_financial')
  const [values, setValues] = useState<Record<string, string>>(initialDraft?.values ?? {})
  const [result, setResult] = useState<Schema<'StatementScoringResponse'> | null>(null)
  const [previousScore, setPreviousScore] = useState<number | null>(null)
  const [scenarioCompared, setScenarioCompared] = useState(false)
  const [revision, setRevision] = useState(0)
  const [resultRevision, setResultRevision] = useState(-1)
  const [error, setError] = useState('')
  const [invalidField, setInvalidField] = useState<string | null>(null)
  const [csvStatus, setCsvStatus] = useState('')
  const [importing, setImporting] = useState(false)
  const [submitted, setSubmitted] = useState(false)
  const file = useRef<HTMLInputElement>(null)
  const yearInputRef = useRef<HTMLInputElement>(null)
  const firstInput = useRef<HTMLInputElement>(null)
  const task = useTask()
  const disabled = importing || task.busy

  useEffect(() => {
    try {
      sessionStorage.setItem(draftKey, JSON.stringify({ yearInput, scope, entityType, values }))
    } catch { /* sessionStorage optional */ }
  }, [draftKey, yearInput, scope, entityType, values])

  function markEdited() {
    setRevision(v => v + 1)
    setSubmitted(false)
    setError('')
    setInvalidField(null)
    setCsvStatus('')
  }

  function clearDraft() {
    setYear(String(initialYear))
    setScope('consolidated')
    setEntityType('non_financial')
    setValues({})
    setResult(null)
    setPreviousScore(null)
    setScenarioCompared(false)
    setResultRevision(-1)
    setRevision(v => v + 1)
    setSubmitted(false)
    setError('')
    setInvalidField(null)
    setCsvStatus('')
    try { sessionStorage.removeItem(draftKey) } catch { /* noop */ }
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
      setRevision(v => v + 1)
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
    setSubmitted(false)
    setError('')
    setInvalidField(null)
    setCsvStatus('')
    if (!year) {
      setInvalidField('year')
      setError('Nhập năm tài chính gần nhất đã kết thúc.')
      yearInputRef.current?.focus()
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
          setInvalidField(name)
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
    const sentRevision = revision
    setSubmitted(true)
    void task.run(async () => {
      const response = await api<Schema<'StatementScoringResponse'>>('/api/v1/inference/predict/statements', { method: 'POST', body })
      setResult(response)
      setResultRevision(sentRevision)
      if (previousScore != null) setScenarioCompared(true)
    })
  }

  const totalRequired = requiredStatementFields.length * 2
  const completedRequired = ['', previousSuffix].reduce((acc, suffix) => (
    acc + requiredStatementFields.filter(field => {
      const val = parseStatementAmount(values[field.key + suffix] ?? '')
      return val != null && Number.isFinite(val)
    }).length
  ), 0)
  const completionPct = Math.round((completedRequired / totalRequired) * 100)
  const checks = evaluateStatementChecks(values, year, scope)
  const stale = !!result && resultRevision !== revision

  return <div className="scoring-workspace scoring-workspace--two-col">
    <div className="scoring-form-col">
      <Panel title="Số liệu báo cáo tài chính năm">
        <form className="form-stack" noValidate onSubmit={submit}>
          <div className="scoring-progress-wrap">
            <div className="scoring-progress-head">
              <span>Tiến độ chỉ tiêu bắt buộc (2 năm)</span>
              <strong>{count(completedRequired)}/{count(totalRequired)} ({completionPct}%)</strong>
            </div>
            <div
              className="scoring-progress-track"
              role="progressbar"
              aria-label={`Hoàn thành ${completedRequired} trên ${totalRequired} chỉ tiêu bắt buộc`}
              aria-valuenow={completedRequired}
              aria-valuemin={0}
              aria-valuemax={totalRequired}
            >
              <span className="scoring-progress-fill" style={{ width: `${completionPct}%` }} />
            </div>
          </div>

          <div className="scoring-setup">
            <label>Năm tài chính gần nhất
              <Input ref={yearInputRef} name="fiscal_year" value={yearInput} inputMode="numeric" maxLength={4} aria-invalid={invalidField === 'year'} disabled={disabled}
                onChange={event => { setYear(event.target.value); markEdited() }} />
            </label>
            <label>Phạm vi báo cáo
              <SelectField label="Phạm vi báo cáo" value={scope} disabled={disabled} onChange={event => {
                setScope(event.target.value === 'standalone' ? 'standalone' : 'consolidated'); markEdited()
              }}>
                <option value="consolidated">Hợp nhất</option>
                <option value="standalone">Riêng lẻ</option>
              </SelectField>
            </label>
            <label>Loại doanh nghiệp
              <SelectField label="Loại doanh nghiệp" value={entityType} disabled={disabled} onChange={event => {
                setEntityType(event.target.value === 'financial' ? 'financial' : 'non_financial'); markEdited()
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
            {statementGroups.map((group, groupIndex) => <fieldset className="scoring-period" key={group.label}>
              <legend>{group.label}</legend>
              {group.fields.filter(field => scope === 'consolidated' || field.key !== 'separate_noncontrolling_interest').map((field, fieldIndex) =>
                <div className="scoring-matrix scoring-line" key={field.key}>
                  <div className="scoring-field-label">
                    {field.label}{field.required && ' *'}
                    {'hint' in field && <small id={'statement-hint-' + field.key}>{field.hint}</small>}
                  </div>
                  {['', previousSuffix].map((suffix, colIndex) => {
                    const column = suffix ? year ? year - 1 : 'năm liền trước' : year ?? 'năm gần nhất'
                    const name = field.key + suffix
                    return <Input
                      key={name}
                      ref={groupIndex === 0 && fieldIndex === 0 && colIndex === 0 ? firstInput : undefined}
                      name={name}
                      aria-label={field.label + ' · ' + column}
                      aria-describedby={'hint' in field ? 'statement-hint-' + field.key : undefined}
                      aria-invalid={invalidField === name}
                      inputMode="decimal"
                      value={values[name] ?? ''}
                      disabled={disabled}
                      onChange={event => {
                        const value = event.target.value
                        setValues(current => ({ ...current, [name]: value }))
                        markEdited()
                      }}
                    />
                  })}
                </div>,
              )}
            </fieldset>)}
            <Feedback error={error || (submitted ? task.error : '')} success={csvStatus} />
            <div className="inline-actions wrap">
              <Button className="desk-button" type="submit" disabled={disabled}>
                <Calculator size={16} /> {task.busy ? 'Đang đánh giá…' : 'Xem dự báo'}
              </Button>
              <Button className="desk-button" type="button" variant="ghost" disabled={disabled} onClick={clearDraft}>Xóa nháp</Button>
            </div>
          </>}
        </form>
      </Panel>
    </div>

    <aside className="scoring-outcome scoring-outcome-side sticky-side" aria-live="polite">
      {result ? <ScoringResult
        result={result.scoring}
        company={result}
        features={result.features}
        stale={stale}
        previousScore={previousScore}
        scenarioCompared={scenarioCompared}
        onCompareScenario={() => {
          setPreviousScore(result.scoring.score)
          setScenarioCompared(false)
          firstInput.current?.focus()
        }}
        onClearScenario={() => {
          setPreviousScore(null)
          setScenarioCompared(false)
        }}
      /> : <Panel title="Trạng thái & kiểm tra sơ bộ" description="Cập nhật trực tiếp khi nhập báo cáo tài chính 2 năm.">
        <div className="form-stack">
          <div className="scoring-checks">
            <span className="scoring-checks-title">Kiểm tra kế toán sơ bộ</span>
            <ul className="scoring-checks-list">
              {checks.map(item => <li key={item.key} className={item.status}>
                <span>{item.label}</span>
                <span>{item.detail}</span>
              </li>)}
            </ul>
          </div>
          <div className="scoring-boundary-box">
            <strong>Cách sử dụng nhanh</strong>
            <span>
              Nhập đủ {count(totalRequired)} chỉ tiêu bắt buộc hoặc tải mẫu CSV để điền hàng loạt.
              Nháp được tự động lưu trong phiên trình duyệt hiện tại.
            </span>
          </div>
          <div className="scoring-boundary-box">
            <strong>Phạm vi mô hình HOSE/HNX</strong>
            <span>
              Áp dụng cho doanh nghiệp phi tài chính; đánh giá điều kiện kế toán: lợi nhuận trước lãi vay và thuế (EBIT) &lt; chi phí lãi vay 2 năm liên tiếp,
              không thay thế thẩm định tín dụng chuyên sâu.
            </span>
          </div>
        </div>
      </Panel>}
    </aside>
  </div>
}
