import { bankruptcyFeatureLabel } from '@/lib/bankruptcy-input'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { FactorDivergingChart, ScoreGaugeTrack } from '@/components/charts'
import { ChartDisclosure, DataTable, State } from '@/components/common'
import { ChartContainer, type ChartConfig } from '@/components/ui/chart'
import { useChartPointer } from '@/hooks/use-chart-pointer'
import { useIsMobile } from '@/hooks/use-mobile'
import type {
  AltmanUSResult,
  BankruptcyBatchResponse,
  BankruptcyInfo,
  BankruptcyResult,
} from '@/lib/bankruptcy-input'
import { count, number, percent, score, signed } from '@/lib/format'

const axisTick = { fontFamily: 'var(--font-mono)', fontSize: 10, fill: 'var(--faint)' }
const altmanZoneLabels: Record<string, string> = {
  distress: 'Vùng nguy hiểm',
  grey: 'Vùng xám',
  safe: 'Vùng an toàn',
}

function SeriesLegend({ entries }: { entries: Array<{ label: string; color: string }> }) {
  return <ul className="series-legend">
    {entries.map(item => <li key={item.label}>
      <i aria-hidden="true" style={{ backgroundColor: item.color }} />{item.label}
    </li>)}
  </ul>
}

export function BankruptcyScore({
  result,
}: {
  result: Pick<BankruptcyResult, 'score' | 'threshold_used' | 'calibrated'>
}) {
  return <div className="bk-score-chart">
    <ScoreGaugeTrack
      score={result.score}
      threshold={result.threshold_used}
      tone="bankruptcy"
      label="Điểm mô hình phá sản (US)"
      subtitle={result.score >= result.threshold_used ? 'Vượt ngưỡng cảnh báo' : 'Dưới ngưỡng cảnh báo'}
    />
    <p className="bk-chart-note">
      Điểm này chưa phải xác suất phá sản ({result.calibrated ? 'đã hiệu chuẩn' : 'chưa hiệu chuẩn xác suất phá sản'}).
    </p>
  </div>
}

