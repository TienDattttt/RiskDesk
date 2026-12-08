import { ArrowsLeftRight, DownloadSimple, Info, Plus } from '@phosphor-icons/react'
import { useState } from 'react'
import { CompanyZTrend, ContributionWaterfall, FinancialBars, billion } from '@/components/analytics-charts'
import { FactorDivergingChart, HistoryChart, PeerPositionPlot, ScoreGaugeTrack, type FactorContributionItem, type PeerPositionItem } from '@/components/charts'
import { ActionButton, CompanyLink, DataTable, LoadState, PageHeading, Panel, RiskBadge, Segmented, SelectField, State, Feedback } from '@/components/common'
import { AltmanZone } from '@/components/company/AltmanZone'
import { CompanyScoreHistoryChart, EbitInterestAndMarginCharts, type ScoreHistoryChartPoint } from '@/components/company/CompanyCharts'
import { isFinancialSector } from '@/components/company/helpers'
import { ScoreDelta } from '@/components/company/ScoreDelta'
import { Badge } from '@/components/ui/badge'
import { ApiError, query, type Schema } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { companyTypes, financialNames, keyRatios, normalizeInterestExpense, sameScoreBasis, statementFields, statementNames, yearOverYear, type Amount } from '@/lib/financial'
import { billions, downloadBlob, metricLabel, number, percent, score, signed } from '@/lib/format'
import { getFiscalYear, useRoute } from '@/lib/navigation'
import { riskLabels, toCsv } from '@/lib/risk'
import { financialMetrics, metricUnit } from '@/lib/screening'
import { useSession } from '@/lib/session'
import '@/styles/company.css'

const profileTabs = {
  overview: 'Tổng quan',
  financials: 'Báo cáo tài chính',
  risk: 'Dự báo rủi ro',
  peers: 'Đối chiếu doanh nghiệp',
} as const
type ProfileTab = keyof typeof profileTabs
type Statement = keyof typeof statementNames

const overviewAmounts: Amount[] = ['revenue', 'net_income', 'total_assets', 'cfo']

export const companyPath = (ticker: string, year?: number, tab?: ProfileTab) =>
  '#/companies/' + encodeURIComponent(ticker) + query({ year, tab: tab === 'overview' ? undefined : tab })

const companyApi = (ticker: string) => '/api/v1/companies/' + encodeURIComponent(ticker)
const optional = <T,>(request: Promise<T>) => request.catch(error => {
  if (error instanceof ApiError && (error.status === 404 || error.status === 422)) return null
  throw error
})

function resolveInterestShortfall(row: Schema<'CompanyFinancialYear'>): boolean | null {
  if (row.current_interest_shortfall != null) return row.current_interest_shortfall
  const ebit = row.financials?.ebit
  const interest = normalizeInterestExpense(row.financials?.interest_expense)
  if (ebit != null && interest != null) return ebit < interest
  return null
}

