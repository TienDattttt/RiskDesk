import { ArrowDown, ArrowLeft, ArrowUp, CaretDown, CaretLeft, CaretRight, Info, WarningCircle } from '@phosphor-icons/react'
import { useState, type ReactNode, type SelectHTMLAttributes } from 'react'
import { ApiError, query } from '@/lib/api'
import { count, points } from '@/lib/format'
import { riskLabels, type RiskLevel } from '@/lib/risk'
import { Badge } from './ui/badge'
import { Button } from './ui/button'
import { Card } from './ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from './ui/table'

export function ActionButton({ children, primary, disabled, onAction }: {
  children: ReactNode; primary?: boolean; disabled?: boolean; onAction: () => void
}) {
  return <Button type="button" className="desk-button" variant={primary ? 'default' : 'outline'} disabled={disabled} onClick={onAction}>{children}</Button>
}

export function SelectField({ label, children, className = '', ...props }: SelectHTMLAttributes<HTMLSelectElement> & { label: string }) {
  return <span className={'select-field ' + className}>
    <select aria-label={label} {...props}>{children}</select><CaretDown size={13} aria-hidden />
  </span>
}

export function PageHeading({
  title,
  description,
  actions,
  back,
  backLabel = 'Quay lại doanh nghiệp',
}: {
  title: string
  description?: string
  actions?: ReactNode
  back?: string
  backLabel?: string
}) {
  return <div className="page-heading">
    <div>
      {back && <a className="back-link" href={back}><ArrowLeft size={14} aria-hidden /> {backLabel}</a>}
      <h1>{title}</h1>
      {description && <p>{description}</p>}
    </div>
    {actions && <div className="heading-actions">{actions}</div>}
  </div>
}