export function BankruptcyFactors({
  result,
}: {
  result: Pick<BankruptcyResult, 'contributions'> & {
    base_value?: number | null
    explanation_space?: string | null
  }
}) {
  const sorted = [...result.contributions].sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution))
  const pointer = useChartPointer()
  const isMobile = useIsMobile()

  if (!sorted.length) {
    return <p className="bk-chart-note">Giải thích cho hồ sơ này chưa sẵn sàng. Kết quả điểm vẫn được tính từ mô hình.</p>
  }

  const waterfall: { label: string; range: [number, number]; delta: number; neutral?: boolean }[] = []
  if (result.base_value != null && Number.isFinite(result.base_value)) {
    let running = result.base_value
    waterfall.push({ label: 'Điểm nền', range: [Math.min(0, running), Math.max(0, running)], delta: running, neutral: true })
    const main = sorted.slice(0, 6).map(item => ({ label: bankruptcyFeatureLabel(item.label), delta: item.contribution }))
    const rest = sorted.slice(6).reduce((sum, item) => sum + item.contribution, 0)
    if (sorted.length > 6) {
      main.push({ label: 'Các yếu tố còn lại', delta: rest })
    }
    for (const item of main) {
      waterfall.push({
        label: bankruptcyFeatureLabel(item.label),
        range: [Math.min(running, running + item.delta), Math.max(running, running + item.delta)],
        delta: item.delta,
      })
      running += item.delta
    }
    waterfall.push({
      label: 'Đầu ra cuối',
      range: [Math.min(0, running), Math.max(0, running)],
      delta: running,
      neutral: true,
    })
  }

  const waterfallConfig: ChartConfig = {
    range: { label: 'Diễn tiến điểm', color: 'var(--bk-decrease)' },
  }

  return <>
    <FactorDivergingChart
      contributions={sorted.map(item => ({
        feature: item.feature,
        contribution: item.contribution,
        label: bankruptcyFeatureLabel(item.label),
        value: item.value,
      }))}
      tone="bankruptcy"
      initialLimit={8}
      explanationSpace={result.explanation_space === 'log_odds' ? 'log_odds' : 'output'}
      ariaLabel="Các yếu tố SHAP tăng và giảm điểm phá sản US"
    />
    <p className="bk-chart-note">
      Đây là cách mô hình diễn giải theo từng chỉ tiêu, không khẳng định quan hệ nhân quả gây phá sản.
    </p>
    {waterfall.length > 0 && <details className="bk-details">
      <summary>Khám phá các yếu tố cộng dồn từ mức ban đầu</summary>
      <p className="bk-chart-note">
        Từ điểm nền đến đầu ra cuối. Sáu yếu tố lớn nhất được tách riêng; các yếu tố còn lại được cộng chung để giữ đúng tổng.
      </p>
      <ChartContainer {...pointer.containerProps} config={waterfallConfig} className="bk-waterfall-plot">
        <BarChart
          data={waterfall}
          layout="vertical"
          accessibilityLayer
          margin={{ top: 8, right: 20, bottom: 4, left: 4 }}
          aria-label="Diễn tiến đóng góp SHAP từ điểm nền đến đầu ra cuối"
        >
          <CartesianGrid horizontal={false} stroke="var(--grid)" strokeDasharray="3 4" />
          <XAxis
            type="number"
            tick={axisTick}
            tickLine={false}
            axisLine={false}
            tickFormatter={v => number(Number(v))}
          />
          <YAxis
            type="category"
            dataKey="label"
            width={isMobile ? 116 : 150}
            tick={{ fontFamily: 'var(--font-body)', fontSize: 10, fill: 'var(--text)' }}
            tickLine={false}
            axisLine={false}
            tickFormatter={value => {
              const text = String(value)
              return isMobile && text.length > 16 ? text.slice(0, 15) + '…' : text
            }}
          />
          <ReferenceLine x={0} stroke="var(--chart-guide)" />
          <Tooltip
            trigger={pointer.trigger}
            cursor={{ fill: 'var(--chart-hover)' }}
            content={({ active, payload }) => {
              const item = payload?.[0]?.payload as typeof waterfall[number] | undefined
              if (!active || !item) return null
              return <div className="chart-tooltip" role="status" aria-atomic="true">
                <strong>{item.label}</strong>
                <span>
                  <span>{item.neutral ? 'Giá trị' : 'Đóng góp'}</span>
                  <b>{item.neutral ? number(item.delta) : signed(item.delta, number)}</b>
                </span>
              </div>
            }}
          />
          <Bar dataKey="range" maxBarSize={14} isAnimationActive={false} radius={[2, 2, 2, 2]}>
            {waterfall.map((item, index) => <Cell
              key={index}
              fill={item.neutral ? 'var(--chart-guide)' : item.delta >= 0 ? 'var(--bk-increase)' : 'var(--bk-decrease)'}
            />)}
          </Bar>
        </BarChart>
      </ChartContainer>
      <ChartDisclosure summary="Xem bảng chuỗi cộng dồn SHAP">
        <DataTable
          items={waterfall}
          rowKey={item => item.label}
          caption="Bảng chuỗi cộng dồn SHAP từ điểm nền đến đầu ra cuối"
          columns={[
            { key: 'label', label: 'Thành phần', cell: item => item.label },
            {
              key: 'delta',
              label: 'Giá trị / Đóng góp',
              className: 'numeric',
              cell: item => item.neutral ? number(item.delta) : signed(item.delta, number),
            },
          ]}
        />
      </ChartDisclosure>
    </details>}
  </>
}