export default function CompanyProfile({
  ticker,
  onTrack,
  trackSuccess = '',
  following = false,
  followPending = false,
}: {
  ticker: string
  onTrack: () => void
  trackSuccess?: string
  following?: boolean
  followPending?: boolean
}) {
  const { session, api, downloadReport } = useSession()
  const { params } = useRoute()
  const requested = getFiscalYear(params.get('year'))
  const section = params.get('tab')
  const tab = section && Object.hasOwn(profileTabs, section) ? section as ProfileTab : 'overview'

  const result = useLoad(ticker, signal => optional(api<Schema<'CompanyAnalytics'>>(
    '/api/v1/analytics/companies/' + encodeURIComponent(ticker) + '?years=20', { signal },
  )))
  const profileResult = useLoad(`${ticker}/profile/${requested ?? ''}`, signal => optional(api<Schema<'CompanyProfile'>>(
    companyApi(ticker) + query({ year: requested }), { signal },
  )))

  const report = useTask()
  const data = result.data
  const rows = data?.years ?? []
  const year = requested ?? rows.at(-1)?.year
  const current = rows.find(row => row.year === year)
  const previous = rows.find(row => row.year === (year ?? 0) - 1)
  const availableYears = [...new Set([...rows.map(row => row.year), ...(year ? [year] : [])])].sort((a, b) => b - a)
  const company = data?.company
  const reg = current
    ? (current.regulatory_flags ?? (current.year === rows.at(-1)?.year ? data?.regulatory : undefined))
    : undefined
  const hasRegWarning = Boolean(reg && reg.status !== 'excluded_financial' && (
    reg.negative_equity || reg.accumulated_loss || reg.consecutive_losses_2y
    || reg.consecutive_losses_3y || reg.decree_155_delisting_risk
  ))

  const breakdownKey = year != null && current?.ml_score != null ? `${ticker}/breakdown/${year}` : `${ticker}/breakdown/idle`
  const breakdown = useLoad(breakdownKey, signal => {
    if (year == null || current?.ml_score == null) return Promise.resolve(null)
    return optional(api<Schema<'ScoreBreakdown'>>(companyApi(ticker) + '/score-breakdown' + query({ year }), { signal }))
  })

  const peersKey = year != null ? `${ticker}/peers/${year}` : `${ticker}/peers/idle`
  const peersResult = useLoad(peersKey, signal => {
    if (year == null) return Promise.resolve(null)
    return optional(api<Schema<'PeerComparison'>>(companyApi(ticker) + '/peers' + query({ year }), { signal }))
  })

  const profileSummary = profileResult.data
  const breakdownThreshold = breakdown.data && year != null && breakdown.data.fiscal_year === year ? breakdown.data.threshold : null
  const profileThreshold = profileSummary && year != null && profileSummary.fiscal_year === year ? profileSummary.threshold ?? null : null
  const activeThreshold = current?.threshold ?? breakdownThreshold ?? profileThreshold ?? null

  const contributions: FactorContributionItem[] = (
    breakdown.data && current && breakdown.data.model_version === current.model_version
      ? breakdown.data.contributions
      : []
  ).map(item => ({ feature: item.feature, contribution: item.contribution }))

  const topPeers = peersResult.data?.peers.slice(0, 3).map(peer => peer.ticker) ?? []
  const compareHref = '#/compare' + query({ companies: [ticker, ...topPeers].join(','), year })
  const hasAnyStatements = rows.some(item => item.financials != null)
  const entityType = current?.financials?.entity_type ?? rows.find(item => item.financials?.entity_type)?.financials?.entity_type
  const financialSector = isFinancialSector(entityType)

  function exportReport() {
    void report.run(async () => {
      const item = await api<Schema<'ReportCreated'>>('/api/v1/reports/company/' + encodeURIComponent(ticker) + query({ year }), { method: 'POST' })
      await downloadReport(item.report_id)
    }, 'Đã tải báo cáo dự báo PDF.')
  }

  function exportAllFinancials() {
    const targetYear = year ?? rows.at(-1)?.year ?? 0
    const history = year != null ? rows.filter(item => item.year <= year) : rows
    const fields = Object.values(statementFields).flat()
    const file = toCsv([
      ['Mã chứng khoán', 'Năm tài chính', ...fields.map(key => financialNames[key] + ' (VND)')],
      ...history.filter(item => item.financials != null).reverse().map(item => [ticker, item.year, ...fields.map(key => item.financials?.[key] ?? null)]),
    ])
    downloadBlob(new Blob(['\uFEFF', file], { type: 'text/csv;charset=utf-8' }), ticker + '-tai-chinh-' + targetYear + '.csv')
  }

  return <div className="page company-workspace">
    <PageHeading
      title={company?.name || ticker}
      back="#/companies"
      description={company ? [company.ticker, current?.financials?.exchange ?? company.exchange,
        current?.financials && companyTypes[current.financials.entity_type]].filter(Boolean).join(' · ') : undefined}
      actions={company && <>
        <a className="text-link company-heading-link" href={compareHref}>
          <ArrowsLeftRight size={17} /> {topPeers.length ? 'So sánh với nhóm quy mô' : 'So sánh'}
        </a>
        {Boolean(session) && <ActionButton disabled={followPending} onAction={onTrack}><Plus size={16} /> {followPending ? 'Đang kiểm tra theo dõi…' : following ? 'Đang theo dõi' : 'Theo dõi'}</ActionButton>}
        {current?.ml_score != null && (
          <ActionButton disabled={report.busy} onAction={exportReport}>
            <DownloadSimple size={16} /> Tải báo cáo PDF
          </ActionButton>
        )}
        {hasAnyStatements && (
          <ActionButton onAction={exportAllFinancials}>
            <DownloadSimple size={16} /> Tải báo cáo tài chính CSV
          </ActionButton>
        )}
      </>}
    />
    {result.loading || result.error ? <Panel title="Hồ sơ doanh nghiệp"><LoadState {...result} /></Panel>
      : !data ? <Panel title="Hồ sơ doanh nghiệp"><State title="Không tìm thấy mã doanh nghiệp.">Quay lại danh mục để tìm theo mã hoặc tên.</State></Panel>
      : <>
        <div className="research-toolbar">
          <nav className="research-tabs" aria-label="Nội dung hồ sơ">
            {Object.entries(profileTabs).map(([key, label]) => <a key={key} aria-current={tab === key ? 'page' : undefined}
              href={companyPath(ticker, requested, key as ProfileTab)}>{label}</a>)}
          </nav>
          {!!availableYears.length && <label className="research-year">Năm tài chính
            <SelectField label="Năm tài chính" value={year ?? ''} onChange={event => { location.hash = companyPath(ticker, Number(event.target.value), tab).slice(1) }}>
              {availableYears.map(value => <option key={value} value={value}>{value}</option>)}
            </SelectField>
          </label>}
        </div>
        <Feedback error={report.error} success={report.success || trackSuccess} />
        {financialSector && entityType && (
          <p className="company-scope-notice" role="note">
            <Info size={16} aria-hidden />
            <span>
              Doanh nghiệp thuộc nhóm <strong>{companyTypes[entityType]}</strong> — nằm ngoài phạm vi mô hình kiệt quệ tài chính và Altman Z″ (chỉ áp dụng cho doanh nghiệp phi tài chính). Báo cáo tài chính vẫn được hiển thị đầy đủ để tra cứu.
            </span>
          </p>
        )}
        {hasRegWarning && reg && <Panel
          title="Cảnh báo theo Nghị định 155/2020/NĐ-CP"
          description={reg.decree_155_delisting_risk ? 'Có dấu hiệu thuộc diện hủy niêm yết bắt buộc theo Điều 120.' : 'Dấu hiệu cần theo dõi về vốn chủ và kết quả kinh doanh.'}
          className={reg.decree_155_delisting_risk ? 'reg-panel--delisting' : 'reg-panel--watch'}
        >
          <ul className="form-stack">{reg.notes.map(note => <li key={note}>{note}</li>)}</ul>
        </Panel>}
        {year === undefined || !current ? <Panel title="Dữ liệu doanh nghiệp"><State title={year ? 'Chưa có dữ liệu cho năm ' + year + '.' : 'Chưa có báo cáo tài chính hoặc dự báo.'}>
          {!!rows.length && 'Chọn năm tài chính khác để xem dữ liệu.'}
        </State></Panel> : <>
          {tab === 'overview' && <CompanyOverview
            ticker={ticker}
            data={data}
            row={current}
            previous={previous}
            threshold={activeThreshold}
            marketPercentile={profileSummary?.fiscal_year === current.year ? profileSummary.percentile ?? null : null}
            peerPercentile={peersResult.data?.score?.percentile ?? null}
            contributions={contributions}
            breakdownLoading={breakdown.loading}
            breakdownError={breakdown.error}
            breakdownReload={breakdown.reload}
            financialSector={financialSector}
            regStatus={reg?.status}
          />}
          {tab === 'financials' && <Statements
            ticker={ticker}
            data={data}
            row={current}
            onExport={exportAllFinancials}
          />}
          {tab === 'risk' && <Forecast
            ticker={ticker}
            data={data}
            row={current}
            previous={previous}
            threshold={activeThreshold}
            contributions={contributions}
            breakdownLoading={breakdown.loading}
            breakdownError={breakdown.error}
            breakdownReload={breakdown.reload}
            financialSector={financialSector}
            onExport={exportReport}
            exporting={report.busy}
          />}
          {tab === 'peers' && <PeerAnalysis
            ticker={ticker}
            year={year}
            peersResult={peersResult}
            financialSector={financialSector}
            entityType={entityType}
          />}
        </>}
      </>}
  </div>
}

