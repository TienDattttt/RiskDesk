import { ArrowsLeftRight, Check, DownloadSimple, NotePencil, Plus, Trash, X } from '@phosphor-icons/react'
import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { ScoreSparkline } from '@/components/charts'
import { ActionButton, CompanyLink, DataTable, Feedback, KpiStrip, LoadState, PageHeading, Pagination, Panel, RiskBadge, SelectField } from '@/components/common'
import { WatchlistDeltaChart } from '@/components/ops/WatchlistDeltaChart'
import type { WatchlistDetailView, WatchlistItemView } from '@/components/ops/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { query, type Schema } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { count, date, deltaScore, metricLabel, score } from '@/lib/format'
import { useSession } from '@/lib/session'
import '@/styles/ops.css'

const base = '/api/v1/watchlists'
const statuses: Schema<'ItemStatus'>[] = ['new', 'under_review', 'monitoring', 'resolved']
const PAGE_SIZE = 20
type RiskFilter = 'all' | 'high' | 'medium' | 'low' | 'unscored'
type StatusFilter = 'all' | Schema<'ItemStatus'>

function recomputeWatchlistCounts(items: WatchlistItemView[]) {
  let high = 0
  let medium = 0
  let low = 0
  let unread = 0
  for (const row of items) {
    const level = row.latest_score?.risk_level
    if (level === 'high') high += 1
    else if (level === 'medium') medium += 1
    else if (level === 'low') low += 1
    unread += row.new_alerts.filter(alert => !alert.is_read).length
  }
  return {
    item_count: items.length,
    high_risk_count: high,
    medium_risk_count: medium,
    low_risk_count: low,
    unread_alert_count: unread,
  }
}

function RiskCompositionStack({
  high,
  medium,
  low,
  total,
}: {
  high: number
  medium: number
  low: number
  total: number
}) {
  const denom = Math.max(1, total, high + medium + low)
  const unscored = Math.max(0, total - (high + medium + low))
  if (!total) return <span className="muted">—</span>
  if (high + medium + low === 0) return <span className="muted">Chưa có điểm</span>

  return <div className="ops-mini-stack">
    <div
      className="stack-bar"
      role="img"
      aria-label={`Cao ${high}, Trung bình ${medium}, Thấp ${low}${unscored ? `, Chưa có điểm ${unscored}` : ''}`}
    >
      {high > 0 && <span className="high" style={{ width: `${(high / denom) * 100}%` }} />}
      {medium > 0 && <span className="medium" style={{ width: `${(medium / denom) * 100}%` }} />}
      {low > 0 && <span className="low" style={{ width: `${(low / denom) * 100}%` }} />}
      {unscored > 0 && <span className="ops-stack-unscored" style={{ width: `${(unscored / denom) * 100}%` }} />}
    </div>
    <small>Cao {count(high)} · Trung bình {count(medium)} · Thấp {count(low)}</small>
  </div>
}

function ScoreChange({ row }: { row: Pick<WatchlistItemView, 'score_delta' | 'score_changed' | 'basis_changed' | 'latest_score'> }) {
  if (row.basis_changed) return <span>Đổi phiên bản mô hình</span>
  if (row.score_changed && row.score_delta == null) return <span>{row.latest_score ? 'Có điểm mới' : 'Không còn điểm'}</span>
  if (row.score_delta == null) return <span className="muted">—</span>
  return <span className={'delta ' + (row.score_delta < 0 ? 'positive' : row.score_delta > 0 ? 'negative' : 'muted')}>{deltaScore(row.score_delta)}</span>
}

export default function Watchlists({ id }: { id?: number }) {
  return id === undefined ? <WatchlistIndex /> : <WatchlistDetail id={id} />
}

