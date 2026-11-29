import { DownloadSimple, MagnifyingGlass, Plus, X } from '@phosphor-icons/react'
import { useEffect, useState, type FormEvent } from 'react'
import { ActionButton, CompanyLink, DataTable, LoadState, PageHeading, Panel, RiskBadge, Segmented, SelectField, State, type Column } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { ApiError, query, type Schema } from '@/lib/api'
import { useLoad } from '@/lib/async'
import { comparisonTickers, financialNames, keyRatios, maxComparisonCompanies, sameScoreBasis, statementFields, statementNames, yearOverYear, type Amount } from '@/lib/financial'
import { billions, downloadBlob, number, percent, score } from '@/lib/format'
import { getFiscalYear, useRoute } from '@/lib/navigation'
import { riskLabels, toCsv } from '@/lib/risk'
import { useSession } from '@/lib/session'

type ComparedCompany = { ticker: string; data: Schema<'CompanyAnalytics'> | null }
type Cell = { value: number | string | null; label: string }
type Metric = { name: string; read: (company: ComparedCompany, year: number) => Cell }

const atYear = (company: ComparedCompany, year: number) => company.data?.years.find(row => row.year === year)
const pivot = (tickers: string[], year?: number) => { location.hash = '/compare' + query({ companies: tickers.join(','), year }) }
const cell = (value: number | null | undefined, unit: 'amount' | '%' | 'lần'): Cell => value == null ? { value: null, label: '—' } : ({
  value: unit === '%' ? value * 100 : value,
  label: unit === 'amount' ? billions(value) : unit === '%' ? percent(value * 100) : number(value) + ' lần',
})
const financialRows = (fields: readonly Amount[]): Metric[] => fields.map(key => ({
  name: financialNames[key],
  read: (company, year) => cell(atYear(company, year)?.financials?.[key], 'amount'),
}))
const overviewFields = ['revenue', 'gross_profit', 'net_income', 'total_assets', 'liabilities', 'equity', 'cfo'] as const
type StatementTab = 'overview' | keyof typeof statementNames
const statementTabs = [{ value: 'overview', label: 'Tóm tắt' } as const,
  ...Object.entries(statementNames).map(([value, label]) => ({ value: value as StatementTab, label }))]
const ratioRows: Metric[] = [
  {
    name: 'Tăng trưởng doanh thu (%)',
    read: (company, year) => cell(yearOverYear(atYear(company, year)?.financials?.revenue, atYear(company, year - 1)?.financials?.revenue), '%'),
  },
  ...keyRatios.map(item => ({
    name: item.label + ' (' + item.unit + ')',
    read: (company: ComparedCompany, year: number) => cell(item.value(atYear(company, year)?.financials), item.unit),
  })),
]