function CompanyOverview({
  ticker,
  data,
  row,
  previous,
  threshold,
  marketPercentile,
  peerPercentile,
  contributions,
  breakdownLoading,
  breakdownError,
  breakdownReload,
  financialSector,
  regStatus,
}: {
  ticker: string
  data: Schema<'CompanyAnalytics'>
  row: Schema<'CompanyFinancialYear'>
  previous?: Schema<'CompanyFinancialYear'>
  threshold: number | null
  marketPercentile: number | null
  peerPercentile: number | null
  contributions: FactorContributionItem[]
  breakdownLoading: boolean
  breakdownError: unknown
  breakdownReload: () => void
  financialSector: boolean
  regStatus?: Schema<'RegulatoryFlags'>['status']
}) {
  const recent = data.years.filter(item => item.year <= row.year && item.year >= row.year - 9)
  const sameBasis = sameScoreBasis(recent)
  const byYear = new Map(recent.map(item => [item.year, item]))
  const trend = Array.from({ length: row.year - (recent[0]?.year ?? row.year) + 1 }, (_, index) => {
    const year = (recent[0]?.year ?? row.year) + index
    return { year, value: byYear.get(year)?.ml_score ?? null }
  })
  const change = previous?.ml_score != null && row.ml_score != null && sameScoreBasis([row, previous])
    ? row.ml_score - previous.ml_score
    : null
  const shortfall = resolveInterestShortfall(row)
  const hasAnyRatio = keyRatios.some(item => item.value(row.financials) != null)

  return <>
    <Panel
      title={'Tổng quan tín hiệu rủi ro · ' + row.year}
      description="Điểm từ số liệu kế toán quá khứ trên thang 0–1; chưa được hiệu chuẩn thành xác suất vỡ nợ."
      action={<a className="text-link" href={companyPath(ticker, row.year, 'risk')}>Xem phân tích chi tiết</a>}
    >
      <div className="company-exec-grid">
        <div className="risk-readout">
          {row.ml_score != null && threshold != null ? (
            <ScoreGaugeTrack
              score={row.ml_score}
              threshold={threshold}
              tone="vn"
              label="Điểm dự báo kiệt quệ"
              subtitle={row.model_version ?? undefined}
            />
          ) : row.ml_score != null ? (
            <div><strong>{score(row.ml_score)}</strong><RiskBadge level={row.risk_level} /></div>
          ) : financialSector ? (
            <State title="Ngoài phạm vi mô hình phi tài chính.">
              Doanh nghiệp thuộc nhóm tài chính nên không tính điểm dự báo kiệt quệ.
            </State>
          ) : (
            <State title="Chưa có dự báo cho năm này.">Bạn có thể xem báo cáo tài chính hoặc chọn kỳ khác.</State>
          )}
          {(row.ml_score != null || row.risk_level != null || shortfall != null || financialSector || regStatus === 'excluded_financial') && (
            <div className="inline-actions wrap">
              {financialSector && row.risk_level == null ? (
                <Badge
                  variant="outline"
                  className="risk-badge unknown"
                  title="Ngân hàng / Chứng khoán / Bảo hiểm — ngoài phạm vi mô hình phi tài chính"
                >
                  <i aria-hidden />Ngoài phạm vi
                </Badge>
              ) : (row.ml_score != null || row.risk_level != null) && (
                <RiskBadge level={row.risk_level} />
              )}
              {shortfall != null && (
                <span className={'shortfall-pill ' + (shortfall ? 'shortfall-yes' : 'shortfall-no')}>
                  {shortfall ? 'EBIT < Chi phí lãi vay' : 'EBIT ≥ Chi phí lãi vay'}
                </span>
              )}
              {(financialSector || regStatus === 'excluded_financial') && (
                <span className="compare-flag clear" title="Doanh nghiệp thuộc nhóm tài chính — ngoài phạm vi Nghị định 155">
                  NĐ 155: Ngoài phạm vi
                </span>
              )}
            </div>
          )}
          {row.ml_score != null && <p>Tín hiệu cho năm {row.year + 1}, dựa trên báo cáo năm {row.year}.</p>}
        </div>
        <dl className="company-exec-metrics">
          <div>
            <dt>Thay đổi so với năm trước</dt>
            <dd><ScoreDelta value={change} showSmallNote /></dd>
            <small>{change != null ? `So với năm ${row.year - 1}` : 'Chưa đủ dữ liệu kỳ trước cùng mô hình'}</small>
          </div>
          <div>
            <dt title="Vị trí tương đối của điểm trong thị trường, trên thang 0–100. Giá trị cao hơn tương ứng với điểm rủi ro cao hơn.">Bách phân vị thị trường</dt>
            <dd>{marketPercentile != null ? percent(marketPercentile) : '—'}</dd>
            <small>Toàn thị trường cùng kỳ &amp; phiên bản</small>
          </div>
          <div>
            <dt title="Vị trí tương đối của điểm trong nhóm cùng quy mô, trên thang 0–100. Giá trị cao hơn tương ứng với điểm rủi ro cao hơn.">Bách phân vị nhóm quy mô</dt>
            <dd>{peerPercentile != null ? percent(peerPercentile) : '—'}</dd>
            <small>Cùng sàn &amp; nhóm quy mô tài sản</small>
          </div>
          <div>
            <dt>Altman Z″ (tham chiếu)</dt>
            <dd>
              <span>{row.altman.value != null ? number(row.altman.value) : '—'}</span>
              <AltmanZone zone={row.altman.zone} />
              {row.altman.flags.includes('near_zero_liabilities') && (
                <Badge
                  variant="outline"
                  className="risk-badge medium"
                  title="Nợ phải trả dưới 1% tổng tài sản khiến hệ số Vốn chủ sở hữu / Nợ đẩy Altman Z″ lên rất cao."
                >
                  Nợ rất nhỏ (&lt;1% tài sản)
                </Badge>
              )}
            </dd>
            <small>Mốc: &lt; {number(data.altman.distress_below)} · &gt; {number(data.altman.safe_above)}</small>
          </div>
        </dl>
      </div>
    </Panel>
    <div className="company-overview">
      <Panel title="Tình hình tài chính" description={'Năm ' + row.year + ' · Tỷ đồng'}
        action={<a className="text-link" href={companyPath(ticker, row.year, 'financials')}>Xem báo cáo</a>}>
        {overviewAmounts.some(key => row.financials?.[key] != null) ? <dl className="company-figures">
          {overviewAmounts.map(key => {
            const value = row.financials?.[key]
            const yoy = yearOverYear(value, previous?.financials?.[key])
            return <div key={key}>
              <dt>{financialNames[key]}</dt><dd>{billions(value)}</dd>
              {yoy != null && <dd className="figure-context">{signed(yoy * 100, percent)} so với {row.year - 1}</dd>}
            </div>
          })}
        </dl> : <State title="Chưa có số liệu báo cáo cho năm này." />}
      </Panel>
      <Panel title="Chỉ số tài chính" description={'Năm ' + row.year}
        action={<a className="text-link" href={companyPath(ticker, row.year, 'peers')}>Đối chiếu theo quy mô</a>}>
        {hasAnyRatio ? <dl className="company-figures">
          {keyRatios.map(item => <div key={item.key}>
            <dt>{item.label}</dt><dd>{displayRatio(item.value(row.financials), item.unit)}</dd>
          </div>)}
        </dl> : <State title="Chưa có dữ liệu tỷ số tài chính cho năm này." />}
      </Panel>
    </div>
    <div className="detail-grid">
      <Panel
        title="Xu hướng điểm dự báo (5–10 năm)"
        description={sameBasis ? 'Kèm đường ngưỡng cảnh báo mô hình hiện hành.' : 'Cách tính điểm thay đổi giữa các kỳ; xem bảng bên dưới.'}
        action={<a className="text-link" href={companyPath(ticker, row.year, 'risk')}>Chi tiết lịch sử</a>}
      >
        {!trend.some(point => point.value != null)
          ? <State title={financialSector ? 'Ngoài phạm vi mô hình phi tài chính.' : 'Chưa có dự báo trong giai đoạn này.'} />
          : sameBasis ? <HistoryChart points={trend} label="Lịch sử dự báo kiệt quệ tài chính" valueLabel="Điểm dự báo" format={score} reference={threshold ?? undefined} />
          : <DataTable items={recent.filter(item => item.ml_score != null).reverse()} rowKey={item => item.year} caption="Lịch sử dự báo" columns={[
            { key: 'year', label: 'Năm tài chính', className: 'numeric', cell: item => item.year },
            { key: 'risk', label: 'Mức rủi ro', cell: item => <RiskBadge level={item.risk_level} /> },
            { key: 'model', label: 'Phiên bản mô hình', cell: item => item.model_version ? <span className="model-cell">{item.model_version}</span> : <span className="muted">—</span> },
          ]} />}
      </Panel>
      <Panel
        title="Yếu tố ảnh hưởng nổi bật"
        description="Các chỉ tiêu đóng góp lớn nhất vào điểm dự báo, đo bằng log-odds (logarit tỷ số khả năng xảy ra so với không xảy ra dấu hiệu kiệt quệ). Đây không phải mức thay đổi xác suất vỡ nợ."
        action={<a className="text-link" href={companyPath(ticker, row.year, 'risk')}>Xem đầy đủ</a>}
      >
        {breakdownLoading || breakdownError
          ? <LoadState loading={breakdownLoading} error={breakdownError} reload={breakdownReload} />
          : contributions.some(item => item.contribution !== 0)
            ? <FactorDivergingChart contributions={contributions} tone="vn" initialLimit={5} explanationSpace="log_odds" />
            : <State title="Chưa có phân rã đóng góp yếu tố cho năm này." />}
      </Panel>
    </div>
  </>
}

