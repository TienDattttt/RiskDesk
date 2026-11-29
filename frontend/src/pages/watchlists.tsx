import { DownloadSimple, NotePencil, Plus, Trash } from '@phosphor-icons/react'
import { useState, type FormEvent } from 'react'
import { CompanyLink, DataTable, Delta, ActionButton, Feedback, LoadState, PageHeading, Panel, RiskBadge, SelectField } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { query, type Schema } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { date, metricLabel, score } from '@/lib/format'
import { useSession } from '@/lib/session'

const base = '/api/v1/watchlists'
const statuses: Schema<'ItemStatus'>[] = ['new', 'under_review', 'monitoring', 'resolved']
type WatchlistRow = Omit<Schema<'WatchlistItemDetail'>, 'latest_score'> & {
  latest_score: Pick<Schema<'CompanyProfile'>, 'score' | 'risk_level'> | null
  loadingScore?: boolean
  scoreUnavailable?: boolean
}
type WatchlistView = Omit<Schema<'WatchlistDetail'>, 'items'> & { items: WatchlistRow[] }

function ScoreChange({ row }: { row: Pick<WatchlistRow, 'score_delta' | 'score_changed' | 'latest_score'> }) {
  if (row.score_changed && row.score_delta == null) return <span>{row.latest_score ? 'Có điểm mới' : 'Không còn điểm'}</span>
  return <Delta value={row.score_delta == null ? null : row.score_delta * 100} favorable={(row.score_delta ?? 0) < 0} />
}

export default function Watchlists({ id }: { id?: number }) {
  return id === undefined ? <WatchlistIndex /> : <WatchlistDetail id={id} />
}

function WatchlistIndex() {
  const { session, api } = useSession()
  const [showCreate, setShowCreate] = useState(false)
  const result = useLoad('lists', signal => api<Schema<'WatchlistSummary'>[]>(base, { signal }))

  return <div className="page">
    <PageHeading title="Danh sách theo dõi" description="Quản lý nhóm doanh nghiệp đang xem xét và theo dõi thay đổi điểm rủi ro."
      actions={session?.user.role !== 'viewer' && <ActionButton primary onAction={() => setShowCreate(true)}><Plus size={16} /> Tạo danh sách</ActionButton>} />
    <Panel title="Các danh sách đang hoạt động" className="table-panel">
      {result.loading || result.error ? <LoadState {...result} /> : <DataTable items={result.data ?? []} rowKey={row => row.id} caption="Danh sách theo dõi" empty="Chưa có danh sách theo dõi." columns={[
        { label: 'Danh sách', cell: row => <a className="text-link" href={'#/watchlists/' + row.id}>{row.name}</a> },
        { label: 'Mô tả', cell: row => row.description ?? '—' },
        { label: 'Chủ sở hữu', cell: row => row.owner_id === session?.user.id ? 'Bạn' : '#' + row.owner_id },
        { label: 'Ngày tạo', cell: row => date(row.created_at) },
      ]} />}
    </Panel>
    <Dialog open={showCreate} onOpenChange={setShowCreate}>{showCreate && <ListForm onDone={created => {
      setShowCreate(false)
      location.hash = '/watchlists/' + created.id
    }} />}</Dialog>
  </div>
}

