import { ArrowRight, ArrowsLeftRight, CalendarBlank, DownloadSimple, Info, SlidersHorizontal } from '@phosphor-icons/react'
import { useEffect, useState } from 'react'
import {
  ActionButton,
  CompanyLink,
  DataTable,
  Delta,
  KpiStrip,
  LoadState,
  PageHeading,
  Panel,
  RiskBadge,
  Segmented,
  SelectField,
  State,
  type KpiStripItem,
} from '@/components/common'
import { HistoryChart, RiskBandStackedTrend, RiskMigrationMatrix } from '@/components/charts'
import { ScoreDelta } from '@/components/company/ScoreDelta'
import { TransitionBadge } from '@/components/market/TransitionBadge'
import { computeTrendCallout } from '@/components/market/helpers'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { Separator } from '@/components/ui/separator'
import { Skeleton } from '@/components/ui/skeleton'
import { query, type Schema } from '@/lib/api'
import { useLoad } from '@/lib/async'
import { count, downloadBlob, metricLabel, percent, points, score, signed } from '@/lib/format'
import { exposureRate, riskLabels, toCsv } from '@/lib/risk'
import { useSession } from '@/lib/session'
import { MobileQuickActions, MobileRiskHero } from '@/components/mobile-shell'
import { MobileNotableCompanies } from '@/components/mobile-company-list'
import { useIsMobile } from '@/hooks/use-mobile'
import '@/styles/market.css'

const endpoint = '/api/v1/portfolio'
const levelOrder = ['low', 'medium', 'high'] as const
const movementOptions = [{ value: 'worse', label: 'Tăng rủi ro' }, { value: 'better', label: 'Giảm rủi ro' }] as const
const periodOptions = [{ value: '5', label: '5 năm' }, { value: '10', label: '10 năm' }] as const
const trendViewOptions = [
  { value: 'rate', label: 'Tỷ lệ rủi ro cao' },
  { value: 'bands', label: 'Cơ cấu 3 mức rủi ro' },
] as const

