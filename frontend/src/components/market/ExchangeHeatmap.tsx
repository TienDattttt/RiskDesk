import type { Schema } from '@/lib/api'
import { count, percent } from '@/lib/format'
import { exposureRate } from '@/lib/risk'

type Exchange = NonNullable<Schema<'FilterRequest'>['exchange']>

const HEATMAP_STOPS = [
  { label: '0%', ratio: 0 },
  { label: '10%', ratio: 10 },
  { label: '20%', ratio: 20 },
  { label: '30%', ratio: 30 },
  { label: '40%+', ratio: 40 },
] as const

function heatBackground(ratio: number) {
  return `color-mix(in srgb, var(--heat-color) ${Math.min(48, 8 + ratio * 1.25)}%, var(--surface))`
}

export function ExchangeHeatmap({
  data,
  year,
  selected,
  onSelect,
}: {
  data: Schema<'MarketAnalytics'>
  year: number
  selected?: Exchange
  onSelect: (year: number, exchange?: Exchange) => void
}) {
  const history = new Map(data.exchange_history.map(row => [row.exchange + '/' + row.year, row]))
  const exchanges: Exchange[] = ['HOSE', 'HNX']

  return (
    <div className="heatmap-wrapper">
      <div className="heatmap-legend" aria-label="Thang cường độ tỷ lệ rủi ro cao">
        <span>Cường độ tỷ lệ rủi ro cao:</span>
        <ul className="heatmap-legend-stops">
          {HEATMAP_STOPS.map(stop => (
            <li key={stop.label}>
              <i aria-hidden="true" style={{ background: heatBackground(stop.ratio) }} />
              <span>{stop.label}</span>
            </li>
          ))}
        </ul>
      </div>
      <div className="heatmap-scroll" role="region" aria-label="Rủi ro theo sàn và năm" tabIndex={0}>
        <table className="heatmap">
          <caption className="sr-only">Tỷ lệ rủi ro cao theo sàn và năm</caption>
          <thead>
            <tr>
              <th scope="col">Sàn</th>
              {data.timeline.map(row => (
                <th key={row.year} scope="col" data-active={year === row.year ? 'true' : undefined}>
                  {row.year}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {exchanges.map(exchange => (
              <tr key={exchange}>
                <th scope="row">{exchange}</th>
                {data.timeline.map(({ year: period }) => {
                  const item = history.get(exchange + '/' + period)
                  const ratio = item ? exposureRate(item.high, item.scored) : null
                  const isCellActive = year === period && selected === exchange
                  const isYearActive = year === period
                  return (
                    <td key={period}>
                      {item && ratio != null ? (
                        <button
                          type="button"
                          className="heatmap-cell"
                          data-active={isCellActive || (!selected && isYearActive) ? 'true' : 'false'}
                          data-column-active={isYearActive ? 'true' : undefined}
                          aria-pressed={isCellActive}
                          style={{ background: heatBackground(ratio) }}
                          aria-label={exchange + ' ' + period + ': ' + percent(ratio) + ', ' + count(item.high) + ' trên ' + count(item.scored) + ' doanh nghiệp'}
                          onClick={() => onSelect(period, isCellActive ? undefined : exchange)}
                        >
                          <strong>{percent(ratio)}</strong>
                          <small>{count(item.high)}/{count(item.scored)}</small>
                        </button>
                      ) : (
                        <span className="heatmap-empty" title="Chưa có dự báo">—</span>
                      )}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
