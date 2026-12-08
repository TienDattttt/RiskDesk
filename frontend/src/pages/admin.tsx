import { CaretDown, CaretUp, Check, Copy, Plus, Pulse } from '@phosphor-icons/react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ActionButton, DataTable, Feedback, KpiStrip, LoadState, PageHeading, Panel, Pagination, Segmented, SelectField } from '@/components/common'
import { ModelMetricsChart } from '@/components/ops/ModelMetricsChart'
import {
  AUDIT_ACTION_OPTIONS,
  extractBatchJobResult,
  extractModelMetrics,
  featureCountFromModel,
  formatAuditAction,
  formatAuditEntity,
  formatAuditPayloadEntries,
} from '@/components/ops/helpers'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { query, type Schema } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { count, date, metricLabel, number as formatNumber, percent, score } from '@/lib/format'
import { useSession } from '@/lib/session'
import '@/styles/ops.css'

const base = '/api/v1/admin'
const tabs = [{ value: 'models', label: 'Mô hình và tác vụ' }, { value: 'users', label: 'Tài khoản' }, { value: 'audit', label: 'Nhật ký' }] as const
const familyFilters = [{ value: 'all', label: 'Tất cả' }, { value: 'vn_distress', label: 'Kiệt quệ tài chính Việt Nam' }, { value: 'us_bankruptcy', label: 'Phá sản Hoa Kỳ' }] as const
const compareFamilyOptions = [{ value: 'vn_distress', label: 'Kiệt quệ tài chính Việt Nam' }, { value: 'us_bankruptcy', label: 'Phá sản Hoa Kỳ' }] as const
const auditEntityOptions = [
  { value: '', label: 'Mọi đối tượng' },
  { value: 'user', label: 'Tài khoản' },
  { value: 'model_version', label: 'Phiên bản mô hình' },
  { value: 'watchlist', label: 'Danh sách theo dõi' },
  { value: 'watchlist_item', label: 'Mã theo dõi' },
  { value: 'alert', label: 'Cảnh báo' },
  { value: 'alert_rule', label: 'Quy tắc cảnh báo' },
  { value: 'report', label: 'Báo cáo' },
  { value: 'screening_view', label: 'Bộ lọc lưu' },
  { value: 'audit_log', label: 'Nhật ký' },
  { value: 'job', label: 'Tác vụ nền' },
  { value: 'endpoint', label: 'Truy cập hệ thống' },
] as const
const roles = ['analyst', 'admin'] as const
type Role = typeof roles[number]
type FamilyFilter = typeof familyFilters[number]['value']
type ModelFamily = typeof compareFamilyOptions[number]['value']
const POLL_LIMIT = 30
const MIN_BATCH_YEAR = 2000

const JOB_STATUS_LABELS: Record<string, string> = {
  PENDING: 'Đang chờ xử lý',
  RECEIVED: 'Đã tiếp nhận',
  STARTED: 'Đang chạy',
  RETRY: 'Đang thử lại',
  PROGRESS: 'Đang xử lý',
  SUCCESS: 'Hoàn tất',
  FAILURE: 'Thất bại',
  REVOKED: 'Đã hủy',
}

function jobStatusLabel(status: string) {
  return JOB_STATUS_LABELS[status] ?? 'Chưa xác định trạng thái'
}

function jobStatusTone(status: string) {
  if (status === 'SUCCESS') return 'low'
  if (status === 'FAILURE' || status === 'REVOKED') return 'high'
  if (status === 'STARTED' || status === 'PROGRESS' || status === 'RETRY') return 'medium'
  return 'unknown'
}

function familyLabel(family: string) {
  if (family === 'vn_distress') return 'Kiệt quệ tài chính Việt Nam'
  if (family === 'us_bankruptcy') return 'Phá sản Hoa Kỳ'
  return 'Nhóm mô hình khác'
}

function stageLabel(stage: string) {
  if (stage === 'production') return 'Đang sử dụng'
  if (stage === 'staging') return 'Thử nghiệm'
  if (stage === 'archived') return 'Lưu trữ'
  return 'Chưa xác định giai đoạn'
}

function stageTone(stage: string) {
  if (stage === 'production') return 'low'
  if (stage === 'staging') return 'medium'
  return 'unknown'
}

function formatResultValue(value: unknown, kind: 'text' | 'count' | 'mode' = 'text') {
  if (value == null) return '—'
  if (kind === 'count' && typeof value === 'number') return count(value)
  if (kind === 'mode') return value === 'production' ? 'Đang sử dụng' : value === 'shadow' ? 'Chạy thử' : 'Chưa xác định chế độ'
  return String(value)
}

function asCount(value: number | null | undefined): number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : 0
}

function buildHashActionUrl(hashPath: string, token: string): string {
  const fullHash = `#/${hashPath}?token=${encodeURIComponent(token)}`
  if (typeof window === 'undefined') return fullHash
  return `${window.location.origin}${window.location.pathname}${fullHash}`
}