function displayRatio(value: number | null | undefined, unit: string) {
  if (value == null) return '—'
  return unit === '%' ? percent(value * 100) : number(value) + (unit ? ' ' + unit : '')
}

function RiskReadout({
  row,
  previous,
  financialSector,
}: {
  row: Schema<'CompanyFinancialYear'>
  previous?: Schema<'CompanyFinancialYear'>
  financialSector: boolean
}) {
  if (row.ml_score == null) {
    return financialSector
      ? <State title="Ngoài phạm vi mô hình phi tài chính.">Doanh nghiệp thuộc nhóm tài chính nên không tính điểm dự báo kiệt quệ.</State>
      : <State title="Chưa có dự báo cho năm này.">Bạn có thể xem báo cáo tài chính hoặc chọn kỳ khác.</State>
  }
  const change = previous?.ml_score != null && sameScoreBasis([row, previous]) ? row.ml_score - previous.ml_score : null
  const shortfall = resolveInterestShortfall(row)
  return <div className="risk-readout">
    <div><strong>{score(row.ml_score)}</strong><RiskBadge level={row.risk_level} /></div>
    {change != null && <div><ScoreDelta value={change} showSmallNote /><span>so với {row.year - 1}</span></div>}
    {shortfall != null && (
      <span className={'shortfall-pill ' + (shortfall ? 'shortfall-yes' : 'shortfall-no')}>
        {shortfall ? 'EBIT < Chi phí lãi vay trong năm báo cáo' : 'EBIT ≥ Chi phí lãi vay trong năm báo cáo'}
      </span>
    )}
    <p>Tín hiệu cho năm {row.year + 1}, dựa trên báo cáo năm {row.year} (thang 0–1, chưa hiệu chuẩn xác suất).</p>
  </div>
}