export function AltmanZGauge({ altman }: { altman: AltmanUSResult }) {
  if (altman.status !== 'ok' || altman.value == null) return null
  const low = altman.distress_below ?? 1.81
  const high = altman.safe_above ?? 2.99
  const scaleMax = Math.max(4.5, high * 1.4, altman.value * 1.15)
  const clampPct = (v: number) => Math.max(0, Math.min(100, (v / scaleMax) * 100))
  const lowPct = clampPct(low)
  const highPct = clampPct(high)
  const markerPct = clampPct(altman.value)

  return <div className="bk-altman-gauge">
    <div
      className="bk-altman-track"
      role="img"
      aria-label={`Thước đo Altman Z 1968: ${number(altman.value)}, ngưỡng nguy hiểm dưới ${number(low)}, an toàn trên ${number(high)}`}
    >
      <span className="bk-altman-zone distress" style={{ left: '0%', width: `${lowPct}%` }} aria-hidden />
      <span className="bk-altman-zone grey" style={{ left: `${lowPct}%`, width: `${Math.max(0, highPct - lowPct)}%` }} aria-hidden />
      <span className="bk-altman-zone safe" style={{ left: `${highPct}%`, width: `${Math.max(0, 100 - highPct)}%` }} aria-hidden />
      <span className="bk-altman-tick" style={{ left: `${lowPct}%` }} aria-hidden />
      <span className="bk-altman-tick" style={{ left: `${highPct}%` }} aria-hidden />
      <span className="bk-altman-marker" style={{ left: `${markerPct}%` }} aria-hidden />
    </div>
    <div className="bk-altman-axis" aria-hidden>
      <span>0</span>
      <span>{number(scaleMax)}</span>
    </div>
    <div className="bk-altman-legend" aria-hidden>
      <span className="bk-altman-legend-item">
        <i className="bk-altman-swatch distress" />Nguy hiểm (&lt; {number(low)})
      </span>
      <span className="bk-altman-legend-item">
        <i className="bk-altman-swatch grey" />Vùng xám ({number(low)}–{number(high)})
      </span>
      <span className="bk-altman-legend-item">
        <i className="bk-altman-swatch safe" />An toàn (&gt; {number(high)})
      </span>
    </div>
  </div>
}

