import { ArrowRight, ArrowsLeftRight, CalendarBlank, DownloadSimple, SlidersHorizontal } from '@phosphor-icons/react'
import { useState } from 'react'
import { ActionButton, CompanyLink, DataTable, Delta, LoadState, PageHeading, Panel, RiskBadge, Segmented, SelectField, State } from '@/components/common'
import { HistoryChart } from '@/components/charts'
import { Progress } from '@/components/ui/progress'
import { Separator } from '@/components/ui/separator'
import { Skeleton } from '@/components/ui/skeleton'
import { query, type Schema } from '@/lib/api'
import { useLoad } from '@/lib/async'
import { count, downloadBlob, metricLabel, percent, score, signed } from '@/lib/format'
import { exposureRate, riskLabels, toCsv } from '@/lib/risk'
import { useSession } from '@/lib/session'

const endpoint = '/api/v1/portfolio'
const levelOrder = ['low', 'medium', 'high'] as const
const movementOptions = [{ value: 'worse', label: 'Tăng rủi ro' }, { value: 'better', label: 'Giảm rủi ro' }] as const
const periodOptions = [{ value: '5', label: '5 năm' }, { value: '10', label: '10 năm' }] as const

function RiskSummary({ data }: { data: Schema<'Summary'> }) {
  const change = data.delta?.total_companies
  const previousYear = data.previous_year?.year
  return <>
    <div className="coverage">
      <strong>{count(data.total_companies)}</strong>
      <div className="coverage-meta">
        <span>Doanh nghiệp có dự báo</span>
        {change != null && previousYear != null && <span><b>{signed(change, count)}</b> so với {previousYear}</span>}
      </div>
    </div>
    <Separator className="risk-divider" />
    <ul className="risk-summary-list">
      {(['high', 'medium', 'low'] as const).map(level => {
        const amount = data.risk_levels[level]?.count ?? 0
        const share = data.risk_levels[level]?.percent ?? 0
        const difference = data.delta?.risk_levels[level]?.percentage_points
        return <li className="risk-summary-item" key={level}>
          <div className="risk-summary-label">
            <span><i className={'legend-dot ' + level} aria-hidden />{riskLabels[level]}</span>
            <span><span aria-label={count(amount) + ' doanh nghiệp'}>{count(amount)}</span><b>{percent(share)}</b></span>
          </div>
          <Progress className={'risk-progress ' + level} value={share} aria-label={'Tỷ trọng rủi ro ' + riskLabels[level].toLowerCase()} aria-hidden />
          {difference != null && previousYear != null && <div className="risk-summary-delta">
            <Delta value={difference} favorable={level === 'high' ? difference < 0 : level === 'low' ? difference > 0 : undefined} />
            <span>so với {previousYear}</span>
          </div>}
        </li>
      })}
    </ul>
  </>
}

function YearControl({ years, year, onChange }: { years: number[]; year: number | undefined; onChange: (value: number | undefined) => void }) {
  return <div className="year-control">
    <CalendarBlank size={17} aria-hidden />
    <span>Năm tài chính</span>
    <SelectField label="Năm tài chính" value={year ?? ''} onChange={event => onChange(event.target.value ? Number(event.target.value) : undefined)}>
      {!year && <option value="">Mới nhất</option>}
      {years.map(value => <option key={value} value={value}>{value}</option>)}
    </SelectField>
  </div>
}

function WidgetPlaceholder() {
  return <div className="widget-placeholder" role="status">
    <span className="sr-only">Đang tải dữ liệu</span>
    <Skeleton /><Skeleton /><Skeleton />
  </div>
}