function Statements({
  ticker,
  data,
  row,
  onExport,
}: {
  ticker: string
  data: Schema<'CompanyAnalytics'>
  row: Schema<'CompanyFinancialYear'>
  onExport: () => void
}) {
  const [statement, setStatement] = useState<Statement>('earnings')
  const keys = statementFields[statement]
  const year = row.year
  const history = data.years.filter(item => item.year <= year)
  const byYear = new Map(history.map(item => [item.year, item]))
  const recentYears = Array.from({ length: 5 }, (_, index) => year - index)
    .filter(value => value >= (history[0]?.year ?? year))
  const chartRows: Schema<'CompanyFinancialYear'>[] = [...recentYears].reverse().map(value => byYear.get(value) ?? {
    year: value, financials: null, ml_score: null, risk_level: null, model_version: null,
    altman: { status: 'missing_statements', value: null, zone: null, fields: [], flags: [], components: [] },
  })
  const hasStatements = history.some(item => item.financials != null)

  return <>
    <Panel title="Báo cáo tài chính năm" description="Tỷ đồng · Giữ dấu thu, chi theo báo cáo gốc" className="statement-panel table-panel"
      action={<ActionButton onAction={onExport} disabled={!hasStatements}><DownloadSimple size={16} /> Tải CSV</ActionButton>}>
      <div className="panel-toolbar"><Segmented label="Nhóm báo cáo" value={statement}
        options={Object.entries(statementNames).map(([value, label]) => ({ value: value as Statement, label }))} onChange={setStatement} /></div>
      {hasStatements ? <DataTable items={[...keys]} rowKey={key => key} caption={statementNames[statement] + ', tỷ đồng'} columns={[
        { label: 'Chỉ tiêu', cell: key => <strong>{financialNames[key]}</strong> },
        ...recentYears.map((value, index) => ({
          label: String(value), className: 'numeric', cell: (key: Amount) => {
            const amount = byYear.get(value)?.financials?.[key]
            return index === 0 ? <strong>{billions(amount)}</strong> : billions(amount)
          },
        })),
      ]} /> : <State title="Chưa có số liệu báo cáo trong giai đoạn này." />}
    </Panel>
    {chartRows.some(item => keys.some(key => item.financials?.[key] != null)) &&
      <Panel title={'Diễn biến ' + statementNames[statement].toLocaleLowerCase('vi-VN')}>
        <FinancialBars kind={statement} rows={chartRows} selected={year} />
      </Panel>}
    <Panel
      title="EBIT, chi phí lãi vay và biên lợi nhuận"
      description="Đối chiếu EBIT (lợi nhuận trước lãi vay và thuế) với chi phí lãi vay. Mô hình xét dấu hiệu EBIT thấp hơn chi phí lãi vay trong 2 năm liên tiếp."
    >
      <EbitInterestAndMarginCharts rows={chartRows} selectedYear={year} />
    </Panel>
    <p className="analytics-source">Số liệu lấy từ báo cáo tài chính năm.
      {' '}<a href={'https://huggingface.co/datasets/' + data.source.dataset + '/tree/' + data.source.revision} target="_blank" rel="noreferrer">Xem nguồn dữ liệu</a>
    </p>
  </>
}

