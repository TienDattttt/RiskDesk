import { ArrowDown, ArrowsLeftRight, ArrowUp, BookmarkSimple, DownloadSimple, FunnelSimple, Plus, Trash, X } from '@phosphor-icons/react'
import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { ActionButton, CompanyLink, DataTable, Feedback, LoadState, PageHeading, Pagination, Panel, RiskBadge, Segmented, SelectField, State, type Column } from '@/components/common'
import { ScoreSparkline } from '@/components/charts'
import { ScreeningDistributionChart, ScreeningSummaryStrip, medianOfScores, summarizeCompanies } from '@/components/scoring/ScreeningCharts'
import { WatchlistPickerDialog } from '@/components/scoring/WatchlistPickerDialog'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { query, type Schema } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { count, deltaScore, downloadBlob, metricLabel, number, percent, score } from '@/lib/format'
import { maxComparisonCompanies } from '@/lib/financial'
import { useRoute } from '@/lib/navigation'
import { riskLabels, riskLevel, toCsv, type RiskLevel } from '@/lib/risk'
import { formatFilterValue, metricUnit, parseFilterValue } from '@/lib/screening'
import { useSession } from '@/lib/session'
import '@/styles/scoring.css'

const base = '/api/v1/screening'
const pageSize = 20
const operations = [['gte', '≥'], ['gt', '>'], ['lte', '≤'], ['lt', '<'], ['eq', '='], ['between', 'Trong khoảng'], ['in', 'Một trong các giá trị']] as const
const operatorSymbols: Record<string, string> = { gte: '≥', gt: '>', lte: '≤', lt: '<', eq: '=', between: 'trong', in: 'thuộc' }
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
type RiskLevelFilter = NonNullable<Request['risk_level']>
type FromRiskLevelFilter = NonNullable<Request['from_risk_level']>
type TransitionFilter = NonNullable<Request['transition']>
const initialRules = { logic: 'AND', conditions: {} } satisfies Pick<Request, 'logic' | 'conditions'>

const riskFilterLabels: Record<RiskLevelFilter, string> = {
  ...riskLabels,
  unscored: 'Chưa có điểm',
}

const transitionLabels: Record<TransitionFilter, string> = {
  entered_high: 'Mới vào vùng Cao',
  improved_from_high: 'Thoát vùng Cao',
}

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

function formatConditionLabel(metric: string, condition: Schema<'FilterCondition'>) {
  const name = metricLabel(metric)
  const unit = metricUnit(metric)
  const suffix = unit === '%' ? '%' : unit ? ' ' + unit : ''
  const fmt = (val: number) => (metric === 'score' ? score(val) : formatFilterValue(metric, val) + suffix)
  if (condition.operator === 'between' && Array.isArray(condition.value)) {
    return `${name} trong ${fmt(condition.value[0])}–${fmt(condition.value[1])}`
  }
  if (condition.operator === 'in' && Array.isArray(condition.value)) {
    return `${name} thuộc [${condition.value.map(fmt).join('; ')}]`
  }
  if (typeof condition.value === 'number') {
    return `${name} ${operatorSymbols[condition.operator] ?? condition.operator} ${fmt(condition.value)}`
  }
  return name
}

function formatSavedViewSummary(rawFilters: unknown): string {
  if (!rawFilters || typeof rawFilters !== 'object') return '—'
  const parsed = rawFilters as Partial<Request>
  const parts: string[] = []
  if (parsed.year) parts.push(`Năm ${parsed.year}`)
  if (parsed.exchange) parts.push(parsed.exchange)
  if (parsed.risk_level) parts.push(`Mức rủi ro: ${riskFilterLabels[parsed.risk_level] ?? parsed.risk_level}`)
  if (parsed.from_risk_level) parts.push(`Mức năm trước: ${riskLabels[parsed.from_risk_level] ?? parsed.from_risk_level}`)
  if (parsed.transition) parts.push(`Chuyển dịch: ${transitionLabels[parsed.transition] ?? parsed.transition}`)
  const condEntries = Object.entries(parsed.conditions ?? {})
  if (condEntries.length > 1 && parsed.logic === 'OR') {
    parts.push('Thỏa ít nhất 1')
  }
  for (const [metric, condition] of condEntries) {
    parts.push(formatConditionLabel(metric, condition))
  }
  return parts.length ? parts.join(' · ') : 'Tất cả doanh nghiệp'
}

