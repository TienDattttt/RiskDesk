import { ArrowsLeftRight, MagnifyingGlass, X } from '@phosphor-icons/react'
import { useEffect, useState, type FormEvent } from 'react'
import CompanyProfile from './company-profile'
import { ScoreSparkline } from '@/components/charts'
import { CompanyLink, DataTable, Feedback, KpiStrip, LoadState, PageHeading, Panel, Pagination, RiskBadge, Segmented, SelectField, type KpiStripItem } from '@/components/common'
import { isFinancialSector } from '@/components/company/helpers'
import { ScoreDelta } from '@/components/company/ScoreDelta'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { query, type Schema } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { companyTypes, maxComparisonCompanies } from '@/lib/financial'
import { count, percent, score } from '@/lib/format'
import { exposureRate } from '@/lib/risk'
import { useSession } from '@/lib/session'
import { membershipsFor } from '@/lib/mobile-access'
import { MobileCompanyRows } from '@/components/mobile-company-list'
import { useIsMobile } from '@/hooks/use-mobile'
import '@/styles/company.css'

const base = '/api/v1/companies'
const pageSize = 20

type RiskFilter = '' | 'low' | 'medium' | 'high' | 'unscored'
type SortOption = 'ticker' | 'score_desc' | 'score_asc' | 'delta_desc'

const riskFilterOptions: ReadonlyArray<{ value: RiskFilter; label: string }> = [
  { value: '', label: 'Tất cả' },
  { value: 'high', label: 'Cao' },
  { value: 'medium', label: 'Trung bình' },
  { value: 'low', label: 'Thấp' },
  { value: 'unscored', label: 'Chưa có điểm' },
]

export default function Companies({ ticker }: { ticker?: string }) {
  return ticker ? <Profile ticker={ticker} /> : <CompanyDirectory />
}

