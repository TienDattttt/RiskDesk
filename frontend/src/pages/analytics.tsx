import { ArrowDown, Table } from '@phosphor-icons/react'
import { useMemo, useState } from 'react'
import { CompanyLink, DataTable, Delta, LoadState, PageHeading, Pagination, Panel, RiskBadge, SelectField, State } from '@/components/common'
import { binLabel, MarketTrend, RiskHistogram, ScoreScatter } from '@/components/analytics-charts'
import { Button } from '@/components/ui/button'
import { query, type Schema } from '@/lib/api'
import { useLoad } from '@/lib/async'
import { count, number, percent, score } from '@/lib/format'
import { getFiscalYear, useRoute } from '@/lib/navigation'
import { exposureRate } from '@/lib/risk'
import { useSession } from '@/lib/session'
import { AltmanZone, Provenance } from './analytics-company'

const base = '/api/v1/analytics'
const historyOptions = [5, 8, 12, 20]
const pageSize = 12
type Exchange = 'HOSE' | 'HNX'
type MarketData = Schema<'MarketAnalytics'>

function toAnalytics(params: Record<string, string | number | undefined>) {
  location.hash = '/analytics' + query(params)
}

export default function Analytics() {
  const { params } = useRoute()
  const year = getFiscalYear(params.get('year'))
  const rawYears = Number(params.get('years'))
  const years = historyOptions.includes(rawYears) ? rawYears : 8
  const rawExchange = params.get('exchange')
  const exchange = rawExchange === 'HOSE' || rawExchange === 'HNX' ? rawExchange : undefined

  return <div className="page analytics">
    <PageHeading title="Thị trường doanh nghiệp" description="Xem độ phủ báo cáo và diễn biến rủi ro của doanh nghiệp niêm yết theo sàn." />
    <Market year={year} years={years} exchange={exchange} />
  </div>
}
function Market({ year, years, exchange }: {
  year?: number; years: number; exchange?: Exchange;
}) {
  const { api } = useSession()
  const request = useLoad([year, years, exchange].join('/'), signal =>
    api<MarketData>(base + '/market' + query({ year, years, exchange }), { signal }),
  )
  const data = request.data
  const selected = data?.year ?? year
  const available = [...new Set([...(selected ? [selected] : []), ...(data?.available_years ?? [])])].sort((a, b) => b - a)
  const changeFilter = (nextYear = selected, market = exchange) => toAnalytics({ year: nextYear, years, exchange: market })
  const openCompany = (ticker: string) => { location.hash = '/companies/' + encodeURIComponent(ticker) + query({ tab: 'financials', year: selected }) }

  return <>
    <div className="analytics-toolbar">
      <SelectField label="Số năm lịch sử" value={years} onChange={event => toAnalytics({ year: selected, years: Number(event.target.value), exchange })}>
        {historyOptions.map(item => <option key={item} value={item}>{item} năm</option>)}
      </SelectField>
      <div className="analytics-controls">
        <SelectField label="Năm phân tích" value={selected ?? ''} onChange={event => changeFilter(Number(event.target.value))}>
          {!selected && <option value="">Năm mới nhất</option>}
          {available.map(value => <option key={value} value={value}>{value}</option>)}
        </SelectField>
        <SelectField label="Sàn phân tích" value={exchange ?? ''} onChange={event => {
          const next = event.target.value as Exchange | ''
          toAnalytics({ year: selected, years, exchange: next || undefined })
        }}>
          <option value="">Tất cả sàn</option><option value="HOSE">HOSE</option><option value="HNX">HNX</option>
        </SelectField>
      </div>
    </div>
    {request.loading || request.error ? <Panel title="Thị trường"><LoadState {...request} /></Panel>
      : data?.year ? <MarketStory key={data.year + '/' + exchange + '/' + years}
        data={data} year={data.year} exchange={exchange} onSelectYear={changeFilter} onCompany={openCompany} />
      : <Panel title="Thị trường"><State title="Chưa có kỳ báo cáo trong hệ thống." /></Panel>}
  </>
}