function Forecast({
  ticker,
  data,
  row,
  previous,
  threshold,
  contributions,
  breakdownLoading,
  breakdownError,
  breakdownReload,
  financialSector,
  onExport,
  exporting,
}: {
  ticker: string
  data: Schema<'CompanyAnalytics'>
  row: Schema<'CompanyFinancialYear'>
  previous?: Schema<'CompanyFinancialYear'>
  threshold: number | null
  contributions: FactorContributionItem[]
  breakdownLoading: boolean
  breakdownError: unknown
  breakdownReload: () => void
  financialSector: boolean
  onExport: () => void
  exporting: boolean
}) {
  const recent = data.years.filter(item => item.year <= row.year && item.year >= row.year - 9)
  const sameBasis = sameScoreBasis(recent)
  const byYear = new Map(recent.map(item => [item.year, item]))
  const historyPoints: ScoreHistoryChartPoint[] = Array.from({ length: row.year - (recent[0]?.year ?? row.year) + 1 }, (_, index) => {
    const year = (recent[0]?.year ?? row.year) + index
    const item = byYear.get(year)
    return {
      year,
      value: item?.ml_score ?? null,
      threshold: item?.threshold ?? (year === row.year ? threshold : null),
      riskLevel: item?.risk_level ?? null,
      interestShortfall: item ? resolveInterestShortfall(item) : null,
    }
  })
  const canExplain = contributions.some(item => item.contribution !== 0)
  const cashFlow = row.financials?.cfo
  const netIncome = row.financials?.net_income
  const liquidity = keyRatios.find(item => item.key === 'current_ratio')?.value(row.financials)

  return <>
    <div className="detail-grid">
      <Panel title={'Dự báo kiệt quệ tài chính · ' + row.year} className="company-signal"
        action={row.ml_score != null && <ActionButton disabled={exporting} onAction={onExport}><DownloadSimple size={16} /> Tải PDF</ActionButton>}>
        {row.ml_score != null && threshold != null && (
          <ScoreGaugeTrack
            score={row.ml_score}
            threshold={threshold}
            tone="vn"
            label="Vị trí điểm so với ngưỡng"
            subtitle={row.model_version ?? undefined}
          />
        )}
        <RiskReadout row={row} previous={previous} financialSector={financialSector} />
      </Panel>
      <Panel title={canExplain || breakdownLoading || breakdownError ? 'Yếu tố ảnh hưởng đến dự báo' : 'Chỉ tiêu tài chính liên quan'}>
        {breakdownLoading || breakdownError ? <LoadState loading={breakdownLoading} error={breakdownError} reload={breakdownReload} />
          : canExplain ? <FactorDivergingChart contributions={contributions} tone="vn" initialLimit={8} explanationSpace="log_odds" />
          : cashFlow == null && netIncome == null && liquidity == null ? <State title="Chưa có số liệu tài chính để đối chiếu." />
          : <dl className="company-figures">
            <div><dt>Dòng tiền từ kinh doanh</dt><dd>{billion(cashFlow)}</dd></div>
            <div><dt>Lợi nhuận sau thuế</dt><dd>{billion(netIncome)}</dd></div>
            <div><dt>Hệ số thanh toán hiện hành</dt><dd>{displayRatio(liquidity, 'lần')}</dd></div>
          </dl>}
      </Panel>
    </div>
    <Panel
      title="Lịch sử dự báo và ngưỡng cảnh báo"
      description={sameBasis ? 'Hiển thị ngưỡng cảnh báo, nửa ngưỡng và các kỳ có EBIT < Chi phí lãi vay.' : 'Cách tính điểm đã thay đổi giữa các kỳ. Xem mức rủi ro theo từng năm.'}
    >
      {threshold != null && (
        <div className="company-threshold-meta">
          <span>Ngưỡng Cao: <strong>{score(threshold)}</strong></span>
          <span>Nửa ngưỡng (Trung bình): <strong>{score(threshold / 2)}</strong></span>
          {row.model_version && <span>Phiên bản mô hình: <strong>{row.model_version}</strong></span>}
        </div>
      )}
      {!historyPoints.some(point => point.value != null)
        ? <State title={financialSector ? 'Ngoài phạm vi mô hình phi tài chính.' : 'Chưa có dự báo trong giai đoạn này.'} />
        : sameBasis ? <CompanyScoreHistoryChart points={historyPoints} selectedYear={row.year} fallbackThreshold={threshold} />
        : <DataTable items={recent.filter(item => item.ml_score != null).reverse()} rowKey={item => item.year} caption="Lịch sử dự báo" columns={[
          { key: 'year', label: 'Năm tài chính', className: 'numeric', cell: item => item.year },
          { key: 'risk', label: 'Mức rủi ro', cell: item => <RiskBadge level={item.risk_level} /> },
          { key: 'model', label: 'Phiên bản mô hình', cell: item => item.model_version ? <span className="model-cell">{item.model_version}</span> : <span className="muted">—</span> },
          { key: 'shortfall', label: 'EBIT < Chi phí lãi vay', cell: item => {
            const flag = resolveInterestShortfall(item)
            return flag == null ? '—' : flag ? 'Có' : 'Không'
          } },
        ]} />}
    </Panel>
    <Panel
      title="Đối chứng Altman Z″ (doanh nghiệp phi tài chính)"
      description={`Các mốc tham chiếu: vùng kiệt quệ < ${number(data.altman.distress_below)}, vùng an toàn > ${number(data.altman.safe_above)}.`}
    >
      {row.altman.flags.includes('near_zero_liabilities') && (
        <p className="company-scope-notice" role="note">
          <Info size={16} aria-hidden />
          <span>
            <strong>Cảnh báo ngoại lai Altman Z″:</strong> Nợ phải trả năm {row.year} dưới 1% tổng tài sản, khiến tỷ số Vốn chủ sở hữu / Nợ khuếch đại chỉ số Z″.
          </span>
        </p>
      )}
      {recent.some(item => item.altman.value != null) ? <>
        <CompanyZTrend rows={recent} selected={row.year} low={data.altman.distress_below} high={data.altman.safe_above} />
        {row.altman.value != null && <ContributionWaterfall value={row.altman.value} items={row.altman.components} />}
      </> : <State title={financialSector ? 'Ngoài phạm vi Altman Z″ (nhóm tài chính).' : 'Chưa có chỉ số Altman Z″ trong giai đoạn này.'} />}
    </Panel>
    <details className="research-disclosure">
      <summary>Phương pháp và giới hạn mô hình</summary>
      <p>Dự báo tập trung vào dấu hiệu lợi nhuận trước lãi vay và thuế thấp hơn chi phí lãi vay trong hai năm liên tiếp. Mức {riskLabels.high.toLocaleLowerCase('vi-VN')} cho biết điểm đã chạm ngưỡng cảnh báo.</p>
      <p>Các năm được ghi theo kỳ báo cáo. Điểm lịch sử được tính lại từ số liệu thu thập được về sau và chưa hiệu chuẩn xác suất vỡ nợ.</p>
    </details>
  </>
}

