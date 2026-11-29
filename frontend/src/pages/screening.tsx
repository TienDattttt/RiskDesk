import { ArrowsLeftRight, DownloadSimple, FunnelSimple, Plus, Trash, X } from '@phosphor-icons/react'
import { useState, type FormEvent } from 'react'
import { ActionButton, CompanyLink, DataTable, Feedback, LoadState, PageHeading, Pagination, Panel, RiskBadge, Segmented, SelectField, State, type Column } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { query, type Schema } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { metricLabel, number, percent, score } from '@/lib/format'
import { maxComparisonCompanies } from '@/lib/financial'
import { riskLevel } from '@/lib/risk'
import { formatFilterValue, metricUnit, parseFilterValue } from '@/lib/screening'
import { useSession } from '@/lib/session'

const base = '/api/v1/screening'
const pageSize = 20
const operations = [['gte', '≥'], ['gt', '>'], ['lte', '≤'], ['lt', '<'], ['eq', '='], ['between', 'Trong khoảng'], ['in', 'Một trong các giá trị']] as const
const groups = {
  overview: ['score', 'debt_to_assets', 'current_ratio', 'roa'],
  profitability: ['roa', 'net_margin', 'revenue_to_assets', 'ebit_to_assets'],
  balance: ['debt_to_assets', 'equity_to_assets', 'current_ratio', 'quick_ratio', 'interest_to_assets'],
  cash: ['cfo_to_assets', 'cfo_to_liabilities', 'cash_to_assets'],
} as const
const groupOptions = [
  { value: 'overview', label: 'Tổng quan' },
  { value: 'profitability', label: 'Sinh lời' },
  { value: 'balance', label: 'Nợ và thanh khoản' },
  { value: 'cash', label: 'Dòng tiền' },
] as const
type Request = Schema<'FilterRequest'>
type Company = Schema<'ScreeningCompany'>
type Condition = { id: number; metric: string; operator: Schema<'FilterCondition'>['operator']; value: string; end: string }
type Rule = Request['conditions']
type Exchange = NonNullable<Request['exchange']>
const initialRules = { logic: 'AND', conditions: {} } satisfies Pick<Request, 'logic' | 'conditions'>

const presets = [
  { key: 'all', label: 'Tất cả doanh nghiệp', metric: null },
  { key: 'high', label: 'Rủi ro cao', metric: 'score' },
  { key: 'loss', label: 'ROA âm', metric: 'roa' },
  { key: 'cash', label: 'Dòng tiền kinh doanh âm', metric: 'cfo_to_assets' },
  { key: 'liquidity', label: 'Thanh toán hiện hành dưới 1 lần', metric: 'current_ratio' },
] as const

function readConditions(conditions: Rule): Condition[] {
  return Object.entries(conditions).map(([metric, { operator, value }], id) => ({
    id, metric, operator,
    value: Array.isArray(value)
      ? operator === 'between' ? formatFilterValue(metric, value[0]) : value.map(item => formatFilterValue(metric, item)).join('; ')
      : formatFilterValue(metric, value),
    end: Array.isArray(value) && operator === 'between' ? formatFilterValue(metric, value[1]) : '',
  }))
}

function valueOf(company: Company, metric: string) {
  return metric === 'score' ? company.score : company.features[metric] ?? null
}

function renderValue(value: number | null, metric: string) {
  if (metric === 'score') return score(value)
  if (value == null) return '—'
  const unit = metricUnit(metric)
  return unit === '%' ? percent(value * 100) : number(value) + (unit ? ' ' + unit : '')
}