function WatchlistDetail({ id }: { id: number }) {
  const { session, api, downloadReport } = useSession()
  const [editList, setEditList] = useState(false)
  const [editItem, setEditItem] = useState<Schema<'WatchlistItemResponse'> | 'new' | null>(null)
  const [since, setSince] = useState('')
  const [activeSince, setActiveSince] = useState('')
  const task = useTask()
  const path = base + '/' + id
  const result = useLoad<WatchlistView>(path, signal => api<Schema<'WatchlistDetail'>>(path, { signal }))
  const changes = useLoad(path + '/' + activeSince, signal => activeSince
    ? api<Schema<'WatchlistChanges'>>(path + '/changes' + query({ since: activeSince }), { signal })
    : Promise.resolve(null))
  const list = result.data
  const owned = session?.user.role !== 'viewer' && list?.owner_id === session?.user.id

  function saveItem(saved: Schema<'WatchlistItemResponse'>) {
    const added = editItem === 'new'
    // The detail GET records a visit. Update rows locally to preserve the comparison from this visit.
    result.update(current => ({
      ...current,
      items: added ? [...current.items, {
        ...saved, latest_score: null, previous_score: null, score_delta: null,
        score_changed: false, risk_level_changed: false, new_alerts: [], loadingScore: true,
      }].sort((a, b) => a.ticker.localeCompare(b.ticker)) : current.items.map(row => row.id === saved.id ? { ...row, ...saved } : row),
    }))
    if (added) {
      const updateScore = (profile: Schema<'CompanyProfile'> | null) => result.update(current => ({
        ...current, items: current.items.map(row => row.id === saved.id ? { ...row, latest_score: profile, loadingScore: false, scoreUnavailable: !profile } : row),
      }))
      void api<Schema<'CompanyProfile'>>('/api/v1/companies/' + encodeURIComponent(saved.ticker)).then(updateScore, () => updateScore(null))
    }
    setEditItem(null)
    if (activeSince) changes.reload()
  }

  return <div className="page">
    <a className="back-link" href="#/watchlists">← Danh sách theo dõi</a>
    <PageHeading title={list?.name ?? 'Chi tiết danh sách'} description={list?.description ?? undefined} actions={list && <>
      {owned && <><ActionButton onAction={() => setEditList(true)}><NotePencil size={16} /> Sửa danh sách</ActionButton>
        <ActionButton primary onAction={() => setEditItem('new')}><Plus size={16} /> Thêm doanh nghiệp</ActionButton></>}
      <ActionButton disabled={task.busy} onAction={() => void task.run(async () => {
        const report = await api<Schema<'ReportCreated'>>('/api/v1/reports/watchlist/' + id, { method: 'POST' })
        await downloadReport(report.report_id)
      }, 'Đã tải báo cáo Excel.')}><DownloadSimple size={16} /> Xuất Excel</ActionButton>
    </>} />
    <Feedback {...task} />
    <Panel title="Doanh nghiệp đang theo dõi" className="table-panel"
      description={list?.previous_viewed_at ? 'So sánh từ lần mở trước · ' + date(list.previous_viewed_at) : undefined}>
      {result.loading || result.error ? <LoadState {...result} /> : <DataTable items={list?.items ?? []} rowKey={row => row.id} caption="Các doanh nghiệp trong danh sách" empty="Danh sách chưa có doanh nghiệp." columns={[
        { label: 'Doanh nghiệp', cell: row => <CompanyLink ticker={row.ticker} name={row.company_name} /> },
        { label: 'Điểm gần nhất', className: 'numeric', cell: row => row.loadingScore ? 'Đang tải…' : score(row.latest_score?.score) },
        { label: 'Biến động', className: 'numeric', cell: row => <ScoreChange row={row} /> },
        { label: 'Mức rủi ro', cell: row => row.scoreUnavailable ? 'Chưa tải được điểm' : row.loadingScore ? '—' : <span className="inline-actions">
          {row.risk_level_changed && <><RiskBadge level={row.previous_score?.risk_level} /><span aria-label="chuyển sang">→</span></>}
          <RiskBadge level={row.latest_score?.risk_level} />
        </span> },
        { label: 'Trạng thái', cell: row => metricLabel(row.status) },
        { label: 'Ghi chú', cell: row => <span className="wrap-cell">{row.note ?? '—'}</span> },
        { label: 'Phụ trách', cell: row => row.assigned_to == null ? '—' : '#' + row.assigned_to },
        { label: 'Cảnh báo mới', cell: row => row.new_alerts.length ? <a className="text-link" href="#/alerts">{row.new_alerts.length} cảnh báo</a> : '—' },
        ...(owned ? [{ label: 'Thao tác', cell: (row: WatchlistRow) => <div className="inline-actions">
          <Button className="icon-button" variant="ghost" size="icon" aria-label={'Sửa ' + row.ticker} onClick={() => setEditItem(row)}><NotePencil size={16} /></Button>
          <Button className="icon-button" variant="ghost" size="icon" aria-label={'Xóa ' + row.ticker} disabled={task.busy} onClick={() => {
            if (!window.confirm('Bỏ ' + row.ticker + ' khỏi danh sách?')) return
            void task.run(async () => {
              await api(path + '/items/' + row.company_id, { method: 'DELETE' })
              result.update(current => ({ ...current, items: current.items.filter(item => item.id !== row.id) }))
              if (activeSince) changes.reload()
            }, 'Đã bỏ doanh nghiệp khỏi danh sách.')
          }}><Trash size={16} /></Button>
        </div> }] : []),
      ]} />}
    </Panel>
    {list && <Panel title="Thay đổi từ một ngày" className="change-panel">
      <form className="inline-actions wrap" onSubmit={event => { event.preventDefault(); if (since === activeSince) changes.reload(); else setActiveSince(since) }}>
        <Input className="inline-input" type="date" aria-label="Ngày bắt đầu so sánh" value={since} onChange={event => setSince(event.target.value)} required />
        <Button className="desk-button" type="submit" variant="outline">Xem thay đổi</Button>
      </form>
      {activeSince && (changes.loading || changes.error ? <LoadState {...changes} /> : <DataTable items={changes.data?.items ?? []} rowKey={row => row.company_id} caption="Các thay đổi" empty="Không ghi nhận thay đổi." columns={[
        { label: 'Doanh nghiệp', cell: row => <CompanyLink ticker={row.ticker} name={row.company_name} /> },
        { label: 'Điểm trước', className: 'numeric', cell: row => score(row.previous_score?.score) },
        { label: 'Điểm mới nhất', className: 'numeric', cell: row => score(row.latest_score?.score) },
        { label: 'Thay đổi', className: 'numeric', cell: row => <ScoreChange row={row} /> },
        { label: 'Mức rủi ro', cell: row => <span className="inline-actions">
          {row.risk_level_changed && <><RiskBadge level={row.previous_score?.risk_level} /><span aria-label="chuyển sang">→</span></>}
          <RiskBadge level={row.latest_score?.risk_level} />
        </span> },
      ]} />)}
      {owned && <Button className="desk-button remove-button" variant="outline" disabled={task.busy} onClick={() => {
        if (!window.confirm('Xóa danh sách “' + list.name + '”?')) return
        void task.run(async () => { await api(path, { method: 'DELETE' }); location.hash = '/watchlists' })
      }}><Trash size={16} /> Xóa danh sách</Button>}
    </Panel>}
    <Dialog open={editList} onOpenChange={setEditList}>{editList && list && <ListForm item={list} onDone={saved => {
      result.update(current => ({ ...current, ...saved }))
      setEditList(false)
    }} />}</Dialog>
    <Dialog open={editItem !== null} onOpenChange={open => { if (!open) setEditItem(null) }}>
      {editItem && <ItemForm id={id} item={editItem === 'new' ? undefined : editItem} onDone={saveItem} />}
    </Dialog>
  </div>
}