function MarketStory({ data, year, exchange, onSelectYear, onCompany }: {
  data: MarketData; year: number; exchange?: Exchange;
  onSelectYear: (year: number, exchange?: Exchange) => void; onCompany: (ticker: string) => void;
}) {
  const [bin, setBin] = useState<number | null>(null)
  const [contrastsOnly, setContrastsOnly] = useState(false)
  const [advanced, setAdvanced] = useState(false)
  const [sort, setSort] = useState<'ml' | 'z'>('ml')
  const [page, setPage] = useState(1)
  const latest = data.timeline.at(-1)
  const previous = data.timeline.at(-2)
  const share = latest ? exposureRate(latest.high, latest.scored) : null
  const prior = previous ? exposureRate(previous.high, previous.scored) : null
  const difference = share != null && prior != null ? share - prior : null
  const subset = useMemo(() => {
    const range = bin == null ? undefined : data.histogram[bin]
    return data.companies.filter(item => (!contrastsOnly || isContrasting(item))
      && (!range || (item.ml_score != null && item.ml_score >= range.lower
      && (range.upper === 1 ? item.ml_score <= 1 : item.ml_score < range.upper))))
      .sort((a, b) => sort === 'z' ? (a.altman_z ?? Infinity) - (b.altman_z ?? Infinity) || a.ticker.localeCompare(b.ticker)
        : (b.ml_score ?? -1) - (a.ml_score ?? -1) || a.ticker.localeCompare(b.ticker))
  }, [bin, contrastsOnly, data.companies, data.histogram, sort])
  const pairs = data.companies.filter(item => item.ml_score != null && item.altman_z != null).length
  const contrasts = data.companies.filter(isContrasting).length

  function pickBin(next: number | null) {
    setBin(next === bin ? null : next)
    setPage(1)
  }

  function goToTable() {
    const section = document.getElementById('analytics-ranking')
    section?.focus({ preventScroll: true })
    section?.scrollIntoView({ block: 'start' })
  }

  return <>
    <div className="analytics-lead">
      <Panel title="Rủi ro qua các kỳ báo cáo"
        description="Tỷ lệ rủi ro cao trong số doanh nghiệp có dự báo." className="analytics-main-panel">
        {data.timeline.some(item => item.scored) ? <MarketTrend rows={data.timeline} selected={year} showReference={advanced} />
          : <State title="Chưa có điểm trong khoảng năm đã chọn." />}
      </Panel>
      <Panel title={'Độ phủ dữ liệu năm ' + year} description={exchange ?? 'HOSE và HNX'} className="risk-summary-panel market-coverage">
        <dl className="coverage-readout">
          <div><dt>Tỷ lệ rủi ro cao</dt><dd>{share == null ? 'Thiếu dữ liệu' : percent(share)}</dd></div>
          <div><dt>Có dự báo</dt><dd>{count(latest?.scored ?? 0)}<span> / {count(latest?.companies ?? 0)} doanh nghiệp</span></dd></div>
          <div><dt>Có báo cáo tài chính</dt><dd>{count(latest?.reported ?? 0)}<span> / {count(latest?.companies ?? 0)} doanh nghiệp</span></dd></div>
        </dl>
        {difference != null && previous && <div className="analytics-comparison">
          <Delta value={difference} favorable={difference < 0} /> so với {previous.year}
        </div>}

      </Panel>
    </div>

    <Panel title="Rủi ro theo sàn và năm" description="Chọn một ô để xem các doanh nghiệp của sàn và năm tương ứng.">
      <ExchangeHeatmap data={data} year={year} selected={exchange} onSelect={onSelectYear} />
    </Panel>

    <div className="analytics-pair market-details">
      <Panel title="Phân bố điểm dự báo" description="Mỗi cột là một khoảng 10 điểm phần trăm. Chọn khoảng để lọc bảng doanh nghiệp.">
        {latest?.scored ? <RiskHistogram bins={data.histogram} selected={bin} onSelect={pickBin} /> : <State title="Chưa có dự báo trong năm này." />}
        <div className="inline-actions wrap analytics-chart-actions">
          <SelectField label="Khoảng điểm trong bảng" value={bin ?? ''} onChange={event => {
            setBin(event.target.value === '' ? null : Number(event.target.value)); setPage(1)
          }}>
            <option value="">Mọi khoảng điểm</option>{data.histogram.map((item, index) =>
              <option key={item.lower} value={index}>{binLabel(item)} ({count(item.count)})</option>)}
          </SelectField>
          {bin !== null && <a className="text-link" href="#analytics-ranking" onClick={event => {
            event.preventDefault()
            goToTable()
          }}>Xem bảng <ArrowDown size={14} /></a>}
        </div>
      </Panel>
      <Panel title="Đối chiếu chỉ số tham chiếu">
        <details className="research-disclosure" onToggle={event => {
          const open = event.currentTarget.open
          setAdvanced(open)
          if (!open) { setContrastsOnly(false); setSort('ml'); setPage(1) }
        }}>
          <summary>Xem phân tích Altman Z″</summary>
          {advanced && <>
        {pairs ? <ScoreScatter companies={data.companies} low={data.altman.distress_below} high={data.altman.safe_above} onOpen={onCompany} />
          : <State title="Chưa có doanh nghiệp đủ cả hai chỉ số." />}
        <p className="field-hint">{count(pairs)} doanh nghiệp có đủ dữ liệu để đối chiếu. Chọn một điểm để mở báo cáo tài chính.</p>
        {contrasts > 0 && <Button className="desk-button contrast-button" variant="outline" type="button" aria-pressed={contrastsOnly}
          onClick={() => {
            setContrastsOnly(!contrastsOnly); setBin(null); setPage(1); goToTable()
          }}>{contrastsOnly ? 'Hiện toàn bộ doanh nghiệp' : 'Xem ' + count(contrasts) + ' mã có tín hiệu trái chiều'} <ArrowDown size={15} /></Button>}
          </>}
        </details>
      </Panel>
    </div>

    <section id="analytics-ranking" tabIndex={-1} className="analytics-ranking">
      <Panel title="Doanh nghiệp theo kỳ báo cáo" description={[
        contrastsOnly ? 'Dự báo rủi ro cao và Altman Z″ trong vùng an toàn.' : null,
        bin == null ? null : 'Khoảng điểm dự báo ' + binLabel(data.histogram[bin]) + '.',
      ].filter(Boolean).join(' ') || 'Xem điểm của từng doanh nghiệp và mở báo cáo theo mã.'} className="table-panel"
        action={<SelectField label="Sắp xếp bảng phân tích" value={sort} onChange={event => {
          setSort(event.target.value as typeof sort); setPage(1)
        }}><option value="ml">Điểm dự báo cao trước</option>{advanced && <option value="z">Altman Z″ thấp trước</option>}</SelectField>}>
        <DataTable items={subset.slice((page - 1) * pageSize, page * pageSize)} rowKey={row => row.ticker} caption="Các doanh nghiệp trong mẫu phân tích" columns={[
          { label: 'Doanh nghiệp', cell: row => <CompanyLink ticker={row.ticker} name={row.name} year={year} /> },
          { label: 'Sàn', cell: row => <span className="exchange">{row.exchange}</span> },
          { label: 'Điểm dự báo', className: 'numeric', cell: row => score(row.ml_score) },
          { label: 'Mức rủi ro', cell: row => <RiskBadge level={row.risk_level} /> },
          ...(advanced ? [
            { label: 'Altman Z″', className: 'numeric', cell: (row: Schema<'AnalyticsCompanyPoint'>) => number(row.altman_z) },
            { label: 'Vùng Altman', cell: (row: Schema<'AnalyticsCompanyPoint'>) => <AltmanZone zone={row.altman_zone} /> },
          ] : []),
          { label: 'Báo cáo', cell: row => <Button className="desk-button" variant="ghost" type="button"
            aria-label={'Báo cáo tài chính ' + row.ticker} onClick={() => onCompany(row.ticker)}><Table size={16} /> Xem</Button> },
        ]} />
        <Pagination page={page} pageSize={pageSize} total={subset.length} onPage={setPage} />
      </Panel>
    </section>
    <Provenance source={data.source} />
  </>
}