export function Panel({ title, description, action, children, className = '' }: { title: string; description?: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return <Card className={'desk-panel ' + className}>
    <header className="panel-header"><div><h2>{title}</h2>{description && <p>{description}</p>}</div>{action}</header>
    {children}
  </Card>
}

export function State({ title, children, tone = 'empty', retry }: { title: string; children?: ReactNode; tone?: 'empty' | 'error' | 'loading'; retry?: () => void }) {
  return <div className={'data-state ' + tone} role={tone === 'error' ? 'alert' : 'status'}>
    {tone === 'loading' ? <ef-loader aria-hidden /> : tone === 'error' ? <WarningCircle aria-hidden size={24} /> : <Info aria-hidden size={22} />}
    <strong>{title}</strong>
    {children && <p>{children}</p>}
    {retry && <Button className="desk-button" variant="outline" onClick={retry}>Thử lại</Button>}
  </div>
}

export function LoadState({ loading, error, reload }: { loading: boolean; error: unknown; reload?: () => void }) {
  if (loading) return <State title="Đang tải dữ liệu" tone="loading" />
  if (!error) return null
  return <State title="Không thể tải dữ liệu" tone="error" retry={reload}>
    {error instanceof Error ? error.message : 'Hãy thử lại.'}
    {error instanceof ApiError && error.requestId && <small className="request-id">Mã yêu cầu {error.requestId}</small>}
  </State>
}

export function Feedback({ error, success }: { error: string; success: string }) {
  if (!error && !success) return null
  return <p className={'feedback ' + (error ? 'error' : 'success')} role={error ? 'alert' : 'status'}>{error || success}</p>
}

export function RiskBadge({ level }: { level: RiskLevel | null | undefined }) {
  return <Badge variant="outline" className={'risk-badge ' + (level ?? 'unknown')}>
    <i aria-hidden />{level ? riskLabels[level] : 'Chưa có điểm'}
  </Badge>
}

export function Delta({ value, favorable }: { value: number | null | undefined; favorable?: boolean }) {
  if (value == null || !Number.isFinite(value)) return <span className="muted">—</span>
  return <span className={'delta ' + (value && favorable !== undefined ? favorable ? 'positive' : 'negative' : 'muted')}>
    {value > 0 ? <ArrowUp size={12} weight="bold" aria-hidden /> : value < 0 ? <ArrowDown size={12} weight="bold" aria-hidden /> : null}
    {points(value)}
  </span>
}

export type Column<T> = { key?: string; label: ReactNode; className?: string; cell: (row: T, index: number) => ReactNode }

export function DataTable<T>({ items, columns, rowKey, caption, empty = 'Chưa có dữ liệu phù hợp.' }: {
  items: T[]; columns: Column<T>[]; rowKey: (item: T) => string | number; caption: string; empty?: string
}) {
  if (!items.length) return <State title={empty} />
  return <Table className="desk-table" containerProps={{ className: 'table-region', role: 'region', 'aria-label': caption, tabIndex: 0 }}>
      <caption className="sr-only">{caption}</caption>
      <TableHeader><TableRow>{columns.map((column, index) =>
        <TableHead key={column.key ?? index} scope="col" className={column.className}>{column.label}</TableHead>
      )}</TableRow></TableHeader>
      <TableBody>{items.map((row, index) => <TableRow key={rowKey(row)}>
        {columns.map((column, indexColumn) => <TableCell key={column.key ?? indexColumn} className={column.className}>{column.cell(row, index)}</TableCell>)}
      </TableRow>)}</TableBody>
    </Table>
}

export function Pagination({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (page: number) => void }) {
  if (!total) return null
  return <div className="pagination">
    <span>{count((page - 1) * pageSize + 1)}–{count(Math.min(page * pageSize, total))} / {count(total)} kết quả</span>
    <div className="inline-actions">
      <Button className="icon-button" variant="ghost" size="icon" aria-label="Trang trước" disabled={page === 1} onClick={() => onPage(page - 1)}><CaretLeft /></Button>
      <span className="mono">{page} / {Math.ceil(total / pageSize)}</span>
      <Button className="icon-button" variant="ghost" size="icon" aria-label="Trang sau" disabled={page * pageSize >= total} onClick={() => onPage(page + 1)}><CaretRight /></Button>
    </div>
  </div>
}

export function CompanyLink({ ticker, name, details = true, year }: { ticker: string; name?: string; details?: boolean; year?: number }) {
  const shade = (ticker.charCodeAt(0) + ticker.charCodeAt(ticker.length - 1)) % 5
  return <a className="company-link" href={'#/companies/' + encodeURIComponent(ticker) + query({ year })}>
    <span className={'ticker-mark shade-' + shade} aria-hidden>{ticker.slice(0, 2)}</span>
    <span><strong>{ticker}</strong>{details && name && name !== ticker && <small>{name}</small>}</span>
  </a>
}

export function Segmented<T extends string>({ label, value, options, onChange }: {
  label: string; value: T; options: ReadonlyArray<{ value: T; label: string }>; onChange: (value: T) => void
}) {
  return <div className="segmented" role="group" aria-label={label}>
    {options.map(option => <button type="button" key={option.value} aria-pressed={option.value === value} onClick={() => onChange(option.value)}>{option.label}</button>)}
  </div>
}

export type KpiStripItem = {
  key: string
  label: string
  value: ReactNode
  detail?: ReactNode
  tone?: 'default' | 'accent' | 'low' | 'medium' | 'high'
  active?: boolean
  onClick?: () => void
  href?: string
}

export function KpiStrip({ items, label = 'Chỉ số tóm tắt', className = '' }: {
  items: KpiStripItem[]
  label?: string
  className?: string
}) {
  if (!items.length) return null
  return <div className={'kpi-strip ' + className} data-count={items.length} role="region" aria-label={label}>
    {items.map(item => {
      const cardClass = [
        'kpi-strip-card',
        item.tone && item.tone !== 'default' ? 'kpi-strip-card--' + item.tone : '',
        item.active ? 'active' : '',
      ].filter(Boolean).join(' ')
      const body = <>
        <span>{item.label}</span>
        <strong>{item.value}</strong>
        {item.detail != null && <small>{item.detail}</small>}
      </>
      if (item.onClick) {
        return <button key={item.key} type="button" className={cardClass} aria-pressed={item.active} onClick={item.onClick}>{body}</button>
      }
      if (item.href) {
        return <a key={item.key} className={cardClass} href={item.href}>{body}</a>
      }
      return <div key={item.key} className={cardClass}>{body}</div>
    })}
  </div>
}

export function ChartDisclosure({
  summary = 'Xem bảng số liệu đối chiếu',
  children,
  defaultOpen = false,
  className = '',
}: {
  summary?: ReactNode
  children: ReactNode
  defaultOpen?: boolean
  className?: string
}) {
  const [isOpen, setIsOpen] = useState(defaultOpen)
  return <details
    className={'chart-disclosure ' + className}
    open={isOpen || undefined}
    onToggle={event => setIsOpen(event.currentTarget.open)}
  >
    <summary>{summary}</summary>
    {isOpen ? children : null}
  </details>
}