function WatchlistIndex() {
  const { session, api } = useSession()
  const [showCreate, setShowCreate] = useState(false)
  const [editingAssigned, setEditingAssigned] = useState<Schema<'AssignedWatchlistItem'> | null>(null)
  const [assignedBanner, setAssignedBanner] = useState('')
  const [page, setPage] = useState(1)
  const result = useLoad('lists', signal => api<Schema<'WatchlistSummary'>[]>(base, { signal }))
  const assigned = useLoad('assigned-items', signal => api<Schema<'AssignedWatchlistItem'>[]>(base + '/assigned', { signal }))
  const lists = result.data ?? []
  const assignedItems = assigned.data ?? []
  const totalItems = lists.reduce((acc, row) => acc + (row.item_count ?? 0), 0)
  const totalHighRisk = lists.reduce((acc, row) => acc + (row.high_risk_count ?? 0), 0)
  const totalUnreadAlerts = lists.reduce((acc, row) => acc + (row.unread_alert_count ?? 0), 0)
  const totalPages = Math.max(1, Math.ceil(lists.length / PAGE_SIZE))
  const safePage = Math.min(page, totalPages)
  const pagedLists = lists.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE)

  return <div className="page">
    <PageHeading title="Danh sách theo dõi" description="Quản lý nhóm doanh nghiệp đang xem xét và theo dõi thay đổi điểm rủi ro."
      actions={Boolean(session) && <ActionButton primary onAction={() => setShowCreate(true)}><Plus size={16} /> Tạo danh sách</ActionButton>} />
    {!result.loading && !result.error && lists.length > 0 && <KpiStrip
      label="Tổng hợp các danh sách theo dõi"
      items={[
        { key: 'lists', label: 'Danh sách hoạt động', value: count(lists.length) },
        { key: 'items', label: 'Tổng số mã theo dõi', value: count(totalItems) },
        { key: 'high', label: 'Mã rủi ro cao', value: count(totalHighRisk), tone: totalHighRisk > 0 ? 'high' : 'default' },
        { key: 'alerts', label: 'Cảnh báo chưa đọc', value: count(totalUnreadAlerts), tone: totalUnreadAlerts > 0 ? 'medium' : 'default', href: '#/alerts' },
      ]}
    />}
    <Panel title="Các danh sách đang hoạt động" className="table-panel">
      {result.loading || result.error ? <LoadState {...result} /> : <>
        <DataTable items={pagedLists} rowKey={row => row.id} caption="Danh sách theo dõi" empty="Chưa có danh sách theo dõi. Chọn Tạo danh sách để bắt đầu." columns={[
          { label: 'Danh sách', cell: row => <a className="text-link" href={'#/watchlists/' + row.id}>{row.name}</a> },
          { label: 'Mô tả', cell: row => <span className="wrap-cell">{row.description ?? '—'}</span> },
          { label: 'Số lượng mã', className: 'numeric', cell: row => <span className="mono">{count(row.item_count ?? 0)}</span> },
          { label: 'Cơ cấu rủi ro', cell: row => <RiskCompositionStack
            high={row.high_risk_count ?? 0}
            medium={row.medium_risk_count ?? 0}
            low={row.low_risk_count ?? 0}
            total={row.item_count ?? 0}
          /> },
          { label: 'Cảnh báo mới', className: 'numeric', cell: row => {
            const unread = row.unread_alert_count ?? 0
            return unread > 0
              ? <a href="#/alerts"><Badge variant="outline" className="risk-badge high"><i aria-hidden />{count(unread)} chưa đọc</Badge></a>
              : <span className="muted">0</span>
          } },
          { label: 'Chủ sở hữu', cell: row => row.owner_id === session?.user.id ? 'Bạn' : <>Thành viên <span className="mono">#{row.owner_id}</span></> },
          { label: 'Ngày tạo', cell: row => date(row.created_at) },
        ]} />
        <Pagination page={safePage} pageSize={PAGE_SIZE} total={lists.length} onPage={setPage} />
      </>}
    </Panel>
    <Panel title="Được giao cho tôi" description="Các doanh nghiệp thuộc danh sách theo dõi được phân công cho bạn xử lý." className="table-panel">
      <Feedback error="" success={assignedBanner} />
      {assigned.loading || assigned.error ? <LoadState {...assigned} /> : (
        <DataTable
          items={assignedItems}
          rowKey={row => row.id}
          caption="Các mã được giao cho tôi"
          empty="Chưa có doanh nghiệp nào được phân công cho bạn."
          columns={[
            { label: 'Doanh nghiệp', cell: row => <CompanyLink ticker={row.ticker} name={row.company_name} year={row.latest_score?.fiscal_year ?? undefined} /> },
            { label: 'Danh sách', cell: row => row.owner_id === session?.user.id
              ? <a className="text-link" href={'#/watchlists/' + row.watchlist_id}>{row.watchlist_name}</a>
              : <span>{row.watchlist_name} <small className="muted">({row.owner_name})</small></span> },
            { label: 'Điểm gần nhất', className: 'numeric', cell: row => score(row.latest_score?.score) },
            { label: 'Mức rủi ro', cell: row => <RiskBadge level={row.latest_score?.risk_level} /> },
            { label: 'Trạng thái', cell: row => metricLabel(row.status) },
            { label: 'Ghi chú', cell: row => <span className="wrap-cell">{row.note ?? '—'}</span> },
            { label: 'Cập nhật', cell: row => date(row.updated_at) },
            { label: 'Thao tác', cell: row => (
              <Button className="desk-button" variant="outline" onClick={() => { setAssignedBanner(''); setEditingAssigned(row) }}>
                <NotePencil size={15} /> Cập nhật
              </Button>
            ) },
          ]}
        />
      )}
    </Panel>
    <Dialog open={showCreate} onOpenChange={setShowCreate}>{showCreate && <ListForm onDone={created => {
      setShowCreate(false)
      location.hash = '/watchlists/' + created.id
    }} />}</Dialog>
    <Dialog open={editingAssigned !== null} onOpenChange={open => { if (!open) setEditingAssigned(null) }}>
      {editingAssigned && (
        <AssignedItemDialog
          item={editingAssigned}
          onDone={() => {
            setEditingAssigned(null)
            setAssignedBanner(`Đã cập nhật trạng thái xử lý cho ${editingAssigned.ticker}.`)
            assigned.reload()
          }}
        />
      )}
    </Dialog>
  </div>
}