function Movers({ year }: { year: number | undefined }) {
  const { api } = useSession()
  const [direction, setDirection] = useState<'worse' | 'better'>('worse')
  const result = useLoad(year + '/' + direction, async signal =>
    (await api<Schema<'Movers'>>(endpoint + '/movers' + query({ year, direction, limit: 5, same_basis: true }), { signal })).items
  )
  return <Panel title="Biến động rủi ro" description={year ? 'So với ' + (year - 1) + ' · Cùng cách tính điểm' : 'So với năm tài chính liền trước'}
    action={<Segmented label="Chiều biến động" value={direction} options={movementOptions} onChange={setDirection} />} className="table-panel movers-panel">
    {result.loading || result.error ? <LoadState {...result} /> : <DataTable items={result.data ?? []} caption="Doanh nghiệp có điểm thay đổi nhiều nhất"
      empty="Chưa có biến động cùng cơ sở tính điểm để đối chiếu." rowKey={row => row.ticker} columns={[
      { label: 'Doanh nghiệp', cell: row => <CompanyLink ticker={row.ticker} name={row.name} year={year} /> },
      { label: 'Điểm kỳ này', className: 'numeric', cell: row => <strong>{score(row.score)}</strong> },
      { label: 'Thay đổi', className: 'numeric', cell: row => <Delta value={row.delta * 100} favorable={row.delta < 0} /> },
      { label: 'Mức rủi ro', cell: row => <RiskBadge level={row.risk_level} /> },
      { label: 'Điểm năm trước', className: 'numeric', cell: row => score(row.previous_score) },
      { label: 'Sàn', cell: row => <span className="exchange">{row.exchange}</span> },
    ]} />}
    <div className="panel-footer">
      <a className="text-link" href={'#/screening' + query({ year })}>Mở bảng sàng lọc <ArrowRight size={15} /></a>
    </div>
  </Panel>
}

function Groups({ year }: { year: number | undefined }) {
  const { api } = useSession()
  const [grouping, setGrouping] = useState<'exchange' | 'size_bucket' | 'industry'>('exchange')
  const result = useLoad(year + '/' + grouping, async signal => {
    if (grouping === 'industry') {
      const data = await api<Schema<'Heatmap'>>(endpoint + '/sector-heatmap' + query({ year }), { signal })
      return { groups: data.groups, fallback: data.fallback_reason === 'no_industry_data' }
    }
    const data = await api<Schema<'Distribution'>>(endpoint + '/distribution' + query({ year, group_by: grouping }), { signal })
    return { groups: data.groups, fallback: false }
  })
  return <Panel title="Rủi ro theo nhóm" description={result.data?.fallback ? 'Dữ liệu ngành còn thiếu. Đang hiển thị theo nhóm quy mô.' : 'Tỷ trọng tính trên số doanh nghiệp đã chấm điểm trong từng nhóm.'}
    action={<SelectField label="Phân nhóm rủi ro" value={grouping} onChange={event => setGrouping(event.target.value as typeof grouping)}>
      <option value="exchange">Theo sàn</option><option value="size_bucket">Theo quy mô</option><option value="industry">Theo ngành</option>
    </SelectField>} className="group-panel">
    {result.loading || result.error ? <LoadState {...result} /> : result.data?.groups.length ? <ul className="group-list">
      {result.data.groups.map(item => <li key={item.group ?? '_'} className="group-item">
        <div className="group-line">
          <strong>{item.group ? metricLabel(item.group) : 'Chưa phân nhóm'}</strong>
          <span>{count(item.total_companies)} doanh nghiệp</span>
        </div>
        <div className="stack-bar" aria-hidden>{levelOrder.map(level => <span key={level} className={level} style={{ width: (item.risk_levels[level]?.percent ?? 0) + '%' }} />)}</div>
        <dl className="group-values">{levelOrder.map(level => <div key={level}>
          <dt><i className={'legend-dot ' + level} aria-hidden />{riskLabels[level]}</dt>
          <dd>{percent(item.risk_levels[level]?.percent ?? 0)}</dd>
        </div>)}</dl>
      </li>)}
    </ul> : <State title="Chưa có dữ liệu theo nhóm." />}
  </Panel>
}