function CompanyDirectory() {
  const mobile = useIsMobile()
  const { api } = useSession()
  const [input, setInput] = useState('')
  const [search, setSearch] = useState('')
  const [exchange, setExchange] = useState('')
  const [riskLevel, setRiskLevel] = useState<RiskFilter>('')
  const [sortBy, setSortBy] = useState<SortOption>('ticker')
  const [page, setPage] = useState(1)
  const [compareTickers, setCompareTickers] = useState<string[]>([])

  useEffect(() => {
    const trimmed = input.trim()
    if (trimmed === search) return
    const timer = window.setTimeout(() => { setSearch(trimmed); setPage(1) }, 240)
    return () => window.clearTimeout(timer)
  }, [input, search])

  const companyQuery = query({
    search,
    exchange,
    risk_level: riskLevel || undefined,
    sort_by: sortBy === 'ticker' ? undefined : sortBy,
    page,
    page_size: pageSize,
  })
  const result = useLoad(companyQuery, signal => api<Schema<'CompanyList'>>(base + companyQuery, { signal }))
  const data = result.data
  const items: Schema<'CompanyDirectoryItem'>[] = data?.items ?? []

  const hoseCount = items.filter(item => item.exchange === 'HOSE').length
  const hnxCount = items.filter(item => item.exchange === 'HNX').length
  const scoredCount = items.filter(item => item.latest_score != null).length
  const highCount = items.filter(item => item.risk_level === 'high').length
  const financialSectorCount = items.filter(item => isFinancialSector(item.entity_type)).length
  const isPaginated = Boolean(data && data.total > items.length)
  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1
  const pageScope = data ? `trang ${count(data.page)}` : 'trang hiện tại'

  const kpiItems: KpiStripItem[] = data ? [
    {
      key: 'total',
      label: 'Tổng mã khớp bộ lọc',
      value: count(data.total),
      detail: isPaginated
        ? `Hiển thị ${count(items.length)} mã · Trang ${count(data.page)} / ${count(totalPages)}`
        : (exchange ? `Sàn ${exchange} · Hiển thị toàn bộ kết quả` : 'Hiển thị toàn bộ kết quả'),
      tone: 'accent',
    },
    {
      key: 'exchange',
      label: isPaginated ? `HOSE / HNX (${pageScope})` : 'HOSE / HNX (khớp bộ lọc)',
      value: `${count(hoseCount)} / ${count(hnxCount)}`,
      detail: isPaginated ? `Chỉ tính ${count(items.length)} dòng trên ${pageScope}` : `Trong ${count(items.length)} mã khớp bộ lọc`,
    },
    {
      key: 'coverage',
      label: isPaginated ? `Có điểm (${pageScope})` : 'Có điểm mô hình (khớp bộ lọc)',
      value: `${count(scoredCount)} / ${count(items.length)}`,
      detail: items.length ? `${percent(exposureRate(scoredCount, items.length))} trên ${isPaginated ? pageScope : 'tập khớp bộ lọc'}` : 'Chưa có dữ liệu',
      tone: 'low',
    },
    {
      key: 'high-risk',
      label: isPaginated ? `Rủi ro cao (${pageScope})` : 'Rủi ro cao (khớp bộ lọc)',
      value: count(highCount),
      detail: financialSectorCount > 0 ? `${count(financialSectorCount)} mã tài chính ngoài phạm vi · Bấm lọc Cao` : 'Bấm để lọc toàn bộ mã mức Cao',
      tone: 'high',
      active: riskLevel === 'high',
      onClick: () => {
        setRiskLevel(prev => prev === 'high' ? '' : 'high')
        setPage(1)
      },
    },
  ] : []

  function toggleCompare(ticker: string) {
    setCompareTickers(prev => {
      if (prev.includes(ticker)) return prev.filter(item => item !== ticker)
      if (prev.length >= maxComparisonCompanies) return prev
      return [...prev, ticker]
    })
  }

  return <div className="page company-directory">
    <PageHeading
      title="Doanh nghiệp"
      description={mobile?"Tra cứu hồ sơ và tín hiệu tài chính.":"Tra cứu báo cáo tài chính, điểm dự báo mới nhất, biến động so với năm trước (YoY) và xu hướng 5 năm của doanh nghiệp niêm yết HOSE/HNX."}
      actions={<a className="text-link company-heading-link" href={'#/compare' + (compareTickers.length ? query({ companies: compareTickers.join(',') }) : '')}><ArrowsLeftRight size={17} /> So sánh doanh nghiệp</a>}
    />
    {kpiItems.length > 0 && <KpiStrip items={kpiItems} label={isPaginated ? `Tóm tắt tổng bộ lọc và ${pageScope}` : 'Tóm tắt danh mục khớp bộ lọc'} />}
    <Panel title={mobile?"Kết quả tra cứu":"Danh mục doanh nghiệp"} action={mobile&&data?<span className="muted">{count(data.total)} doanh nghiệp</span>:undefined} className="table-panel">
      <div className="panel-toolbar">
        <label className="search-input">
          <MagnifyingGlass size={18} aria-hidden />
          <Input
            aria-label="Tìm mã hoặc tên doanh nghiệp"
            placeholder="Tìm mã hoặc tên doanh nghiệp"
            value={input}
            maxLength={120}
            onChange={event => setInput(event.target.value)}
          />
        </label>
        <SelectField label="Sàn giao dịch" value={exchange} onChange={event => { setExchange(event.target.value); setPage(1) }}>
          <option value="">Tất cả sàn</option>
          <option value="HOSE">HOSE</option>
          <option value="HNX">HNX</option>
        </SelectField>
        <Segmented
          label="Lọc mức rủi ro"
          value={riskLevel}
          options={riskFilterOptions}
          onChange={value => { setRiskLevel(value); setPage(1) }}
        />
        <SelectField label="Sắp xếp danh mục" value={sortBy} onChange={event => { setSortBy(event.target.value as SortOption); setPage(1) }}>
          <option value="ticker">{mobile?'Mã A–Z':'Sắp xếp: Mã chứng khoán'}</option>
          <option value="score_desc">{mobile?'Điểm cao nhất':'Điểm rủi ro cao nhất'}</option>
          <option value="score_asc">{mobile?'Điểm thấp nhất':'Điểm rủi ro thấp nhất'}</option>
          <option value="delta_desc">{mobile?'Tăng mạnh so với năm trước':'Điểm tăng mạnh nhất so với năm trước'}</option>
        </SelectField>
      </div>
      <p className="company-directory-note">
        Ngân hàng / Chứng khoán / Bảo hiểm — ngoài phạm vi mô hình phi tài chính nên không tính điểm kiệt quệ.
      </p>
      {compareTickers.length > 0 && <div className="company-compare-tray" role="region" aria-label="Danh sách chọn để so sánh">
        <div className="company-compare-tray-list">
          <span>Đã chọn so sánh ({compareTickers.length}/{maxComparisonCompanies}):</span>
          {compareTickers.map(ticker => <span key={ticker} className="company-compare-chip">
            {ticker}
            <button type="button" aria-label={`Bỏ ${ticker} khỏi danh sách so sánh`} onClick={() => toggleCompare(ticker)}>
              <X size={12} aria-hidden />
            </button>
          </span>)}
        </div>
        <div className="inline-actions">
          <Button type="button" variant="ghost" className="desk-button" onClick={() => setCompareTickers([])}>Bỏ chọn tất cả</Button>
          {compareTickers.length >= 2 ? (
            <a
              className="text-link"
              href={'#/compare' + query({ companies: compareTickers.join(',') })}
            >
              <ArrowsLeftRight size={15} /> So sánh {compareTickers.length} mã
            </a>
          ) : (
            <span className="muted">Chọn thêm ít nhất 1 mã để so sánh.</span>
          )}
        </div>
      </div>}
      {result.loading || result.error ? <LoadState {...result} /> : <>
        {mobile ? <MobileCompanyRows items={items} selected={compareTickers} onCompare={toggleCompare}/> : <DataTable
          items={items}
          rowKey={row => row.ticker}
          caption="Danh mục doanh nghiệp"
          empty="Không tìm thấy doanh nghiệp phù hợp. Hãy thử mã, tên hoặc bộ lọc khác."
          columns={[
            {
              key: 'ticker',
              label: 'Mã chứng khoán',
              cell: row => <CompanyLink ticker={row.ticker} details={false} year={row.latest_year ?? undefined} />,
            },
            {
              key: 'name',
              label: 'Tên doanh nghiệp',
              cell: row => <>
                <span>{row.name}</span>
                {isFinancialSector(row.entity_type) && (
                  <span className="company-entity-hint">
                    {companyTypes[row.entity_type]} — ngoài phạm vi mô hình phi tài chính
                  </span>
                )}
              </>,
            },
            {
              key: 'exchange',
              label: 'Sàn',
              cell: row => <span className="exchange">{row.exchange}</span>,
            },
            {
              key: 'latest_score',
              label: 'Điểm mới nhất (năm)',
              className: 'numeric',
              cell: row => row.latest_score != null
                ? <span className="company-score-cell">
                    <strong>{score(row.latest_score)}</strong>
                    {row.latest_year != null && <small>({row.latest_year})</small>}
                  </span>
                : <span className="muted">—</span>,
            },
            {
              key: 'risk_level',
              label: 'Mức rủi ro',
              cell: row => isFinancialSector(row.entity_type) && row.risk_level == null
                ? <Badge
                    variant="outline"
                    className="risk-badge unknown"
                    title="Ngân hàng / Chứng khoán / Bảo hiểm — ngoài phạm vi mô hình phi tài chính"
                  >
                    <i aria-hidden />Ngoài phạm vi
                  </Badge>
                : <RiskBadge level={row.risk_level} />,
            },
            {
              key: 'score_delta',
              label: 'Thay đổi so với năm trước',
              className: 'numeric',
              cell: row => <ScoreDelta value={row.score_delta} />,
            },
            {
              key: 'recent_scores',
              label: 'Xu hướng 5 năm',
              cell: row => <ScoreSparkline points={row.recent_scores ?? []} riskLevel={row.risk_level} ticker={row.ticker} />,
            },
            {
              key: 'actions',
              label: 'Thao tác',
              cell: row => {
                const selected = compareTickers.includes(row.ticker)
                return <div className="company-row-actions">
                  <a className="text-link" href={'#/companies/' + encodeURIComponent(row.ticker) + query({ year: row.latest_year })}>
                    Xem hồ sơ
                  </a>
                  <Button
                    type="button"
                    variant="outline"
                    className="company-compare-btn"
                    aria-pressed={selected}
                    disabled={!selected && compareTickers.length >= maxComparisonCompanies}
                    onClick={() => toggleCompare(row.ticker)}
                  >
                    {selected ? 'Đã chọn' : '+ So sánh'}
                  </Button>
                </div>
              },
            },
          ]}
        />}
        {data && <Pagination page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} />}
      </>}
    </Panel>
  </div>
}