function WatchlistDetail({ id }: { id: number }) {
  const { session, api, downloadReport } = useSession()
  const [editList, setEditList] = useState(false)
  const [editItem, setEditItem] = useState<Schema<'WatchlistItemResponse'> | 'new' | null>(null)
  const [banner, setBanner] = useState('')
  const [riskFilter, setRiskFilter] = useState<RiskFilter>('all')
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all')
  const [page, setPage] = useState(1)
  const [selectedTickers, setSelectedTickers] = useState<string[]>([])
  const [since, setSince] = useState('')
  const [sinceError, setSinceError] = useState('')
  const [activeSince, setActiveSince] = useState('')
  const sinceInputRef = useRef<HTMLInputElement>(null)
  const task = useTask()
  const path = base + '/' + id
  const result = useLoad<WatchlistDetailView>(path, signal => api<WatchlistDetailView>(path, { signal }))
  const users = useLoad(!session ? '' : 'assignable-users', signal =>
    !session ? Promise.resolve([]) : api<Schema<'AssignableUser'>[]>('/api/v1/users/assignable', { signal }))
  const changes = useLoad(path + '/' + activeSince, signal => activeSince
    ? api<Schema<'WatchlistChanges'>>(path + '/changes' + query({ since: activeSince }), { signal })
    : Promise.resolve(null))
  const list = result.data
  const owned = Boolean(session) && list?.owner_id === session?.user.id
  const assignableUsers = users.data ?? []
  const userNames = new Map(assignableUsers.map(user => [user.id, user.full_name]))

  const allItems = list?.items ?? []
  const totalCount = list?.item_count ?? allItems.length
  const highCount = list?.high_risk_count ?? allItems.filter(row => row.latest_score?.risk_level === 'high').length
  const mediumCount = list?.medium_risk_count ?? allItems.filter(row => row.latest_score?.risk_level === 'medium').length
  const lowCount = list?.low_risk_count ?? allItems.filter(row => row.latest_score?.risk_level === 'low').length
  const barDenom = Math.max(1, totalCount, highCount + mediumCount + lowCount)
  const unscoredCount = Math.max(0, totalCount - (highCount + mediumCount + lowCount))
  const increasedCount = allItems.filter(row => row.score_delta != null && row.score_delta > 0).length
  const unreadAlertsCount = list?.unread_alert_count ?? allItems.reduce(
    (acc, row) => acc + row.new_alerts.filter(alert => !alert.is_read).length,
    0,
  )

  const filteredItems = allItems.filter(row => {
    const level = row.latest_score?.risk_level ?? null
    if (riskFilter === 'unscored' && level !== null) return false
    if (riskFilter !== 'all' && riskFilter !== 'unscored' && level !== riskFilter) return false
    if (statusFilter !== 'all' && row.status !== statusFilter) return false
    return true
  })
  const totalPages = Math.max(1, Math.ceil(filteredItems.length / PAGE_SIZE))
  const safePage = Math.min(page, totalPages)
  const pagedItems = filteredItems.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE)

  function toggleSelectTicker(ticker: string) {
    setSelectedTickers(prev => {
      if (prev.includes(ticker)) return prev.filter(t => t !== ticker)
      if (prev.length >= 4) return prev
      return [...prev, ticker]
    })
  }

  function saveItem(saved: Schema<'WatchlistItemResponse'>) {
    const added = editItem === 'new'
    result.update(current => {
      const nextItems: WatchlistItemView[] = added
        ? [
            ...current.items,
            {
              ...saved,
              latest_score: null,
              previous_score: null,
              score_delta: null,
              score_changed: false,
              risk_level_changed: false,
              basis_changed: false,
              new_alerts: [],
              recent_scores: [],
              loadingScore: true,
            },
          ].sort((a, b) => a.ticker.localeCompare(b.ticker))
        : current.items.map(row => row.id === saved.id ? { ...row, ...saved } : row)
      return {
        ...current,
        ...recomputeWatchlistCounts(nextItems),
        items: nextItems,
      }
    })
    setEditItem(null)
    setBanner(added ? `Đã thêm ${saved.ticker} vào danh sách.` : `Đã cập nhật ${saved.ticker}.`)
    if (added) result.reload()
    if (activeSince) changes.reload()
  }

  const deltaChartItems = (changes.data?.items ?? [])
    .filter((item): item is Schema<'ScoreChange'> & { score_delta: number } => item.score_delta != null && Number.isFinite(item.score_delta))
    .map(item => ({
      ticker: item.ticker,
      company_name: item.company_name,
      score_delta: item.score_delta,
      latest_score: item.latest_score?.score ?? null,
      previous_score: item.previous_score?.score ?? null,
    }))

  return <div className="page">
    <PageHeading
      back="#/watchlists"
      backLabel="Quay lại danh sách theo dõi"
      title={list?.name ?? 'Chi tiết danh sách'}
      description={list?.description ?? undefined}
      actions={list && <>
        {owned && <><ActionButton onAction={() => setEditList(true)}><NotePencil size={16} /> Sửa danh sách</ActionButton>
          <ActionButton primary onAction={() => setEditItem('new')}><Plus size={16} /> Thêm doanh nghiệp</ActionButton></>}
        <ActionButton disabled={task.busy} onAction={() => void task.run(async () => {
          await api<Schema<'WatchlistDetail'>>(path + '/ack-view', { method: 'POST' })
          result.reload()
        }, 'Đã đánh dấu danh sách là đã xem.')}><Check size={16} /> Đánh dấu đã xem</ActionButton>
        <ActionButton disabled={task.busy} onAction={() => void task.run(async () => {
          const report = await api<Schema<'ReportCreated'>>('/api/v1/reports/watchlist/' + id, { method: 'POST' })
          await downloadReport(report.report_id)
        }, 'Đã tải báo cáo Excel.')}><DownloadSimple size={16} /> Xuất Excel</ActionButton>
      </>}
    />
    <Feedback error={task.error} success={task.success || banner} />
    {list && <>
      <KpiStrip
        label="Tổng quan sức khỏe danh sách theo dõi"
        items={[
          { key: 'total', label: 'Tổng số mã', value: count(totalCount), detail: `Có điểm: ${count(highCount + mediumCount + lowCount)}` },
          {
            key: 'high',
            label: 'Rủi ro cao',
            value: count(highCount),
            tone: highCount > 0 ? 'high' : 'default',
            active: riskFilter === 'high',
            onClick: () => { setRiskFilter(prev => prev === 'high' ? 'all' : 'high'); setPage(1) },
          },
          {
            key: 'increased',
            label: 'Điểm tăng từ lần đã xem',
            value: count(increasedCount),
            tone: increasedCount > 0 ? 'medium' : 'default',
            detail: list.previous_viewed_at ? 'Từ ' + date(list.previous_viewed_at) : 'Chưa đánh dấu mốc xem',
          },
          {
            key: 'unread',
            label: 'Cảnh báo chưa đọc',
            value: count(unreadAlertsCount),
            tone: unreadAlertsCount > 0 ? 'high' : 'default',
            href: '#/alerts',
          },
        ]}
      />
      {totalCount > 0 && <div className="ops-composition-bar" role="region" aria-label="Cơ cấu mức rủi ro của danh sách">
        <div className="ops-composition-head">
          <strong>Cơ cấu phân bổ rủi ro</strong>
          <div className="ops-composition-legend">
            <span><i className="legend-dot high" aria-hidden="true" />Cao: <b>{count(highCount)}</b></span>
            <span><i className="legend-dot medium" aria-hidden="true" />Trung bình: <b>{count(mediumCount)}</b></span>
            <span><i className="legend-dot low" aria-hidden="true" />Thấp: <b>{count(lowCount)}</b></span>
            {unscoredCount > 0 && <span><i className="legend-dot ops-stack-unscored" aria-hidden="true" />Chưa có điểm: <b>{count(unscoredCount)}</b></span>}
          </div>
        </div>
        <div
          className="stack-bar"
          role="img"
          aria-label={`Cao ${count(highCount)}, Trung bình ${count(mediumCount)}, Thấp ${count(lowCount)}${unscoredCount > 0 ? `, Chưa có điểm ${count(unscoredCount)}` : ''}`}
        >
          {highCount > 0 && <span className="high" style={{ width: `${(highCount / barDenom) * 100}%` }} />}
          {mediumCount > 0 && <span className="medium" style={{ width: `${(mediumCount / barDenom) * 100}%` }} />}
          {lowCount > 0 && <span className="low" style={{ width: `${(lowCount / barDenom) * 100}%` }} />}
          {unscoredCount > 0 && <span className="ops-stack-unscored" style={{ width: `${(unscoredCount / barDenom) * 100}%` }} />}
        </div>
      </div>}
    </>}
    {selectedTickers.length > 0 && <div className="ops-selection-tray" role="region" aria-label="Chọn doanh nghiệp để so sánh">
      <div className="ops-selection-tickers">
        <span>Đã chọn <span className="mono">{selectedTickers.length}/4</span> mã:</span>
        {selectedTickers.map(ticker => <span key={ticker} className="ops-ticker-chip">
          {ticker}
          <button type="button" aria-label={'Bỏ chọn ' + ticker} onClick={() => toggleSelectTicker(ticker)}>
            <X size={12} />
          </button>
        </span>)}
      </div>
      <div className="inline-actions">
        <Button type="button" className="desk-button" variant="outline" onClick={() => setSelectedTickers([])}>Bỏ chọn</Button>
        <Button
          type="button"
          className="desk-button"
          disabled={selectedTickers.length < 2}
          onClick={() => { location.hash = '/compare' + query({ companies: selectedTickers.join(',') }) }}
        >
          <ArrowsLeftRight size={15} /> So sánh (<span className="mono">{selectedTickers.length}/4</span>)
        </Button>
      </div>
    </div>}
    <Panel title="Doanh nghiệp đang theo dõi" className="table-panel"
      description={list?.previous_viewed_at ? 'So sánh từ lần đánh dấu trước · ' + date(list.previous_viewed_at) : undefined}>
      <div className="panel-toolbar">
        <SelectField label="Lọc theo mức rủi ro" value={riskFilter} onChange={event => { setRiskFilter(event.target.value as RiskFilter); setPage(1) }}>
          <option value="all">Tất cả mức rủi ro</option>
          <option value="high">Rủi ro cao</option>
          <option value="medium">Rủi ro trung bình</option>
          <option value="low">Rủi ro thấp</option>
          <option value="unscored">Chưa có điểm</option>
        </SelectField>
        <SelectField label="Lọc theo trạng thái xử lý" value={statusFilter} onChange={event => { setStatusFilter(event.target.value as StatusFilter); setPage(1) }}>
          <option value="all">Tất cả trạng thái</option>
          {statuses.map(value => <option key={value} value={value}>{metricLabel(value)}</option>)}
        </SelectField>
        {(riskFilter !== 'all' || statusFilter !== 'all') && <Button
          type="button"
          className="desk-button"
          variant="ghost"
          onClick={() => { setRiskFilter('all'); setStatusFilter('all'); setPage(1) }}
        >
          Xóa bộ lọc
        </Button>}
      </div>
      {result.error || (result.loading && !list) ? <LoadState {...result} /> : <>
        <DataTable items={pagedItems} rowKey={row => row.id} caption="Các doanh nghiệp trong danh sách" empty={allItems.length ? 'Không có doanh nghiệp khớp bộ lọc.' : 'Danh sách chưa có doanh nghiệp.'} columns={[
          { label: 'Chọn', cell: row => {
            const checked = selectedTickers.includes(row.ticker)
            return <label className="ops-checkbox-hit">
              <input
                type="checkbox"
                className="comparison-checkbox"
                aria-label={'Chọn ' + row.ticker + ' để so sánh'}
                checked={checked}
                disabled={!checked && selectedTickers.length >= 4}
                onChange={() => toggleSelectTicker(row.ticker)}
              />
            </label>
          } },
          { label: 'Doanh nghiệp', cell: row => <CompanyLink ticker={row.ticker} name={row.company_name} year={row.latest_score?.fiscal_year ?? undefined} /> },
          { label: 'Điểm gần nhất', className: 'numeric', cell: row => row.loadingScore ? 'Đang tải…' : score(row.latest_score?.score) },
          { label: 'Xu hướng 5 năm', cell: row => <ScoreSparkline
            points={(row.recent_scores ?? []).map(point => ({ year: point.year, score: point.score ?? null }))}
            threshold={row.latest_score?.threshold ?? undefined}
            riskLevel={row.latest_score?.risk_level}
            ticker={row.ticker}
          /> },
          { label: 'Biến động', className: 'numeric', cell: row => <ScoreChange row={row} /> },
          { label: 'Mức rủi ro', cell: row => row.scoreUnavailable ? 'Chưa tải được điểm' : row.loadingScore ? '—' : <span className="inline-actions">
            {row.risk_level_changed && <><RiskBadge level={row.previous_score?.risk_level} /><span aria-label="chuyển sang">→</span></>}
            <RiskBadge level={row.latest_score?.risk_level} />
          </span> },
          { label: 'Trạng thái', cell: row => metricLabel(row.status) },
          { label: 'Ghi chú', cell: row => <span className="wrap-cell">{row.note ?? '—'}</span> },
          { label: 'Phụ trách', cell: row => row.assigned_to == null
            ? '—'
            : row.assigned_to === session?.user.id
              ? 'Bạn'
              : userNames.get(row.assigned_to) ?? <>Thành viên <span className="mono">#{row.assigned_to}</span> (không còn hoạt động)</> },
          { label: 'Cảnh báo mới', cell: row => row.new_alerts.length ? <a className="text-link" href="#/alerts"><span className="mono">{count(row.new_alerts.length)}</span> cảnh báo</a> : '—' },
          ...(owned ? [{ label: 'Thao tác', cell: (row: WatchlistItemView) => <div className="inline-actions">
            <Button className="icon-button" variant="ghost" size="icon" aria-label={'Sửa ' + row.ticker} onClick={() => setEditItem(row)}><NotePencil size={16} /></Button>
            <Button className="icon-button" variant="ghost" size="icon" aria-label={'Xóa ' + row.ticker} disabled={task.busy} onClick={() => {
              if (!window.confirm('Bỏ ' + row.ticker + ' khỏi danh sách?')) return
              void task.run(async () => {
                await api(path + '/items/' + row.company_id, { method: 'DELETE' })
                result.update(current => {
                  const nextItems = current.items.filter(item => item.id !== row.id)
                  return {
                    ...current,
                    ...recomputeWatchlistCounts(nextItems),
                    items: nextItems,
                  }
                })
                result.reload()
                setSelectedTickers(prev => prev.filter(t => t !== row.ticker))
                if (activeSince) changes.reload()
              }, 'Đã bỏ doanh nghiệp khỏi danh sách.')
            }}><Trash size={16} /></Button>
          </div> }] : []),
        ]} />
        <Pagination page={safePage} pageSize={PAGE_SIZE} total={filteredItems.length} onPage={setPage} />
      </>}
    </Panel>
    {list && <Panel title="Thay đổi kể từ ngày đã chọn" className="change-panel">
      <form className="inline-actions wrap" noValidate onSubmit={event => {
        event.preventDefault()
        if (!since.trim()) {
          setSinceError('Chọn ngày bắt đầu để so sánh.')
          sinceInputRef.current?.focus()
          return
        }
        setSinceError('')
        if (since === activeSince) changes.reload()
        else setActiveSince(since)
      }}>
        <label className="research-year">
          <span>Từ ngày</span>
          <Input
            ref={sinceInputRef}
            className="inline-input"
            type="date"
            aria-invalid={Boolean(sinceError)}
            value={since}
            onChange={event => {
              setSince(event.target.value)
              if (sinceError) setSinceError('')
            }}
          />
        </label>
        <Button className="desk-button" type="submit" variant="outline">Xem thay đổi</Button>
      </form>
      {sinceError && <p className="ops-field-error" role="alert">{sinceError}</p>}
      {activeSince && (changes.loading || changes.error ? <LoadState {...changes} /> : <>
        {deltaChartItems.length > 0 && <WatchlistDeltaChart items={deltaChartItems} />}
        <DataTable items={changes.data?.items ?? []} rowKey={row => row.company_id} caption="Các thay đổi" empty="Không ghi nhận thay đổi kể từ ngày đã chọn." columns={[
          { label: 'Doanh nghiệp', cell: row => <CompanyLink ticker={row.ticker} name={row.company_name} /> },
          { label: 'Điểm trước', className: 'numeric', cell: row => score(row.previous_score?.score) },
          { label: 'Điểm mới nhất', className: 'numeric', cell: row => score(row.latest_score?.score) },
          { label: 'Thay đổi', className: 'numeric', cell: row => <ScoreChange row={row} /> },
          { label: 'Mức rủi ro', cell: row => <span className="inline-actions">
            {row.risk_level_changed && <><RiskBadge level={row.previous_score?.risk_level} /><span aria-label="chuyển sang">→</span></>}
            <RiskBadge level={row.latest_score?.risk_level} />
          </span> },
        ]} />
      </>)}
      {owned && <Button className="desk-button remove-button" variant="outline" disabled={task.busy} onClick={() => {
        if (!window.confirm('Xóa danh sách “' + list.name + '”?')) return
        void task.run(async () => { await api(path, { method: 'DELETE' }); location.hash = '/watchlists' })
      }}><Trash size={16} /> Xóa danh sách</Button>}
    </Panel>}
    <Dialog open={editList} onOpenChange={setEditList}>{editList && list && <ListForm item={list} onDone={saved => {
      result.update(current => ({
        ...current,
        name: saved.name,
        description: saved.description,
        item_count: saved.item_count ?? current.item_count,
        high_risk_count: saved.high_risk_count ?? current.high_risk_count,
        medium_risk_count: saved.medium_risk_count ?? current.medium_risk_count,
        low_risk_count: saved.low_risk_count ?? current.low_risk_count,
        unread_alert_count: saved.unread_alert_count ?? current.unread_alert_count,
      }))
      setEditList(false)
      setBanner('Đã cập nhật thông tin danh sách.')
    }} />}</Dialog>
    <Dialog open={editItem !== null} onOpenChange={open => { if (!open) setEditItem(null) }}>
      {editItem && <ItemForm id={id} item={editItem === 'new' ? undefined : editItem} users={assignableUsers} onDone={saveItem} />}
    </Dialog>
  </div>
}