function parseRiskFilterParam(value: string | null): RiskLevelFilter | null {
  return value === 'low' || value === 'medium' || value === 'high' || value === 'unscored' ? value : null
}

function parseFromRiskParam(value: string | null): FromRiskLevelFilter | null {
  return value === 'low' || value === 'medium' || value === 'high' ? value : null
}

function parseTransitionParam(value: string | null): TransitionFilter | null {
  return value === 'entered_high' || value === 'improved_from_high' ? value : null
}

export default function Screening({ initialYear }: { initialYear?: number }) {
  const { api, downloadReport, session } = useSession()
  const { params } = useRoute()
  const urlRiskLevel = parseRiskFilterParam(params.get('risk_level'))
  const urlFromRiskLevel = parseFromRiskParam(params.get('from_risk_level'))
  const urlTransition = parseTransitionParam(params.get('transition'))
  const [manualYear, setManualYear] = useState(initialYear)
  const prevInitialYear = useRef(initialYear)
  const [exchange, setExchange] = useState<Exchange | ''>('')
  const [logic, setLogic] = useState<'AND' | 'OR'>('AND')
  const [conditions, setConditions] = useState<Condition[]>([])
  const [rules, setRules] = useState<Pick<Request, 'logic' | 'conditions'>>(initialRules)
  const [preset, setPreset] = useState<string | null>(() => (
    urlRiskLevel === 'high' && !urlFromRiskLevel && !urlTransition
      ? 'high'
      : urlRiskLevel || urlFromRiskLevel || urlTransition ? null : 'all'
  ))
  const [riskLevelFilter, setRiskLevelFilter] = useState<RiskLevelFilter | null>(urlRiskLevel)
  const [fromRiskLevel, setFromRiskLevel] = useState<FromRiskLevelFilter | null>(urlFromRiskLevel)
  const [transitionFilter, setTransitionFilter] = useState<TransitionFilter | null>(urlTransition)
  const [savedId, setSavedId] = useState<number | null>(null)
  const [viewName, setViewName] = useState('')
  const [saveError, setSaveError] = useState('')
  const [filterError, setFilterError] = useState('')
  const [selected, setSelected] = useState<string[]>([])
  const selectedSnapshots = useRef(new Map<string, Company>())
  const [group, setGroup] = useState<keyof typeof groups>('overview')
  const [page, setPage] = useState(1)
  const [sort, setSort] = useState({ metric: 'score', order: 'desc' as 'asc' | 'desc' })
  const [watchlistOpen, setWatchlistOpen] = useState(false)
  const [watchlistFeedback, setWatchlistFeedback] = useState('')
  const appliedRouteFilter = useRef<string | null>(null)
  const task = useTask()
  const options = useLoad('screening-options', signal => api<Schema<'ScreeningOptions'>>(base + '/options', { signal }))
  const saved = useLoad('saved-views', signal => api<Schema<'SavedView'>[]>(base + '/views', { signal }))
  const year = manualYear ?? options.data?.years[0]
  const years = [...new Set([...(year ? [year] : []), ...(options.data?.years ?? [])])].sort((a, b) => b - a)
  const supported = options.data?.metrics ?? []
  const metrics = ['score', ...supported]
  const columns = groups[group].filter(key => key === 'score' || supported.includes(key))
  const hasConditionRules = Object.keys(rules.conditions).length > 0
  const hasRules = hasConditionRules || riskLevelFilter != null || fromRiskLevel != null
  const isFiltered = hasRules || transitionFilter != null
  const filters: Request | null = year
    ? {
        year,
        ...rules,
        ...(exchange ? { exchange } : {}),
        ...(riskLevelFilter ? { risk_level: riskLevelFilter } : {}),
        ...(fromRiskLevel ? { from_risk_level: fromRiskLevel } : {}),
        ...(transitionFilter ? { transition: transitionFilter } : {}),
      }
    : null
  const rankQuery = query({
    year,
    exchange,
    transition: transitionFilter ?? undefined,
    page,
    page_size: pageSize,
    sort_by: sort.metric,
    order: sort.order,
  })
  const ranked = useLoad<Schema<'RankingPage'>>(hasRules ? JSON.stringify(filters) + '/' + savedId : rankQuery, async signal => {
    if (hasRules && filters) {
      const items = await api<Company[]>(savedId ? base + '/views/' + savedId + '/run' : base + '/filter',
        savedId ? { signal } : { method: 'POST', body: filters, signal })
      return { items, total: items.length, page: 1, page_size: items.length || pageSize, summary: null }
    }
    if (!year) return { items: [], total: 0, page: 1, page_size: pageSize, summary: null }
    return api<Schema<'RankingPage'>>(base + '/ranking' + rankQuery, { signal })
  })
  const universeProbe = useLoad(
    isFiltered && year ? `screening-universe-${year}-${exchange || 'all'}` : '',
    signal => isFiltered && year
      ? api<Schema<'RankingPage'>>(base + '/ranking' + query({ year, exchange, page: 1, page_size: 1 }), { signal })
      : Promise.resolve(null),
  )

  const threshold = options.data?.threshold ?? null

  useEffect(() => {
    if (prevInitialYear.current !== initialYear) {
      prevInitialYear.current = initialYear
      if (initialYear !== undefined) {
        setManualYear(initialYear)
        setPage(1)
      }
    }
  }, [initialYear])

  useEffect(() => {
    const routeKey = urlRiskLevel || urlFromRiskLevel || urlTransition
      ? `${urlRiskLevel ?? ''}:${urlFromRiskLevel ?? ''}:${urlTransition ?? ''}`
      : ''
    if (!routeKey) {
      if (appliedRouteFilter.current) {
        appliedRouteFilter.current = ''
        setRiskLevelFilter(null)
        setFromRiskLevel(null)
        setTransitionFilter(null)
        setRules(initialRules)
        setConditions([])
        setLogic('AND')
        setPreset('all')
        setPage(1)
        setSavedId(null)
        setFilterError('')
      } else {
        appliedRouteFilter.current = ''
      }
      return
    }
    if (appliedRouteFilter.current === routeKey) return
    appliedRouteFilter.current = routeKey
    setRiskLevelFilter(urlRiskLevel)
    setFromRiskLevel(urlFromRiskLevel)
    setTransitionFilter(urlTransition)
    setRules(initialRules)
    setConditions([])
    setLogic('AND')
    setPreset(urlRiskLevel === 'high' && !urlFromRiskLevel && !urlTransition ? 'high' : null)
    setPage(1)
    setSavedId(null)
    setFilterError('')
  }, [urlFromRiskLevel, urlRiskLevel, urlTransition])

  const rankedItems = useMemo(() => ranked.data?.items ?? [], [ranked.data])

  useEffect(() => {
    for (const row of rankedItems) {
      if (selectedSnapshots.current.has(row.ticker)) {
        selectedSnapshots.current.set(row.ticker, row)
      }
    }
  }, [rankedItems])

  useEffect(() => {
    selectedSnapshots.current.clear()
    setSelected([])
  }, [year])

  const items = useMemo(() => {
    if (!hasRules) return rankedItems
    return [...rankedItems].sort((a, b) => {
      if (sort.metric === 'ticker') return (sort.order === 'asc' ? 1 : -1) * a.ticker.localeCompare(b.ticker)
      const first = valueOf(a, sort.metric)
      const second = valueOf(b, sort.metric)
      if (first == null || second == null) return Number(first == null) - Number(second == null) || a.ticker.localeCompare(b.ticker)
      return (sort.order === 'asc' ? first - second : second - first) || a.ticker.localeCompare(b.ticker)
    }).slice((page - 1) * pageSize, page * pageSize)
  }, [hasRules, page, rankedItems, sort.metric, sort.order])

  const summary = useMemo(
    () => (hasRules ? summarizeCompanies(rankedItems, threshold) : (ranked.data?.summary ?? summarizeCompanies(rankedItems, threshold))),
    [hasRules, ranked.data?.summary, rankedItems, threshold],
  )
  const totalCount = ranked.data?.total ?? 0
  const universeTotal = isFiltered ? (universeProbe.data?.total ?? null) : totalCount
  const medianScore = useMemo(
    () => (isFiltered && totalCount <= rankedItems.length ? medianOfScores(rankedItems) : null),
    [isFiltered, rankedItems, totalCount],
  )

  function updateRules(next: Pick<Request, 'logic' | 'conditions'>, nextPreset: string | null) {
    setRules(next)
    setPreset(nextPreset)
    setPage(1)
    setSavedId(null)
    setFilterError('')
  }

  function removeConditionChip(metricKey: string) {
    const nextConditions = { ...rules.conditions }
    delete nextConditions[metricKey]
    const remainingKeys = Object.keys(nextConditions)
    updateRules(
      { logic: rules.logic, conditions: nextConditions },
      remainingKeys.length || riskLevelFilter || fromRiskLevel || transitionFilter ? null : 'all',
    )
    setConditions(readConditions(nextConditions))
  }

  function clearAllFilters() {
    setExchange('')
    setRiskLevelFilter(null)
    setFromRiskLevel(null)
    setTransitionFilter(null)
    setLogic('AND')
    setConditions([])
    updateRules(initialRules, 'all')
  }

  function choosePreset(next: typeof presets[number]) {
    if (next.key === 'high') {
      setRiskLevelFilter('high')
      setFromRiskLevel(null)
      setTransitionFilter(null)
      updateRules(initialRules, 'high')
      setConditions([])
      setLogic('AND')
      return
    }
    const entries: Rule = next.metric == null ? {} : {
      [next.metric]: { operator: 'lt', value: next.key === 'liquidity' ? 1 : 0 },
    }
    setRiskLevelFilter(null)
    setFromRiskLevel(null)
    setTransitionFilter(null)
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
        if (item.operator === 'in') {
          setFilterError(
            item.metric === 'score'
              ? 'Nhập các điểm dự báo từ 0 đến 1, phân cách bằng dấu chấm phẩy (ví dụ: 0,1; 0,2).'
              : 'Nhập các giá trị số cho ' + metricLabel(item.metric).toLocaleLowerCase('vi-VN') + ', phân cách bằng dấu chấm phẩy (ví dụ: 10; 20; 30).',
          )
        } else {
          setFilterError(item.metric === 'score' ? 'Nhập điểm dự báo từ 0 đến 1.' : 'Nhập số cho ' + metricLabel(item.metric).toLocaleLowerCase('vi-VN') + '.')
        }
        return
      }
      const numeric = values as number[]
      if (item.operator === 'between' && numeric[0] > numeric[1]) {
        setFilterError('Giá trị đầu khoảng phải nhỏ hơn hoặc bằng giá trị cuối.'); return
      }
      entries[item.metric] = { operator: item.operator, value: item.operator === 'between' || item.operator === 'in' ? numeric : numeric[0] }
    }
    const nextPreset = conditions.length > 0 || riskLevelFilter || fromRiskLevel || transitionFilter ? null : 'all'
    updateRules({ logic, conditions: entries }, nextPreset)
  }

  function openView(view: Schema<'SavedView'>) {
    const savedFilters = view.filters as Request
    const nextRisk = savedFilters.risk_level ?? null
    const nextFromRisk = savedFilters.from_risk_level ?? null
    const nextTransition = savedFilters.transition ?? null
    setRiskLevelFilter(nextRisk)
    setFromRiskLevel(nextFromRisk)
    setTransitionFilter(nextTransition)
    updateRules(
      { conditions: savedFilters.conditions ?? {}, logic: savedFilters.logic ?? 'AND' },
      nextRisk === 'high' && !nextFromRisk && !nextTransition && !Object.keys(savedFilters.conditions ?? {}).length ? 'high' : null,
    )
    setManualYear(savedFilters.year)
    setExchange(savedFilters.exchange ?? '')
    setLogic(savedFilters.logic ?? 'AND')
    setConditions(readConditions(savedFilters.conditions ?? {}))
    setSavedId(view.id)
  }

  function save(event: FormEvent) {
    event.preventDefault()
    if (!filters) return
    if (!viewName.trim()) {
      setSaveError('Nhập tên bộ lọc trước khi lưu.')
      return
    }
    setSaveError('')
    void task.run(async () => {
      await api(base + '/views', { method: 'POST', body: { name: viewName.trim(), filters } })
      setViewName('')
      saved.reload()
    }, 'Đã lưu bộ lọc.')
  }

  function editCondition(id: number, change: Partial<Condition>) {
    setConditions(rows => rows.map(row => row.id === id ? { ...row, ...change } : row))
  }

  function exportExcel() {
    if (!filters) return
    void task.run(async () => {
      const report = await api<Schema<'ReportCreated'>>('/api/v1/reports/screening', { method: 'POST', body: { filters } })
      await downloadReport(report.report_id)
    }, 'Đã tải báo cáo Excel.')
  }

  function exportSelectedCsv() {
    const byTicker = new Map<string, Company>(selectedSnapshots.current)
    for (const row of rankedItems) byTicker.set(row.ticker, row)
    const picked = selected.map(ticker => byTicker.get(ticker)).filter((row): row is Company => row != null)
    if (!picked.length) return
    const header = ['Mã', 'Doanh nghiệp', 'Sàn', 'Năm', 'Điểm dự báo', 'Thay đổi so với năm trước', 'Mức rủi ro', ...columns.filter(c => c !== 'score').map(c => metricLabel(c))]
    const body = picked.map(row => {
      const lvl = riskLevel(row.score, threshold)
      return [
        row.ticker,
        row.name,
        row.exchange,
        row.fiscal_year,
        row.score != null ? score(row.score) : '',
        row.score_delta != null ? deltaScore(row.score_delta) : '',
        lvl ? riskLabels[lvl] : 'Chưa có điểm',
        ...columns.filter(c => c !== 'score').map(c => renderValue(valueOf(row, c), c)),
      ]
    })
    downloadBlob(
      new Blob(['\uFEFF' + toCsv([header, ...body])], { type: 'text/csv;charset=utf-8' }),
      `sang-loc-${year ?? 'data'}.csv`,
    )
  }

  const nextMetric = metrics.find(key => !conditions.some(row => row.metric === key))
  const comparisonPath = '#/compare' + query({ companies: selected.join(','), year })
  const activeConditionEntries = Object.entries(rules.conditions)
  const hasActiveChips = Boolean(exchange) || Boolean(riskLevelFilter) || Boolean(fromRiskLevel) || Boolean(transitionFilter) || activeConditionEntries.length > 0

  const resultsColumns: Column<Company>[] = [
    {
      key: 'comparison', label: <span className="sr-only">Chọn để so sánh</span>,
      cell: row => <input type="checkbox" className="comparison-checkbox" aria-label={'Chọn ' + row.ticker + ' để so sánh'}
        checked={selected.includes(row.ticker)} disabled={!selected.includes(row.ticker) && selected.length >= maxComparisonCompanies}
        onChange={event => {
          const checked = event.target.checked
          if (checked) {
            selectedSnapshots.current.set(row.ticker, row)
          } else {
            selectedSnapshots.current.delete(row.ticker)
          }
          setSelected(current => checked ? [...current, row.ticker] : current.filter(item => item !== row.ticker))
        }} />,
    },
    { label: 'Doanh nghiệp', cell: row => <CompanyLink ticker={row.ticker} name={row.name} year={year} /> },
    { label: 'Sàn', cell: row => <span className="exchange">{row.exchange}</span> },
    ...columns.map(key => ({
      key,
      label: metricLabel(key),
      className: 'numeric',
      cell: (row: Company) => key === 'score' ? <strong>{score(row.score)}</strong> : renderValue(valueOf(row, key), key),
    })),
    ...(group === 'overview' ? [
      {
        key: 'score_delta',
        label: 'Thay đổi so với năm trước',
        className: 'numeric',
        cell: (row: Company) => {
          if (row.score_delta == null) return <span className="muted">—</span>
          const tone = row.score_delta < 0 ? 'positive' : row.score_delta > 0 ? 'negative' : 'muted'
          return <span className={'delta ' + tone}>
            {row.score_delta > 0 ? <ArrowUp size={12} weight="bold" aria-hidden /> : row.score_delta < 0 ? <ArrowDown size={12} weight="bold" aria-hidden /> : null}
            {deltaScore(row.score_delta)}
          </span>
        },
      },
      {
        key: 'recent_scores',
        label: 'Xu hướng 5 năm',
        cell: (row: Company) => <ScoreSparkline
          points={(row.recent_scores ?? []).map(point => ({ year: point.year, score: point.score ?? null }))}
          threshold={threshold}
          riskLevel={riskLevel(row.score, threshold)}
          ticker={row.ticker}
        />,
      },
      { key: 'risk_level', label: 'Mức rủi ro', cell: (row: Company) => <RiskBadge level={riskLevel(row.score, threshold)} /> },
    ] : []),
  ]

  return <div className="page screening-workspace">
    <PageHeading title="Sàng lọc doanh nghiệp" description="Tìm doanh nghiệp theo sức khỏe tài chính, thanh khoản và mức rủi ro dự báo."
      actions={filters && <ActionButton disabled={task.busy} onAction={exportExcel}><DownloadSimple size={16} /> Xuất Excel (kết quả lọc)</ActionButton>} />
    {options.loading || options.error ? <Panel title="Thiết lập sàng lọc"><LoadState {...options} /></Panel> : <>
    <Panel title="Bộ lọc" description={threshold != null ? `Ngưỡng cảnh báo mô hình hiện hành: ${score(threshold)} (thang 0–1)` : undefined}>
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
        {hasActiveChips && <div className="screening-chips-bar" role="region" aria-label="Điều kiện lọc đang áp dụng">
          {exchange && <span className="filter-chip">
            Sàn: {exchange}
            <button type="button" className="filter-chip-remove" aria-label={`Bỏ lọc sàn ${exchange}`} onClick={() => { setExchange(''); setPage(1); setSavedId(null) }}>
              <X size={12} weight="bold" aria-hidden />
            </button>
          </span>}
          {riskLevelFilter && <span className="filter-chip">
            Mức rủi ro: {riskFilterLabels[riskLevelFilter]}
            <button type="button" className="filter-chip-remove" aria-label="Bỏ lọc mức rủi ro" onClick={() => {
              setRiskLevelFilter(null)
              setPreset(hasConditionRules || fromRiskLevel || transitionFilter ? null : 'all')
              setPage(1)
              setSavedId(null)
            }}>
              <X size={12} weight="bold" aria-hidden />
            </button>
          </span>}
          {fromRiskLevel && <span className="filter-chip">
            Mức năm trước: {riskLabels[fromRiskLevel]}
            <button type="button" className="filter-chip-remove" aria-label="Bỏ lọc mức rủi ro năm trước" onClick={() => {
              setFromRiskLevel(null)
              setPreset(hasConditionRules || riskLevelFilter || transitionFilter ? null : 'all')
              setPage(1)
              setSavedId(null)
            }}>
              <X size={12} weight="bold" aria-hidden />
            </button>
          </span>}
          {transitionFilter && <span className="filter-chip">
            Chuyển dịch: {transitionLabels[transitionFilter]}
            <button type="button" className="filter-chip-remove" aria-label="Bỏ lọc chuyển dịch rủi ro" onClick={() => {
              setTransitionFilter(null)
              setPreset(hasConditionRules || riskLevelFilter || fromRiskLevel ? null : 'all')
              setPage(1)
              setSavedId(null)
            }}>
              <X size={12} weight="bold" aria-hidden />
            </button>
          </span>}
          {activeConditionEntries.length > 1 && <span className="filter-chip">
            Kết hợp: {rules.logic === 'OR' ? 'Thỏa ít nhất một' : 'Thỏa tất cả'}
          </span>}
          {activeConditionEntries.map(([metricKey, condition]) => <span key={metricKey} className="filter-chip">
            {formatConditionLabel(metricKey, condition)}
            <button type="button" className="filter-chip-remove" aria-label={`Bỏ điều kiện ${metricLabel(metricKey)}`} onClick={() => removeConditionChip(metricKey)}>
              <X size={12} weight="bold" aria-hidden />
            </button>
          </span>)}
          <Button type="button" variant="ghost" className="desk-button" onClick={clearAllFilters}>Xóa tất cả</Button>
        </div>}
        <details className="research-disclosure">
          <summary><FunnelSimple size={16} /> Điều kiện lọc tùy chỉnh {hasConditionRules && <span>· {count(Object.keys(rules.conditions).length)} đang áp dụng</span>}</summary>
          <form className="form-stack" noValidate onSubmit={apply}>
            {conditions.length > 1 && <label className="research-year">Kết hợp điều kiện
              <SelectField label="Kết hợp điều kiện" value={logic} onChange={event => setLogic(event.target.value as typeof logic)}>
                <option value="AND">Thỏa tất cả</option><option value="OR">Thỏa ít nhất một</option>
              </SelectField>
            </label>}
            {conditions.map(item => <div className="filter-row" key={item.id}>
              <SelectField label="Chỉ tiêu lọc" value={item.metric} onChange={event => editCondition(item.id, { metric: event.target.value, value: '', end: '' })}>
                {[...new Set([...metrics, item.metric])].map(key => <option key={key} value={key}>{metricLabel(key)}</option>)}
              </SelectField>
              <SelectField label="Phép so sánh" value={item.operator} onChange={event => {
                const nextOperator = event.target.value as Condition['operator']
                editCondition(item.id, { operator: nextOperator, ...(nextOperator === 'between' ? {} : { end: '' }) })
              }}>
                {operations.map(([value, label]) => <option value={value} key={value}>{label}</option>)}
              </SelectField>
              <FilterValue label="Giá trị so sánh" metric={item.metric} value={item.value}
                placeholder={item.operator === 'in' ? '10; 20; 30' : 'Giá trị'} onChange={value => editCondition(item.id, { value })} />
              {item.operator === 'between' && <FilterValue label="Giá trị cuối khoảng" metric={item.metric} value={item.end} placeholder="Đến" onChange={end => editCondition(item.id, { end })} />}
              <Button className="icon-button" type="button" variant="ghost" size="icon" aria-label={'Bỏ điều kiện ' + metricLabel(item.metric)}
                onClick={() => setConditions(rows => rows.filter(row => row.id !== item.id))}><X size={16} /></Button>
            </div>)}
            {conditions.some(item => item.operator === 'in') && <p className="field-hint">Ngăn cách các giá trị bằng dấu chấm phẩy (ví dụ: 10; 20; 30).</p>}
            <Feedback error={filterError} success="" />
            <div className="inline-actions wrap">
              <Button className="desk-button" type="submit" disabled={!year}>Áp dụng điều kiện</Button>
              <Button className="desk-button" type="button" variant="outline" disabled={!nextMetric}
                onClick={() => nextMetric && setConditions(rows => [...rows, { id: 1 + Math.max(-1, ...rows.map(row => row.id)), metric: nextMetric, operator: 'gte', value: '', end: '' }])}><Plus size={16} /> Thêm điều kiện</Button>
            </div>
          </form>
        </details>
    </Panel>
    <div className="scoring-boundary-box" role="note" aria-label="Phạm vi mô hình HOSE/HNX">
      <strong>Lưu ý phạm vi mô hình (HOSE/HNX)</strong>
      <span>
        Điểm dự báo trên thang 0–1{threshold != null ? ` (ngưỡng cảnh báo hiện hành ${score(threshold)})` : ''} là dấu hiệu kiệt quệ tài chính được xác định từ số liệu kế toán quá khứ
        (nhận diện doanh nghiệp có lợi nhuận trước lãi vay và thuế — EBIT — thấp hơn chi phí lãi vay trong 2 năm liên tiếp) cho doanh nghiệp phi tài chính,
        chưa hiệu chuẩn thành xác suất vỡ nợ thực tế và không phải khuyến nghị đầu tư.
      </span>
    </div>
    <Feedback error={task.error} success={task.success || watchlistFeedback} />
    {year && !ranked.loading && !ranked.error && <>
      <ScreeningSummaryStrip
        summary={summary}
        total={totalCount}
        universeTotal={universeTotal}
        medianScore={medianScore}
        threshold={threshold}
        isFiltered={isFiltered}
        year={year}
      />
      <ScreeningDistributionChart
        items={rankedItems}
        summary={summary}
        threshold={threshold}
        isFiltered={isFiltered}
      />
    </>}
    <Panel title="Kết quả sàng lọc" description={year ? `Năm tài chính ${year}${exchange ? ` · ${exchange}` : ''}${threshold != null ? ` · Ngưỡng ${score(threshold)}` : ''}` : undefined} className="table-panel">
      {year ? <>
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
          <span role="status">Đã chọn: <strong className="mono">{selected.join(', ')}</strong> · <strong className="mono">{selected.length}/{maxComparisonCompanies}</strong> mã</span>
          <div className="inline-actions wrap">
            {selected.length > 1
              ? <a className="text-link" href={comparisonPath}><ArrowsLeftRight size={16} /> So sánh (<span className="mono">{selected.length}/{maxComparisonCompanies}</span> mã)</a>
              : <span className="muted">Chọn thêm ít nhất 1 mã để so sánh.</span>}
            {Boolean(session) && <Button className="desk-button" type="button" variant="outline" onClick={() => setWatchlistOpen(true)}>
              <BookmarkSimple size={16} /> Thêm vào Danh sách theo dõi
            </Button>}
            <Button className="desk-button" type="button" variant="outline" onClick={exportSelectedCsv}>
              <DownloadSimple size={16} /> Xuất CSV đã chọn
            </Button>
            {filters && <Button className="desk-button" type="button" variant="outline" disabled={task.busy} onClick={exportExcel}>
              <DownloadSimple size={16} /> Xuất Excel (kết quả lọc)
            </Button>}
            <Button className="desk-button" type="button" variant="ghost" onClick={() => {
              selectedSnapshots.current.clear()
              setSelected([])
            }}>Bỏ chọn</Button>
          </div>
        </div>}
        {ranked.loading || ranked.error ? <LoadState {...ranked} /> : <>
          <DataTable items={items} rowKey={row => row.ticker} caption="Kết quả sàng lọc doanh nghiệp" columns={resultsColumns}
            empty="Không có doanh nghiệp khớp điều kiện. Thử đổi sàn hoặc điều chỉnh bộ lọc." />
          <Pagination page={page} pageSize={pageSize} total={totalCount} onPage={setPage} />
        </>}
      </> : <State title="Chưa có kỳ tài chính để sàng lọc." />}
    </Panel>
    <Panel title="Bộ lọc đã lưu">
      {filters && <form className="inline-actions wrap" noValidate onSubmit={save}>
        <Input className="inline-input" aria-label="Tên bộ lọc" placeholder="Tên bộ lọc" maxLength={255} aria-invalid={!!saveError} value={viewName} onChange={event => { setViewName(event.target.value); setSaveError('') }} />
        <Button className="desk-button" type="submit" variant="outline" disabled={task.busy || !viewName.trim()}>Lưu bộ lọc hiện tại</Button>
      </form>}
      <Feedback error={saveError} success="" />
      {saved.loading || saved.error ? <LoadState {...saved} /> : <DataTable items={saved.data ?? []} rowKey={row => row.id}
        caption="Các bộ lọc đã lưu" empty="Chưa có bộ lọc đã lưu." columns={[
          { label: 'Tên', cell: row => <strong>{row.name}</strong> },
          { label: 'Điều kiện', cell: row => <span className="saved-view-summary">{formatSavedViewSummary(row.filters)}</span> },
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
    </>}
    <WatchlistPickerDialog
      open={watchlistOpen}
      tickers={selected}
      onOpenChange={setWatchlistOpen}
      onCompleted={message => setWatchlistFeedback(message)}
    />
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