export function AltmanComponentWaterfall({ altman }: { altman: AltmanUSResult }) {
  const pointer = useChartPointer()
  const isMobile = useIsMobile()
  const components = altman.components ?? []
  if (altman.status !== 'ok' || altman.value == null || !components.length) return null

  let running = 0
  const rows: Array<{ label: string; range: [number, number]; delta: number; total?: boolean }> = []
  for (const comp of components) {
    const next = running + comp.contribution
    rows.push({
      label: comp.label,
      range: [Math.min(running, next), Math.max(running, next)],
      delta: comp.contribution,
    })
    running = next
  }
  rows.push({
    label: 'Altman Z (1968)',
    range: [Math.min(0, altman.value), Math.max(0, altman.value)],
    delta: altman.value,
    total: true,
  })

  const config: ChartConfig = { range: { label: 'Thành phần Z', color: 'var(--bk-decrease)' } }

  return <>
    <SeriesLegend entries={[
      { label: 'Thành phần dương (kéo Z tăng)', color: 'var(--bk-decrease)' },
      { label: 'Thành phần âm (kéo Z giảm)', color: 'var(--bk-increase)' },
      { label: 'Tổng Altman Z', color: 'var(--chart-guide)' },
    ]} />
    <ChartContainer {...pointer.containerProps} config={config} className="bk-waterfall-plot">
      <BarChart
        data={rows}
        layout="vertical"
        margin={{ top: 8, right: 20, bottom: 4, left: 4 }}
        accessibilityLayer
        aria-label="Biểu đồ thác nước 5 thành phần Altman Z 1968"
      >
        <CartesianGrid horizontal={false} stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis
          type="number"
          tick={axisTick}
          tickLine={false}
          axisLine={false}
          tickFormatter={v => number(Number(v))}
        />
        <YAxis
          type="category"
          dataKey="label"
          width={isMobile ? 116 : 150}
          tick={{ fontFamily: 'var(--font-body)', fontSize: 10, fill: 'var(--text)' }}
          tickLine={false}
          axisLine={false}
          tickFormatter={value => {
            const text = String(value)
            return isMobile && text.length > 16 ? text.slice(0, 15) + '…' : text
          }}
        />
        <ReferenceLine x={0} stroke="var(--chart-guide)" />
        {altman.distress_below != null && <ReferenceLine x={altman.distress_below} stroke="var(--bk-increase)" strokeDasharray="4 4" />}
        {altman.safe_above != null && <ReferenceLine x={altman.safe_above} stroke="var(--bk-decrease)" strokeDasharray="4 4" />}
        <Tooltip
          trigger={pointer.trigger}
          cursor={{ fill: 'var(--chart-hover)' }}
          content={({ active, payload }) => {
            const item = payload?.[0]?.payload as typeof rows[number] | undefined
            if (!active || !item) return null
            return <div className="chart-tooltip" role="status" aria-atomic="true">
              <strong>{item.label}</strong>
              <span>
                <span>{item.total ? 'Tổng Z' : 'Đóng góp'}</span>
                <b>{item.total ? number(item.delta) : signed(item.delta, number)}</b>
              </span>
            </div>
          }}
        />
        <Bar dataKey="range" maxBarSize={14} isAnimationActive={false} radius={[2, 2, 2, 2]}>
          {rows.map((item, idx) => <Cell
            key={idx}
            fill={item.total ? 'var(--chart-guide)' : item.delta >= 0 ? 'var(--bk-decrease)' : 'var(--bk-increase)'}
          />)}
        </Bar>
      </BarChart>
    </ChartContainer>
    <ChartDisclosure summary="Xem bảng diễn tiến 5 thành phần Altman Z (1968)">
      <DataTable
        items={rows}
        rowKey={item => item.label}
        caption="Bảng diễn tiến cộng dồn 5 thành phần Altman Z (1968)"
        columns={[
          { key: 'label', label: 'Thành phần', cell: item => item.label },
          { key: 'delta', label: 'Đóng góp / Tổng', className: 'numeric', cell: item => item.total ? number(item.delta) : signed(item.delta, number) },
        ]}
      />
    </ChartDisclosure>
  </>
}