function ListForm({ item, onDone }: { item?: Schema<'WatchlistSummary'>; onDone: (saved: Schema<'WatchlistSummary'>) => void }) {
  const { api } = useSession()
  const [name, setName] = useState(item?.name ?? '')
  const [description, setDescription] = useState(item?.description ?? '')
  const task = useTask()

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!name.trim()) return
    void task.run(async () => {
      const saved = await api<Schema<'WatchlistSummary'>>(item ? base + '/' + item.id : base, { method: item ? 'PATCH' : 'POST', body: { name: name.trim(), description: description.trim() || null } })
      onDone(saved)
    })
  }

  return <DialogContent className="workspace-dialog">
    <DialogHeader><DialogTitle>{item ? 'Sửa danh sách' : 'Tạo danh sách theo dõi'}</DialogTitle><DialogDescription>Đặt tên và mô tả nhóm doanh nghiệp cần theo dõi.</DialogDescription></DialogHeader>
    <form className="form-stack" onSubmit={submit}>
      <label>Tên danh sách<Input value={name} maxLength={255} required onChange={event => setName(event.target.value)} /></label>
      <label>Mô tả<textarea aria-label="Mô tả" value={description} rows={3} onChange={event => setDescription(event.target.value)} /></label>
      <Feedback {...task} /><Button className="desk-button" type="submit" disabled={task.busy || !name.trim()}>{item ? 'Lưu thay đổi' : 'Tạo danh sách'}</Button>
    </form>
  </DialogContent>
}

function ItemForm({ id, item, onDone }: { id: number; item?: Schema<'WatchlistItemResponse'>; onDone: (saved: Schema<'WatchlistItemResponse'>) => void }) {
  const { api } = useSession()
  const [ticker, setTicker] = useState(item?.ticker ?? '')
  const [note, setNote] = useState(item?.note ?? '')
  const [status, setStatus] = useState(item?.status ?? 'new')
  const [assignee, setAssignee] = useState(item?.assigned_to?.toString() ?? '')
  const task = useTask()

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!ticker.trim()) return
    const path = base + '/' + id + '/items'
    const body = { note: note.trim() || null, status, assigned_to: assignee ? Number(assignee) : null }
    void task.run(async () => {
      const saved = await api<Schema<'WatchlistItemResponse'>>(item ? path + '/' + item.company_id : path, { method: item ? 'PATCH' : 'POST', body: item ? body : { ...body, ticker: ticker.trim().toUpperCase() } })
      onDone(saved)
    })
  }

  return <DialogContent className="workspace-dialog">
    <DialogHeader><DialogTitle>{item ? 'Cập nhật ' + item.ticker : 'Thêm doanh nghiệp'}</DialogTitle><DialogDescription>Cập nhật trạng thái theo dõi và thông tin phụ trách.</DialogDescription></DialogHeader>
    <form className="form-stack" onSubmit={submit}>
      {!item && <label>Mã chứng khoán<Input value={ticker} maxLength={20} required onChange={event => setTicker(event.target.value)} /></label>}
      <label>Trạng thái<SelectField label="Trạng thái" value={status} onChange={event => setStatus(event.target.value)}>
        {statuses.map(value => <option key={value} value={value}>{metricLabel(value)}</option>)}
      </SelectField></label>
      <label>ID người phụ trách<Input type="number" min={1} max={2147483647} step={1} value={assignee} onChange={event => setAssignee(event.target.value)} /></label>
      <label>Ghi chú<textarea aria-label="Ghi chú" value={note} rows={3} onChange={event => setNote(event.target.value)} /></label>
      <Feedback {...task} /><Button className="desk-button" type="submit" disabled={task.busy || !ticker.trim()}>{item ? 'Lưu thay đổi' : 'Thêm doanh nghiệp'}</Button>
    </form>
  </DialogContent>
}