function Profile({ ticker }: { ticker: string }) {
  const { api, session } = useSession()
  const [addOpen, setAddOpen] = useState(false)
  const [trackSuccess, setTrackSuccess] = useState('')
  const memberships = useLoad(`memberships/${session?.user.id}/${ticker}`, async signal => {
    const lists = await api<Schema<'WatchlistSummary'>[]>('/api/v1/watchlists', {signal})
    const details = await Promise.all(lists.filter(list=>list.owner_id===session?.user.id).map(list=>api<Schema<'WatchlistDetail'>>('/api/v1/watchlists/'+list.id,{signal})))
    return membershipsFor(details, session!.user.id, ticker)
  })

  useEffect(() => {
    setTrackSuccess('')
  }, [ticker])

  return <>
    <CompanyProfile ticker={ticker} following={Boolean(memberships.data?.length)} followPending={memberships.loading} trackSuccess={trackSuccess} onTrack={() => { setTrackSuccess(''); setAddOpen(true) }} />
    {memberships.error != null && <div role="status" className="page"><p>Chưa kiểm tra được trạng thái theo dõi.</p><Button variant="outline" onClick={memberships.reload}>Thử lại</Button></div>}
    <Dialog open={addOpen} onOpenChange={setAddOpen}>
      {addOpen && <AddToList ticker={ticker} onDone={message => {
        setAddOpen(false)
        memberships.reload()
        if (message) setTrackSuccess(message)
      }} />}
    </Dialog>
  </>
}