function ProductionStatusCard({ family, title, version }: {
  family: ModelFamily
  title: string
  version: Schema<'ModelVersionSummary'> | undefined
}) {
  const metrics = version ? extractModelMetrics(version.metrics) : null
  const featuresCount = version ? featureCountFromModel(version.feature_names) : null

  return <article className="ops-prod-card" aria-label={`Trạng thái mô hình ${title}`}>
    <div className="ops-prod-head">
      <div>
        <h2>{title}</h2>
        <small>{version ? `${familyLabel(family)} · Huấn luyện ${date(version.trained_at)}` : 'Chưa có phiên bản đang sử dụng'}</small>
      </div>
      {version
        ? <Badge variant="outline" className="risk-badge low"><i aria-hidden />Đang sử dụng</Badge>
        : <Badge variant="outline" className="risk-badge unknown"><i aria-hidden />Chưa kích hoạt</Badge>}
    </div>
    {version && metrics && <>
      <div className="inline-actions wrap">
        <strong className="mono">{version.version}</strong>
        <span className="muted">Ngưỡng: <b className="mono">{score(version.threshold)}</b></span>
        {featuresCount != null && <span className="muted">· {count(featuresCount)} chỉ tiêu đầu vào</span>}
      </div>
      <div className="ops-prod-metrics">
        <div><span title="Độ chính xác trung bình trên các mức ngưỡng cảnh báo">AP</span><strong>{formatNumber(metrics.ap)}</strong></div>
        <div><span title="Khả năng phân biệt hai nhóm; giá trị cao hơn thường tốt hơn">ROC-AUC</span><strong>{formatNumber(metrics.rocAuc)}</strong></div>
        <div><span title="Tỷ lệ trường hợp thực sự có sự kiện được mô hình phát hiện">Tỷ lệ phát hiện</span><strong>{formatNumber(metrics.recall)}</strong></div>
        <div><span title="Chỉ số kết hợp độ chính xác và tỷ lệ phát hiện, ưu tiên phát hiện trường hợp có sự kiện">F2</span><strong>{formatNumber(metrics.f2)}</strong></div>
      </div>
    </>}
  </article>
}

export default function Admin() {
  const [tab, setTab] = useState<'models' | 'users' | 'audit'>('models')
  return <div className="page">
    <PageHeading title="Quản trị" description="Quản lý phiên bản mô hình, tài khoản, tác vụ và nhật ký hệ thống."
      actions={<Segmented label="Phần quản trị" options={tabs} value={tab} onChange={setTab} />} />
    {tab === 'models' ? <Models /> : tab === 'users' ? <Users /> : <Audit />}
  </div>
}