function ListForm({ item, onDone }: { item?: Schema<'WatchlistSummary'>; onDone: (saved: Schema<'WatchlistSummary'>) => void }) {
  const { api } = useSession()
  const [name, setName] = useState(item?.name ?? '')
  const [description, setDescription] = useState(item?.description ?? '')
  const [nameError, setNameError] = useState('')
  const nameRef = useRef<HTMLInputElement>(null)
  const task = useTask()

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!name.trim()) {
      setNameError('Nhập tên danh sách theo dõi.')
      nameRef.current?.focus()
      return
    }
    setNameError('')
    void task.run(async () => {
      const saved = await api<Schema<'WatchlistSummary'>>(item ? base + '/' + item.id : base, { method: item ? 'PATCH' : 'POST', body: { name: name.trim(), description: description.trim() || null } })
      onDone(saved)
    })
  }

  return <DialogContent className="workspace-dialog">
    <DialogHeader><DialogTitle>{item ? 'Sửa danh sách' : 'Tạo danh sách theo dõi'}</DialogTitle><DialogDescription>Đặt tên và mô tả nhóm doanh nghiệp cần theo dõi.</DialogDescription></DialogHeader>
    <form className="form-stack" noValidate onSubmit={submit}>
      <label>
        Tên danh sách
        <Input
          ref={nameRef}
          value={name}
          maxLength={255}
          aria-invalid={Boolean(nameError)}
          onChange={event => {
            setName(event.target.value)
            if (nameError) setNameError('')
          }}
        />
        {nameError && <span className="ops-field-error" role="alert">{nameError}</span>}
      </label>
      <label>Mô tả<textarea aria-label="Mô tả" value={description} rows={3} onChange={event => setDescription(event.target.value)} /></label>
      <Feedback {...task} /><Button className="desk-button" type="submit" disabled={task.busy}>{item ? 'Lưu thay đổi' : 'Tạo danh sách'}</Button>
    </form>
  </DialogContent>
}

