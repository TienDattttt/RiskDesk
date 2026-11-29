import { ArrowsLeftRight, MagnifyingGlass } from '@phosphor-icons/react'
import { useEffect, useState, type FormEvent } from 'react'
import CompanyProfile from './company-profile'
import { CompanyLink, DataTable, Feedback, LoadState, PageHeading, Panel, Pagination, SelectField } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { query, type Schema } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { useSession } from '@/lib/session'

const base = '/api/v1/companies'
const pageSize = 20

export default function Companies({ ticker }: { ticker?: string }) {
  return ticker ? <Profile ticker={ticker} /> : <CompanyDirectory />
}

function CompanyDirectory() {
  const { api } = useSession()
  const [input, setInput] = useState('')
  const [search, setSearch] = useState('')
  const [exchange, setExchange] = useState('')
  const [page, setPage] = useState(1)

  useEffect(() => {
    const timer = window.setTimeout(() => { setSearch(input.trim()); setPage(1) }, 240)
    return () => window.clearTimeout(timer)
  }, [input])

  const companyQuery = query({ search, exchange, page, page_size: pageSize })
  const result = useLoad(companyQuery, signal => api<Schema<'CompanyList'>>(base + companyQuery, { signal }))

  return <div className="page">
    <PageHeading title="Doanh nghiệp" description="Tra cứu báo cáo tài chính và dự báo rủi ro của doanh nghiệp niêm yết." actions={<a className="text-link" href="#/compare"><ArrowsLeftRight size={17} /> So sánh doanh nghiệp</a>} />
    <Panel title="Danh mục doanh nghiệp" className="table-panel">
      <div className="panel-toolbar">
        <label className="search-input"><MagnifyingGlass size={18} aria-hidden /><Input aria-label="Tìm mã hoặc tên doanh nghiệp" placeholder="Tìm mã hoặc tên doanh nghiệp" value={input} maxLength={120} onChange={event => setInput(event.target.value)} /></label>
        <SelectField label="Sàn giao dịch" value={exchange} onChange={event => { setExchange(event.target.value); setPage(1) }}>
          <option value="">Tất cả sàn</option><option value="HOSE">HOSE</option><option value="HNX">HNX</option>
        </SelectField>
      </div>
      {result.loading || result.error ? <LoadState {...result} /> : <>
        <DataTable items={result.data?.items ?? []} rowKey={row => row.ticker} caption="Danh mục doanh nghiệp" empty="Không tìm thấy doanh nghiệp." columns={[
          { label: 'Mã chứng khoán', cell: row => <CompanyLink ticker={row.ticker} details={false} /> },
          { label: 'Tên doanh nghiệp', cell: row => row.name },
          { label: 'Sàn', cell: row => <span className="exchange">{row.exchange}</span> },
        ]} />
        {result.data && <Pagination page={result.data.page} pageSize={result.data.page_size} total={result.data.total} onPage={setPage} />}
      </>}
    </Panel>
  </div>
}

function Profile({ ticker }: { ticker: string }) {
  const [addOpen, setAddOpen] = useState(false)
  return <>
    <CompanyProfile ticker={ticker} onTrack={() => setAddOpen(true)} />
    <Dialog open={addOpen} onOpenChange={setAddOpen}>{addOpen && <AddToList ticker={ticker} onDone={() => setAddOpen(false)} />}</Dialog>
  </>
}
function AddToList({ ticker, onDone }: { ticker: string; onDone: () => void }) {
  const { api, session } = useSession()
  const [list, setList] = useState('')
  const task = useTask()
  const result = useLoad('my-lists', signal => api<Schema<'WatchlistSummary'>[]>('/api/v1/watchlists', { signal }))
  const owned = (result.data ?? []).filter(item => item.owner_id === session?.user.id)

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!list) return
    void task.run(async () => {
      await api('/api/v1/watchlists/' + list + '/items', { method: 'POST', body: { ticker } })
      onDone()
    })
  }

  return <DialogContent className="workspace-dialog">
    <DialogHeader><DialogTitle>Theo dõi {ticker}</DialogTitle><DialogDescription>Chọn danh sách bạn sở hữu.</DialogDescription></DialogHeader>
    {result.loading || result.error ? <LoadState {...result} /> : owned.length ? <form className="form-stack" onSubmit={submit}>
      <SelectField label="Danh sách theo dõi" value={list} onChange={event => setList(event.target.value)} required>
        <option value="">Chọn danh sách</option>{owned.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </SelectField>
      <Feedback {...task} /><Button className="desk-button" disabled={task.busy || !list} type="submit">Thêm vào danh sách</Button>
    </form> : <a className="text-link" href="#/watchlists" onClick={onDone}>Tạo danh sách theo dõi</a>}
  </DialogContent>
}
