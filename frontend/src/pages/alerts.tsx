import { Check, EnvelopeOpen, ListMagnifyingGlass, Plus, Trash, UserPlus } from '@phosphor-icons/react'
import { useState, type FormEvent } from 'react'
import { CompanyLink, DataTable, ActionButton, Feedback, LoadState, PageHeading, Panel, Pagination, Segmented, SelectField, State } from '@/components/common'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { query, type Schema } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { date, metricLabel, points, score } from '@/lib/format'
import { useSession } from '@/lib/session'

const base = '/api/v1/alerts'
const views = [{ value: 'all', label: 'Tất cả' }, { value: 'unread', label: 'Chưa đọc' }, { value: 'unresolved', label: 'Chưa xử lý' }] as const
const types: Record<Schema<'RuleType'>, string> = {
  score_threshold: 'Điểm vượt ngưỡng',
  score_change: 'Điểm thay đổi',
  risk_level_change: 'Rủi ro chuyển từ thấp lên cao',
  missing_data: 'Thiếu điểm trong danh sách',
}
const severities: Schema<'Severity'>[] = ['info', 'warning', 'critical']
const size = 20

export default function Alerts() {
  return <div className="page"><Inbox /></div>
}

function Inbox() {
  const { api, session } = useSession()
  const canWrite = session?.user.role !== 'viewer'
  const [view, setView] = useState<'all' | 'unread' | 'unresolved'>('all')
  const [severity, setSeverity] = useState('')
  const [page, setPage] = useState(1)
  const [ruleForm, setRuleForm] = useState<Schema<'RuleResponse'> | 'new' | null>(null)
  const [assign, setAssign] = useState<Schema<'AlertResponse'> | null>(null)
  const [detail, setDetail] = useState<Schema<'AlertResponse'> | null>(null)
  const task = useTask()
  const result = useLoad(view + '/' + severity + '/' + page, signal => api<Schema<'InboxPage'>>(base + query({
    is_read: view === 'unread' ? false : undefined, unresolved: view === 'unresolved' ? true : undefined, severity, page, page_size: size,
  }), { signal }))
  const rules = useLoad('my-rules', signal => api<Schema<'RuleResponse'>[]>(base + '/rules', { signal }))

  function changeAlert(row: Schema<'AlertResponse'>, action: 'read' | 'ack') {
    void task.run(async () => {
      await api(base + '/' + row.id + '/' + action, { method: 'PATCH' })
      if (page > 1 && result.data?.items.length === 1 && view !== 'all') setPage(page - 1)
      else result.reload()
    }, action === 'read' ? 'Đã đánh dấu là đã đọc.' : 'Đã xác nhận xử lý.')
  }

  return <>
    <PageHeading title="Cảnh báo" description="Xem cảnh báo phát sinh từ các lượt chấm điểm và xác nhận xử lý."
      actions={canWrite && <ActionButton primary onAction={() => setRuleForm('new')}><Plus size={16} /> Tạo quy tắc</ActionButton>} />
    <Feedback {...task} />
    <Panel title="Hộp thư cảnh báo" className="table-panel" action={<Segmented label="Trạng thái cảnh báo" value={view} options={views} onChange={next => { setView(next); setPage(1) }} />}>
      <div className="panel-toolbar">
        <SelectField label="Mức độ cảnh báo" value={severity} onChange={event => { setSeverity(event.target.value); setPage(1) }}>
          <option value="">Mọi mức độ</option>{severities.map(value => <option value={value} key={value}>{metricLabel(value)}</option>)}
        </SelectField>
      </div>
      {result.loading || result.error ? <LoadState {...result} /> : <>
        <DataTable items={result.data?.items ?? []} rowKey={row => row.id} caption="Cảnh báo" empty="Chưa có cảnh báo khớp bộ lọc." columns={[
          { label: 'Doanh nghiệp', cell: row => <CompanyLink ticker={row.ticker} name={row.company_name} /> },
          { label: 'Quy tắc', cell: row => <strong>{row.rule_name}</strong> },
          { label: 'Mức độ', cell: row => <Badge variant="outline" className={'risk-badge ' + (row.severity === 'critical' ? 'high' : row.severity === 'warning' ? 'medium' : 'unknown')}><i aria-hidden />{metricLabel(row.severity)}</Badge> },
          { label: 'Thời điểm', cell: row => date(row.triggered_at) },
          { label: 'Trạng thái', cell: row => row.acknowledged_at ? 'Đã xử lý' : row.is_read ? 'Đã đọc' : 'Chưa đọc' },
          { label: 'Phụ trách', cell: row => row.assigned_to ? '#' + row.assigned_to : '—' },
          { label: 'Thao tác', cell: row => <div className="inline-actions">
            <Button className="icon-button" variant="ghost" size="icon" aria-label={'Xem chi tiết cảnh báo ' + row.id} onClick={() => setDetail(row)}><ListMagnifyingGlass size={17} /></Button>
            {!row.is_read && <Button className="icon-button" variant="ghost" size="icon" aria-label={'Đánh dấu đọc cảnh báo ' + row.id} disabled={task.busy} onClick={() => changeAlert(row, 'read')}><EnvelopeOpen size={17} /></Button>}
            {!row.acknowledged_at && <Button className="icon-button" variant="ghost" size="icon" aria-label={'Xác nhận xử lý cảnh báo ' + row.id} disabled={task.busy} onClick={() => changeAlert(row, 'ack')}><Check size={17} /></Button>}
            {canWrite && rules.data?.some(rule => rule.id === row.rule_id) && <Button className="icon-button" variant="ghost" size="icon" aria-label={'Giao cảnh báo ' + row.id} onClick={() => setAssign(row)}><UserPlus size={17} /></Button>}
          </div> },
        ]} />
        {result.data && <Pagination page={page} pageSize={size} total={result.data.total} onPage={setPage} />}
      </>}
    </Panel>
    <Panel title="Quy tắc cảnh báo" className="table-panel">
      {rules.loading || rules.error ? <LoadState {...rules} /> : <DataTable items={rules.data ?? []} rowKey={row => row.id} caption="Quy tắc cảnh báo" empty="Chưa có quy tắc cảnh báo." columns={[
        { label: 'Tên quy tắc', cell: row => <strong>{row.name}</strong> },
        { label: 'Điều kiện', cell: row => types[row.rule_type as Schema<'RuleType'>] ?? row.rule_type },
        { label: 'Phạm vi', cell: row => row.scope === 'all' ? 'Toàn thị trường' : 'Danh sách #' + row.scope.watchlist_id },
        { label: 'Trạng thái', cell: row => row.is_active ? 'Đang áp dụng' : 'Đã tắt' },
        ...(canWrite ? [{ label: 'Thao tác', cell: (row: Schema<'RuleResponse'>) => <div className="inline-actions">
          <Button className="desk-button" variant="outline" onClick={() => setRuleForm(row)}>Sửa</Button>
          <Button className="desk-button" variant="ghost" disabled={task.busy} onClick={() => void task.run(async () => {
            await api(base + '/rules/' + row.id, { method: 'PATCH', body: { is_active: !row.is_active } }); rules.reload()
          })}>{row.is_active ? 'Tắt' : 'Bật'}</Button>
          <Button className="icon-button" variant="ghost" size="icon" aria-label={'Xóa ' + row.name} disabled={task.busy} onClick={() => {
            if (!window.confirm('Xóa quy tắc “' + row.name + '”?')) return
            void task.run(async () => { await api(base + '/rules/' + row.id, { method: 'DELETE' }); rules.reload() }, 'Đã xóa quy tắc.')
          }}><Trash size={16} /></Button>
        </div> }] : []),
      ]} />}
    </Panel>
    <Dialog open={ruleForm !== null} onOpenChange={open => { if (!open) setRuleForm(null) }}>
      {ruleForm && <RuleForm item={ruleForm === 'new' ? undefined : ruleForm} onDone={() => { setRuleForm(null); rules.reload() }} />}
    </Dialog>
    <Dialog open={assign !== null} onOpenChange={open => { if (!open) setAssign(null) }}>
      {assign && <AssignForm item={assign} onDone={() => { setAssign(null); result.reload() }} />}
    </Dialog>
    <Dialog open={detail !== null} onOpenChange={open => { if (!open) setDetail(null) }}>
      {detail && <AlertDetail item={detail} />}
    </Dialog>
  </>
}