function AssignedItemDialog({ item, onDone }: {
  item: Schema<'AssignedWatchlistItem'>
  onDone: () => void
}) {
  const { api } = useSession()
  const [status, setStatus] = useState(item.status || 'new')
  const [note, setNote] = useState(item.note ?? '')
  const task = useTask()

  function submit(event: FormEvent) {
    event.preventDefault()
    void task.run(async () => {
      await api<Schema<'WatchlistItemResponse'>>(
        `${base}/${item.watchlist_id}/items/${item.company_id}`,
        { method: 'PATCH', body: { status, note: note.trim() || null } },
      )
      onDone()
    })
  }

  return <DialogContent className="workspace-dialog">
    <DialogHeader>
      <DialogTitle>Cập nhật {item.ticker}</DialogTitle>
      <DialogDescription>{item.watchlist_name} · Chủ sở hữu: {item.owner_name}</DialogDescription>
    </DialogHeader>
    <form className="form-stack" noValidate onSubmit={submit}>
      <label>Trạng thái<SelectField label="Trạng thái" value={status} onChange={event => setStatus(event.target.value)}>
        {statuses.map(value => <option key={value} value={value}>{metricLabel(value)}</option>)}
      </SelectField></label>
      <label>Ghi chú<textarea aria-label="Ghi chú" value={note} rows={3} onChange={event => setNote(event.target.value)} /></label>
      <Feedback {...task} />
      <Button className="desk-button" type="submit" disabled={task.busy}>Lưu thay đổi</Button>
    </form>
  </DialogContent>
}

