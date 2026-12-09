import { ArrowSquareOut, Check, EnvelopeOpen, ListMagnifyingGlass, Plus, Trash, UserPlus } from '@phosphor-icons/react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ScoreGaugeTrack } from '@/components/charts'
import { ActionButton, CompanyLink, DataTable, Feedback, KpiStrip, LoadState, PageHeading, Panel, Pagination, Segmented, SelectField, State } from '@/components/common'
import {
  ALL_RISK_TRANSITIONS,
  extractRuleConfig,
  formatAlertEvidence,
  formatRuleCondition,
  parseRuleType,
  type RiskTransition,
} from '@/components/ops/helpers'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { query, type Schema } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { count, date, deltaScore, metricLabel, number as formatNumber, score } from '@/lib/format'
import { parseStrictViNumber } from '@/lib/number-input'
import { riskLabels, type RiskLevel } from '@/lib/risk'
import { useSession } from '@/lib/session'
import { useRoute } from '@/lib/navigation'
import '@/styles/ops.css'

const base = '/api/v1/alerts'
const views = [{ value: 'all', label: 'Tất cả' }, { value: 'unread', label: 'Chưa đọc' }, { value: 'unresolved', label: 'Chưa xử lý' }] as const
const types: Record<Schema<'RuleType'>, string> = {
  score_threshold: 'Điểm vượt ngưỡng',
  score_change: 'Điểm thay đổi',
  risk_level_change: 'Mức rủi ro tăng bậc',
  missing_data: 'Thiếu điểm trong danh sách',
}
const severities: Schema<'Severity'>[] = ['info', 'warning', 'critical']
const size = 20

function alertYear(item: Schema<'AlertResponse'>) {
  const payload = item.payload && typeof item.payload === 'object' && !Array.isArray(item.payload)
    ? item.payload as Record<string, unknown> : null
  return typeof payload?.fiscal_year === 'number' ? payload.fiscal_year : undefined
}

export default function Alerts() {
  return <div className="page"><Inbox /></div>
}