function Models() {
  const { api } = useSession()
  const currentYear = new Date().getFullYear()
  const [familyFilter, setFamilyFilter] = useState<FamilyFilter>('all')
  const [compareFamily, setCompareFamily] = useState<ModelFamily>('vn_distress')
  const [expandedModelId, setExpandedModelId] = useState<number | null>(null)
  const [year, setYear] = useState('')
  const [yearError, setYearError] = useState('')
  const [modelId, setModelId] = useState('')
  const [overwrite, setOverwrite] = useState(false)
  const [jobId, setJobId] = useState('')
  const [jobInput, setJobInput] = useState('')
  const [jobInputError, setJobInputError] = useState('')
  const [jobStatus, setJobStatus] = useState<Schema<'JobStatus'> | null>(null)
  const [pollCount, setPollCount] = useState(0)
  const yearRef = useRef<HTMLInputElement>(null)
  const jobInputRef = useRef<HTMLInputElement>(null)
  const task = useTask()
  const models = useLoad('models', signal => api<Schema<'ModelVersionSummary'>[]>(base + '/model-versions', { signal }))
  const job = useLoad(jobId, signal => jobId ? api<Schema<'JobStatus'>>(base + '/jobs/' + encodeURIComponent(jobId), { signal }) : Promise.resolve(null))

  useEffect(() => {
    if (!job.data) return
    setJobStatus(job.data)
    if (['SUCCESS', 'FAILURE', 'REVOKED'].includes(job.data.status) || pollCount >= POLL_LIMIT) return
    const timer = window.setTimeout(() => {
      setPollCount(prev => prev + 1)
      job.reload()
    }, 4000)
    return () => window.clearTimeout(timer)
  }, [job.data, pollCount])

  const allModels = models.data ?? []
  const filteredModels = familyFilter === 'all' ? allModels : allModels.filter(item => item.model_family === familyFilter)
  const vnModels = allModels.filter(item => item.model_family === 'vn_distress')
  const usModels = allModels.filter(item => item.model_family === 'us_bankruptcy')
  const prodVn = vnModels.find(item => item.stage === 'production')
  const prodUs = usModels.find(item => item.stage === 'production')
  const activeCompareFamily: ModelFamily = familyFilter === 'all' ? compareFamily : familyFilter
  const comparedVersions = activeCompareFamily === 'vn_distress' ? vnModels : usModels
  const expandedModel = allModels.find(item => item.id === expandedModelId) ?? null

  const selectedVnModel = vnModels.find(item => String(item.id) === modelId)
  const isShadowRun = Boolean(selectedVnModel && selectedVnModel.stage !== 'production')
  const isJobTerminal = jobStatus ? ['SUCCESS', 'FAILURE', 'REVOKED'].includes(jobStatus.status) : false
  const pollTimedOut = Boolean(jobStatus && !isJobTerminal && pollCount >= POLL_LIMIT)

  function launch(event: FormEvent) {
    event.preventDefault()
    const trimmedYear = year.trim()
    const parsedYear = /^\d{4}$/.test(trimmedYear) ? Number(trimmedYear) : NaN
    if (!Number.isInteger(parsedYear) || parsedYear < MIN_BATCH_YEAR || parsedYear > currentYear) {
      setYearError(`Nhập năm tài chính hợp lệ từ ${MIN_BATCH_YEAR} đến ${currentYear}.`)
      yearRef.current?.focus()
      return
    }
    setYearError('')
    if (overwrite && !window.confirm(`Ghi đè điểm chấm đã có cho năm tài chính ${parsedYear}? Điểm cũ sẽ bị thay thế.`)) {
      return
    }
    void task.run(async () => {
      const result = await api<Schema<'JobAccepted'>>(base + '/jobs/batch-scoring', { method: 'POST', body: {
        year: parsedYear, overwrite, ...(modelId ? { model_version_id: Number(modelId) } : {}),
      } })
      setPollCount(0); setJobInput(result.task_id); setJobInputError(''); setJobId(result.task_id); setJobStatus(null)
    }, 'Đã gửi tác vụ chấm điểm.')
  }

  const jobResult = extractBatchJobResult(jobStatus?.result)
  const jobResultRows = jobResult ? [
    { label: 'Chế độ chạy', value: formatResultValue(jobResult.runPurpose, 'mode') },
    { label: 'Phiên bản mô hình', value: formatResultValue(jobResult.modelVersion) },
    { label: 'Năm tài chính', value: formatResultValue(jobResult.year) },
    { label: 'Tổng doanh nghiệp', value: formatResultValue(jobResult.totalCompanies, 'count') },
    { label: 'Đã chấm điểm', value: formatResultValue(jobResult.scored, 'count') },
    { label: 'Bỏ qua (đã có điểm)', value: formatResultValue(jobResult.skipped, 'count') },
    { label: 'Ngoài phạm vi (tài chính / khác)', value: formatResultValue(jobResult.ineligibleEntity, 'count') },
    { label: 'Lỗi dữ liệu', value: formatResultValue(jobResult.errors, 'count') },
    { label: 'Cảnh báo mới', value: formatResultValue(jobResult.alertsCreated, 'count') },
  ] : []

  const scoredCount = asCount(jobResult?.scored)
  const skippedCount = asCount(jobResult?.skipped)
  const ineligibleCount = asCount(jobResult?.ineligibleEntity)
  const errorsCount = asCount(jobResult?.errors)
  const batchDenom = Math.max(asCount(jobResult?.totalCompanies), scoredCount + skippedCount + ineligibleCount + errorsCount)

  return <>
    <Feedback {...task} />
    {!models.loading && !models.error && <div className="ops-prod-grid" role="region" aria-label="Trạng thái mô hình đang sử dụng">
      <ProductionStatusCard family="vn_distress" title="Kiệt quệ tài chính (VN)" version={prodVn} />
      <ProductionStatusCard family="us_bankruptcy" title="Phá sản doanh nghiệp (US)" version={prodUs} />
    </div>}
    <Panel title="Phiên bản mô hình" className="table-panel" action={<Segmented label="Lọc theo họ mô hình" options={familyFilters} value={familyFilter} onChange={next => {
      setFamilyFilter(next)
      if (next !== 'all') setCompareFamily(next)
    }} />}>
      {models.loading || models.error ? <LoadState {...models} /> : <>
        <DataTable items={filteredModels} rowKey={row => row.id} caption="Phiên bản mô hình" columns={[
          { label: 'Phiên bản', cell: row => <strong className="mono">{row.version}</strong> },
          { label: 'Họ mô hình', cell: row => familyLabel(row.model_family) },
          { label: 'Giai đoạn', cell: row => <div className="inline-actions wrap">
            <Badge variant="outline" className={'risk-badge ' + stageTone(row.stage)}><i aria-hidden />{stageLabel(row.stage)}</Badge>
            {row.rolled_back_at && <Badge variant="outline" className="risk-badge high"><i aria-hidden />Đã hoàn tác</Badge>}
          </div> },
          { label: 'Ngưỡng', className: 'numeric', cell: row => score(row.threshold) },
          { label: 'AP / ROC-AUC', className: 'numeric', cell: row => {
            const m = extractModelMetrics(row.metrics)
            return <span className="mono">{formatNumber(m.ap)} / {formatNumber(m.rocAuc)}</span>
          } },
          { label: 'Huấn luyện', cell: row => date(row.trained_at) },
          { label: 'Chi tiết', cell: row => {
            const isOpen = expandedModelId === row.id
            return <Button
              type="button"
              className="desk-button"
              variant="ghost"
              aria-expanded={isOpen}
              onClick={() => setExpandedModelId(isOpen ? null : row.id)}
            >
              {isOpen ? <CaretUp size={14} /> : <CaretDown size={14} />}
              {isOpen ? 'Thu gọn' : 'Chi tiết'}
            </Button>
          } },
          { label: 'Thao tác', cell: row => {
            const canPromote = row.stage === 'staging' || row.stage === 'archived'
            const canRollback = row.stage === 'production' && Boolean(row.rollback_target_version)
            if (!canPromote && !canRollback) return '—'
            return <Button className="desk-button" variant="outline" disabled={task.busy} onClick={() => {
              const target = row.rollback_target_version
              const message = canRollback
                ? `Quay lại phiên bản ${target} để thay cho ${row.version}?`
                : `Sử dụng phiên bản ${row.version} cho các kết quả và cảnh báo mới?`
              if (!window.confirm(message)) return
              void task.run(async () => {
                await api(base + '/model-versions/' + row.id + (canRollback ? '/rollback' : '/promote'), { method: 'POST' })
                models.reload()
              }, 'Đã cập nhật phiên bản đang hoạt động.')
            }}>{canRollback ? 'Quay lại bản ' + row.rollback_target_version : row.stage === 'archived' ? 'Kích hoạt lại' : 'Đưa vào sử dụng'}</Button>
          } },
        ]} />
        {expandedModel && <div className="ops-model-detail" role="region" aria-label={`Chi tiết kỹ thuật ${expandedModel.version}`}>
          <div className="ops-model-detail-head">
            <strong className="mono">{expandedModel.version} · {familyLabel(expandedModel.model_family)}</strong>
            <Button type="button" className="desk-button" variant="ghost" onClick={() => setExpandedModelId(null)}>Đóng</Button>
          </div>
          <div className="ops-model-meta">
            <div><span>Mã kiểm chứng tệp mô hình (SHA-256)</span><code>{expandedModel.artifact_sha256}</code></div>
            <div><span>Số chỉ tiêu đầu vào</span><strong className="mono">{count(featureCountFromModel(expandedModel.feature_names) ?? 0)}</strong></div>
            <div><span>Đưa vào sử dụng</span><strong className="mono">{date(expandedModel.promoted_at)}</strong></div>
            <div><span>Precision / Recall / F2</span><strong className="mono">
              {(() => {
                const m = extractModelMetrics(expandedModel.metrics)
                return `${formatNumber(m.precision)} / ${formatNumber(m.recall)} / ${formatNumber(m.f2)}`
              })()}
            </strong></div>
          </div>
        </div>}
      </>}
    </Panel>
    {!models.loading && !models.error && allModels.length > 0 && <Panel
      title="Đối chiếu chỉ số kiểm định theo phiên bản"
      description="So sánh trong cùng nhóm mô hình: AP là độ chính xác trung bình; ROC-AUC thể hiện khả năng phân biệt; Precision là tỷ lệ cảnh báo đúng; Recall là tỷ lệ phát hiện; F2 kết hợp độ chính xác và tỷ lệ phát hiện, ưu tiên phát hiện trường hợp có sự kiện."
      action={familyFilter === 'all' && <Segmented label="Họ mô hình đối chiếu" options={compareFamilyOptions} value={compareFamily} onChange={setCompareFamily} />}
    >
      <ModelMetricsChart versions={comparedVersions} familyLabel={familyLabel(activeCompareFamily)} />
    </Panel>}
    <Panel title="Chấm điểm theo lô" description="Gửi tác vụ nền chấm điểm doanh nghiệp niêm yết Việt Nam (HOSE/HNX) cho một năm tài chính.">
      <form className="form-stack" noValidate onSubmit={launch}>
        <div className="form-row">
          <label>
            Năm tài chính ({MIN_BATCH_YEAR}–{currentYear})
            <Input
              ref={yearRef}
              type="text"
              inputMode="numeric"
              placeholder={String(currentYear)}
              aria-invalid={Boolean(yearError)}
              value={year}
              onChange={event => {
                setYear(event.target.value)
                if (yearError) setYearError('')
              }}
            />
            {yearError && <span className="ops-field-error" role="alert">{yearError}</span>}
          </label>
          <label>Phiên bản mô hình (Kiệt quệ tài chính Việt Nam)<SelectField label="Phiên bản mô hình" value={modelId} onChange={event => setModelId(event.target.value)}>
            <option value="">Phiên bản đang sử dụng</option>{vnModels.map(item => <option key={item.id} value={item.id}>{`${item.version} (${stageLabel(item.stage)}${item.rolled_back_at ? ' · Đã hoàn tác' : ''})`}</option>)}
          </SelectField></label>
        </div>
        {isShadowRun && <p className="feedback" role="status">
          <strong>Chế độ chạy thử:</strong> Phiên bản <code className="mono">{selectedVnModel?.version}</code> chưa được đưa vào sử dụng; điểm được lưu riêng để đối chiếu, không kích hoạt cảnh báo và không thay đổi kết quả đang sử dụng.
        </p>}
        <div className="inline-actions wrap"><label className="checkbox-label"><input type="checkbox" checked={overwrite} onChange={event => setOverwrite(event.target.checked)} /> Ghi đè điểm đã có</label>
          <Button className="desk-button" type="submit" disabled={task.busy}><Pulse size={16} /> Gửi tác vụ</Button>
        </div>
      </form>
      <form className="inline-actions wrap" noValidate onSubmit={event => {
        event.preventDefault()
        const trimmed = jobInput.trim()
        if (!trimmed) {
          setJobInputError('Nhập mã tác vụ cần tra cứu.')
          jobInputRef.current?.focus()
          return
        }
        setJobInputError('')
        setPollCount(0)
        if (trimmed === jobId) job.reload()
        else { setJobId(trimmed); setJobStatus(null) }
      }}>
        <Input
          ref={jobInputRef}
          className="job-input"
          aria-label="Mã tác vụ"
          placeholder="Nhập mã tác vụ…"
          aria-invalid={Boolean(jobInputError)}
          value={jobInput}
          onChange={event => {
            setJobInput(event.target.value)
            if (jobInputError) setJobInputError('')
          }}
        />
        <Button className="desk-button" variant="outline" type="submit">Tra trạng thái</Button>
      </form>
      {jobInputError && <p className="ops-field-error" role="alert">{jobInputError}</p>}
      {jobId && (job.error || (job.loading && !jobStatus) ? <LoadState {...job} /> : jobStatus && <div className="job-status" role="status">
        <div className="inline-actions wrap">
          <strong>Trạng thái:</strong>
          <Badge variant="outline" className={'risk-badge ' + jobStatusTone(jobStatus.status)}>
            <i aria-hidden />{jobStatusLabel(jobStatus.status)}
          </Badge>
          <span className="mono wrap-cell">{jobStatus.task_id}</span>
          {pollTimedOut && <Button type="button" className="desk-button" variant="outline" onClick={() => { setPollCount(0); job.reload() }}>Kiểm tra lại</Button>}
        </div>
        {pollTimedOut && <p className="feedback">Đã đạt giới hạn theo dõi tự động (2 phút). Nhấn «Kiểm tra lại» để cập nhật thủ công.</p>}
        {batchDenom > 0 && <div className="ops-batch-bar" role="region" aria-label="Phân bổ kết quả chấm điểm theo lô">
          <div className="ops-composition-head">
            <strong>Phân bổ xử lý ({count(batchDenom)} doanh nghiệp)</strong>
            <div className="ops-composition-legend">
              <span><i className="legend-dot low" aria-hidden="true" />Đã chấm: <b>{count(scoredCount)} ({percent((scoredCount / batchDenom) * 100)})</b></span>
              <span><i className="legend-dot ops-stack-skipped" aria-hidden="true" />Bỏ qua: <b>{count(skippedCount)}</b></span>
              <span><i className="legend-dot medium" aria-hidden="true" />Ngoài phạm vi: <b>{count(ineligibleCount)}</b></span>
              <span><i className="legend-dot high" aria-hidden="true" />Lỗi: <b>{count(errorsCount)}</b></span>
            </div>
          </div>
          <div className="stack-bar" aria-hidden="true">
            {scoredCount > 0 && <span className="low" style={{ width: `${(scoredCount / batchDenom) * 100}%` }} />}
            {skippedCount > 0 && <span className="ops-stack-skipped" style={{ width: `${(skippedCount / batchDenom) * 100}%` }} />}
            {ineligibleCount > 0 && <span className="ops-stack-ineligible" style={{ width: `${(ineligibleCount / batchDenom) * 100}%` }} />}
            {errorsCount > 0 && <span className="ops-stack-error" style={{ width: `${(errorsCount / batchDenom) * 100}%` }} />}
          </div>
        </div>}
        {jobResultRows.length > 0 && <DataTable items={jobResultRows} rowKey={item => item.label} caption="Kết quả tác vụ chấm điểm" columns={[
          { label: 'Chỉ tiêu', cell: item => item.label },
          { label: 'Giá trị', className: 'numeric', cell: item => <span className="mono">{item.value}</span> },
        ]} />}
        {jobStatus.error && <Feedback error="Không hoàn tất được tác vụ. Hãy kiểm tra dữ liệu và thử lại." success="" />}
      </div>)}
    </Panel>
  </>
}

