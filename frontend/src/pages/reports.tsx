import { ArrowSquareOut, DownloadSimple, FilePdf, FileXls, MagnifyingGlass, Trash, Warning } from '@phosphor-icons/react'
import { useState } from 'react'
import { DataTable, Feedback, KpiStrip, LoadState, PageHeading, Pagination, Panel, Segmented } from '@/components/common'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { query, type Schema } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { count, date, metricLabel } from '@/lib/format'
import { useSession } from '@/lib/session'
import '@/styles/ops.css'

type ReportFilter = 'all' | 'company' | 'screening' | 'watchlist' | 'bankruptcy'
const PAGE_SIZE = 20

const reportFilters: ReadonlyArray<{ value: ReportFilter; label: string }> = [
  { value: 'all', label: 'Tất cả' },
  { value: 'company', label: 'Hồ sơ doanh nghiệp' },
  { value: 'screening', label: 'Sàng lọc' },
  { value: 'watchlist', label: 'Theo dõi' },
  { value: 'bankruptcy', label: 'Phá sản Hoa Kỳ' },
]

function isPdfReport(reportType: string) {
  return reportType === 'company' || reportType === 'bankruptcy'
}

function targetLabel(row: Schema<'ReportSummary'>): string {
  if (row.ticker) {
    const base = row.display_name ? `${row.ticker} · ${row.display_name}` : row.ticker
    return row.fiscal_year ? `${base} · ${row.fiscal_year}` : base
  }
  if (row.display_name) return row.fiscal_year ? `${row.display_name} · ${row.fiscal_year}` : row.display_name
  if (row.assessment_id != null) {
    return row.fiscal_year ? `Hồ sơ Hoa Kỳ #${row.assessment_id} · ${row.fiscal_year}` : `Hồ sơ Hoa Kỳ #${row.assessment_id}`
  }
  if (row.watchlist_id != null) return `Danh sách #${row.watchlist_id}`
  if (row.report_type === 'screening') return row.fiscal_year ? `Sàng lọc · ${row.fiscal_year}` : 'Kết quả sàng lọc'
  return '—'
}

function targetHref(row: Schema<'ReportSummary'>): string | null {
  if (row.report_type === 'company' && row.ticker) {
    return '#/companies/' + encodeURIComponent(row.ticker) + query({ year: row.fiscal_year ?? undefined })
  }
  if (row.report_type === 'watchlist' && row.watchlist_id != null) {
    return '#/watchlists/' + row.watchlist_id
  }
  if (row.report_type === 'screening') {
    return '#/screening' + query({ year: row.fiscal_year ?? undefined })
  }
  if (row.report_type === 'bankruptcy') {
    return row.assessment_id != null
      ? '#/bankruptcy' + query({ tab: 'history', assessment: row.assessment_id })
      : '#/bankruptcy'
  }
  return null
}