function PeerAnalysis({
  ticker,
  year,
  peersResult,
  financialSector,
  entityType,
}: {
  ticker: string
  year: number
  peersResult: { data: Schema<'PeerComparison'> | null; loading: boolean; error: unknown; reload: () => void }
  financialSector: boolean
  entityType?: Schema<'ReportedFinancials'>['entity_type']
}) {
  const { api } = useSession()
  const [metric, setMetric] = useState('net_margin')
  const trend = useLoad(ticker + '/trend/' + metric, signal => api<Schema<'FinancialTrend'>>(
    companyApi(ticker) + '/financial-trend' + query({ metric, years: 20 }), { signal },
  ))
  const comparison = peersResult.data
  const metrics = financialMetrics.filter(key => comparison?.metrics[key] != null)
  const peerKeys = [...(comparison?.score ? ['score'] : []), ...metrics]
  const readMetric = (key: string) => key === 'score' ? comparison?.score : comparison?.metrics[key]
  const formatMetric = (key: string, value: number | null | undefined) =>
    key === 'score' ? score(value) : displayRatio(value, metricUnit(key))
  const industry = peerKeys.some(key => readMetric(key)?.industry_average != null)
  const rawPoints = (trend.data?.items ?? []).filter(item => item.fiscal_year <= year && item.fiscal_year >= year - 7)
  const byTrendYear = new Map(rawPoints.map(item => [item.fiscal_year, item.value]))
  const startTrendYear = rawPoints.length ? Math.min(...rawPoints.map(item => item.fiscal_year)) : year
  const points = rawPoints.length
    ? Array.from({ length: year - startTrendYear + 1 }, (_, index) => {
        const fy = startTrendYear + index
        return { year: fy, value: byTrendYear.get(fy) ?? null }
      })
    : []
  const sizeDescription = comparison ? [
    comparison.peer_count + ' doanh nghiệp cùng sàn và nhóm quy mô tài sản',
    comparison.size_group ? 'Quy mô ' + metricLabel(comparison.size_group).toLocaleLowerCase('vi-VN') + (comparison.size_percentile != null ? ' (bách phân vị ' + percent(comparison.size_percentile) + ')' : '') : null,
    String(year),
  ].filter(Boolean).join(' · ') : undefined

  const peerPositionItems: PeerPositionItem[] = peerKeys.flatMap(key => {
    const entry = readMetric(key)
    if (!entry) return []
    return [{
      key,
      label: metricLabel(key),
      value: entry.value,
      percentile: entry.percentile,
      peerMedian: entry.peer_median,
      peerAverage: entry.peer_average,
      formattedValue: formatMetric(key, entry.value),
      formattedMedian: entry.peer_median != null ? formatMetric(key, entry.peer_median) : undefined,
      formattedAverage: entry.peer_average != null ? formatMetric(key, entry.peer_average) : undefined,
    }]
  })

  return <>
    {financialSector ? (
      <Panel title="Đối chiếu doanh nghiệp cùng quy mô">
        <State title="Ngoài phạm vi đối chiếu nhóm phi tài chính.">
          Doanh nghiệp thuộc nhóm {entityType && companyTypes[entityType] ? companyTypes[entityType].toLocaleLowerCase('vi-VN') : 'tài chính'} nên không xếp nhóm quy mô và không đối chiếu điểm dự báo kiệt quệ với doanh nghiệp phi tài chính.
        </State>
      </Panel>
    ) : <>
    <Panel title="Vị thế so với trung vị nhóm (P50)" description={sizeDescription}>
      {peersResult.loading || peersResult.error ? <LoadState {...peersResult} /> : !comparison
        ? <State title="Chưa có dữ liệu đối chiếu cho năm này." />
        : <PeerPositionPlot ticker={ticker} items={peerPositionItems} />}
    </Panel>
    <Panel title="Đối chiếu với doanh nghiệp cùng quy mô" className="table-panel" description={sizeDescription}>
      {peersResult.loading || peersResult.error ? <LoadState {...peersResult} /> : !comparison
        ? <State title="Chưa có dữ liệu đối chiếu cho năm này." /> : <>
          <DataTable items={peerKeys} rowKey={key => key} caption="Đối chiếu chỉ số tài chính" columns={[
            { label: 'Chỉ số', cell: key => metricLabel(key) },
            { label: ticker, className: 'numeric', cell: key => formatMetric(key, readMetric(key)?.value) },
            { label: <span title="Vị trí tương đối của chỉ số trong nhóm, trên thang 0–100; giá trị cao hơn tương ứng với chỉ số lớn hơn.">Bách phân vị</span>, className: 'numeric', cell: key => {
              const pct = readMetric(key)?.percentile
              return pct != null ? percent(pct) : '—'
            } },
            { label: 'Trung bình nhóm', className: 'numeric', cell: key => formatMetric(key, readMetric(key)?.peer_average) },
            { label: <span title="Trung vị (P50) là giá trị ở giữa khi sắp xếp các doanh nghiệp theo chỉ số.">Trung vị nhóm</span>, className: 'numeric', cell: key => formatMetric(key, readMetric(key)?.peer_median) },
            ...(industry ? [
              { label: 'Trung bình ngành', className: 'numeric', cell: (key: string) => formatMetric(key, readMetric(key)?.industry_average) },
              { label: 'Trung vị ngành', className: 'numeric', cell: (key: string) => formatMetric(key, readMetric(key)?.industry_median) },
            ] : []),
          ]} />
          {!!comparison.peers.length && <div className="peer-shortlist">
            <strong>Doanh nghiệp cùng nhóm ({comparison.peers.length})</strong>
            <div className="peer-chip-list">
              {comparison.peers.slice(0, 8).map(peer => <div key={peer.ticker} className="peer-chip" title={peer.name}>
                <CompanyLink ticker={peer.ticker} details={false} year={year} />
                {peer.score != null && <span className="peer-chip-score">{score(peer.score)}</span>}
                <RiskBadge level={peer.risk_level} />
              </div>)}
            </div>
            <a className="text-link" href={'#/compare' + query({ companies: [ticker, ...comparison.peers.slice(0, 3).map(peer => peer.ticker)].join(','), year })}>
              So sánh cùng kỳ với nhóm quy mô
            </a>
          </div>}
        </>}
    </Panel>
    </>}
    <Panel title="Xu hướng chỉ số tài chính" action={<SelectField label="Chỉ số tài chính" value={metric} onChange={event => setMetric(event.target.value)}>
      {financialMetrics.map(item => <option key={item} value={item}>{metricLabel(item)}</option>)}
    </SelectField>}>
      {trend.loading || trend.error ? <LoadState {...trend} /> : points.some(item => item.value != null)
        ? <HistoryChart points={points} label={metricLabel(metric)}
          valueLabel={metricLabel(metric)} format={value => displayRatio(value, metricUnit(metric))} />
        : <State title="Chưa có dữ liệu cho chỉ số này." />}
    </Panel>
  </>
}