export default function Compare() {
  const { api } = useSession()
  const [statement, setStatement] = useState<StatementTab>('overview')
  const { params } = useRoute()
  const tickers = comparisonTickers(params.get('companies') ?? '')
  const requestedYear = getFiscalYear(params.get('year'))
  const selection = tickers.join(',')
  const result = useLoad(selection, signal => Promise.all(tickers.map(async (ticker): Promise<ComparedCompany> => {
    try {
      const data = await api<Schema<'CompanyAnalytics'>>('/api/v1/analytics/companies/' + encodeURIComponent(ticker) + '?years=20', { signal })
      return { ticker, data }
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return { ticker, data: null }
      throw error
    }
  })))
  const companies = result.data ?? []
  const valid = companies.filter(company => company.data)
  const periods = [...new Set(companies.flatMap(company => company.data?.years.map(row => row.year) ?? []))].sort((a, b) => b - a)
  const commonYear = periods.find(value => valid.every(company => atYear(company, value)?.financials != null))
  const year = requestedYear ?? commonYear ?? periods[0]
  const available = [...new Set([...periods, ...(year ? [year] : [])])].sort((a, b) => b - a)
  const current = year ? companies.flatMap(company => atYear(company, year) ?? []) : []
  const aligned = sameScoreBasis(current)
  const dataCount = current.filter(row => row.financials != null).length
  const missing = companies.filter(company => company.data == null).map(company => company.ticker)
  const forecastRows: Metric[] = [
    {
      name: 'Mức rủi ro',
      read: (company, period) => {
        const level = atYear(company, period)?.risk_level
        return { value: level ? riskLabels[level] : null, label: level ? riskLabels[level] : '—' }
      },
    },
    ...(aligned ? [{
      name: 'Điểm dự báo (%)',
      read: (company: ComparedCompany, period: number) => {
        const value = atYear(company, period)?.ml_score
        return { value: value == null ? null : value * 100, label: score(value) }
      },
    }] : []),
  ]

  function exportComparison() {
    if (year == null) return
    const amounts = financialRows(Object.values(statementFields).flat())
    const rows = toCsv([
      ['Năm tài chính', year],
      ['Chỉ tiêu', ...tickers],
      ...amounts.map(row => [row.name + ' (VND)', ...companies.map(company => row.read(company, year).value)]),
      ...[...ratioRows, ...forecastRows].map(row => [row.name, ...companies.map(company => row.read(company, year).value)]),
    ])
    downloadBlob(new Blob(['\uFEFF', rows], { type: 'text/csv;charset=utf-8' }), 'so-sanh-' + year + '-' + tickers.join('-') + '.csv')
  }

  return <div className="page compare-workspace">
    <PageHeading title="So sánh doanh nghiệp" description="Đặt báo cáo tài chính và dự báo rủi ro cạnh nhau trong cùng một năm."
      actions={valid.length >= 2 && current.length > 0 && <ActionButton onAction={exportComparison}><DownloadSimple size={16} /> Tải CSV</ActionButton>} />
    <Panel title="Chọn doanh nghiệp" description={'Tối đa ' + maxComparisonCompanies + ' mã trên HOSE và HNX.'}
      action={available.length > 0 && <label className="research-year">Năm tài chính
        <SelectField label="Năm tài chính so sánh" value={year ?? ''} onChange={event => pivot(tickers, Number(event.target.value))}>
          {available.map(value => <option key={value} value={value}>{value}</option>)}
        </SelectField>
      </label>}>
      {tickers.length > 0 && <ul className="comparison-selection" aria-label="Doanh nghiệp đã chọn">
        {tickers.map(ticker => <li key={ticker}>
          <strong>{ticker}</strong>
          <Button className="icon-button" variant="ghost" size="icon" aria-label={'Bỏ ' + ticker}
            onClick={() => pivot(tickers.filter(item => item !== ticker), requestedYear)}><X size={15} /></Button>
        </li>)}
      </ul>}
      {tickers.length < maxComparisonCompanies && <CompareSearch key={selection} selected={tickers}
        onAdd={ticker => pivot([...tickers, ticker], requestedYear)} />}
      {missing.length > 0 && <p className="feedback error" role="status">Không tìm thấy mã {missing.join(', ')}. Bạn có thể bỏ mã và tìm theo tên doanh nghiệp.</p>}
    </Panel>
    {tickers.length >= 2 && (result.loading || result.error)
      ? <Panel title="Kết quả so sánh"><LoadState {...result} /></Panel>
      : valid.length < 2
        ? <Panel title="Kết quả so sánh"><State title="Chọn ít nhất hai doanh nghiệp để so sánh." /></Panel>
        : year == null || !current.length
          ? <Panel title="Kết quả so sánh"><State title="Chưa có dữ liệu trong năm đã chọn.">Chọn một năm tài chính khác để xem kết quả.</State></Panel>
          : <>
            <Panel title={'Số liệu tài chính năm ' + year} description={'Tỷ đồng · Có báo cáo của ' + dataCount + '/' + tickers.length + ' doanh nghiệp'}
              className="comparison-table table-panel">
              <div className="panel-toolbar"><Segmented label="Nhóm báo cáo so sánh" options={statementTabs} value={statement} onChange={setStatement} /></div>
              <p className="field-hint comparison-scroll-hint">Vuốt bảng sang trái để xem các mã còn lại.</p>
              <CompareTable caption="So sánh báo cáo tài chính theo năm, tỷ đồng"
                metrics={financialRows(statement === 'overview' ? overviewFields : statementFields[statement])} companies={companies} year={year} />
            </Panel>
            <Panel title="Chỉ số tài chính và dự báo rủi ro"
              description={aligned ? undefined : 'Điểm dự báo được tính theo các phương pháp khác nhau. Bảng hiển thị mức rủi ro của từng doanh nghiệp.'}
              className="comparison-table table-panel">
              <CompareTable caption="So sánh chỉ số tài chính và dự báo rủi ro" metrics={[...ratioRows, ...forecastRows]}
                companies={companies} year={year} showRiskBadges />
            </Panel>
          </>}
  </div>
}