function RuleForm({ item, onDone }: { item?: Schema<'RuleResponse'>; onDone: () => void }) {
  const { api, session } = useSession()
  const config = (item?.config ?? {}) as { threshold?: number; severity?: Schema<'Severity'>; direction?: string }
  const [type, setType] = useState<Schema<'RuleType'>>((item?.rule_type as Schema<'RuleType'>) ?? 'score_threshold')
  const [name, setName] = useState(item?.name ?? '')
  const [threshold, setThreshold] = useState(String(config.threshold ?? 0.2))
  const [severity, setSeverity] = useState(config.severity ?? 'warning')
  const [direction, setDirection] = useState(config.direction ?? 'absolute')
  const [scope, setScope] = useState(item && item.scope !== 'all' ? String(item.scope.watchlist_id) : '')
  const task = useTask()
  const lists = useLoad('rule-watchlists', signal => api<Schema<'WatchlistSummary'>[]>('/api/v1/watchlists', { signal }))
  const owned = (lists.data ?? []).filter(list => list.owner_id === session?.user.id)

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!name.trim() || (type === 'missing_data' && !scope)) return
    const body = {
      name: name.trim(),
      scope: scope ? { watchlist_id: Number(scope) } : 'all',
      config: {
        severity,
        ...(type === 'score_threshold' || type === 'score_change' ? { threshold: Number(threshold) } : {}),
        ...(type === 'score_change' ? { direction } : {}),
      },
    }
    void task.run(async () => {
      await api(base + '/rules' + (item ? '/' + item.id : ''), { method: item ? 'PATCH' : 'POST', body: item ? body : { ...body, rule_type: type } })
      onDone()
    })
  }

  return <DialogContent className="workspace-dialog">
    <DialogHeader><DialogTitle>{item ? 'Sửa quy tắc cảnh báo' : 'Tạo quy tắc cảnh báo'}</DialogTitle><DialogDescription>Quy tắc được đánh giá sau lượt chấm điểm theo lô.</DialogDescription></DialogHeader>
    <form className="form-stack" onSubmit={submit}>
      <label>Tên quy tắc<Input value={name} maxLength={255} required onChange={event => setName(event.target.value)} /></label>
      <label>Điều kiện<SelectField label="Điều kiện cảnh báo" value={type} disabled={!!item} onChange={event => setType(event.target.value as Schema<'RuleType'>)}>
        {Object.entries(types).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
      </SelectField></label>
      {(type === 'score_threshold' || type === 'score_change') && <label>Ngưỡng (0–1)<Input type="number" min={0} max={1} step="any" required value={threshold} onChange={event => setThreshold(event.target.value)} /></label>}
      {type === 'score_change' && <label>Chiều thay đổi<SelectField label="Chiều thay đổi" value={direction} onChange={event => setDirection(event.target.value)}>
        <option value="absolute">Cả hai chiều</option><option value="increase">Chỉ khi tăng</option>
      </SelectField></label>}
      <label>Mức độ<SelectField label="Mức độ" value={severity} onChange={event => setSeverity(event.target.value as Schema<'Severity'>)}>
        {severities.map(value => <option value={value} key={value}>{metricLabel(value)}</option>)}
      </SelectField></label>
      <label>Phạm vi<SelectField label="Phạm vi áp dụng" value={scope} onChange={event => setScope(event.target.value)} required={type === 'missing_data'}>
        <option value="">{type === 'missing_data' ? 'Chọn danh sách theo dõi' : 'Toàn thị trường'}</option>
        {scope && !owned.some(list => String(list.id) === scope) && <option value={scope}>Danh sách #{scope}</option>}
        {owned.map(list => <option key={list.id} value={list.id}>{list.name}</option>)}
      </SelectField></label>
      {Boolean(lists.error) && <Feedback error="Không tải được danh sách theo dõi." success="" />}
      <Feedback {...task} /><Button className="desk-button" type="submit" disabled={task.busy || !name.trim() || (type === 'missing_data' && !scope)}>{item ? 'Lưu thay đổi' : 'Tạo quy tắc'}</Button>
    </form>
  </DialogContent>
}

function AssignForm({ item, onDone }: { item: Schema<'AlertResponse'>; onDone: () => void }) {
  const { api } = useSession()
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
    <DialogHeader><DialogTitle>Giao cảnh báo {item.ticker}</DialogTitle><DialogDescription>Nhập ID tài khoản. Để trống để bỏ giao.</DialogDescription></DialogHeader>
    <form className="form-stack" onSubmit={submit}>
      <label>ID người phụ trách<Input type="number" min={1} max={2147483647} step={1} value={assignee} onChange={event => setAssignee(event.target.value)} /></label>
      <Feedback {...task} /><Button className="desk-button" type="submit" disabled={task.busy}>Lưu phân công</Button>
    </form>
  </DialogContent>
}

function AlertDetail({ item }: { item: Schema<'AlertResponse'> }) {
  const payload = item.payload && typeof item.payload === 'object' && !Array.isArray(item.payload)
    ? item.payload as Record<string, unknown> : {}
  const metrics = [
    ['Năm tài chính', typeof payload.fiscal_year === 'number' ? String(payload.fiscal_year) : undefined],
    ['Điểm hiện tại', typeof payload.score === 'number' ? score(payload.score) : payload.score === null ? 'Chưa có điểm' : undefined],
    ['Điểm năm trước', typeof payload.previous_score === 'number' ? score(payload.previous_score) : undefined],
    ['Thay đổi điểm', typeof payload.score_delta === 'number' ? points(payload.score_delta * 100) : undefined],
    ['Ngưỡng quy tắc', typeof payload.threshold === 'number' ? score(payload.threshold) : undefined],
  ].filter(([, value]) => value !== undefined)
  return <DialogContent className="workspace-dialog">
    <DialogHeader><DialogTitle>{item.rule_name}</DialogTitle><DialogDescription>{item.ticker} · {date(item.triggered_at)}</DialogDescription></DialogHeader>
    {metrics.length ? <dl className="alert-evidence">{metrics.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
      : <State title="Chưa có chi tiết cho cảnh báo này." />}
  </DialogContent>
}