export function EvaluationByYearChart({
  byTargetYear,
}: {
  byTargetYear?: BankruptcyInfo['metrics']['by_target_year']
}) {
  const pointer = useChartPointer()
  const rows = Object.entries(byTargetYear ?? {})
    .map(([year, metrics]) => ({
      year,
      ap: metrics.AP * 100,
      recall: metrics.recall * 100,
      n: metrics.n,
      positives: metrics.positives,
    }))
    .sort((a, b) => Number(a.year) - Number(b.year))

  if (!rows.length) return null

  const config: ChartConfig = {
    ap: { label: 'AP (PR-AUC %)', color: 'var(--bk-decrease)' },
    recall: { label: 'Recall (%)', color: 'var(--bk-increase)' },
  }

  return <>
    <SeriesLegend entries={[
      { label: 'AP (PR-AUC %)', color: 'var(--bk-decrease)' },
      { label: 'Recall (%)', color: 'var(--bk-increase)' },
    ]} />
    <ChartContainer {...pointer.containerProps} config={config} className="bk-plot">
      <BarChart
        data={rows}
        margin={{ top: 10, right: 14, bottom: 4, left: 0 }}
        accessibilityLayer
        aria-label="Hiệu năng AP và Recall theo năm mục tiêu kiểm định"
      >
        <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis dataKey="year" tick={axisTick} tickLine={false} axisLine={false} tickMargin={6} />
        <YAxis
          tick={axisTick}
          tickLine={false}
          axisLine={false}
          domain={[0, 100]}
          width={42}
          tickFormatter={v => `${Number(v)}%`}
        />
        <Tooltip
          trigger={pointer.trigger}
          cursor={{ fill: 'var(--chart-hover)' }}
          content={({ active, payload }) => {
            const row = payload?.[0]?.payload as typeof rows[number] | undefined
            if (!active || !row) return null
            return <div className="chart-tooltip" role="status" aria-atomic="true">
              <strong>Năm mục tiêu {row.year}</strong>
              <span><span>Chính xác trung bình (AP)</span><b>{percent(row.ap)}</b></span>
              <span><span>Recall</span><b>{percent(row.recall)}</b></span>
              <small>{count(row.n)} quan sát · {count(row.positives)} mẫu dương</small>
            </div>
          }}
        />
        <Bar dataKey="ap" name="AP" fill="var(--bk-decrease)" maxBarSize={24} radius={[3, 3, 0, 0]} isAnimationActive={false} />
        <Bar dataKey="recall" name="Recall" fill="var(--bk-increase)" maxBarSize={24} radius={[3, 3, 0, 0]} isAnimationActive={false} />
      </BarChart>
    </ChartContainer>
    <ChartDisclosure summary="Xem bảng chỉ số kiểm định theo từng năm mục tiêu">
      <DataTable
        items={rows}
        rowKey={row => row.year}
        caption="Chỉ số kiểm định theo năm mục tiêu"
        columns={[
          { key: 'year', label: 'Năm mục tiêu', className: 'numeric', cell: row => row.year },
          { key: 'n', label: 'Hồ sơ / Có sự kiện', className: 'numeric', cell: row => `${count(row.n)} / ${count(row.positives)}` },
          { key: 'ap', label: 'Chính xác trung bình (AP)', className: 'numeric', cell: row => percent(row.ap) },
          { key: 'recall', label: 'Nhận diện rủi ro', className: 'numeric', cell: row => percent(row.recall) },
        ]}
      />
    </ChartDisclosure>
  </>
}

