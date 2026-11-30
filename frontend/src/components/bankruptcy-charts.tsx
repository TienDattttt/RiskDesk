import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useState } from 'react'
import type { BankruptcyResult } from '@/lib/bankruptcy-input'

const number = (n: number) => n.toLocaleString('vi-VN', { maximumFractionDigits: 6 })

export function BankruptcyScore({ result }: { result: BankruptcyResult }) {
  return <div className="bk-score-chart" aria-label={`Điểm ${number(result.score)}, ngưỡng ${number(result.threshold_used)} trên thang 0 đến 1`}>
    <div className="bk-score-labels"><span>Điểm mô hình</span><strong title={String(result.score)}>{number(result.score)} <small>/ 1</small></strong></div>
    <div className="bk-score-track" aria-hidden="true">
      <div className="bk-score-alert-zone" style={{ left: `${result.threshold_used * 100}%` }} />
      <div className="bk-threshold" style={{ left: `${result.threshold_used * 100}%` }} />
      <div className="bk-marker" style={{ left: `${result.score * 100}%` }} />
    </div>
    <div className="bk-axis"><span>0</span><span>Ngưỡng {number(result.threshold_used)}</span><span>1</span></div>
    <p className="bk-chart-note">{result.score >= result.threshold_used ? 'Cao hơn hoặc bằng' : 'Thấp hơn'} ngưỡng {number(Math.abs(result.score - result.threshold_used))} điểm. Điểm này chưa phải xác suất phá sản.</p>
  </div>
}

export function BankruptcyFactors({ result }: { result: BankruptcyResult }) {
  const [all, setAll] = useState(false)
  const sorted = [...result.contributions].sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution))
  const shown = all ? sorted : sorted.slice(0, 8)
  const waterfall: { label: string; range: [number, number]; delta: number; neutral?: boolean }[] = []
  if (result.base_value !== null) {
    let running = result.base_value
    waterfall.push({ label: 'Điểm nền', range: [0, running], delta: running, neutral: true })
    const main = sorted.slice(0, 6).map(item => ({ label: item.label, delta: item.contribution }))
    const rest = sorted.slice(6).reduce((sum, item) => sum + item.contribution, 0)
    main.push({ label: 'Các yếu tố còn lại', delta: rest })
    for (const item of main) {
      waterfall.push({ label: item.label, range: [Math.min(running, running + item.delta), Math.max(running, running + item.delta)], delta: item.delta })
      running += item.delta
    }
    waterfall.push({ label: 'Đầu ra cuối', range: [Math.min(0, running), Math.max(0, running)], delta: running, neutral: true })
  }
  if (!shown.length) return <p className="bk-chart-note">Giải thích cho hồ sơ này chưa sẵn sàng. Kết quả điểm vẫn được tính từ mô hình.</p>
  return <>
    <div className="bk-chart-legend"><span><i className="bk-dot increase" />Tăng điểm</span><span><i className="bk-dot decrease" />Giảm điểm</span></div>
    <div style={{ height: shown.length * 44 + 32 }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={shown} layout="vertical" margin={{ left: 0, right: 24, top: 8, bottom: 4 }} accessibilityLayer aria-label="Các yếu tố tăng và giảm điểm mô hình">
          <CartesianGrid horizontal={false} stroke="var(--grid)" strokeDasharray="3 5" />
          <XAxis type="number" tick={{ fontSize: 11, fill: 'var(--muted)' }} tickFormatter={number} axisLine={false} tickLine={false} />
          <YAxis type="category" dataKey="label" width={146} tick={{ fontSize: 11, fill: 'var(--text)' }} axisLine={false} tickLine={false} />
          <ReferenceLine x={0} stroke="var(--muted)" />
          <Tooltip cursor={{ fill: 'var(--grid)', opacity: .3 }} content={({ active, payload }) => {
            const point = payload?.[0]?.payload as BankruptcyResult['contributions'][number] | undefined
            return active && point ? <div className="chart-tooltip"><strong>{point.label}</strong><p>Đầu vào: {number(point.value)}</p><p>{point.contribution >= 0 ? 'Tăng' : 'Giảm'} điểm: {number(Math.abs(point.contribution))}</p></div> : null
          }} />
          <Bar dataKey="contribution" radius={[3, 3, 3, 3]} maxBarSize={16} isAnimationActive={false}>
            {shown.map(point => <Cell key={point.feature} fill={point.contribution >= 0 ? 'var(--bk-increase)' : 'var(--bk-decrease)'} />)}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
    <button type="button" className="text-link" onClick={() => setAll(value => !value)}>{all ? 'Thu gọn yếu tố' : 'Xem tất cả 18 yếu tố'}</button>
    <p className="bk-chart-note">Đóng góp {result.explanation_space === 'log_odds' ? 'trong không gian log-odds' : 'trên đầu ra mô hình'}. Đây là cách mô hình diễn giải, không khẳng định nguyên nhân gây phá sản.</p>
    {waterfall.length > 0 && <details className="bk-details"><summary>Khám phá cách hình thành điểm số</summary><p className="bk-chart-note">Từ điểm nền đến đầu ra cuối. Sáu yếu tố lớn nhất được tách riêng; các yếu tố còn lại được cộng chung để giữ đúng tổng.</p><div style={{ height: 370 }}><ResponsiveContainer width="100%" height="100%"><BarChart data={waterfall} layout="vertical" accessibilityLayer margin={{ right: 24, left: 0 }} aria-label="Diễn tiến đóng góp từ điểm nền đến đầu ra cuối">
      <CartesianGrid horizontal={false} stroke="var(--grid)" strokeDasharray="3 5" />
      <XAxis type="number" tickFormatter={number} tick={{ fontSize: 10, fill: 'var(--muted)' }} axisLine={false} tickLine={false} />
      <YAxis type="category" dataKey="label" width={146} tick={{ fontSize: 10, fill: 'var(--text)' }} axisLine={false} tickLine={false} />
      <Tooltip content={({ active, payload }) => { const item = payload?.[0]?.payload as typeof waterfall[number] | undefined; return active && item ? <div className="chart-tooltip"><strong>{item.label}</strong><p>{item.neutral ? 'Giá trị' : 'Đóng góp'}: {number(item.delta)}</p></div> : null }} />
      <Bar dataKey="range" maxBarSize={14} isAnimationActive={false} radius={[2, 2, 2, 2]}>{waterfall.map((item, index) => <Cell key={index} fill={item.neutral ? 'var(--chart-line)' : item.delta >= 0 ? 'var(--bk-increase)' : 'var(--bk-decrease)'} />)}</Bar>
    </BarChart></ResponsiveContainer></div></details>}
    <details className="bk-details"><summary>Xem bảng đóng góp</summary><div className="bk-table-wrap"><table><thead><tr><th>Chỉ tiêu</th><th>Hướng</th><th>Đóng góp</th></tr></thead><tbody>{sorted.map(item => <tr key={item.feature}><th>{item.label}</th><td>{item.contribution >= 0 ? 'Tăng' : 'Giảm'}</td><td>{number(item.contribution)}</td></tr>)}</tbody></table></div></details>
  </>
}