export default function Screening({ initialYear }: { initialYear?: number }) {
  const { api, downloadReport } = useSession()
  const [manualYear, setManualYear] = useState(initialYear)
  const [exchange, setExchange] = useState<Exchange | ''>('')
  const [logic, setLogic] = useState<'AND' | 'OR'>('AND')
  const [conditions, setConditions] = useState<Condition[]>([])
  const [rules, setRules] = useState<Pick<Request, 'logic' | 'conditions'>>(initialRules)
  const [preset, setPreset] = useState<string | null>('all')
  const [savedId, setSavedId] = useState<number | null>(null)
  const [viewName, setViewName] = useState('')
  const [filterError, setFilterError] = useState('')
  const [selected, setSelected] = useState<string[]>([])
  const [group, setGroup] = useState<keyof typeof groups>('overview')
  const [page, setPage] = useState(1)
  const [sort, setSort] = useState({ metric: 'score', order: 'desc' as 'asc' | 'desc' })
  const task = useTask()
  const options = useLoad('screening-options', signal => api<Schema<'ScreeningOptions'>>(base + '/options', { signal }))
  const saved = useLoad('saved-views', signal => api<Schema<'SavedView'>[]>(base + '/views', { signal }))
  const year = manualYear ?? options.data?.years[0]
  const years = [...new Set([...(year ? [year] : []), ...(options.data?.years ?? [])])].sort((a, b) => b - a)
  const supported = options.data?.metrics ?? []
  const metrics = ['score', ...supported]
  const columns = groups[group].filter(key => key === 'score' || supported.includes(key))
  const hasRules = Object.keys(rules.conditions).length > 0
  const filters = year && (hasRules || exchange) ? { year, ...rules, ...(exchange ? { exchange } : {}) } satisfies Request : null
  const rankQuery = query({ year, exchange, page, page_size: pageSize, sort_by: sort.metric, order: sort.order })
  const ranked = useLoad(hasRules ? JSON.stringify(filters) + '/' + savedId : rankQuery, async signal => {
    if (hasRules && filters) {
      const items = await api<Company[]>(savedId ? base + '/views/' + savedId + '/run' : base + '/filter',
        savedId ? { signal } : { method: 'POST', body: filters, signal })
      return { items, total: items.length }
    }
    if (!year) return { items: [], total: 0 }
    return api<Schema<'RankingPage'>>(base + '/ranking' + rankQuery, { signal })
  })

  const rankedItems = ranked.data?.items ?? []
  const items = hasRules ? [...rankedItems].sort((a, b) => {
    if (sort.metric === 'ticker') return (sort.order === 'asc' ? 1 : -1) * a.ticker.localeCompare(b.ticker)
    const first = valueOf(a, sort.metric)
    const second = valueOf(b, sort.metric)
    if (first == null || second == null) return Number(first == null) - Number(second == null) || a.ticker.localeCompare(b.ticker)
    return (sort.order === 'asc' ? first - second : second - first) || a.ticker.localeCompare(b.ticker)
  }).slice((page - 1) * pageSize, page * pageSize) : rankedItems

  function updateRules(next: Pick<Request, 'logic' | 'conditions'>, nextPreset: string | null) {
    setRules(next)
    setPreset(nextPreset)
    setPage(1)
    setSavedId(null)
    setFilterError('')
  }

  function choosePreset(next: typeof presets[number]) {
    const threshold = options.data?.threshold
    if (threshold == null) return
    const entries: Rule = next.metric == null ? {} : {
      [next.metric]: { operator: next.key === 'high' ? 'gte' : 'lt', value: next.key === 'high' ? threshold : next.key === 'liquidity' ? 1 : 0 },
    }
    updateRules({ logic: 'AND', conditions: entries }, next.key)
    setConditions(readConditions(entries))
    setLogic('AND')
  }

  function apply(event: FormEvent) {
    event.preventDefault()
    if (new Set(conditions.map(item => item.metric)).size !== conditions.length) {
      setFilterError('Mỗi chỉ tiêu chỉ được dùng trong một điều kiện.'); return
    }
    const entries: Rule = {}
    for (const item of conditions) {
      const parts = item.operator === 'between' ? [item.value, item.end] : item.operator === 'in' ? item.value.split(';') : [item.value]
      const values = parts.map(value => parseFilterValue(item.metric, value))
      if (values.some(value => value == null)) {
        setFilterError(item.metric === 'score' ? 'Nhập điểm dự báo từ 0 đến 100%.' : 'Nhập số cho ' + metricLabel(item.metric).toLocaleLowerCase('vi-VN') + '.'); return
      }
      const numeric = values as number[]
      if (item.operator === 'between' && numeric[0] > numeric[1]) {
        setFilterError('Giá trị đầu khoảng phải nhỏ hơn hoặc bằng giá trị cuối.'); return
      }
      entries[item.metric] = { operator: item.operator, value: item.operator === 'between' || item.operator === 'in' ? numeric : numeric[0] }
    }
    updateRules({ logic, conditions: entries }, conditions.length > 0 ? null : 'all')
  }

  function openView(view: Schema<'SavedView'>) {
    const savedFilters = view.filters as Request
    updateRules({ conditions: savedFilters.conditions, logic: savedFilters.logic ?? 'AND' }, null)
    setManualYear(savedFilters.year)
    setExchange(savedFilters.exchange ?? '')
    setLogic(savedFilters.logic ?? 'AND')
    setConditions(readConditions(savedFilters.conditions))
    setSavedId(view.id)
  }

  function save(event: FormEvent) {
    event.preventDefault()
    if (!filters || !viewName.trim()) return
    void task.run(async () => {
      await api(base + '/views', { method: 'POST', body: { name: viewName.trim(), filters } })
      setViewName('')
      saved.reload()
    }, 'Đã lưu bộ lọc.')
  }

  function editCondition(id: number, change: Partial<Condition>) {
    setConditions(rows => rows.map(row => row.id === id ? { ...row, ...change } : row))
  }

  const nextMetric = metrics.find(key => !conditions.some(row => row.metric === key))
  const threshold = options.data?.threshold ?? null
  const comparisonPath = '#/compare' + query({ companies: selected.join(','), year })
  const resultsColumns: Column<Company>[] = [
    {
      key: 'comparison', label: <span className="sr-only">Chọn để so sánh</span>,
      cell: row => <input type="checkbox" className="comparison-checkbox" aria-label={'Chọn ' + row.ticker + ' để so sánh'}
        checked={selected.includes(row.ticker)} disabled={!selected.includes(row.ticker) && selected.length >= maxComparisonCompanies}
        onChange={event => {
          const checked = event.target.checked
          setSelected(current => checked ? [...current, row.ticker] : current.filter(item => item !== row.ticker))
        }} />,
    },
    { label: 'Doanh nghiệp', cell: row => <CompanyLink ticker={row.ticker} name={row.name} year={year} /> },
    { label: 'Sàn', cell: row => <span className="exchange">{row.exchange}</span> },
    ...columns.map(key => ({
      label: metricLabel(key), className: 'numeric', cell: (row: Company) =>
        key === 'score' ? <strong>{score(row.score)}</strong> : renderValue(valueOf(row, key), key),
    })),
    ...(group === 'overview' ? [{ label: 'Mức rủi ro', cell: (row: Company) => <RiskBadge level={riskLevel(row.score, threshold)} /> }] : []),
  ]

  return <div className="page screening-workspace">
    <PageHeading title="Sàng lọc doanh nghiệp" description="Tìm doanh nghiệp theo sức khỏe tài chính, thanh khoản và mức rủi ro dự báo."
      actions={filters && <ActionButton disabled={task.busy} onAction={() => void task.run(async () => {
        const report = await api<Schema<'ReportCreated'>>('/api/v1/reports/screening', { method: 'POST', body: { filters } })
        await downloadReport(report.report_id)
      }, 'Đã tải báo cáo Excel.')}><DownloadSimple size={16} /> Xuất Excel</ActionButton>} />
    <Panel title="Bộ lọc">
      {options.loading || options.error ? <LoadState {...options} /> : <>
        <div className="screening-controls">
          <label className="research-year">Năm tài chính
            <SelectField label="Năm tài chính" value={year ?? ''} onChange={event => {
              setManualYear(Number(event.target.value)); setPage(1); setSavedId(null)
            }}>
              {years.length ? years.map(value => <option key={value} value={value}>{value}</option>) : <option value="">Chưa có kỳ</option>}
            </SelectField>
          </label>
          <label className="research-year">Sàn giao dịch
            <SelectField label="Sàn giao dịch" value={exchange} onChange={event => {
              setExchange(event.target.value as Exchange | ''); setPage(1); setSavedId(null)
            }}>
              <option value="">Tất cả sàn</option><option value="HOSE">HOSE</option><option value="HNX">HNX</option>
            </SelectField>
          </label>
        </div>
        <div className="screening-presets" role="group" aria-label="Bộ lọc nhanh">
          {presets.filter(item => item.metric == null || metrics.includes(item.metric)).map(item => <Button key={item.key}
            type="button" className="desk-button" variant="outline" aria-pressed={preset === item.key} onClick={() => choosePreset(item)}>{item.label}</Button>)}
        </div>
        <details className="research-disclosure">
          <summary><FunnelSimple size={16} /> Điều kiện lọc tùy chỉnh {hasRules && <span>· {Object.keys(rules.conditions).length} đang áp dụng</span>}</summary>
          <form className="form-stack" onSubmit={apply}>
            {conditions.length > 1 && <label className="research-year">Kết hợp điều kiện
              <SelectField label="Kết hợp điều kiện" value={logic} onChange={event => setLogic(event.target.value as typeof logic)}>
                <option value="AND">Thỏa tất cả</option><option value="OR">Thỏa ít nhất một</option>
              </SelectField>
            </label>}
            {conditions.map(item => <div className="filter-row" key={item.id}>
              <SelectField label="Chỉ tiêu lọc" value={item.metric} onChange={event => editCondition(item.id, { metric: event.target.value, value: '', end: '' })}>
                {[...new Set([...metrics, item.metric])].map(key => <option key={key} value={key}>{metricLabel(key)}</option>)}
              </SelectField>
              <SelectField label="Phép so sánh" value={item.operator} onChange={event => editCondition(item.id, { operator: event.target.value as Condition['operator'] })}>
                {operations.map(([value, label]) => <option value={value} key={value}>{label}</option>)}
              </SelectField>
              <FilterValue label="Giá trị so sánh" metric={item.metric} value={item.value}
                placeholder={item.operator === 'in' ? '10; 20; 30' : 'Giá trị'} onChange={value => editCondition(item.id, { value })} />
              {item.operator === 'between' && <FilterValue label="Giá trị cuối khoảng" metric={item.metric} value={item.end} placeholder="Đến" onChange={end => editCondition(item.id, { end })} />}
              <Button className="icon-button" type="button" variant="ghost" size="icon" aria-label={'Bỏ điều kiện ' + metricLabel(item.metric)}
                onClick={() => setConditions(rows => rows.filter(row => row.id !== item.id))}><X size={16} /></Button>
            </div>)}
            {conditions.some(item => item.operator === 'in') && <p className="field-hint">Ngăn cách các giá trị bằng dấu chấm phẩy.</p>}
            <Feedback error={filterError} success="" />
            <div className="inline-actions wrap">
              <Button className="desk-button" type="submit" disabled={!year}>Áp dụng điều kiện</Button>
              <Button className="desk-button" type="button" variant="outline" disabled={!nextMetric}
                onClick={() => nextMetric && setConditions(rows => [...rows, { id: 1 + Math.max(-1, ...rows.map(row => row.id)), metric: nextMetric, operator: 'gte', value: '', end: '' }])}><Plus size={16} /> Thêm điều kiện</Button>
            </div>
          </form>
        </details>
      </>}
    </Panel>
    <Feedback {...task} />
    <Panel title="Kết quả sàng lọc" description={year ? 'Năm tài chính ' + year + (exchange ? ' · ' + exchange : '') : undefined} className="table-panel">
      {options.loading || options.error ? <LoadState {...options} /> : year ? <>
        <div className="panel-toolbar screening-results-controls">
          <Segmented label="Nhóm chỉ tiêu" value={group} options={groupOptions} onChange={next => {
            setGroup(next); setPage(1)
            setSort({ metric: groups[next].find(key => metrics.includes(key)) ?? 'ticker', order: 'desc' })
          }} />
          <div className="inline-actions wrap">
            <SelectField label="Sắp xếp theo" value={sort.metric} onChange={event => {
              setSort({ ...sort, metric: event.target.value }); setPage(1)
            }}>
              {columns.map(key => <option key={key} value={key}>{metricLabel(key)}</option>)}
              <option value="ticker">Mã chứng khoán</option>
            </SelectField>
            <SelectField label="Thứ tự sắp xếp" value={sort.order} onChange={event => {
              setSort({ ...sort, order: event.target.value as typeof sort.order }); setPage(1)
            }}>
              <option value="desc">{sort.metric === 'ticker' ? 'Z đến A' : 'Giảm dần'}</option><option value="asc">{sort.metric === 'ticker' ? 'A đến Z' : 'Tăng dần'}</option>
            </SelectField>
          </div>
        </div>
        {selected.length > 0 && <div className="comparison-tray">
          <span role="status">{selected.join(', ')} · {selected.length}/{maxComparisonCompanies}</span>
          <div className="inline-actions wrap">
            {selected.length > 1 ? <a className="text-link" href={comparisonPath}><ArrowsLeftRight size={16} /> So sánh mã đã chọn</a>
              : <span>Chọn thêm một mã để so sánh.</span>}
            <Button className="desk-button" variant="ghost" onClick={() => setSelected([])}>Bỏ chọn</Button>
          </div>
        </div>}
        {ranked.loading || ranked.error ? <LoadState {...ranked} /> : <>
          <DataTable items={items} rowKey={row => row.ticker} caption="Kết quả sàng lọc doanh nghiệp" columns={resultsColumns}
            empty="Không có doanh nghiệp khớp điều kiện. Thử đổi sàn hoặc điều chỉnh bộ lọc." />
          <Pagination page={page} pageSize={pageSize} total={ranked.data?.total ?? 0} onPage={setPage} />
        </>}
      </> : <State title="Chưa có kỳ tài chính để sàng lọc." />}
    </Panel>
    <Panel title="Bộ lọc đã lưu">
      {filters && <form className="inline-actions wrap" onSubmit={save}>
        <Input className="inline-input" aria-label="Tên bộ lọc" placeholder="Tên bộ lọc" maxLength={255} required value={viewName} onChange={event => setViewName(event.target.value)} />
        <Button className="desk-button" type="submit" variant="outline" disabled={task.busy || !viewName.trim()}>Lưu bộ lọc hiện tại</Button>
      </form>}
      {saved.loading || saved.error ? <LoadState {...saved} /> : <DataTable items={saved.data ?? []} rowKey={row => row.id}
        caption="Các bộ lọc đã lưu" empty="Chưa có bộ lọc đã lưu." columns={[
          { label: 'Tên', cell: row => <strong>{row.name}</strong> },
          { label: 'Thao tác', cell: row => <div className="inline-actions">
            <Button className="desk-button" variant="outline" onClick={() => openView(row)}>Áp dụng lại</Button>
            <Button className="icon-button" variant="ghost" size="icon" aria-label={'Xóa bộ lọc ' + row.name} disabled={task.busy} onClick={() => {
              if (!window.confirm('Xóa bộ lọc “' + row.name + '”?')) return
              void task.run(async () => {
                await api(base + '/views/' + row.id, { method: 'DELETE' })
                if (savedId === row.id) setSavedId(null)
                saved.reload()
              }, 'Đã xóa bộ lọc.')
            }}><Trash size={16} /></Button>
          </div> },
        ]} />}
    </Panel>
  </div>
}

function FilterValue({ metric, label, value, placeholder, onChange }: {
  metric: string; label: string; value: string; placeholder: string; onChange: (value: string) => void
}) {
  const unit = metricUnit(metric)
  return <div className="filter-value-with-unit">
    <Input aria-label={label + (unit ? ' (' + unit + ')' : '')} inputMode="decimal" placeholder={placeholder} value={value}
      onChange={event => onChange(event.target.value)} />
    {unit && <span aria-hidden>{unit}</span>}
  </div>
}