export default function Dashboard() {
  const { api } = useSession()
  const [requestedYear, setYear] = useState<number>()
  const [period, setPeriod] = useState<'5' | '10'>('5')
  const summary = useLoad(String(requestedYear), signal => api<Schema<'Summary'>>(endpoint + '/summary' + query({ year: requestedYear }), { signal }))
  const trend = useLoad('trend', signal => api<Schema<'Trend'>>(endpoint + '/trend?years=20', { signal }).then(result => result.items))
  const year = requestedYear ?? summary.data?.year ?? undefined
  const years = [...new Set([...(year === undefined ? [] : [year]), ...(trend.data ?? []).filter(row => row.total_companies > 0).map(row => row.year)])].sort((a, b) => b - a)
  const data = summary.data
  const points = (trend.data ?? []).filter(item => !year || item.year <= year).slice(-Number(period)).map(item => ({
    year: item.year, value: exposureRate(item.high_risk_count, item.total_companies), count: item.high_risk_count, total: item.total_companies,
  }))
  const latest = points.at(-1)
  const change = data?.delta?.risk_levels.high?.percentage_points

  function exportSummary() {
    if (!data || !year) return
    const csv = toCsv([
      ['Năm tài chính', 'Mức rủi ro', 'Số doanh nghiệp', 'Tỷ lệ (%)'],
      ...levelOrder.map(level => [year, riskLabels[level], data.risk_levels[level]?.count ?? 0, data.risk_levels[level]?.percent ?? 0]),
    ])
    downloadBlob(new Blob(['\uFEFF', csv], { type: 'text/csv;charset=utf-8' }), 'tong-quan-rui-ro-' + year + '.csv')
  }

  return <div className="page dashboard">
    <PageHeading title="Tổng quan doanh nghiệp" description="Dữ liệu tài chính và dự báo rủi ro kiệt quệ của doanh nghiệp niêm yết trên HOSE và HNX."
      actions={<><YearControl years={years} year={year} onChange={setYear} /><ActionButton disabled={!data?.total_companies || summary.loading} onAction={exportSummary}><DownloadSimple size={16} /> Xuất CSV</ActionButton></>} />
    <div className="dashboard-research inline-actions wrap">
      <a className="text-link" href={'#/screening' + query({ year })}><SlidersHorizontal size={17} /> Sàng lọc doanh nghiệp</a>
      <a className="text-link" href={'#/compare' + query({ year })}><ArrowsLeftRight size={17} /> So sánh doanh nghiệp</a>
      <a className="text-link" href={'#/analytics' + query({ year })}>Xem độ phủ dữ liệu <ArrowRight size={15} /></a>
    </div>
    <div className="dashboard-grid">
      <Panel title="Xu hướng rủi ro cao" description="Tỷ lệ doanh nghiệp rủi ro cao qua các năm tài chính" className="trend-panel"
        action={<Segmented label="Giai đoạn xu hướng" value={period} options={periodOptions} onChange={setPeriod} />}>
        {trend.loading ? <WidgetPlaceholder /> : trend.error ? <LoadState {...trend} /> : points.some(point => point.value !== null) ? <>
            <div className="chart-summary">
              <strong>{percent(latest?.value)}</strong>
              {change != null && data?.previous_year?.year != null && <div className="chart-comparison">
                <Delta value={change} favorable={change < 0} /><span>so với {data.previous_year.year}</span>
              </div>}
            </div>
            <HistoryChart points={points} label="Tỷ lệ doanh nghiệp rủi ro cao theo năm tài chính" />
            <div className="chart-foot"><i className="legend-dot trend" aria-hidden />{latest?.count != null && latest.total
              ? count(latest.count) + ' / ' + count(latest.total) + ' doanh nghiệp rủi ro cao'
              : 'Tỷ lệ rủi ro cao'}</div>
          </> : <State title="Chưa có dữ liệu xu hướng cho giai đoạn này." />}
      </Panel>
      <Panel title="Phân bố rủi ro" description={year ? 'Năm tài chính ' + year : 'Cơ cấu theo mức rủi ro'} className="risk-summary-panel">
        {summary.loading ? <WidgetPlaceholder /> : summary.error ? <LoadState {...summary} /> : data?.total_companies
          ? <RiskSummary data={data} />
          : <State title="Chưa có điểm trong năm này." />}
      </Panel>
    </div>
    <div className="dashboard-grid dashboard-lower">
      <Movers year={year} />
      <Groups year={year} />
    </div>
  </div>
}