function isContrasting(point: Schema<'AnalyticsCompanyPoint'>) {
  return point.risk_level === 'high' && point.altman_zone === 'safe'
}

function ExchangeHeatmap({ data, year, selected, onSelect }: {
  data: MarketData; year: number; selected?: Exchange; onSelect: (year: number, exchange?: Exchange) => void;
}) {
  const history = new Map(data.exchange_history.map(row => [row.exchange + '/' + row.year, row]))
  const exchanges: Exchange[] = selected ? [selected] : ['HOSE', 'HNX']
  return <div className="heatmap-scroll" role="region" aria-label="Rủi ro theo sàn và năm và năm" tabIndex={0}>
    <table className="heatmap">
      <caption className="sr-only">Tỷ lệ rủi ro cao theo sàn và năm</caption>
      <thead><tr><th scope="col">Sàn</th>{data.timeline.map(row => <th key={row.year} scope="col">{row.year}</th>)}</tr></thead>
      <tbody>{exchanges.map(exchange => <tr key={exchange}>
        <th scope="row">{exchange}</th>
        {data.timeline.map(({ year: period }) => {
          const item = history.get(exchange + '/' + period)
          const ratio = item ? exposureRate(item.high, item.scored) : null
          return <td key={period}>{item && ratio != null
            ? <button type="button" className="heatmap-cell" data-active={year === period && selected === exchange}
              style={{ background: 'color-mix(in srgb, var(--heat-color) ' + Math.min(48, 8 + ratio * 1.25) + '%, var(--surface))' }}
              aria-label={exchange + ' ' + period + ': ' + percent(ratio) + ', ' + count(item.high) + ' trên ' + count(item.scored) + ' doanh nghiệp'}
              onClick={() => onSelect(period, exchange)}><strong>{percent(ratio)}</strong><small>{count(item.high)}/{count(item.scored)}</small></button>
            : <span className="heatmap-empty" title="Chưa có dự báo">–</span>}</td>
        })}
      </tr>)}</tbody>
    </table>
  </div>
}