export function BatchScatterChart({
  items,
}: {
  items: BankruptcyBatchResponse['items']
}) {
  const pointer = useChartPointer()
  const points = items.flatMap(item => {
    const res = item.result
    const z = res?.altman_z_1968.value
    if (item.status !== 'ok' || !res || z == null || !Number.isFinite(z)) return []
    return [{
      rowId: item.row_id,
      name: item.display_name || item.row_id,
      x: Math.asinh(z),
      altmanZ: z,
      y: res.score,
      threshold: res.threshold_used,
      prediction: res.prediction,
      zone: res.altman_z_1968.zone ?? null,
    }]
  })

  if (!points.length) {
    return <State title="Không có hồ sơ hợp lệ đủ cả điểm mô hình và Altman Z (1968) để vẽ phân tán." />
  }

  const threshold = points[0].threshold
  const xValues = points.map(pt => pt.x)
  const minX = Math.min(0, Math.asinh(1.81), ...xValues)
  const maxX = Math.max(Math.asinh(2.99), ...xValues)
  const ticks = [-10, -2, 0, 1.81, 2.99, 10, 50]
    .map(v => Math.asinh(v))
    .filter(v => v >= minX && v <= maxX)
  const alertPoints = points.filter(pt => pt.prediction === 1)
  const belowPoints = points.filter(pt => pt.prediction !== 1)

  return <>
    <SeriesLegend entries={[
      { label: `Vượt ngưỡng cảnh báo (${count(alertPoints.length)})`, color: 'var(--bk-increase)' },
      { label: `Dưới ngưỡng cảnh báo (${count(belowPoints.length)})`, color: 'var(--bk-decrease)' },
    ]} />
    <ChartContainer {...pointer.containerProps} config={{}} className="bk-plot">
      <ScatterChart
        margin={{ top: 10, right: 16, bottom: 4, left: 0 }}
        accessibilityLayer
        aria-label="Biểu đồ phân tán đối chiếu điểm mô hình và Altman Z của lô CSV"
      >
        <CartesianGrid stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis
          type="number"
          dataKey="x"
          name="Altman Z"
          tick={axisTick}
          tickLine={false}
          axisLine={false}
          domain={[minX, maxX]}
          ticks={ticks}
          tickFormatter={v => number(Math.round(Math.sinh(Number(v)) * 100) / 100)}
        />
        <YAxis
          type="number"
          dataKey="y"
          name="Điểm mô hình"
          tick={axisTick}
          tickLine={false}
          axisLine={false}
          width={48}
          domain={[0, 1]}
          tickFormatter={v => score(Number(v))}
        />
        <ReferenceLine x={Math.asinh(1.81)} stroke="var(--bk-increase)" strokeDasharray="4 4" />
        <ReferenceLine x={Math.asinh(2.99)} stroke="var(--bk-decrease)" strokeDasharray="4 4" />
        <ReferenceLine y={threshold} stroke="var(--bk-increase)" strokeDasharray="4 4" />
        <Tooltip
          trigger={pointer.trigger}
          cursor={{ stroke: 'var(--chart-guide)', strokeDasharray: '4 4' }}
          content={({ active, payload }) => {
            const pt = payload?.[0]?.payload as typeof points[number] | undefined
            if (!active || !pt) return null
            return <div className="chart-tooltip" role="status" aria-atomic="true">
              <strong>{pt.name}</strong>
              <span><span>Điểm mô hình</span><b>{score(pt.y)}</b></span>
              <span><span>Kết luận mô hình (ngưỡng {score(pt.threshold)})</span><b>{pt.prediction === 1 ? 'Vượt ngưỡng cảnh báo' : 'Dưới ngưỡng cảnh báo'}</b></span>
              <span><span>Altman Z (1968)</span><b>{number(pt.altmanZ)}</b></span>
              {pt.zone && <span><span>Vùng Altman Z</span><b>{altmanZoneLabels[pt.zone] ?? pt.zone}</b></span>}
            </div>
          }}
        />
        {belowPoints.length > 0 && <Scatter
          name="Dưới ngưỡng cảnh báo"
          data={belowPoints}
          fill="var(--bk-decrease)"
          fillOpacity={0.78}
          isAnimationActive={false}
        />}
        {alertPoints.length > 0 && <Scatter
          name="Vượt ngưỡng cảnh báo"
          data={alertPoints}
          fill="var(--bk-increase)"
          fillOpacity={0.85}
          isAnimationActive={false}
        />}
      </ScatterChart>
    </ChartContainer>
    <p className="bk-chart-note">
      Trục ngang nén các giá trị quá lớn hoặc nhỏ để dễ đối chiếu, giữ các mốc Altman Z (1,81 và 2,99); đường ngang đứt là ngưỡng mô hình {score(threshold)}.
    </p>
    <ChartDisclosure summary="Xem bảng đối chiếu điểm mô hình và Altman Z lô CSV">
      <DataTable
        items={points}
        rowKey={pt => pt.rowId}
        caption="Bảng đối chiếu điểm mô hình và Altman Z (1968) của các hồ sơ hợp lệ trong lô CSV"
        columns={[
          { key: 'name', label: 'Hồ sơ', cell: pt => pt.name },
          { key: 'score', label: 'Điểm mô hình', className: 'numeric', cell: pt => score(pt.y) },
          { key: 'ml', label: 'Kết luận mô hình', cell: pt => pt.prediction === 1 ? 'Vượt ngưỡng cảnh báo' : 'Dưới ngưỡng cảnh báo' },
          { key: 'z', label: 'Altman Z (1968)', className: 'numeric', cell: pt => number(pt.altmanZ) },
          { key: 'zone', label: 'Vùng Altman Z', cell: pt => pt.zone ? (altmanZoneLabels[pt.zone] ?? pt.zone) : '—' },
        ]}
      />
    </ChartDisclosure>
  </>
}