function ItemForm({ id, item, users, onDone }: {
  id: number; item?: Schema<'WatchlistItemResponse'>; users: Schema<'AssignableUser'>[]; onDone: (saved: Schema<'WatchlistItemResponse'>) => void
}) {
  const { api, session } = useSession()
  const [ticker, setTicker] = useState(item?.ticker ?? '')
  const [searchTerm, setSearchTerm] = useState('')
  const [suggestOpen, setSuggestOpen] = useState(false)
  const [activeIndex, setActiveIndex] = useState(-1)
  const [note, setNote] = useState(item?.note ?? '')
  const [status, setStatus] = useState(item?.status ?? 'new')
  const [assignee, setAssignee] = useState(item?.assigned_to?.toString() ?? '')
  const [tickerError, setTickerError] = useState('')
  const tickerRef = useRef<HTMLInputElement>(null)
  const listboxId = useId()
  const task = useTask()

  useEffect(() => {
    if (item) return
    const trimmed = ticker.trim()
    if (!trimmed) {
      setSearchTerm('')
      setSuggestOpen(false)
      setActiveIndex(-1)
      return
    }
    const timer = window.setTimeout(() => {
      setSearchTerm(trimmed)
      setActiveIndex(-1)
    }, 220)
    return () => window.clearTimeout(timer)
  }, [item, ticker])

  const suggestions = useLoad(!item && searchTerm ? 'wl-company-search:' + searchTerm : '', async signal => {
    if (item || !searchTerm) return []
    return (await api<Schema<'CompanyList'>>('/api/v1/companies' + query({ search: searchTerm, page_size: 8 }), { signal })).items
  })

  const normalizedTicker = ticker.trim().toUpperCase()
  const allFound = suggestions.data ?? []
  const matched = allFound.filter(entry => entry.ticker !== normalizedTicker)
  const exactMatched = allFound.some(entry => entry.ticker === normalizedTicker)
  const showSuggestBox = Boolean(!item && searchTerm && suggestOpen && !exactMatched)

  function selectSuggestion(selectedTicker: string) {
    setTicker(selectedTicker)
    setSuggestOpen(false)
    setActiveIndex(-1)
    if (tickerError) setTickerError('')
  }

  function handleTickerKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (!showSuggestBox || !matched.length) {
      if (event.key === 'Escape') setSuggestOpen(false)
      return
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setActiveIndex(prev => (prev + 1) % matched.length)
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      setActiveIndex(prev => (prev <= 0 ? matched.length - 1 : prev - 1))
    } else if (event.key === 'Enter' && activeIndex >= 0 && matched[activeIndex]) {
      event.preventDefault()
      selectSuggestion(matched[activeIndex].ticker)
    } else if (event.key === 'Escape') {
      event.preventDefault()
      setSuggestOpen(false)
      setActiveIndex(-1)
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!item && !ticker.trim()) {
      setTickerError('Nhập mã chứng khoán cần thêm.')
      tickerRef.current?.focus()
      return
    }
    setTickerError('')
    const path = base + '/' + id + '/items'
    const body = { note: note.trim() || null, status, assigned_to: assignee ? Number(assignee) : null }
    void task.run(async () => {
      const saved = await api<Schema<'WatchlistItemResponse'>>(item ? path + '/' + item.company_id : path, { method: item ? 'PATCH' : 'POST', body: item ? body : { ...body, ticker: ticker.trim().toUpperCase() } })
      onDone(saved)
    })
  }

  const activeOptionId = activeIndex >= 0 && matched[activeIndex] ? `${listboxId}-opt-${matched[activeIndex].ticker}` : undefined

  return <DialogContent className="workspace-dialog">
    <DialogHeader><DialogTitle>{item ? 'Cập nhật ' + item.ticker : 'Thêm doanh nghiệp'}</DialogTitle><DialogDescription>Cập nhật trạng thái theo dõi và thông tin phụ trách.</DialogDescription></DialogHeader>
    <form className="form-stack" noValidate onSubmit={submit}>
      {!item && <>
        <label>
          Mã chứng khoán
          <Input
            ref={tickerRef}
            value={ticker}
            maxLength={20}
            placeholder="Nhập mã hoặc tên doanh nghiệp…"
            role="combobox"
            aria-autocomplete="list"
            aria-expanded={showSuggestBox && matched.length > 0}
            aria-controls={showSuggestBox && matched.length > 0 ? listboxId : undefined}
            aria-activedescendant={showSuggestBox ? activeOptionId : undefined}
            aria-invalid={Boolean(tickerError)}
            onKeyDown={handleTickerKeyDown}
            onChange={event => {
              setTicker(event.target.value)
              setSuggestOpen(true)
              if (tickerError) setTickerError('')
            }}
          />
          {tickerError && <span className="ops-field-error" role="alert">{tickerError}</span>}
        </label>
        {showSuggestBox && (
          suggestions.loading
            ? <div className="ops-suggest-status" role="status">Đang tìm…</div>
            : suggestions.error
              ? <div className="ops-suggest-status negative" role="alert">Không tải được gợi ý. Hãy thử nhập lại mã hoặc tên doanh nghiệp.</div>
              : matched.length > 0
                ? <div id={listboxId} className="ops-suggest-box" role="listbox" aria-label="Gợi ý doanh nghiệp">
                    {matched.map((entry, index) => <button
                      key={entry.ticker}
                      id={`${listboxId}-opt-${entry.ticker}`}
                      type="button"
                      role="option"
                      aria-selected={index === activeIndex}
                      className={'ops-suggest-item' + (index === activeIndex ? ' active' : '')}
                      onMouseEnter={() => setActiveIndex(index)}
                      onClick={() => selectSuggestion(entry.ticker)}
                    >
                      <strong>{entry.ticker}</strong>
                      <span>{entry.name}</span>
                      <small className="exchange">{entry.exchange}</small>
                    </button>)}
                  </div>
                : <div className="ops-suggest-status" role="status">Không tìm thấy mã phù hợp.</div>
        )}
      </>}
      <label>Trạng thái<SelectField label="Trạng thái" value={status} onChange={event => setStatus(event.target.value)}>
        {statuses.map(value => <option key={value} value={value}>{metricLabel(value)}</option>)}
      </SelectField></label>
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
      <label>Ghi chú<textarea aria-label="Ghi chú" value={note} rows={3} onChange={event => setNote(event.target.value)} /></label>
      <Feedback {...task} /><Button className="desk-button" type="submit" disabled={task.busy}>{item ? 'Lưu thay đổi' : 'Thêm doanh nghiệp'}</Button>
    </form>
  </DialogContent>
}