type TokenLinkPayload = {
  kind: 'invite' | 'reset'
  email: string
  token: string | null | undefined
  expiresAt: string
  delivery: 'email' | 'manual_link'
}

function TokenLinkDialog({
  payload,
  onClose,
}: {
  payload: TokenLinkPayload | null
  onClose: () => void
}) {
  const [copied, setCopied] = useState(false)
  useEffect(() => { setCopied(false) }, [payload])

  if (!payload) return null
  const isInvite = payload.kind === 'invite'
  const link = payload.token
    ? buildHashActionUrl(isInvite ? 'activate' : 'reset-password', payload.token)
    : null

  async function copyLink() {
    if (!link) return
    try {
      await navigator.clipboard.writeText(link)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }

  return <Dialog open onOpenChange={open => { if (!open) onClose() }}>
    <DialogContent className="workspace-dialog">
      <DialogHeader>
        <DialogTitle>{isInvite ? 'Liên kết kích hoạt tài khoản' : 'Liên kết đặt lại mật khẩu'}</DialogTitle>
        <DialogDescription>
          {payload.email} · Hết hạn lúc {date(payload.expiresAt)}
        </DialogDescription>
      </DialogHeader>
      <div className="form-stack">
        <p className="feedback" role="status">
          {payload.delivery === 'email'
            ? 'Hệ thống đã gửi email hướng dẫn tới địa chỉ của người dùng.'
            : 'Chưa cấu hình gửi email tự động — hãy sao chép liên kết bên dưới và gửi thủ công cho người dùng (chỉ hiển thị một lần).'}
        </p>
        {link ? <>
          <label>
            Liên kết dùng một lần
            <Input value={link} readOnly onFocus={e => e.currentTarget.select()} />
          </label>
          <div className="inline-actions wrap">
            <Button type="button" className="desk-button" variant="outline" onClick={() => void copyLink()}>
              {copied ? <Check size={16} aria-hidden /> : <Copy size={16} aria-hidden />}
              {copied ? 'Đã sao chép liên kết' : 'Sao chép liên kết'}
            </Button>
            <Button type="button" className="desk-button" onClick={onClose}>Đóng</Button>
          </div>
        </> : (
          <div className="inline-actions">
            <Button type="button" className="desk-button" onClick={onClose}>Đóng</Button>
          </div>
        )}
      </div>
    </DialogContent>
  </Dialog>
}

function Users() {
  const { api, session, logout } = useSession()
  const [role, setRole] = useState('')
  const [status, setStatus] = useState('')
  const [editing, setEditing] = useState<Schema<'UserSummary'> | 'new' | null>(null)
  const [tokenDialog, setTokenDialog] = useState<TokenLinkPayload | null>(null)
  const [banner, setBanner] = useState('')
  const task = useTask()
  const result = useLoad(role + '/' + status, signal => api<Schema<'UserSummary'>[]>(base + '/users' + query({ role, is_active: status }), { signal }))

  const usersList = result.data ?? []
  const adminCount = usersList.filter(u => u.role === 'admin').length
  const memberCount = usersList.filter(u => u.role === 'analyst' || u.role === 'viewer').length
  const activeCount = usersList.filter(u => u.is_active).length

  function toggleActive(row: Schema<'UserSummary'>) {
    const path = `${base}/users/${row.id}`
    const isSelf = row.id === session?.user.id
    if (row.is_active) {
      const confirmMsg = isSelf
        ? `Cảnh báo: Bạn đang tự vô hiệu hóa tài khoản quản trị ${row.email} và sẽ bị đăng xuất ngay lập tức. Tiếp tục?`
        : `Vô hiệu hóa tài khoản ${row.email}?`
      if (!window.confirm(confirmMsg)) return
    }
    setBanner('')
    void task.run(async () => {
      if (row.is_active) {
        await api<void>(path, { method: 'DELETE' })
        if (isSelf) {
          await logout('Tài khoản của bạn đã bị vô hiệu hóa.')
          return
        }
      } else {
        await api<Schema<'UserSummary'>>(path + '/reactivate', { method: 'POST' })
      }
      result.reload()
    }, row.is_active ? `Đã vô hiệu hóa tài khoản ${row.email}.` : `Đã kích hoạt lại tài khoản ${row.email}.`)
  }

  function reissueInvite(row: Schema<'UserSummary'>) {
    setBanner('')
    void task.run(async () => {
      const res = await api<Schema<'UserProvisioned'>>(`${base}/users/${row.id}/reissue-invite`, { method: 'POST' })
      setTokenDialog({
        kind: 'invite',
        email: res.email,
        token: res.invite_token,
        expiresAt: res.invite_expires_at,
        delivery: res.invite_delivery,
      })
      result.reload()
    }, `Đã cấp lại liên kết kích hoạt cho ${row.email}.`)
  }

  function issueResetLink(row: Schema<'UserSummary'>) {
    setBanner('')
    void task.run(async () => {
      const res = await api<Schema<'ResetLinkResponse'>>(`${base}/users/${row.id}/reset-link`, { method: 'POST' })
      setTokenDialog({
        kind: 'reset',
        email: res.email,
        token: res.reset_token,
        expiresAt: res.expires_at,
        delivery: res.delivery,
      })
    }, `Đã tạo liên kết đặt lại mật khẩu cho ${row.email}.`)
  }

  return <>
    {!result.loading && !result.error && <KpiStrip
      label="Phân bổ tài khoản theo vai trò"
      items={[
        { key: 'total', label: 'Tổng tài khoản khớp lọc', value: count(usersList.length), detail: `${count(activeCount)} đang hoạt động` },
        { key: 'admin', label: 'Quản trị viên', value: count(adminCount), tone: 'accent' },
        { key: 'member', label: 'Thành viên', value: count(memberCount), tone: 'low' },
      ]}
    />}
    <Panel title="Tài khoản hệ thống" className="table-panel" action={<ActionButton primary onAction={() => { setBanner(''); setEditing('new') }}><Plus size={16} /> Tạo tài khoản</ActionButton>}>
      <div className="panel-toolbar">
        <SelectField label="Vai trò tài khoản" value={role} onChange={event => setRole(event.target.value)}>
          <option value="">Tất cả vai trò</option>{roles.map(item => <option key={item} value={item}>{metricLabel(item)}</option>)}
        </SelectField>
        <SelectField label="Tình trạng tài khoản" value={status} onChange={event => setStatus(event.target.value)}>
          <option value="">Mọi tình trạng</option><option value="true">Đang hoạt động</option><option value="false">Vô hiệu hóa</option>
        </SelectField>
      </div>
      <Feedback error={task.error} success={task.success || banner} />
      {result.loading || result.error ? <LoadState {...result} /> : <DataTable items={usersList} rowKey={row => row.id} caption="Tài khoản hệ thống" columns={[
        { label: 'Mã tài khoản', cell: row => <span className="mono">#{row.id}</span> },
        { label: 'Tên', cell: row => <strong>{row.full_name}{row.id === session?.user.id ? ' (Bạn)' : ''}</strong> },
        { label: 'Email', cell: row => row.email },
        { label: 'Vai trò', cell: row => metricLabel(row.role) },
        { label: 'Tình trạng', cell: row => {
          if (!row.is_active) {
            return <Badge variant="outline" className="risk-badge unknown"><i aria-hidden />Đã vô hiệu hóa</Badge>
          }
          if (!row.password_set) {
            return <Badge variant="outline" className="risk-badge medium"><i aria-hidden />Chờ kích hoạt</Badge>
          }
          return <Badge variant="outline" className="risk-badge low"><i aria-hidden />Đang hoạt động</Badge>
        } },
        { label: 'Thao tác', cell: row => <div className="inline-actions wrap">
          {row.is_active && <Button className="desk-button" variant="outline" disabled={task.busy} onClick={() => { setBanner(''); setEditing(row) }}>Sửa</Button>}
          {row.is_active && !row.password_set && (
            <Button className="desk-button" variant="outline" disabled={task.busy} onClick={() => reissueInvite(row)}>Cấp lại liên kết mời</Button>
          )}
          {row.is_active && row.password_set && (
            <Button className="desk-button" variant="outline" disabled={task.busy} onClick={() => issueResetLink(row)}>Đặt lại mật khẩu</Button>
          )}
          <Button className="desk-button" variant="outline" disabled={task.busy} onClick={() => toggleActive(row)}>
            {row.is_active ? 'Vô hiệu hóa' : 'Kích hoạt lại'}
          </Button>
        </div> },
      ]} />}
    </Panel>
    <Dialog open={editing !== null} onOpenChange={open => { if (!open) setEditing(null) }}>
      {editing && (
        <UserForm
          item={editing === 'new' ? undefined : editing}
          onCreated={provisioned => {
            setEditing(null)
            setBanner(`Đã tạo tài khoản ${provisioned.email}.`)
            setTokenDialog({
              kind: 'invite',
              email: provisioned.email,
              token: provisioned.invite_token,
              expiresAt: provisioned.invite_expires_at,
              delivery: provisioned.invite_delivery,
            })
            result.reload()
          }}
          onUpdated={message => {
            setEditing(null)
            if (message) setBanner(message)
            result.reload()
          }}
        />
      )}
    </Dialog>
    <TokenLinkDialog payload={tokenDialog} onClose={() => setTokenDialog(null)} />
  </>
}

function UserForm({
  item,
  onCreated,
  onUpdated,
}: {
  item?: Schema<'UserSummary'>
  onCreated: (provisioned: Schema<'UserProvisioned'>) => void
  onUpdated: (message: string) => void
}) {
  const { api, session, logout } = useSession()
  const [email, setEmail] = useState(item?.email ?? '')
  const [name, setName] = useState(item?.full_name ?? '')
  const [role, setRole] = useState<Role>(item?.role === 'admin' ? 'admin' : 'analyst')
  const savedRole: Schema<'UserSummary'>['role'] = item?.role === 'viewer' && role === 'analyst' ? 'viewer' : role
  const [errors, setErrors] = useState<{ email?: string; name?: string }>({})
  const emailRef = useRef<HTMLInputElement>(null)
  const nameRef = useRef<HTMLInputElement>(null)
  const task = useTask()

  function submit(event: FormEvent) {
    event.preventDefault()
    const trimmedEmail = email.trim()
    const trimmedName = name.trim()
    if (!item) {
      const nextErrors: { email?: string } = {}
      if (!trimmedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
        nextErrors.email = 'Nhập địa chỉ email hợp lệ.'
      }
      if (nextErrors.email) {
        setErrors(nextErrors)
        emailRef.current?.focus()
        return
      }
    } else {
      if (!trimmedName) {
        setErrors({ name: 'Nhập họ tên người dùng.' })
        nameRef.current?.focus()
        return
      }
      const nameChanged = trimmedName !== item.full_name
      const roleChanged = savedRole !== item.role
      if (!nameChanged && !roleChanged) {
        onUpdated('')
        return
      }
      if (session && item.id === session.user.id && roleChanged) {
        if (!window.confirm('Bạn đang tự thay đổi vai trò của chính mình. Bạn sẽ mất quyền Quản trị hiện tại và được đăng xuất. Tiếp tục?')) {
          return
        }
      }
    }
    setErrors({})
    void task.run(async () => {
      if (!item) {
        const body: Schema<'UserCreate'> = {
          email: trimmedEmail,
          full_name: trimmedName || null,
          role,
        }
        const provisioned = await api<Schema<'UserProvisioned'>>(base + '/users', { method: 'POST', body })
        onCreated(provisioned)
      } else {
        const patch: Schema<'UserPatch'> = {
          ...(savedRole !== item.role ? { role: savedRole } : {}),
          ...(trimmedName !== item.full_name ? { full_name: trimmedName } : {}),
        }
        await api<Schema<'UserSummary'>>(base + '/users/' + item.id, { method: 'PATCH', body: patch })
        if (session && item.id === session.user.id && savedRole !== item.role) {
          await logout('Vai trò tài khoản của bạn đã được cập nhật. Vui lòng đăng nhập lại.')
          return
        }
        onUpdated(`Đã cập nhật tài khoản ${item.email}.`)
      }
    })
  }

  return <DialogContent className="workspace-dialog">
    <DialogHeader>
      <DialogTitle>{item ? 'Sửa tài khoản' : 'Tạo tài khoản'}</DialogTitle>
      <DialogDescription>
        {item
          ? item.email
          : 'Tài khoản mới sẽ được cấp liên kết kích hoạt dùng một lần để người dùng tự đặt mật khẩu.'}
      </DialogDescription>
    </DialogHeader>
    <form className="form-stack" noValidate onSubmit={submit}>
      {!item && <label>
        Email
        <Input
          ref={emailRef}
          type="email"
          maxLength={255}
          aria-invalid={Boolean(errors.email)}
          value={email}
          onChange={event => {
            setEmail(event.target.value)
            if (errors.email) setErrors(prev => ({ ...prev, email: undefined }))
          }}
        />
        {errors.email && <span className="ops-field-error" role="alert">{errors.email}</span>}
      </label>}
      <label>
        Họ tên
        <Input
          ref={nameRef}
          maxLength={255}
          aria-invalid={Boolean(errors.name)}
          value={name}
          onChange={event => {
            setName(event.target.value)
            if (errors.name) setErrors(prev => ({ ...prev, name: undefined }))
          }}
        />
        {errors.name && <span className="ops-field-error" role="alert">{errors.name}</span>}
      </label>
      <label>Vai trò<SelectField label="Vai trò" value={role} onChange={event => setRole(event.target.value as Role)}>
        {roles.map(value => <option key={value} value={value}>{metricLabel(value)}</option>)}
      </SelectField></label>
      <Feedback {...task} />
      <Button className="desk-button" type="submit" disabled={task.busy}>{item ? 'Lưu thay đổi' : 'Tạo tài khoản'}</Button>
    </form>
  </DialogContent>
}

function Audit() {
  const { api } = useSession()
  const [action, setAction] = useState('')
  const [entityType, setEntityType] = useState('')
  const [userId, setUserId] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [dateError, setDateError] = useState('')
  const [filter, setFilter] = useState({ action: '', entity_type: '', user_id: '', date_from: '', date_to: '' })
  const [page, setPage] = useState(1)
  const [snapshot, setSnapshot] = useState<number>()
  const [detail, setDetail] = useState<Schema<'AuditEvent'> | null>(null)
  const dateFromRef = useRef<HTMLInputElement>(null)

  const usersResult = useLoad('audit-users', signal => api<Schema<'UserSummary'>[]>(base + '/users', { signal }))
  const usersList = usersResult.data ?? []
  const userMap = new Map(usersList.map(u => [u.id, u]))

  const result = useLoad(JSON.stringify(filter) + '/' + page + '/' + snapshot, signal =>
    api<Schema<'AuditPage'>>(base + '/audit-logs' + query({ ...filter, page, snapshot_id: snapshot, page_size: 20 }), { signal })
  )

  const detailEntries = detail ? formatAuditPayloadEntries(detail.payload) : []

  return <Panel title="Nhật ký hệ thống" className="table-panel">
    <form className="panel-toolbar wrap" noValidate onSubmit={event => {
      event.preventDefault()
      if (dateFrom && dateTo && dateFrom > dateTo) {
        setDateError('Ngày bắt đầu không được lớn hơn ngày kết thúc.')
        dateFromRef.current?.focus()
        return
      }
      setDateError('')
      setFilter({
        action: action.trim(),
        entity_type: entityType.trim(),
        user_id: userId.trim(),
        date_from: dateFrom,
        date_to: dateTo,
      })
      setPage(1)
      setSnapshot(undefined)
      result.reload()
    }}>
      <SelectField label="Thao tác" value={action} onChange={event => setAction(event.target.value)}>
        <option value="">Mọi thao tác</option>
        {AUDIT_ACTION_OPTIONS.map(opt => <option key={opt.value} value={opt.value}>{opt.label}</option>)}
      </SelectField>
      <SelectField label="Đối tượng nhật ký" value={entityType} onChange={event => setEntityType(event.target.value)}>
        {auditEntityOptions.map(opt => <option key={opt.value} value={opt.value}>{opt.label}</option>)}
      </SelectField>
      <SelectField label="Tài khoản thực hiện" value={userId} onChange={event => setUserId(event.target.value)}>
        <option value="">Mọi tài khoản</option>
        {usersList.map(u => <option key={u.id} value={u.id}>{u.full_name} ({u.email})</option>)}
      </SelectField>
      <label className="research-year">
        <span>Từ ngày</span>
        <Input ref={dateFromRef} className="inline-input" type="date" aria-invalid={Boolean(dateError)} value={dateFrom} max={dateTo || undefined} onChange={event => { setDateFrom(event.target.value); if (dateError) setDateError('') }} />
      </label>
      <label className="research-year">
        <span>Đến ngày</span>
        <Input className="inline-input" type="date" aria-invalid={Boolean(dateError)} value={dateTo} min={dateFrom || undefined} onChange={event => { setDateTo(event.target.value); if (dateError) setDateError('') }} />
      </label>
      <Button className="desk-button" type="submit">Lọc nhật ký</Button>
      {(filter.action || filter.entity_type || filter.user_id || filter.date_from || filter.date_to) && <Button
        type="button"
        className="desk-button"
        variant="ghost"
        onClick={() => {
          setAction(''); setEntityType(''); setUserId(''); setDateFrom(''); setDateTo(''); setDateError('')
          setFilter({ action: '', entity_type: '', user_id: '', date_from: '', date_to: '' })
          setPage(1); setSnapshot(undefined)
        }}
      >
        Xóa lọc
      </Button>}
    </form>
    {dateError && <div className="panel-toolbar"><p className="ops-field-error" role="alert">{dateError}</p></div>}
    {result.loading || result.error ? <LoadState {...result} /> : <>
      <DataTable items={result.data?.items ?? []} rowKey={row => row.id} caption="Nhật ký hệ thống" columns={[
        { label: 'Thời điểm', cell: row => date(row.created_at) },
        { label: 'Thao tác', cell: row => <strong>{formatAuditAction(row.action)}</strong> },
        { label: 'Đối tượng', cell: row => <span>
          {formatAuditEntity(row.entity_type)}
          {row.entity_id ? <> <span className="mono">#{row.entity_id}</span></> : ''}
        </span> },
        { label: 'Tài khoản', cell: row => {
          if (!row.user_id) return '—'
          const u = userMap.get(row.user_id)
          return u ? <span title={u.email}>{u.full_name} <small className="muted">({u.email})</small></span> : <>Tài khoản <span className="mono">#{row.user_id}</span></>
        } },
        { label: 'Chi tiết', cell: row => <Button className="desk-button" variant="ghost" onClick={() => setDetail(row)}>Xem chi tiết</Button> },
      ]} />
      {result.data && <Pagination page={page} pageSize={20} total={result.data.total} onPage={next => { setSnapshot(result.data?.snapshot_id); setPage(next) }} />}
    </>}
    <Dialog open={detail !== null} onOpenChange={open => { if (!open) setDetail(null) }}>
      {detail && <DialogContent className="workspace-dialog">
        <DialogHeader><DialogTitle>{formatAuditAction(detail.action)}</DialogTitle><DialogDescription>{date(detail.created_at)}</DialogDescription></DialogHeader>
        {detailEntries.length > 0 && <dl className="ops-audit-table">
          {detailEntries.map(entry => <div key={entry.sourceKey} className="ops-audit-row">
            <dt>{entry.key}</dt>
            <dd>{entry.value}</dd>
          </div>)}
        </dl>}
      </DialogContent>}
    </Dialog>
  </Panel>
}
