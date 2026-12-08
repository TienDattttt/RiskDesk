import { ArrowDown, ArrowsLeftRight, Table, X } from '@phosphor-icons/react'
import { useMemo, useState } from 'react'
import {
  CompanyLink,
  DataTable,
  Delta,
  LoadState,
  PageHeading,
  Pagination,
  Panel,
  RiskBadge,
  Segmented,
  SelectField,
  State,
} from '@/components/common'
import { QuadrantScatter, RiskBandStackedTrend } from '@/components/charts'
import { binLabel, MarketTrend, RiskHistogram } from '@/components/analytics-charts'
import { isFinancialSector } from '@/components/company/helpers'
import { ExchangeHeatmap } from '@/components/market/ExchangeHeatmap'
import { computeQuadrantSummary, resolveCompanySignal } from '@/components/market/helpers'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { query, type Schema } from '@/lib/api'
import { useLoad } from '@/lib/async'
import { maxComparisonCompanies } from '@/lib/financial'
import { count, number, percent, score } from '@/lib/format'
import { getFiscalYear, useRoute } from '@/lib/navigation'
import { exposureRate, type QuadrantKey } from '@/lib/risk'
import { useSession } from '@/lib/session'
import { AltmanZone, Provenance } from './analytics-company'
import '@/styles/market.css'

const base = '/api/v1/analytics'
const historyOptions = [5, 8, 12, 20]
const pageSize = 12
const trendViewOptions = [
  { value: 'rate', label: 'Tỷ lệ rủi ro cao' },
  { value: 'bands', label: 'Cơ cấu 3 mức rủi ro' },
] as const

type Exchange = NonNullable<Schema<'FilterRequest'>['exchange']>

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

  return (
    <div className="page analytics">
      <PageHeading
        title="Thị trường doanh nghiệp"
        description="Xem mức độ đầy đủ của báo cáo và rủi ro qua các năm. Đối chiếu điểm học máy (ML) với Altman Z″, chỉ số tham chiếu nguy cơ kiệt quệ tài chính."
      />
      <Market year={year} years={years} exchange={exchange} />
    </div>
  )
}

function Market({ year, years, exchange }: { year?: number; years: number; exchange?: Exchange }) {
  const { api } = useSession()
  const request = useLoad([year, years, exchange].join('/'), signal =>
    api<Schema<'MarketAnalytics'>>(base + '/market' + query({ year, years, exchange }), { signal }),
  )
  const data = request.data
  const selected = data?.year ?? year
  const available = [...new Set([...(selected ? [selected] : []), ...(data?.available_years ?? [])])].sort((a, b) => b - a)
  const changeFilter = (nextYear = selected, market = exchange) => toAnalytics({ year: nextYear, years, exchange: market })
  const openCompany = (ticker: string) => {
    location.hash = '/companies/' + encodeURIComponent(ticker) + query({ tab: 'financials', year: selected })
  }

  return <>
    <div className="analytics-toolbar">
      <SelectField
        label="Số năm lịch sử"
        value={years}
        onChange={event => toAnalytics({ year: selected, years: Number(event.target.value), exchange })}
      >
        {historyOptions.map(item => <option key={item} value={item}>{item} năm</option>)}
      </SelectField>
      <div className="analytics-controls">
        <SelectField label="Năm phân tích" value={selected ?? ''} onChange={event => changeFilter(Number(event.target.value))}>
          {!selected && <option value="">Năm mới nhất</option>}
          {available.map(value => <option key={value} value={value}>{value}</option>)}
        </SelectField>
        <SelectField
          label="Sàn phân tích"
          value={exchange ?? ''}
          onChange={event => {
            const next = event.target.value as Exchange | ''
            toAnalytics({ year: selected, years, exchange: next || undefined })
          }}
        >
          <option value="">Tất cả sàn</option>
          <option value="HOSE">HOSE</option>
          <option value="HNX">HNX</option>
        </SelectField>
      </div>
    </div>
    {request.loading || request.error ? (
      <Panel title="Thị trường"><LoadState {...request} /></Panel>
    ) : data?.year ? (
      <MarketStory
        key={data.year + '/' + exchange + '/' + years}
        data={data}
        year={data.year}
        exchange={exchange}
        onSelectYear={changeFilter}
        onCompany={openCompany}
      />
    ) : (
      <Panel title="Thị trường"><State title="Chưa có dữ liệu kỳ báo cáo để phân tích." /></Panel>
    )}
  </>
}