function RiskSummary({ data, year }: { data: Schema<'Summary'>; year: number | undefined }) {
  const change = data.delta?.total_companies
  const previousYear = data.previous_year?.year
  return <>
    <div className="coverage">
      <strong>{count(data.total_companies)}</strong>
      <div className="coverage-meta">
        <span>Doanh nghiệp có dự báo</span>
        {change != null && previousYear != null && (
          <span>
            <b className={change > 0 ? 'positive' : change < 0 ? 'negative' : 'muted'}>{signed(change, count)}</b> so với {previousYear}
          </span>
        )}
      </div>
    </div>
    <Separator className="risk-divider" />
    <ul className="risk-summary-list">
      {(['high', 'medium', 'low'] as const).map(level => {
        const amount = data.risk_levels[level]?.count ?? 0
        const share = data.risk_levels[level]?.percent ?? 0
        const difference = data.delta?.risk_levels[level]?.percentage_points
        return (
          <li className="risk-summary-item" key={level}>
            <a
              className="risk-summary-link"
              href={'#/screening' + query({ year, risk_level: level })}
              aria-label={`Sàng lọc doanh nghiệp mức rủi ro ${riskLabels[level].toLowerCase()}: ${count(amount)} doanh nghiệp (${percent(share)})`}
            >
              <div className="risk-summary-label">
                <span><i className={'legend-dot ' + level} aria-hidden />{riskLabels[level]}</span>
                <span><span aria-label={count(amount) + ' doanh nghiệp'}>{count(amount)}</span><b>{percent(share)}</b></span>
              </div>
              <Progress className={'risk-progress ' + level} value={share} aria-hidden />
              {difference != null && previousYear != null && (
                <div className="risk-summary-delta">
                  <Delta value={difference} favorable={level === 'high' ? difference < 0 : level === 'low' ? difference > 0 : undefined} />
                  <span>so với {previousYear}</span>
                </div>
              )}
            </a>
          </li>
        )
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
  const [limit, setLimit] = useState<5 | 10>(5)
  const [topWorseState, setTopWorseState] = useState<{ year: number | undefined; tickers: string[] }>({
    year,
    tickers: [],
  })
  const result = useLoad([year, direction, limit].join('/'), signal =>
    api<Schema<'Movers'>>(endpoint + '/movers' + query({ year, direction, limit, same_basis: true }), { signal }),
  )

  useEffect(() => {
    setTopWorseState(current => (current.year === year ? current : { year, tickers: [] }))
  }, [year])

  useEffect(() => {
    if (direction === 'worse' && result.data?.items) {
      setTopWorseState({
        year,
        tickers: result.data.items.slice(0, 4).map(row => row.ticker),
      })
    }
  }, [direction, result.data, year])

  const compareTickers = direction === 'worse' && result.data?.items.length
    ? result.data.items.slice(0, 4).map(row => row.ticker)
    : topWorseState.year === year
      ? topWorseState.tickers
      : []
  const compareYear = result.data?.previous_year
  const description = compareYear != null
    ? `So với ${compareYear} · Cùng cách tính điểm`
    : 'So với năm tài chính liền trước · Cùng cách tính điểm'

  return (
    <Panel
      title="Biến động rủi ro"
      description={description}
      action={<Segmented label="Chiều biến động" value={direction} options={movementOptions} onChange={setDirection} />}
      className="table-panel movers-panel"
    >
      {result.loading || result.error ? <LoadState {...result} /> : (
        <DataTable
          items={result.data?.items ?? []}
          caption="Doanh nghiệp có điểm thay đổi nhiều nhất"
          empty="Chưa có biến động cùng cơ sở tính điểm để đối chiếu."
          rowKey={row => row.ticker}
          columns={[
            { label: 'Doanh nghiệp', cell: row => <CompanyLink ticker={row.ticker} name={row.name} year={year} /> },
            { label: 'Điểm năm trước', className: 'numeric', cell: row => score(row.previous_score) },
            { label: 'Điểm kỳ này', className: 'numeric', cell: row => <strong>{score(row.score)}</strong> },
            { label: 'Thay đổi', className: 'numeric', cell: row => <ScoreDelta value={row.delta} /> },
            { label: 'Chuyển bậc', cell: row => <TransitionBadge fromLevel={row.previous_risk_level} toLevel={row.risk_level} /> },
            { label: 'Mức rủi ro', cell: row => <RiskBadge level={row.risk_level} /> },
            { label: 'Sàn', cell: row => <span className="exchange">{row.exchange}</span> },
          ]}
        />
      )}
      <div className="panel-footer movers-footer">
        <div className="movers-footer-links">
          <Button
            type="button"
            variant="ghost"
            className="desk-button"
            onClick={() => setLimit(current => (current === 5 ? 10 : 5))}
          >
            {limit === 5 ? 'Xem 10 mã' : 'Thu gọn 5 mã'}
          </Button>
          {compareTickers.length >= 2 && (
            <a className="text-link" href={'#/compare' + query({ companies: compareTickers.join(','), year })}>
              <ArrowsLeftRight size={15} /> So sánh {compareTickers.length} mã tăng rủi ro nhiều nhất
            </a>
          )}
        </div>
        <a className="text-link" href={'#/screening' + query({ year })}>
          Mở bảng sàng lọc <ArrowRight size={15} />
        </a>
      </div>
    </Panel>
  )
}

function Groups({ year }: { year: number | undefined }) {
  const { api } = useSession()
  const [grouping, setGrouping] = useState<'exchange' | 'size_bucket'>('exchange')
  const result = useLoad(year + '/' + grouping, async signal => {
    const data = await api<Schema<'Distribution'>>(endpoint + '/distribution' + query({ year, group_by: grouping }), { signal })
    return { groups: data.groups }
  })

  return (
    <Panel
      title="Rủi ro theo nhóm"
      description="Tỷ trọng tính trên số doanh nghiệp đã chấm điểm trong từng nhóm."
      action={
        <SelectField label="Phân nhóm rủi ro" value={grouping} onChange={event => setGrouping(event.target.value as typeof grouping)}>
          <option value="exchange">Theo sàn</option>
          <option value="size_bucket">Theo quy mô tài sản</option>
        </SelectField>
      }
      className="group-panel"
    >
      {result.loading || result.error ? <LoadState {...result} /> : result.data?.groups.length ? (
        <ul className="group-list">
          {result.data.groups.map(item => (
            <li key={item.group ?? '_'} className="group-item">
              <div className="group-line">
                <strong>{item.group ? metricLabel(item.group) : 'Chưa phân nhóm'}</strong>
                <span>{count(item.total_companies)} doanh nghiệp</span>
              </div>
              <div className="stack-bar" aria-hidden>
                {levelOrder.map(level => (
                  <span key={level} className={level} style={{ width: (item.risk_levels[level]?.percent ?? 0) + '%' }} />
                ))}
              </div>
              <dl className="group-values">
                {levelOrder.map(level => (
                  <div key={level}>
                    <dt><i className={'legend-dot ' + level} aria-hidden />{riskLabels[level]}</dt>
                    <dd>{percent(item.risk_levels[level]?.percent ?? 0)}</dd>
                  </div>
                ))}
              </dl>
            </li>
          ))}
        </ul>
      ) : <State title="Chưa có dữ liệu theo nhóm." />}
      <p className="group-note">
        Chưa có thông tin phân ngành để phân nhóm doanh nghiệp. Hiện có thể xem theo sàn niêm yết (HOSE/HNX) và quy mô tổng tài sản.
      </p>
    </Panel>
  )
}

export default function Dashboard() {
  const { api, session } = useSession()
  const mobile = useIsMobile()
  const [requestedYear, setYear] = useState<number>()
  const [period, setPeriod] = useState<'5' | '10'>('5')
  const [trendView, setTrendView] = useState<'rate' | 'bands'>('rate')

  const summary = useLoad(String(requestedYear), signal =>
    api<Schema<'Summary'>>(endpoint + '/summary' + query({ year: requestedYear }), { signal }),
  )
  const trend = useLoad('trend-v2', signal =>
    api<Schema<'Trend'>>(endpoint + '/trend?years=20', { signal }).then(result => result.items),
  )
  const transitions = useLoad('transitions-' + String(requestedYear), signal =>
    api<Schema<'Transitions'>>(endpoint + '/transitions' + query({ year: requestedYear, same_basis: true }), { signal }),
  )
  const unresolvedAlerts = useLoad('unresolved-alerts-count', signal =>
    api<Schema<'InboxPage'>>('/api/v1/alerts?unresolved=true&page_size=1', { signal }),
  )

  const year = requestedYear ?? summary.data?.year ?? undefined
  const years = [...new Set([
    ...(year === undefined ? [] : [year]),
    ...(trend.data ?? []).filter(row => row.total_companies > 0).map(row => row.year),
  ])].sort((a, b) => b - a)

  const data = summary.data
  const filteredTrend = (trend.data ?? []).filter(item => !year || item.year <= year).slice(-Number(period))
  const pointsSeries = filteredTrend.map(item => ({
    year: item.year,
    value: exposureRate(item.high_risk_count, item.total_companies),
    count: item.high_risk_count,
    total: item.total_companies,
  }))
  const stackedRows = filteredTrend.map(item => ({
    year: item.year,
    low: item.low_risk_count ?? 0,
    medium: item.medium_risk_count ?? 0,
    high: item.high_risk_count,
    total: item.total_companies,
  }))
  const validTrendPoints = pointsSeries.filter((point): point is typeof point & { value: number } => point.value !== null)
  const firstTrend = validTrendPoints[0]
  const latest = pointsSeries.at(-1)
  const lastTrend = validTrendPoints.at(-1)
  const periodDelta = firstTrend && lastTrend && firstTrend.year !== lastTrend.year
    ? lastTrend.value - firstTrend.value
    : null
  const change = data?.delta?.risk_levels.high?.percentage_points
  const callout = computeTrendCallout(pointsSeries)

  const highCount = data?.risk_levels.high?.count ?? 0
  const highRate = data?.risk_levels.high?.percent ?? null
  const newlyHigh = transitions.data?.upgraded_to_high
  const improvedFromHigh = transitions.data?.improved_from_high
  const alertsTotal = unresolvedAlerts.data?.total
  const loadingMetric = (
    <span aria-busy="true">
      <span aria-hidden>…</span>
      <span className="sr-only">Đang tải số liệu</span>
    </span>
  )

  const kpiItems: KpiStripItem[] = [
    {
      key: 'high-rate',
      label: 'Tỷ lệ rủi ro cao',
      value: summary.loading ? loadingMetric : data?.total_companies ? percent(highRate) : '—',
      detail: summary.loading
        ? 'Đang tải dữ liệu kỳ này'
        : data?.total_companies
          ? `${count(highCount)} / ${count(data.total_companies)} mã${change != null && data.previous_year?.year != null ? ` · ${points(change)}` : ''}`
          : 'Chưa có dữ liệu kỳ này',
      tone: 'high',
      href: '#/screening' + query({ year, risk_level: 'high' }),
    },
    {
      key: 'newly-high',
      label: 'Mới chuyển sang rủi ro cao',
      value: transitions.loading ? loadingMetric : transitions.error || newlyHigh == null ? '—' : count(newlyHigh),
      detail: transitions.data?.previous_year != null
        ? `Từ Thấp/Trung bình so với ${transitions.data.previous_year}`
        : 'Cùng cơ sở mô hình',
      tone: newlyHigh && newlyHigh > 0 ? 'high' : 'default',
      href: '#/screening' + query({ year, transition: 'entered_high' }),
    },
    {
      key: 'improved-from-high',
      label: 'Rời mức rủi ro cao',
      value: transitions.loading ? loadingMetric : transitions.error || improvedFromHigh == null ? '—' : count(improvedFromHigh),
      detail: transitions.data?.previous_year != null
        ? `Từ Cao về Thấp/Trung bình so với ${transitions.data.previous_year}`
        : 'Cùng cơ sở mô hình',
      tone: improvedFromHigh && improvedFromHigh > 0 ? 'low' : 'default',
      href: '#/screening' + query({ year, transition: 'improved_from_high' }),
    },
    {
      key: 'alerts',
      label: 'Cảnh báo chưa xử lý',
      value: unresolvedAlerts.loading ? loadingMetric : unresolvedAlerts.error || alertsTotal == null ? '—' : count(alertsTotal),
      detail: 'Mở hộp thư cảnh báo',
      tone: alertsTotal && alertsTotal > 0 ? 'medium' : 'low',
      href: '#/alerts',
    },
  ]

  function exportSummary() {
    if (!data || !year) return
    const csv = toCsv([
      ['Năm tài chính', 'Mức rủi ro', 'Số doanh nghiệp', 'Tỷ lệ (%)'],
      ...levelOrder.map(level => [year, riskLabels[level], data.risk_levels[level]?.count ?? 0, data.risk_levels[level]?.percent ?? 0]),
    ])
    downloadBlob(new Blob(['\uFEFF', csv], { type: 'text/csv;charset=utf-8' }), 'tong-quan-rui-ro-' + year + '.csv')
  }

  return <div className="page dashboard">
    <PageHeading
      title={mobile ? "Góc nhìn rủi ro" : "Tổng quan doanh nghiệp"}
      description={mobile ? `Chào ${session?.user.full_name ?? "bạn"}, cùng xem bức tranh doanh nghiệp.` : "Dữ liệu tài chính và dự báo rủi ro kiệt quệ của doanh nghiệp niêm yết trên HOSE và HNX."}
      actions={
        <>
          <YearControl years={years} year={year} onChange={setYear} />
          <ActionButton disabled={!data?.total_companies || summary.loading} onAction={exportSummary}>
            <DownloadSimple size={16} /> Xuất CSV
          </ActionButton>
        </>
      }
    />
    <MobileRiskHero year={year} alerts={alertsTotal} loading={unresolvedAlerts.loading} failed={!!unresolvedAlerts.error}/>
    <div className="dashboard-research inline-actions wrap">
      <a className="text-link" href={'#/screening' + query({ year })}><SlidersHorizontal size={17} /> Sàng lọc doanh nghiệp</a>
      <a className="text-link" href={'#/compare' + query({ year })}><ArrowsLeftRight size={17} /> So sánh doanh nghiệp</a>
      <a className="text-link" href={'#/analytics' + query({ year })}>Xem độ phủ dữ liệu <ArrowRight size={15} /></a>
    </div>
    <p className="dashboard-note">
      <Info size={14} aria-hidden />
      Điểm dự báo phản ánh dấu hiệu kiệt quệ từ số liệu kế toán quá khứ: EBIT (lợi nhuận trước lãi vay và thuế) thấp hơn chi phí lãi vay trong 2 năm liên tiếp. Điểm chưa được hiệu chuẩn thành xác suất vỡ nợ (PD) và không phải khuyến nghị đầu tư.
    </p>

    <KpiStrip items={kpiItems} label="Chỉ số rủi ro và giám sát chính" />

    <MobileQuickActions/>
    {mobile && <MobileNotableCompanies/>}
    <div className="dashboard-grid">
      <Panel
        title="Xu hướng rủi ro"
        description={trendView === 'rate' ? 'Tỷ lệ doanh nghiệp rủi ro cao qua các năm tài chính' : 'Cơ cấu tỷ trọng 3 mức rủi ro Thấp / Trung bình / Cao'}
        className="trend-panel"
        action={
          <div className="market-trend-actions">
            <Segmented label="Góc nhìn xu hướng" value={trendView} options={trendViewOptions} onChange={setTrendView} />
            <Segmented label="Giai đoạn xu hướng" value={period} options={periodOptions} onChange={setPeriod} />
          </div>
        }
      >
        {trend.loading ? <WidgetPlaceholder /> : trend.error ? <LoadState {...trend} /> : trendView === 'rate' ? (
          pointsSeries.some(point => point.value !== null) ? <>
            <div className="chart-summary">
              {periodDelta != null && firstTrend && lastTrend ? (
                <>
                  <strong>{points(periodDelta)}</strong>
                  <div className="chart-comparison">
                    <span className={'delta ' + (periodDelta < 0 ? 'positive' : periodDelta > 0 ? 'negative' : 'muted')}>
                      {percent(firstTrend.value)} → {percent(lastTrend.value)}
                    </span>
                    <span>giai đoạn {firstTrend.year}–{lastTrend.year}</span>
                  </div>
                </>
              ) : (
                <>
                  <strong>{percent(lastTrend?.value)}</strong>
                  {lastTrend && (
                    <div className="chart-comparison">
                      <span>Năm {lastTrend.year}</span>
                    </div>
                  )}
                </>
              )}
            </div>
            <HistoryChart points={pointsSeries} label="Tỷ lệ doanh nghiệp rủi ro cao theo năm tài chính" />
            {callout && (
              <div className="trend-callout">
                <span className="trend-callout-item">
                  Đỉnh giai đoạn: <strong>{callout.peakYear} ({percent(callout.peakValue)})</strong>
                </span>
                {callout.maxDeltaPoints != null && callout.maxDeltaYear != null && callout.maxDeltaPreviousYear != null && (
                  <span className="trend-callout-item">
                    Biến động mạnh nhất: <strong>{callout.maxDeltaPreviousYear}→{callout.maxDeltaYear} ({points(callout.maxDeltaPoints)})</strong>
                  </span>
                )}
              </div>
            )}
            <div className="chart-foot">
              <i className="legend-dot trend" aria-hidden />
              {latest?.count != null && latest.total
                ? count(latest.count) + ' / ' + count(latest.total) + ' doanh nghiệp rủi ro cao'
                : 'Tỷ lệ rủi ro cao'}
            </div>
          </> : <State title="Chưa có dữ liệu xu hướng cho giai đoạn này." />
        ) : (
          stackedRows.some(row => row.total > 0) ? (
            <RiskBandStackedTrend rows={stackedRows} mode="percent" selectedYear={year} />
          ) : <State title="Chưa có dữ liệu cơ cấu 3 mức rủi ro cho giai đoạn này." />
        )}
      </Panel>
      <Panel
        title="Phân bố rủi ro"
        description={year ? 'Năm tài chính ' + year + ' · Chọn mức rủi ro để sàng lọc' : 'Cơ cấu theo mức rủi ro'}
        className="risk-summary-panel"
      >
        {summary.loading ? <WidgetPlaceholder /> : summary.error ? <LoadState {...summary} /> : data?.total_companies
          ? <RiskSummary data={data} year={year} />
          : <State title="Chưa có điểm trong năm này." />}
      </Panel>
    </div>

    <div className="dashboard-grid dashboard-lower">
      <Panel
        title="Ma trận chuyển dịch rủi ro"
        description={
          transitions.data?.previous_year
            ? `Chuyển bậc từ ${transitions.data.previous_year} sang ${transitions.data.year} (cùng cơ sở mô hình). Chọn ô để mở bảng sàng lọc.`
            : 'So sánh dịch chuyển mức rủi ro giữa hai năm liên tiếp.'
        }
      >
        {transitions.loading || transitions.error ? (
          <LoadState {...transitions} />
        ) : transitions.data?.year && transitions.data.previous_year && transitions.data.total > 0 ? (
          <RiskMigrationMatrix
            year={transitions.data.year}
            previousYear={transitions.data.previous_year}
            cells={transitions.data.cells}
            summary={{
              upgraded_to_high: transitions.data.upgraded_to_high,
              improved_from_high: transitions.data.improved_from_high,
              unchanged: transitions.data.unchanged,
            }}
            onSelectCell={(fromLevel, toLevel) => {
              location.hash = '#/screening' + query({
                year: transitions.data?.year ?? year,
                risk_level: toLevel,
                from_risk_level: fromLevel,
              })
            }}
          />
        ) : (
          <State title="Chưa có dữ liệu chuyển dịch hai năm liên tiếp cùng cơ sở mô hình." />
        )}
      </Panel>
      <Groups year={year} />
    </div>

    <Movers year={year} />
  </div>
}
