import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, Tooltip, XAxis, YAxis } from 'recharts'
import { State } from '@/components/common'
import { ChartContainer, type ChartConfig } from '@/components/ui/chart'
import { useChartPointer } from '@/hooks/use-chart-pointer'
import { deltaScore, score } from '@/lib/format'

export type WatchlistDeltaDatum = {
  ticker: string
  company_name: string
  score_delta: number
  latest_score: number | null
  previous_score: number | null
}

const axisTick = { fontFamily: 'var(--font-mono)', fontSize: 10, fill: 'var(--faint)' }
const chartConfig: ChartConfig = {
  score_delta: { label: 'Thay đổi điểm', color: 'var(--chart-line)' },
}

export function WatchlistDeltaChart({ items }: { items: WatchlistDeltaDatum[] }) {
  const pointer = useChartPointer()
  const rows = [...items].sort((a, b) => b.score_delta - a.score_delta)

  if (!rows.length) {
    return <State title="Chưa có biến động điểm định lượng trong khoảng thời gian này." />
  }

  return <>
    <ul className="series-legend">
      <li><i aria-hidden="true" style={{ backgroundColor: 'var(--risk-high)' }} />Tăng điểm (rủi ro xấu đi)</li>
      <li><i aria-hidden="true" style={{ backgroundColor: 'var(--risk-low)' }} />Giảm điểm (cải thiện)</li>
    </ul>
    <ChartContainer {...pointer.containerProps} config={chartConfig} className="ops-delta-plot">
      <BarChart
        data={rows}
        margin={{ top: 12, right: 16, bottom: 4, left: 4 }}
        accessibilityLayer
        aria-label="Biểu đồ biến động điểm rủi ro theo doanh nghiệp"
      >
        <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis dataKey="ticker" tick={axisTick} tickLine={false} axisLine={false} tickMargin={8} minTickGap={14} />
        <YAxis
          tick={axisTick}
          tickLine={false}
          axisLine={false}
          tickMargin={8}
          width={56}
          tickFormatter={value => deltaScore(Number(value))}
        />
        <ReferenceLine y={0} stroke="var(--chart-guide)" />
        <Tooltip
          trigger={pointer.trigger}
          cursor={{ fill: 'var(--chart-hover)' }}
          content={({ active, payload }) => {
            const datum = payload?.[0]?.payload as WatchlistDeltaDatum | undefined
            if (!active || !datum) return null
            return <div className="chart-tooltip" role="status" aria-atomic="true">
              <strong>{datum.ticker}</strong>
              <span><span>Thay đổi điểm</span><b>{deltaScore(datum.score_delta)}</b></span>
              <span><span>Điểm trước</span><b>{score(datum.previous_score)}</b></span>
              <span><span>Điểm mới nhất</span><b>{score(datum.latest_score)}</b></span>
            </div>
          }}
        />
        <Bar dataKey="score_delta" name="Thay đổi điểm" maxBarSize={36} radius={[4, 4, 4, 4]} isAnimationActive={false}>
          {rows.map(item => <Cell
            key={item.ticker}
            fill={item.score_delta > 0 ? 'var(--risk-high)' : item.score_delta < 0 ? 'var(--risk-low)' : 'var(--chart-guide)'}
          />)}
        </Bar>
      </BarChart>
    </ChartContainer>
  </>
}