const QUADRANT_FILTER_LABELS: Record<QuadrantKey, string> = {
  consensus_high: 'Đồng thuận cảnh báo',
  ml_early: 'Điểm cao, Z″ an toàn',
  z_warn: 'Z″ cảnh báo, điểm dưới ngưỡng',
  consensus_safe: 'Đồng thuận chưa cảnh báo',
  grey: 'Vùng xám Z″',
}

function MarketStory({
  data,
  year,
  exchange,
  onSelectYear,
  onCompany,
}: {
  data: Schema<'MarketAnalytics'>
  year: number
  exchange?: Exchange
  onSelectYear: (year: number, exchange?: Exchange) => void
  onCompany: (ticker: string) => void
}) {
  const [bin, setBin] = useState<number | null>(null)
  const [quadrant, setQuadrant] = useState<QuadrantKey | null>(null)
  const [trendView, setTrendView] = useState<'rate' | 'bands'>('rate')
  const [showAltmanTrend, setShowAltmanTrend] = useState(true)
  const [sort, setSort] = useState<'ml' | 'z'>('ml')
  const [page, setPage] = useState(1)
  const [selectedTickers, setSelectedTickers] = useState<string[]>([])

  const mlThreshold = data.ml_threshold ?? null
  const zLow = data.altman.distress_below
  const zHigh = data.altman.safe_above
  const latest = data.timeline.at(-1)
  const previous = data.timeline.at(-2)
  const share = latest ? exposureRate(latest.high, latest.scored) : null
  const prior = previous ? exposureRate(previous.high, previous.scored) : null
  const difference = share != null && prior != null ? share - prior : null

  const quadSummary = useMemo(
    () => computeQuadrantSummary(data.companies, mlThreshold, zLow, zHigh),
    [data.companies, mlThreshold, zLow, zHigh],
  )
  const outOfScopeCount = useMemo(
    () => data.companies.filter(item => isFinancialSector(item.entity_type) || item.altman_status === 'excluded_financial').length,
    [data.companies],
  )

  const subset = useMemo(() => {
    const range = bin == null ? undefined : data.histogram[bin]
    return data.companies
      .filter(item => {
        if (quadrant != null) {
          const signal = resolveCompanySignal(item, mlThreshold, zLow, zHigh)
          if (signal.quadrant !== quadrant) return false
        }
        if (range) {
          if (item.ml_score == null || item.ml_score < range.lower) return false
          if (!(range.upper === 1 ? item.ml_score <= 1 : item.ml_score < range.upper)) return false
        }
        return true
      })
      .sort((a, b) => (
        sort === 'z'
          ? (a.altman_z ?? Infinity) - (b.altman_z ?? Infinity) || a.ticker.localeCompare(b.ticker)
          : (b.ml_score ?? -1) - (a.ml_score ?? -1) || a.ticker.localeCompare(b.ticker)
      ))
  }, [bin, data.companies, data.histogram, mlThreshold, quadrant, sort, zHigh, zLow])

  const stackedRows = useMemo(
    () => data.timeline.map(row => ({
      year: row.year,
      low: row.low,
      medium: row.medium,
      high: row.high,
      total: row.scored,
    })),
    [data.timeline],
  )

  function pickBin(next: number | null) {
    setBin(next === bin ? null : next)
    setPage(1)
  }

  function pickQuadrant(next: QuadrantKey | null) {
    setQuadrant(next === quadrant ? null : next)
    setPage(1)
  }

  function goToTable() {
    const section = document.getElementById('analytics-ranking')
    section?.focus({ preventScroll: true })
    section?.scrollIntoView({ block: 'start' })
  }

  const selectedBin = bin != null ? data.histogram[bin] : undefined
  const hasActiveFilter = selectedBin !== undefined || quadrant !== null
  const comparisonHref = '#/compare' + query({ companies: selectedTickers.join(','), year })

  return <>
    <div className="analytics-lead">
      <Panel
        title="Rủi ro qua các kỳ báo cáo"
        description={
          trendView === 'rate'
            ? 'Tỷ lệ rủi ro cao trong số doanh nghiệp có dự báo, kèm tham chiếu vùng kiệt quệ Altman Z″.'
            : 'Cơ cấu tỷ trọng 3 mức rủi ro Thấp / Trung bình / Cao qua các năm.'
        }
        className="analytics-main-panel"
        action={
          <div className="market-trend-actions">
            <Segmented label="Chế độ biểu đồ xu hướng" value={trendView} options={trendViewOptions} onChange={setTrendView} />
            {trendView === 'rate' && (
              <Button
                type="button"
                className="desk-button contrast-button"
                variant="outline"
                aria-pressed={showAltmanTrend}
                onClick={() => setShowAltmanTrend(prev => !prev)}
              >
                {showAltmanTrend ? 'Ẩn Altman Z″' : 'Hiện Altman Z″'}
              </Button>
            )}
          </div>
        }
      >
        {data.timeline.some(item => item.scored) ? (
          trendView === 'rate' ? (
            <MarketTrend rows={data.timeline} selected={year} showReference={showAltmanTrend} />
          ) : (
            <RiskBandStackedTrend rows={stackedRows} mode="percent" selectedYear={year} />
          )
        ) : (
          <State title="Chưa có điểm trong khoảng năm đã chọn." />
        )}
      </Panel>

      <Panel
        title={'Độ phủ dữ liệu năm ' + year}
        description={exchange ?? 'HOSE và HNX'}
        className="risk-summary-panel market-coverage"
      >
        <dl className="coverage-readout">
          <div>
            <dt>Tỷ lệ rủi ro cao</dt>
            <dd>{share == null ? 'Thiếu dữ liệu' : percent(share)}</dd>
          </div>
          <div>
            <dt>Có dự báo</dt>
            <dd>{count(latest?.scored ?? 0)}<span> / {count(latest?.companies ?? 0)} doanh nghiệp</span></dd>
          </div>
          <div>
            <dt>Có báo cáo tài chính</dt>
            <dd>{count(latest?.reported ?? 0)}<span> / {count(latest?.companies ?? 0)} doanh nghiệp</span></dd>
          </div>
          <div>
            <dt>Ngoài phạm vi (tài chính)</dt>
            <dd>{count(outOfScopeCount)}<span> / {count(latest?.companies ?? 0)} doanh nghiệp</span></dd>
          </div>
        </dl>
        {difference != null && previous && (
          <div className="analytics-comparison">
            <Delta value={difference} favorable={difference < 0} /> so với {previous.year}
          </div>
        )}
        <div className="spotlight-model-meta">
          <div className="spotlight-model-row">
            <span>Đồng thuận ML &amp; Altman Z″</span>
            <strong>
              {quadSummary.agreementRate == null
                ? '—'
                : `${percent(quadSummary.agreementRate)} (${count(quadSummary.agreementCount)}/${count(quadSummary.decisiveTotal)})`}
            </strong>
          </div>
          <div className="spotlight-model-row">
            <span>Ngưỡng cảnh báo ML</span>
            <strong>{mlThreshold != null ? score(mlThreshold) : '—'}</strong>
          </div>
          <div className="spotlight-model-row">
            <span>Phiên bản mô hình</span>
            <strong>{data.model_version ?? '—'}</strong>
          </div>
        </div>
        <p className="spotlight-boundary-note">
          Điểm học máy (ML) phản ánh dấu hiệu kiệt quệ từ số liệu kế toán quá khứ: EBIT (lợi nhuận trước lãi vay và thuế) thấp hơn chi phí lãi vay trong 2 năm liên tiếp. Điểm này không phải xác suất vỡ nợ trong tương lai.
        </p>
      </Panel>
    </div>

    <Panel title="Rủi ro theo sàn và năm" description="Chọn một ô để xem các doanh nghiệp của sàn và năm tương ứng.">
      <ExchangeHeatmap data={data} year={year} selected={exchange} onSelect={onSelectYear} />
    </Panel>

    <Panel
      title="Phân bố điểm dự báo"
      description="Mỗi cột là một khoảng 0,1 điểm. Chọn cột hoặc khoảng điểm để lọc bảng doanh nghiệp bên dưới."
    >
      {latest?.scored ? <RiskHistogram bins={data.histogram} selected={bin} onSelect={pickBin} threshold={mlThreshold} /> : <State title="Chưa có dự báo trong năm này." />}
      <div className="threshold-context-strip">
        <span className="threshold-context-item">
          <i className="legend-dot low" aria-hidden />
          Thấp {mlThreshold != null ? `(< ${score(mlThreshold / 2)})` : ''}: <strong>{count(latest?.low ?? 0)}</strong>
        </span>
        <span className="threshold-context-item">
          <i className="legend-dot medium" aria-hidden />
          Trung bình {mlThreshold != null ? `(${score(mlThreshold / 2)}–${score(mlThreshold)})` : ''}: <strong>{count(latest?.medium ?? 0)}</strong>
        </span>
        <span className="threshold-context-item">
          <i className="legend-dot high" aria-hidden />
          Cao {mlThreshold != null ? `(≥ ${score(mlThreshold)})` : ''}: <strong>{count(latest?.high ?? 0)}</strong>
        </span>
      </div>
      <div className="inline-actions wrap analytics-chart-actions">
        <SelectField
          label="Khoảng điểm trong bảng"
          value={bin ?? ''}
          onChange={event => {
            setBin(event.target.value === '' ? null : Number(event.target.value))
            setPage(1)
          }}
        >
          <option value="">Mọi khoảng điểm</option>
          {data.histogram.map((item, index) => (
            <option key={item.lower} value={index}>{binLabel(item)} ({count(item.count)})</option>
          ))}
        </SelectField>
        {selectedBin !== undefined && (
          <div className="active-filter-bar">
            <span className="active-filter-chip">
              Khoảng {binLabel(selectedBin)}
              <button type="button" onClick={() => { setBin(null); setPage(1) }}>
                <X size={12} aria-hidden /> Xóa lọc
              </button>
            </span>
            <a
              className="text-link"
              href="#analytics-ranking"
              onClick={event => {
                event.preventDefault()
                goToTable()
              }}
            >
              Xem bảng <ArrowDown size={14} />
            </a>
          </div>
        )}
      </div>
    </Panel>

    <Panel
      title="Đối chiếu điểm ML và Altman Z″"
      description={`So sánh tín hiệu ML (ngưỡng ${mlThreshold != null ? score(mlThreshold) : '—'}) với Altman Z″ (kiệt quệ < ${number(zLow)}, an toàn > ${number(zHigh)}). Chọn điểm để mở hồ sơ hoặc chọn vùng để lọc bảng.`}
      action={quadrant !== null ? (
        <div className="inline-actions wrap">
          <Button type="button" variant="ghost" className="desk-button" onClick={() => pickQuadrant(null)}>
            Bỏ lọc vùng
          </Button>
          <Button type="button" variant="outline" className="desk-button" onClick={goToTable}>
            Xem {count(subset.length)} mã trong bảng <ArrowDown size={14} />
          </Button>
        </div>
      ) : undefined}
    >
      {quadSummary.pairedTotal > 0 ? <>
        <div className="quadrant-guide-grid" role="group" aria-label="Lọc theo phân vùng đối chiếu ML và Altman Z″">
          <button
            type="button"
            className="quadrant-guide-card quadrant-guide-card--high"
            aria-pressed={quadrant === 'consensus_high'}
            onClick={() => pickQuadrant('consensus_high')}
          >
            <strong><span>Đồng thuận cảnh báo</span><b>{count(quadSummary.counts.consensus_high)}</b></strong>
            <small>{mlThreshold != null ? `ML ≥ ${score(mlThreshold)}` : 'ML mức Cao'} · Z″ &lt; {number(zLow)}</small>
          </button>
          <button
            type="button"
            className="quadrant-guide-card quadrant-guide-card--medium"
            aria-pressed={quadrant === 'ml_early'}
            onClick={() => pickQuadrant('ml_early')}
          >
            <strong><span>Điểm cao, Z″ an toàn</span><b>{count(quadSummary.counts.ml_early)}</b></strong>
            <small>{mlThreshold != null ? `ML ≥ ${score(mlThreshold)}` : 'ML mức Cao'} · Z″ &gt; {number(zHigh)}</small>
          </button>
          <button
            type="button"
            className="quadrant-guide-card quadrant-guide-card--medium"
            aria-pressed={quadrant === 'z_warn'}
            onClick={() => pickQuadrant('z_warn')}
          >
            <strong><span>Z″ cảnh báo, điểm dưới ngưỡng</span><b>{count(quadSummary.counts.z_warn)}</b></strong>
            <small>{mlThreshold != null ? `ML < ${score(mlThreshold)}` : 'ML Thấp/Trung bình'} · Z″ &lt; {number(zLow)}</small>
          </button>
          <button
            type="button"
            className="quadrant-guide-card quadrant-guide-card--low"
            aria-pressed={quadrant === 'consensus_safe'}
            onClick={() => pickQuadrant('consensus_safe')}
          >
            <strong><span>Đồng thuận chưa cảnh báo</span><b>{count(quadSummary.counts.consensus_safe)}</b></strong>
            <small>{mlThreshold != null ? `ML < ${score(mlThreshold)}` : 'ML Thấp/Trung bình'} · Z″ &gt; {number(zHigh)}</small>
          </button>
          <button
            type="button"
            className="quadrant-guide-card quadrant-guide-card--neutral"
            aria-pressed={quadrant === 'grey'}
            onClick={() => pickQuadrant('grey')}
          >
            <strong><span>Vùng xám Z″</span><b>{count(quadSummary.counts.grey)}</b></strong>
            <small>Altman Z″ {number(zLow)}–{number(zHigh)}</small>
          </button>
        </div>

        <QuadrantScatter
          companies={data.companies}
          mlThreshold={mlThreshold}
          zLow={zLow}
          zHigh={zHigh}
          activeQuadrant={quadrant}
          onSelectQuadrant={next => {
            setQuadrant(next)
            setPage(1)
          }}
          onOpenCompany={onCompany}
        />

        <p className="field-hint">
          {count(quadSummary.pairedTotal)} doanh nghiệp có đủ dữ liệu cả hai chỉ số (trong đó {count(quadSummary.counts.grey)} mã ở vùng xám Z″ {number(zLow)}–{number(zHigh)}).
          {' '}Altman Z″ sử dụng giá trị sổ sách của vốn chủ sở hữu làm thước đo tham chiếu độc lập. Vùng xám là khoảng chưa phân định rõ giữa vùng kiệt quệ và vùng an toàn theo chỉ số này.
        </p>
      </> : (
        <State title="Chưa có doanh nghiệp đủ cả điểm ML và Altman Z″." />
      )}
    </Panel>

    <section id="analytics-ranking" tabIndex={-1} className="analytics-ranking">
      <Panel
        title="Doanh nghiệp theo kỳ báo cáo"
        description={[
          quadrant != null ? `Vùng đối chiếu: ${QUADRANT_FILTER_LABELS[quadrant]}.` : null,
          selectedBin != null ? `Khoảng điểm dự báo ${binLabel(selectedBin)}.` : null,
        ].filter(Boolean).join(' ') || 'Xem điểm dự báo, tín hiệu đối chiếu Altman Z″ và chọn 2–4 mã để so sánh.'}
        className="table-panel"
        action={
          <SelectField
            label="Sắp xếp bảng phân tích"
            value={sort}
            onChange={event => {
              setSort(event.target.value as typeof sort)
              setPage(1)
            }}
          >
            <option value="ml">Điểm dự báo cao trước</option>
            <option value="z">Altman Z″ thấp trước</option>
          </SelectField>
        }
      >
        {hasActiveFilter && (
          <div className="panel-toolbar active-filter-bar">
            {selectedBin != null && (
              <span className="active-filter-chip">
                Khoảng điểm: {binLabel(selectedBin)}
                <button type="button" onClick={() => { setBin(null); setPage(1) }}>
                  <X size={12} aria-hidden /> Xóa lọc
                </button>
              </span>
            )}
            {quadrant != null && (
              <span className="active-filter-chip">
                Vùng đối chiếu: {QUADRANT_FILTER_LABELS[quadrant]}
                <button type="button" onClick={() => { setQuadrant(null); setPage(1) }}>
                  <X size={12} aria-hidden /> Xóa lọc
                </button>
              </span>
            )}
          </div>
        )}

        {selectedTickers.length > 0 && (
          <div className="market-compare-tray">
            <span role="status">
              Đã chọn <strong>{selectedTickers.join(', ')}</strong> ({selectedTickers.length}/{maxComparisonCompanies})
            </span>
            <div className="market-compare-actions">
              {selectedTickers.length >= 2 ? (
                <a className="text-link" href={comparisonHref}>
                  <ArrowsLeftRight size={15} /> So sánh {selectedTickers.length} mã
                </a>
              ) : (
                <span className="muted">Chọn thêm ít nhất 1 mã để so sánh.</span>
              )}
              <Button type="button" variant="ghost" className="desk-button" onClick={() => setSelectedTickers([])}>
                Bỏ chọn
              </Button>
            </div>
          </div>
        )}

        <DataTable
          items={subset.slice((page - 1) * pageSize, page * pageSize)}
          rowKey={row => row.ticker}
          caption="Các doanh nghiệp trong mẫu phân tích"
          columns={[
            {
              key: 'compare',
              label: <span className="sr-only">Chọn để so sánh</span>,
              cell: row => (
                <label className="market-compare-check">
                  <input
                    type="checkbox"
                    className="comparison-checkbox"
                    aria-label={'Chọn ' + row.ticker + ' để so sánh'}
                    checked={selectedTickers.includes(row.ticker)}
                    disabled={!selectedTickers.includes(row.ticker) && selectedTickers.length >= maxComparisonCompanies}
                    onChange={event => {
                      const checked = event.target.checked
                      setSelectedTickers(current => (
                        checked
                          ? [...current, row.ticker].slice(0, maxComparisonCompanies)
                          : current.filter(item => item !== row.ticker)
                      ))
                    }}
                  />
                </label>
              ),
            },
            { label: 'Doanh nghiệp', cell: row => <CompanyLink ticker={row.ticker} name={row.name} year={year} /> },
            { label: 'Sàn', cell: row => <span className="exchange">{row.exchange}</span> },
            { label: 'Điểm dự báo', className: 'numeric', cell: row => score(row.ml_score) },
            {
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
            { label: 'Altman Z″', className: 'numeric', cell: (row: Schema<'AnalyticsCompanyPoint'>) => number(row.altman_z) },
            {
              label: 'Vùng Altman',
              cell: (row: Schema<'AnalyticsCompanyPoint'>) => (isFinancialSector(row.entity_type) || row.altman_status === 'excluded_financial') && row.altman_zone == null
                ? <Badge
                    variant="outline"
                    className="risk-badge unknown"
                    title="Ngân hàng / Chứng khoán / Bảo hiểm — ngoài phạm vi Altman Z″"
                  >
                    <i aria-hidden />Ngoài phạm vi
                  </Badge>
                : <AltmanZone zone={row.altman_zone} />,
            },
            {
              label: 'Tín hiệu đối chiếu',
              cell: (row: Schema<'AnalyticsCompanyPoint'>) => {
                const signal = resolveCompanySignal(row, mlThreshold, zLow, zHigh)
                if (signal.tone === 'unknown') return <span className="muted">—</span>
                return <span className={'signal-pill signal-pill--' + signal.tone}>{signal.label}</span>
              },
            },
            {
              label: 'Báo cáo',
              cell: row => (
                <Button
                  className="desk-button"
                  variant="ghost"
                  type="button"
                  aria-label={'Báo cáo tài chính ' + row.ticker}
                  onClick={() => onCompany(row.ticker)}
                >
                  <Table size={16} /> Xem
                </Button>
              ),
            },
          ]}
        />
        <Pagination page={page} pageSize={pageSize} total={subset.length} onPage={setPage} />
      </Panel>
    </section>
    <Provenance source={data.source} />
  </>
}