function AddToList({ ticker, onDone }: { ticker: string; onDone: (message?: string) => void }) {
  const { api, session } = useSession()
  const [list, setList] = useState('')
  const task = useTask()
  const result = useLoad('my-lists', async signal => {
    const lists=await api<Schema<'WatchlistSummary'>[]>('/api/v1/watchlists',{signal})
    return Promise.all(lists.filter(item=>item.owner_id===session?.user.id).map(item=>api<Schema<'WatchlistDetail'>>('/api/v1/watchlists/'+item.id,{signal})))
  })
  const owned = (result.data ?? []).filter(item => item.owner_id === session?.user.id)
  const following = membershipsFor(owned,session!.user.id,ticker)
  const available = owned.filter(item=>!following.some(member=>member.id===item.id))

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!list) return
    const listName = owned.find(item => String(item.id) === list)?.name
    void task.run(async () => {
      await api('/api/v1/watchlists/' + list + '/items', { method: 'POST', body: { ticker } })
      onDone(listName ? `Đã thêm ${ticker} vào danh sách “${listName}”.` : `Đã thêm ${ticker} vào danh sách theo dõi.`)
    })
  }

  return <DialogContent className="workspace-dialog">
    <DialogHeader><DialogTitle>Theo dõi {ticker}</DialogTitle><DialogDescription>Chọn danh sách của bạn để thêm doanh nghiệp này.</DialogDescription></DialogHeader>
    {following.map(item=><div className="follow-membership" key={item.id}><span>Đang theo dõi trong “{item.name}”</span><Button disabled={task.busy} variant="outline" onClick={()=>void task.run(async()=>{
      const company=item.items.find(row=>row.ticker===ticker)!
      await api(`/api/v1/watchlists/${item.id}/items/${company.company_id}`,{method:'DELETE'})
      onDone(`Đã bỏ ${ticker} khỏi “${item.name}”.`)
    })}>Bỏ theo dõi</Button></div>)}
    {result.loading || result.error ? <LoadState {...result} /> : available.length ? <form className="form-stack" onSubmit={submit}>
      <SelectField label="Danh sách theo dõi" value={list} onChange={event => setList(event.target.value)} required>
        <option value="">Chọn danh sách</option>{available.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </SelectField>
      <Feedback {...task} /><Button className="desk-button" disabled={task.busy || !list} type="submit">Thêm vào danh sách</Button>
    </form> : <div className="form-stack">
      <p className="field-hint">{following.length?'Đã theo dõi trong tất cả danh sách của bạn.':'Bạn chưa có danh sách theo dõi nào.'}</p>
      <a className="text-link" href="#/watchlists" onClick={() => onDone()}>Tạo danh sách theo dõi</a>
    </div>}
    <Feedback {...task}/>
  </DialogContent>
}