export default function Reports({ userId }: { userId: number }) {
  const { api, downloadReport, session } = useSession()
  const canWatchlist = Boolean(session)
  const [typeFilter, setTypeFilter] = useState<ReportFilter>('all')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const task = useTask()
  const result = useLoad('reports', signal => api<Schema<'ReportSummary'>[]>('/api/v1/reports', { signal }))

  const reports = result.data ?? []
  const pdfCount = reports.filter(row => isPdfReport(row.report_type)).length
  const excelCount = reports.length - pdfCount
  const availableCount = reports.filter(row => row.file_available).length
  const unavailableCount = reports.length - availableCount

  const term = search.trim().toLowerCase()
  const filtered = reports.filter(row => {
    if (typeFilter !== 'all' && row.report_type !== typeFilter) return false
    if (!term) return true
    const haystack = [
      row.ticker,
      row.display_name,
      row.fiscal_year ? String(row.fiscal_year) : null,
      row.model_version,
      metricLabel(row.report_type),
      targetLabel(row),
      '#' + row.report_id,
    ]
      .filter(Boolean)
      .join(' ')
      .toLowerCase()
    return haystack.includes(term)
  })
  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const safePage = Math.min(page, totalPages)
  const pagedReports = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE)

  function deleteReport(row: Schema<'ReportSummary'>) {
    if (!window.confirm(`Xóa báo cáo #${row.report_id}?`)) return
    void task.run(async () => {
      await api<void>(`/api/v1/reports/${row.report_id}`, { method: 'DELETE' })
      result.reload()
    }, `Đã xóa báo cáo #${row.report_id}.`)
  }

  return <div className="page">
    <PageHeading title="Báo cáo" description="Mở các tệp PDF và Excel đã tạo từ hồ sơ, sàng lọc và danh sách theo dõi." />
    <div className="ops-quick-actions" role="navigation" aria-label="Lối tắt tạo báo cáo mới">
      <span>Tạo báo cáo mới:</span>
      <div className="ops-quick-links">
        <a className="ops-quick-link" href="#/companies"><FilePdf size={15} /> Hồ sơ doanh nghiệp · PDF <ArrowSquareOut size={13} /></a>
        <a className="ops-quick-link" href="#/screening"><FileXls size={15} /> Sàng lọc · Excel <ArrowSquareOut size={13} /></a>
        {canWatchlist && <a className="ops-quick-link" href="#/watchlists"><FileXls size={15} /> Danh sách theo dõi · Excel <ArrowSquareOut size={13} /></a>}
        <a className="ops-quick-link" href="#/bankruptcy"><FilePdf size={15} /> Phá sản Hoa Kỳ · PDF <ArrowSquareOut size={13} /></a>
      </div>
    </div>
    {!result.loading && !result.error && reports.length > 0 && <KpiStrip
      label="Tổng hợp báo cáo đã xuất"
      items={[
        { key: 'total', label: 'Tổng báo cáo', value: count(reports.length) },
        { key: 'pdf', label: 'Báo cáo PDF', value: count(pdfCount), detail: 'Hồ sơ doanh nghiệp · Phá sản Hoa Kỳ' },
        { key: 'excel', label: 'Bảng tính Excel', value: count(excelCount), detail: 'Sàng lọc · Danh sách theo dõi' },
        {
          key: 'ready',
          label: 'Tệp sẵn sàng tải',
          value: count(availableCount),
          tone: unavailableCount > 0 ? 'medium' : 'low',
          detail: unavailableCount > 0 ? `${count(unavailableCount)} tệp không còn khả dụng` : 'Tất cả tệp sẵn sàng',
        },
      ]}
    />}
    <Panel
      title="Lịch sử xuất báo cáo"
      className="table-panel"
      action={<Segmented label="Lọc theo loại báo cáo" value={typeFilter} options={reportFilters} onChange={next => { setTypeFilter(next); setPage(1) }} />}
    >
      <div className="panel-toolbar wrap">
        <div className="search-input">
          <MagnifyingGlass size={16} aria-hidden="true" />
          <Input
            aria-label="Tìm theo mã, tên, năm hoặc phiên bản mô hình"
            placeholder="Tìm mã, tên, phiên bản mô hình…"
            value={search}
            maxLength={120}
            onChange={event => { setSearch(event.target.value); setPage(1) }}
          />
        </div>
        {(typeFilter !== 'all' || search !== '') && <Button
          type="button"
          className="desk-button"
          variant="ghost"
          onClick={() => { setTypeFilter('all'); setSearch(''); setPage(1) }}
        >
          Xóa bộ lọc
        </Button>}
      </div>
      {result.loading || result.error ? <LoadState {...result} /> : <>
        <Feedback {...task} />
        <DataTable items={pagedReports} rowKey={row => row.report_id} caption="Báo cáo đã tạo" empty={reports.length ? 'Không có báo cáo khớp bộ lọc.' : 'Chưa có báo cáo. Chọn một lối tắt phía trên để tạo báo cáo.'} columns={[
          { label: 'Báo cáo', cell: row => <span className="report-title">
            {isPdfReport(row.report_type) ? <FilePdf size={19} /> : <FileXls size={19} />}
            <strong>{metricLabel(row.report_type)}</strong>
            <span className="exchange">{isPdfReport(row.report_type) ? 'PDF' : 'Excel'}</span>
          </span> },
          { label: 'Đối tượng', cell: row => {
            const label = targetLabel(row)
            const href = targetHref(row)
            return href ? <a className="text-link" href={href}>{label}</a> : label
          } },
          { label: 'Năm', className: 'numeric', cell: row => row.fiscal_year != null ? <span className="mono">{row.fiscal_year}</span> : '—' },
          { label: 'Phiên bản mô hình', cell: row => <span className="mono">{row.model_version}</span> },
          { label: 'Mã báo cáo', cell: row => <span className="mono">#{row.report_id}</span> },
          { label: 'Ngày tạo', cell: row => date(row.created_at) },
          { label: 'Người tạo', cell: row => row.generated_by === userId ? 'Bạn' : <>Thành viên <span className="mono">#{row.generated_by}</span></> },
          { label: 'Thao tác', cell: row => {
            const isOwner = row.generated_by === userId
            return <div className="inline-actions wrap">
              {!row.file_available ? (
                <Badge variant="outline" className="risk-badge medium" title="Tệp báo cáo không còn khả dụng. Bạn có thể tạo lại báo cáo từ trang nguồn.">
                  <Warning size={12} aria-hidden="true" /> Tệp không còn khả dụng
                </Badge>
              ) : !isOwner ? (
                <span className="muted" title="Chỉ người tạo báo cáo mới có quyền tải tệp">Tài khoản khác</span>
              ) : (
                <Button className="desk-button" variant="outline" disabled={task.busy}
                  onClick={() => void task.run(() => downloadReport(row.report_id), 'Đã tải báo cáo.')}>
                  <DownloadSimple size={16} /> Tải tệp
                </Button>
              )}
              {isOwner && (
                <Button
                  className="icon-button"
                  variant="ghost"
                  size="icon"
                  disabled={task.busy}
                  aria-label={'Xóa báo cáo #' + row.report_id}
                  onClick={() => deleteReport(row)}
                >
                  <Trash size={16} />
                </Button>
              )}
            </div>
          } },
        ]} />
        <Pagination page={safePage} pageSize={PAGE_SIZE} total={filtered.length} onPage={setPage} />
      </>}
    </Panel>
  </div>
}