function Inbox() {
  const route = useRoute()
  const { api, session } = useSession()
  const canWrite = Boolean(session)
  const rulesRef = useRef<HTMLDivElement>(null)
  const [view, setView] = useState<'all' | 'unread' | 'unresolved'>('all')
  const [severity, setSeverity] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [page, setPage] = useState(1)
  const [ruleForm, setRuleForm] = useState<Schema<'RuleResponse'> | 'new' | null>(null)
  const [assign, setAssign] = useState<Schema<'AlertResponse'> | null>(null)
  const [detail, setDetail] = useState<Schema<'AlertResponse'> | null>(null)
  const [banner, setBanner] = useState('')
  const task = useTask()

  const dateError = dateFrom && dateTo && dateFrom > dateTo
    ? 'Ngày bắt đầu phải trùng hoặc trước ngày kết thúc.'
    : ''
  const effectiveDateFrom = dateError ? '' : dateFrom
  const effectiveDateTo = dateError ? '' : dateTo

  const summary = useLoad('alerts-summary', signal =>
    api<Schema<'AlertSummary'>>(base + '/summary', { signal }))

  const result = useLoad([view, severity, effectiveDateFrom, effectiveDateTo, page].join('/'), signal => api<Schema<'InboxPage'>>(base + query({
    is_read: view === 'unread' ? false : undefined,
    unresolved: view === 'unresolved' ? true : undefined,
    severity,
    date_from: effectiveDateFrom,
    date_to: effectiveDateTo,
    page,
    page_size: size,
  }), { signal }))
  const rules = useLoad(canWrite ? 'my-rules' : 'my-rules-viewer', signal =>
    canWrite ? api<Schema<'RuleResponse'>[]>(base + '/rules', { signal }) : Promise.resolve([]))
  const watchlists = useLoad(canWrite ? 'rule-watchlists' : '', signal =>
    canWrite ? api<Schema<'WatchlistSummary'>[]>('/api/v1/watchlists', { signal }) : Promise.resolve([]))
  const users = useLoad(canWrite ? 'assignable-users' : '', signal =>
    canWrite ? api<Schema<'AssignableUser'>[]>('/api/v1/users/assignable', { signal }) : Promise.resolve([]))

  const assignableUsers = users.data ?? []
  const userNames = new Map(assignableUsers.map(user => [user.id, user.full_name]))
  const watchlistList = watchlists.data ?? []
  const watchlistNames = new Map(watchlistList.map(item => [item.id, item.name]))
  const sumData = summary.data
  const showRulesPanel = canWrite || (rules.data?.length ?? 0) > 0
  const requestedPanel = route.params.get('view')
  useEffect(() => {
    if (requestedPanel === 'rules' && showRulesPanel && !rules.loading) rulesRef.current?.scrollIntoView({block:'start'})
  }, [requestedPanel, showRulesPanel, rules.loading])

  function changeAlert(row: Schema<'AlertResponse'>, action: 'read' | 'ack') {
    setBanner('')
    void task.run(async () => {
      await api(base + '/' + row.id + '/' + action, { method: 'PATCH' })
      if (page > 1 && result.data?.items.length === 1 && view !== 'all') setPage(page - 1)
      else result.reload()
      summary.reload()
    }, action === 'read' ? 'Đã đánh dấu là đã đọc.' : 'Đã xác nhận xử lý.')
  }

  function clearFilters() {
    setView('all')
    setSeverity('')
    setDateFrom('')
    setDateTo('')
    setPage(1)
  }

  const hasFilters = view !== 'all' || severity !== '' || dateFrom !== '' || dateTo !== ''

  return <>
    <PageHeading title="Cảnh báo" description="Xem cảnh báo phát sinh từ các lượt chấm điểm và xác nhận xử lý."
      actions={canWrite && <ActionButton primary onAction={() => { setBanner(''); setRuleForm('new') }}><Plus size={16} /> Tạo quy tắc</ActionButton>} />
    <Feedback error={task.error} success={task.success || banner} />
    {sumData && <KpiStrip
      label="Tổng quan trạng thái cảnh báo"
      items={[
        {
          key: 'unresolved',
          label: 'Chưa xử lý',
          value: count(sumData.unresolved),
          tone: sumData.unresolved > 0 ? 'medium' : 'default',
          detail: `Tổng cộng ${count(sumData.total)} cảnh báo`,
          active: view === 'unresolved' && severity === '',
          onClick: () => {
            if (view === 'unresolved' && severity === '') setView('all')
            else { setView('unresolved'); setSeverity('') }
            setPage(1)
          },
        },
        {
          key: 'critical',
          label: 'Nghiêm trọng chưa xử lý',
          value: count(sumData.critical_unresolved),
          tone: sumData.critical_unresolved > 0 ? 'high' : 'default',
          detail: `Mức cảnh báo: ${count(sumData.warning_unresolved)} · Thông tin: ${count(sumData.info_unresolved)}`,
          active: view === 'unresolved' && severity === 'critical',
          onClick: () => {
            if (view === 'unresolved' && severity === 'critical') { setView('all'); setSeverity('') }
            else { setView('unresolved'); setSeverity('critical') }
            setPage(1)
          },
        },
        {
          key: 'unread',
          label: 'Chưa đọc',
          value: count(sumData.unread),
          tone: sumData.unread > 0 ? 'accent' : 'default',
          active: view === 'unread' && severity === '',
          onClick: () => {
            if (view === 'unread' && severity === '') setView('all')
            else { setView('unread'); setSeverity('') }
            setPage(1)
          },
        },
        {
          key: 'active-rules',
          label: 'Quy tắc đang bật',
          value: count(sumData.active_rules),
          detail: showRulesPanel ? 'Nhấn để xem quy tắc' : undefined,
          onClick: showRulesPanel
            ? () => { rulesRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }
            : undefined,
        },
      ]}
    />}
    <Panel title="Hộp thư cảnh báo" className="table-panel" action={<Segmented label="Trạng thái cảnh báo" value={view} options={views} onChange={next => { setView(next); setPage(1) }} />}>
      <div className="panel-toolbar wrap">
        <SelectField label="Mức độ cảnh báo" value={severity} onChange={event => { setSeverity(event.target.value); setPage(1) }}>
          <option value="">Mọi mức độ</option>{severities.map(value => <option value={value} key={value}>{metricLabel(value)}</option>)}
        </SelectField>
        <label className="research-year">
          <span>Từ ngày</span>
          <Input className="inline-input" type="date" aria-invalid={Boolean(dateError)} value={dateFrom} max={dateTo || undefined} onChange={event => { setDateFrom(event.target.value); setPage(1) }} />
        </label>
        <label className="research-year">
          <span>Đến ngày</span>
          <Input className="inline-input" type="date" aria-invalid={Boolean(dateError)} value={dateTo} min={dateFrom || undefined} onChange={event => { setDateTo(event.target.value); setPage(1) }} />
        </label>
        {hasFilters && <Button type="button" className="desk-button" variant="ghost" onClick={clearFilters}>Xóa bộ lọc</Button>}
      </div>
      {dateError && <div className="panel-toolbar"><p className="ops-field-error" role="alert">{dateError}</p></div>}
      {result.loading || result.error ? <LoadState {...result} /> : <>
        <DataTable items={result.data?.items ?? []} rowKey={row => row.id} caption="Cảnh báo" empty="Không có cảnh báo phù hợp với bộ lọc hiện tại." columns={[
          { label: 'Doanh nghiệp', cell: row => <CompanyLink ticker={row.ticker} name={row.company_name} year={alertYear(row)} /> },
          { label: 'Quy tắc', cell: row => <strong>{row.rule_name}</strong> },
          { label: 'Thông tin cảnh báo', cell: row => <span className="ops-evidence-cell">{formatAlertEvidence(row.payload)}</span> },
          { label: 'Mức độ', cell: row => <Badge variant="outline" className={'risk-badge ' + (row.severity === 'critical' ? 'high' : row.severity === 'warning' ? 'medium' : 'unknown')}><i aria-hidden />{metricLabel(row.severity)}</Badge> },
          { label: 'Thời điểm', cell: row => date(row.triggered_at) },
          { label: 'Trạng thái', cell: row => row.acknowledged_at
            ? <Badge variant="outline" className="risk-badge low"><i aria-hidden />Đã xử lý</Badge>
            : row.is_read
              ? <Badge variant="outline" className="risk-badge unknown"><i aria-hidden />Đã đọc</Badge>
              : <Badge variant="outline" className="risk-badge medium"><i aria-hidden />Chưa đọc</Badge> },
          { label: 'Phụ trách', cell: row => row.assigned_to == null
            ? '—'
            : row.assigned_to === session?.user.id
              ? 'Bạn'
              : userNames.get(row.assigned_to) ?? <>Thành viên <span className="mono">#{row.assigned_to}</span> (không còn hoạt động)</> },
          { label: 'Thao tác', cell: row => <div className="inline-actions">
            <Button className="icon-button" variant="ghost" size="icon" aria-label={'Xem chi tiết cảnh báo ' + row.id} onClick={() => setDetail(row)}><ListMagnifyingGlass size={17} /></Button>
            {!row.is_read && <Button className="icon-button" variant="ghost" size="icon" aria-label={'Đánh dấu đọc cảnh báo ' + row.id} disabled={task.busy} onClick={() => changeAlert(row, 'read')}><EnvelopeOpen size={17} /></Button>}
            {!row.acknowledged_at && <Button className="icon-button" variant="ghost" size="icon" aria-label={'Xác nhận xử lý cảnh báo ' + row.id} disabled={task.busy} onClick={() => changeAlert(row, 'ack')}><Check size={17} /></Button>}
            {row.can_assign && !row.acknowledged_at && <Button className="icon-button" variant="ghost" size="icon" aria-label={'Giao cảnh báo ' + row.id} onClick={() => { setBanner(''); setAssign(row) }}><UserPlus size={17} /></Button>}
          </div> },
        ]} />
        {result.data && <Pagination page={page} pageSize={size} total={result.data.total} onPage={setPage} />}
      </>}
    </Panel>
    {showRulesPanel && <div id="alert-rules-panel" ref={rulesRef}>
      <Panel title="Quy tắc cảnh báo" className="table-panel">
        {rules.loading || rules.error ? <LoadState {...rules} /> : <DataTable items={rules.data ?? []} rowKey={row => row.id} caption="Quy tắc cảnh báo" empty="Chưa có quy tắc cảnh báo." columns={[
          { label: 'Tên quy tắc', cell: row => <strong>{row.name}</strong> },
          { label: 'Điều kiện', cell: row => formatRuleCondition(row) },
          { label: 'Phạm vi', cell: row => {
            if (row.scope === 'all') return 'Toàn thị trường'
            const wid = row.scope.watchlist_id
            const name = row.watchlist_name ?? watchlistNames.get(wid) ?? 'Danh sách #' + wid
            if (row.watchlist_deleted) {
              return <span className="muted">{name} (Đã xóa)</span>
            }
            return <a className="text-link" href={'#/watchlists/' + wid}>{name}</a>
          } },
          { label: 'Trạng thái', cell: row => <Badge variant="outline" className={'risk-badge ' + (row.is_active ? 'low' : 'unknown')}><i aria-hidden />{row.is_active ? 'Đang áp dụng' : 'Đã tắt'}</Badge> },
          ...(canWrite ? [{ label: 'Thao tác', cell: (row: Schema<'RuleResponse'>) => <div className="inline-actions">
            <Button className="desk-button" variant="outline" onClick={() => { setBanner(''); setRuleForm(row) }}>Sửa</Button>
            <Button
              className="desk-button"
              variant="ghost"
              disabled={task.busy || (!row.is_active && row.watchlist_deleted)}
              title={!row.is_active && row.watchlist_deleted ? 'Danh sách theo dõi của quy tắc này đã bị xóa' : undefined}
              onClick={() => {
                setBanner('')
                void task.run(async () => {
                  await api(base + '/rules/' + row.id, { method: 'PATCH', body: { is_active: !row.is_active } })
                  rules.reload()
                  summary.reload()
                }, row.is_active ? 'Đã tắt quy tắc cảnh báo.' : 'Đã bật quy tắc cảnh báo.')
              }}
            >
              {row.is_active ? 'Tắt' : 'Bật'}
            </Button>
            <Button className="icon-button" variant="ghost" size="icon" aria-label={'Xóa ' + row.name} disabled={task.busy} onClick={() => {
              if (!window.confirm('Xóa quy tắc “' + row.name + '”?')) return
              setBanner('')
              void task.run(async () => {
                await api(base + '/rules/' + row.id, { method: 'DELETE' })
                rules.reload()
                summary.reload()
              }, 'Đã xóa quy tắc.')
            }}><Trash size={16} /></Button>
          </div> }] : []),
        ]} />}
      </Panel>
    </div>}
    <Dialog open={ruleForm !== null} onOpenChange={open => { if (!open) setRuleForm(null) }}>
      {ruleForm && <RuleForm
        item={ruleForm === 'new' ? undefined : ruleForm}
        watchlists={watchlistList}
        watchlistsError={Boolean(watchlists.error)}
        onDone={message => { setRuleForm(null); setBanner(message); rules.reload(); summary.reload() }}
      />}
    </Dialog>
    <Dialog open={assign !== null} onOpenChange={open => { if (!open) setAssign(null) }}>
      {assign && <AssignForm item={assign} users={assignableUsers} onDone={() => {
        setAssign(null)
        setBanner('Đã cập nhật phân công cảnh báo.')
        result.reload()
      }} />}
    </Dialog>
    <Dialog open={detail !== null} onOpenChange={open => { if (!open) setDetail(null) }}>
      {detail && <AlertDetail item={detail} />}
    </Dialog>
  </>
}

function RuleForm({ item, watchlists, watchlistsError, onDone }: {
  item?: Schema<'RuleResponse'>
  watchlists: Schema<'WatchlistSummary'>[]
  watchlistsError: boolean
  onDone: (message: string) => void
}) {
  const { api, session } = useSession()
  const config = extractRuleConfig(item?.config)
  const [type, setType] = useState<Schema<'RuleType'>>(parseRuleType(item?.rule_type, 'score_threshold'))
  const [name, setName] = useState(item?.name ?? '')
  const [threshold, setThreshold] = useState(formatNumber(config.threshold ?? 0.2))
  const [severity, setSeverity] = useState<Schema<'Severity'>>(config.severity)
  const [direction, setDirection] = useState<'absolute' | 'increase'>(config.direction)
  const [transitions, setTransitions] = useState<RiskTransition[]>(config.transitions)
  const [scope, setScope] = useState(item && item.scope !== 'all' ? String(item.scope.watchlist_id) : '')
  const [errors, setErrors] = useState<{ name?: string; threshold?: string; scope?: string; transitions?: string }>({})
  const nameRef = useRef<HTMLInputElement>(null)
  const thresholdRef = useRef<HTMLInputElement>(null)
  const scopeWrapRef = useRef<HTMLLabelElement>(null)
  const task = useTask()
  const owned = watchlists.filter(list => list.owner_id === session?.user.id)

  function toggleTransition(value: RiskTransition) {
    setTransitions(prev => prev.includes(value) ? prev.filter(item => item !== value) : [...prev, value])
    if (errors.transitions) setErrors(prev => ({ ...prev, transitions: undefined }))
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    const nextErrors: { name?: string; threshold?: string; scope?: string; transitions?: string } = {}
    const trimmedName = name.trim()
    if (!trimmedName) {
      nextErrors.name = 'Nhập tên quy tắc cảnh báo.'
    }
    const needsThreshold = type === 'score_threshold' || type === 'score_change'
    const parsedThreshold = needsThreshold ? parseStrictViNumber(threshold) : null
    if (needsThreshold && (parsedThreshold === null || !Number.isFinite(parsedThreshold) || parsedThreshold < 0 || parsedThreshold > 1)) {
      nextErrors.threshold = 'Nhập ngưỡng hợp lệ trong khoảng 0 đến 1 (ví dụ 0,2).'
    }
    if (type === 'risk_level_change' && transitions.length === 0) {
      nextErrors.transitions = 'Chọn ít nhất một kiểu chuyển bậc rủi ro.'
    }
    if (type === 'missing_data' && !scope) {
      nextErrors.scope = 'Quy tắc thiếu điểm cần chọn một danh sách theo dõi.'
    }

    if (nextErrors.name || nextErrors.threshold || nextErrors.scope || nextErrors.transitions) {
      setErrors(nextErrors)
      if (nextErrors.name) nameRef.current?.focus()
      else if (nextErrors.threshold) thresholdRef.current?.focus()
      else if (nextErrors.scope) scopeWrapRef.current?.querySelector('select')?.focus()
      return
    }

    setErrors({})
    const body = {
      name: trimmedName,
      scope: scope ? { watchlist_id: Number(scope) } : 'all',
      config: {
        severity,
        ...(needsThreshold && parsedThreshold !== null ? { threshold: parsedThreshold } : {}),
        ...(type === 'score_change' ? { direction } : {}),
        ...(type === 'risk_level_change' ? { transitions } : {}),
      },
    }
    void task.run(async () => {
      await api(base + '/rules' + (item ? '/' + item.id : ''), { method: item ? 'PATCH' : 'POST', body: item ? body : { ...body, rule_type: type } })
      onDone(item ? `Đã cập nhật quy tắc “${trimmedName}”.` : `Đã tạo quy tắc “${trimmedName}”.`)
    })
  }

  return <DialogContent className="workspace-dialog">
    <DialogHeader><DialogTitle>{item ? 'Sửa quy tắc cảnh báo' : 'Tạo quy tắc cảnh báo'}</DialogTitle><DialogDescription>Điều kiện cảnh báo được kiểm tra sau mỗi đợt chấm điểm doanh nghiệp.</DialogDescription></DialogHeader>
    <form className="form-stack" noValidate onSubmit={submit}>
      <label>
        Tên quy tắc
        <Input
          ref={nameRef}
          value={name}
          maxLength={255}
          aria-invalid={Boolean(errors.name)}
          onChange={event => {
            setName(event.target.value)
            if (errors.name) setErrors(prev => ({ ...prev, name: undefined }))
          }}
        />
        {errors.name && <span className="ops-field-error" role="alert">{errors.name}</span>}
      </label>
      <label>Điều kiện<SelectField label="Điều kiện cảnh báo" value={type} disabled={!!item} onChange={event => {
        setType(parseRuleType(event.target.value, 'score_threshold'))
        setErrors(prev => ({ ...prev, scope: undefined, threshold: undefined, transitions: undefined }))
      }}>
        {Object.entries(types).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
      </SelectField></label>
      {(type === 'score_threshold' || type === 'score_change') && <label>
        {type === 'score_change' ? 'Ngưỡng biến động (0–1, chỉ cảnh báo khi vượt ngưỡng)' : 'Ngưỡng điểm (0–1, chỉ cảnh báo khi vượt ngưỡng)'}
        <Input
          ref={thresholdRef}
          type="text"
          inputMode="decimal"
          placeholder="0,2"
          value={threshold}
          aria-invalid={Boolean(errors.threshold)}
          onChange={event => {
            setThreshold(event.target.value)
            if (errors.threshold) setErrors(prev => ({ ...prev, threshold: undefined }))
          }}
        />
        {errors.threshold && <span className="ops-field-error" role="alert">{errors.threshold}</span>}
      </label>}
      {type === 'score_change' && <label>Chiều thay đổi<SelectField label="Chiều thay đổi" value={direction} onChange={event => setDirection(event.target.value === 'increase' ? 'increase' : 'absolute')}>
        <option value="absolute">Cả hai chiều</option><option value="increase">Chỉ khi tăng</option>
      </SelectField></label>}
      {type === 'risk_level_change' && <fieldset className="form-stack">
        <legend>Kiểu chuyển bậc kích hoạt</legend>
        {ALL_RISK_TRANSITIONS.map(opt => (
          <label key={opt.value} className="checkbox-label">
            <input
              type="checkbox"
              checked={transitions.includes(opt.value)}
              onChange={() => toggleTransition(opt.value)}
            />
            {opt.label}
          </label>
        ))}
        {errors.transitions && <span className="ops-field-error" role="alert">{errors.transitions}</span>}
      </fieldset>}
      <label>Mức độ<SelectField label="Mức độ" value={severity} onChange={event => setSeverity(event.target.value as Schema<'Severity'>)}>
        {severities.map(value => <option value={value} key={value}>{metricLabel(value)}</option>)}
      </SelectField></label>
      <label ref={scopeWrapRef}>
        Phạm vi
        <SelectField
          label="Phạm vi áp dụng"
          value={scope}
          aria-invalid={Boolean(errors.scope)}
          onChange={event => {
            setScope(event.target.value)
            if (errors.scope) setErrors(prev => ({ ...prev, scope: undefined }))
          }}
        >
          <option value="">{type === 'missing_data' ? 'Chọn danh sách theo dõi' : 'Toàn thị trường'}</option>
          {scope && !owned.some(list => String(list.id) === scope) && (
            <option value={scope}>
              {item?.watchlist_deleted
                ? `${item.watchlist_name ?? 'Danh sách #' + scope} (Đã xóa)`
                : (item?.watchlist_name ?? 'Danh sách #' + scope)}
            </option>
          )}
          {owned.map(list => <option key={list.id} value={list.id}>{list.name}</option>)}
        </SelectField>
        {errors.scope && <span className="ops-field-error" role="alert">{errors.scope}</span>}
      </label>
      {item?.watchlist_deleted && (
        <Feedback error="" success="Danh sách gốc của quy tắc này đã bị xóa; hãy chọn phạm vi mới nếu muốn bật lại." />
      )}
      {watchlistsError && <Feedback error="Không tải được danh sách theo dõi. Hãy tải lại trang để thử lại." success="" />}
      <Feedback {...task} /><Button className="desk-button" type="submit" disabled={task.busy}>{item ? 'Lưu thay đổi' : 'Tạo quy tắc'}</Button>
    </form>
  </DialogContent>
}

function AssignForm({ item, users, onDone }: {
  item: Schema<'AlertResponse'>; users: Schema<'AssignableUser'>[]; onDone: () => void
}) {
  const { api, session } = useSession()
  const [assignee, setAssignee] = useState(item.assigned_to?.toString() ?? '')
  const task = useTask()
  function submit(event: FormEvent) {
    event.preventDefault()
    void task.run(async () => {
      await api(base + '/' + item.id + '/assign', { method: 'PATCH', body: { assigned_to: assignee ? Number(assignee) : null } })
      onDone()
    })
  }
  return <DialogContent className="workspace-dialog">
    <DialogHeader><DialogTitle>Giao cảnh báo {item.ticker}</DialogTitle><DialogDescription>Chọn người phụ trách, hoặc chọn Chưa giao để bỏ phân công.</DialogDescription></DialogHeader>
    <form className="form-stack" noValidate onSubmit={submit}>
      <label>Người phụ trách<SelectField label="Người phụ trách" value={assignee} onChange={event => setAssignee(event.target.value)}>
        <option value="">Chưa giao</option>
        {assignee && !users.some(u => String(u.id) === assignee) && (
          <option value={assignee}>
            {Number(assignee) === session?.user.id ? 'Bạn' : `Thành viên #${assignee} (không còn hoạt động)`}
          </option>
        )}
        {users.map(user => (
          <option key={user.id} value={user.id}>
            {user.full_name}{user.id === session?.user.id ? ' (Bạn)' : ''} ({metricLabel(user.role)})
          </option>
        ))}
      </SelectField></label>
      <Feedback {...task} /><Button className="desk-button" type="submit" disabled={task.busy}>Lưu phân công</Button>
    </form>
  </DialogContent>
}

function AlertDetail({ item }: { item: Schema<'AlertResponse'> }) {
  const payload = item.payload && typeof item.payload === 'object' && !Array.isArray(item.payload)
    ? item.payload as Record<string, unknown> : {}
  const ruleType = typeof payload.rule_type === 'string' ? payload.rule_type : ''
  const fiscalYear = typeof payload.fiscal_year === 'number' && Number.isFinite(payload.fiscal_year) ? payload.fiscal_year : undefined
  const currentScore = typeof payload.score === 'number' && Number.isFinite(payload.score) ? payload.score : null
  const ruleThreshold = typeof payload.threshold === 'number' && Number.isFinite(payload.threshold) ? payload.threshold : null
  const prevScore = typeof payload.previous_score === 'number' && Number.isFinite(payload.previous_score) ? payload.previous_score : null
  const scoreDelta = typeof payload.score_delta === 'number' && Number.isFinite(payload.score_delta) ? payload.score_delta : null
  const prevLevel = typeof payload.previous_risk_level === 'string' ? payload.previous_risk_level : null
  const nextLevel = typeof payload.risk_level === 'string' ? payload.risk_level : null
  const isScoreThreshold = ruleType === 'score_threshold'
  const isScoreChange = ruleType === 'score_change'

  const metrics = [
    ['Năm tài chính', fiscalYear !== undefined ? String(fiscalYear) : undefined],
    ['Điểm hiện tại', currentScore !== null ? score(currentScore) : payload.score === null ? 'Chưa có điểm' : undefined],
    ['Điểm năm trước', prevScore !== null ? score(prevScore) : undefined],
    ['Thay đổi điểm', scoreDelta !== null ? deltaScore(scoreDelta) : undefined],
    [
      isScoreChange ? 'Ngưỡng biến động' : 'Ngưỡng quy tắc',
      ruleThreshold !== null ? (isScoreChange ? '±' : '') + score(ruleThreshold) : undefined,
    ],
    [
      'Chuyển bậc rủi ro',
      prevLevel && nextLevel
        ? `${riskLabels[prevLevel as RiskLevel] ?? prevLevel} → ${riskLabels[nextLevel as RiskLevel] ?? nextLevel}`
        : undefined,
    ],
    ['Phiên bản mô hình', typeof payload.model_version === 'string' ? payload.model_version : undefined],
  ].filter(([, value]) => value !== undefined)

  const companyHref = '#/companies/' + encodeURIComponent(item.ticker) + query({ year: fiscalYear })

  return <DialogContent className="workspace-dialog">
    <DialogHeader><DialogTitle>{item.rule_name}</DialogTitle><DialogDescription>{item.ticker} · {date(item.triggered_at)}</DialogDescription></DialogHeader>
    {isScoreThreshold && currentScore !== null && ruleThreshold !== null && <div className="ops-alert-gauge-box">
      <ScoreGaugeTrack
        score={currentScore}
        threshold={ruleThreshold}
        label="Điểm tại thời điểm cảnh báo"
        subtitle={fiscalYear !== undefined ? 'Năm ' + fiscalYear : undefined}
      />
    </div>}
    {isScoreChange && ruleThreshold !== null && <p className="field-hint">
      Quy tắc biến động điểm đối chiếu mức thay đổi giữa hai kỳ (±{score(ruleThreshold)}), không phải ngưỡng phân bậc rủi ro.
    </p>}
    {metrics.length ? <dl className="alert-evidence">{metrics.map(([label, value]) => <div key={label}><dt>{label}</dt><dd className="mono">{value}</dd></div>)}</dl>
      : <State title="Chưa có chi tiết cho cảnh báo này." />}
    <a className="text-link" href={companyHref}>
      Mở hồ sơ {item.ticker}{fiscalYear !== undefined ? ` (Năm ${fiscalYear})` : ''} <ArrowSquareOut size={15} />
    </a>
  </DialogContent>
}