function CompareTable({ companies, metrics, year, caption, showRiskBadges }: {
  companies: ComparedCompany[]; metrics: Metric[]; year: number; caption: string; showRiskBadges?: boolean
}) {
  const columns: Column<Metric>[] = [
    { label: 'Chỉ tiêu', cell: row => <strong>{row.name}</strong> },
    ...companies.map(company => ({
      key: company.ticker,
      label: company.data ? <CompanyLink ticker={company.ticker} year={year} name={company.data.company.name} /> : company.ticker,
      className: 'numeric',
      cell: (row: Metric) => showRiskBadges && row.name === 'Mức rủi ro'
        ? <RiskBadge level={atYear(company, year)?.risk_level} /> : row.read(company, year).label,
    })),
  ]
  return <DataTable items={metrics} rowKey={row => row.name} columns={columns} caption={caption} />
}

function CompareSearch({ selected, onAdd }: { selected: string[]; onAdd: (ticker: string) => void }) {
  const { api } = useSession()
  const [input, setInput] = useState('')
  const [search, setSearch] = useState('')
  useEffect(() => {
    const timer = window.setTimeout(() => setSearch(input.trim()), 220)
    return () => window.clearTimeout(timer)
  }, [input])
  const result = useLoad(search, async signal => search ? (await api<Schema<'CompanyList'>>(
    '/api/v1/companies' + query({ search, page_size: 8 }), { signal },
  )).items : [])
  const matches = (result.data ?? []).filter(item => !selected.includes(item.ticker))
  const best = search === input.trim() ? matches.find(item => item.ticker === search.toUpperCase()) ?? (matches.length === 1 ? matches[0] : undefined) : undefined

  function add(event: FormEvent) {
    event.preventDefault()
    if (best) onAdd(best.ticker)
  }

  return <>
    <form className="inline-actions wrap" onSubmit={add}>
      <div className="search-input"><MagnifyingGlass size={18} aria-hidden />
        <Input aria-label="Tìm doanh nghiệp để so sánh" placeholder="Nhập mã hoặc tên doanh nghiệp" value={input} maxLength={120} onChange={event => setInput(event.target.value)} />
      </div>
      <Button className="desk-button" type="submit" disabled={!best}><Plus size={16} /> Thêm mã</Button>
    </form>
    {search && search === input.trim() && (result.loading || result.error ? <LoadState {...result} /> : matches.length ? <ul className="analytics-company-options">
      {matches.map(item => <li key={item.ticker}><Button variant="outline" className="desk-button"
        onClick={() => onAdd(item.ticker)}><strong>{item.ticker}</strong>{item.name !== item.ticker && <span>{item.name}</span>}<small>{item.exchange}</small></Button></li>)}
    </ul> : <p className="field-hint" role="status">{result.data?.length ? 'Doanh nghiệp tìm thấy đã được chọn.' : 'Không tìm thấy doanh nghiệp phù hợp.'}</p>)}
  </>
}
