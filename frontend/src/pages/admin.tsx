import { Plus, Pulse } from '@phosphor-icons/react'
import { useEffect, useState, type FormEvent } from 'react'
import { DataTable, ActionButton, Feedback, LoadState, PageHeading, Panel, Pagination, Segmented, SelectField } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { query, type Schema } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { date, metricLabel, score } from '@/lib/format'
import { useSession } from '@/lib/session'

const base = '/api/v1/admin'
const tabs = [{ value: 'models', label: 'Mô hình và tác vụ' }, { value: 'users', label: 'Tài khoản' }, { value: 'audit', label: 'Nhật ký' }] as const
const roles = ['viewer', 'analyst', 'admin'] as const
type Role = typeof roles[number]

export default function Admin() {
  const [tab, setTab] = useState<'models' | 'users' | 'audit'>('models')
  return <div className="page">
    <PageHeading title="Quản trị" description="Quản lý phiên bản mô hình, tài khoản, tác vụ và nhật ký hệ thống."
      actions={<Segmented label="Phần quản trị" options={tabs} value={tab} onChange={setTab} />} />
    {tab === 'models' ? <Models /> : tab === 'users' ? <Users /> : <Audit />}
  </div>
}

function Models() {
  const { api } = useSession()
  const [year, setYear] = useState('')
  const [modelId, setModelId] = useState('')
  const [overwrite, setOverwrite] = useState(false)
  const [jobId, setJobId] = useState('')
  const [jobInput, setJobInput] = useState('')
  const [jobStatus, setJobStatus] = useState<Schema<'JobStatus'> | null>(null)
  const task = useTask()
  const models = useLoad('models', signal => api<Schema<'ModelVersionSummary'>[]>(base + '/model-versions', { signal }))
  const job = useLoad(jobId, signal => jobId ? api<Schema<'JobStatus'>>(base + '/jobs/' + encodeURIComponent(jobId), { signal }) : Promise.resolve(null))

  useEffect(() => {
    if (!job.data) return
    setJobStatus(job.data)
    if (['SUCCESS', 'FAILURE', 'REVOKED'].includes(job.data.status)) return
    const timer = window.setTimeout(job.reload, 4000)
    return () => window.clearTimeout(timer)
  }, [job.data, job.loading])

  function launch(event: FormEvent) {
    event.preventDefault()
    void task.run(async () => {
      const result = await api<Schema<'JobAccepted'>>(base + '/jobs/batch-scoring', { method: 'POST', body: {
        year: Number(year), overwrite, ...(modelId ? { model_version_id: Number(modelId) } : {}),
      } })
      setJobInput(result.task_id); setJobId(result.task_id); setJobStatus(null)
    }, 'Đã gửi tác vụ chấm điểm.')
  }

  return <>
    <Feedback {...task} />
    <Panel title="Phiên bản mô hình" className="table-panel">
      {models.loading || models.error ? <LoadState {...models} /> : <DataTable items={models.data ?? []} rowKey={row => row.id} caption="Phiên bản mô hình" columns={[
        { label: 'Phiên bản', cell: row => <strong className="mono">{row.version}</strong> },
        { label: 'Giai đoạn', cell: row => row.stage },
        { label: 'Ngưỡng', className: 'numeric', cell: row => score(row.threshold) },
        { label: 'Huấn luyện', cell: row => date(row.trained_at) },
        { label: 'Thao tác', cell: row => row.stage === 'staging' || row.stage === 'production' ? <Button className="desk-button" variant="outline" disabled={task.busy}
          onClick={() => {
            const rollback = row.stage === 'production'
            if (!window.confirm(rollback ? 'Quay lại phiên bản production trước đó?' : 'Đưa phiên bản ' + row.version + ' lên production?')) return
            void task.run(async () => {
              await api(base + '/model-versions/' + row.id + (rollback ? '/rollback' : '/promote'), { method: 'POST' }); models.reload()
            }, 'Đã cập nhật phiên bản đang hoạt động.')
          }}>{row.stage === 'production' ? 'Quay lại phiên bản trước' : 'Đưa lên production'}</Button> : '—' },
      ]} />}
    </Panel>
    <Panel title="Chấm điểm theo lô" description="Gửi tác vụ nền cho một năm tài chính.">
      <form className="form-stack" onSubmit={launch}>
        <div className="form-row">
          <label>Năm tài chính<Input type="number" required min={1} max={9999} step={1} value={year} onChange={event => setYear(event.target.value)} /></label>
          <label>Phiên bản mô hình<SelectField label="Phiên bản mô hình" value={modelId} onChange={event => setModelId(event.target.value)}>
            <option value="">Production đang hoạt động</option>{(models.data ?? []).map(item => <option key={item.id} value={item.id}>{item.version}</option>)}
          </SelectField></label>
        </div>
        <div className="inline-actions wrap"><label className="checkbox-label"><input type="checkbox" checked={overwrite} onChange={event => setOverwrite(event.target.checked)} /> Ghi đè điểm đã có</label>
          <Button className="desk-button" type="submit" disabled={task.busy}><Pulse size={16} /> Gửi tác vụ</Button>
        </div>
      </form>
      <form className="inline-actions wrap" onSubmit={event => { event.preventDefault(); if (jobInput.trim() === jobId) job.reload(); else { setJobId(jobInput.trim()); setJobStatus(null) } }}>
        <Input className="job-input" aria-label="Mã tác vụ" placeholder="Mã tác vụ" value={jobInput} onChange={event => setJobInput(event.target.value)} required />
        <Button className="desk-button" variant="outline" type="submit">Tra trạng thái</Button>
      </form>
      {jobId && (job.error || (job.loading && !jobStatus) ? <LoadState {...job} /> : jobStatus && <div className="job-status" role="status">
        <strong>{jobStatus.status}</strong><span className="mono wrap-cell">{jobStatus.task_id}</span>
        {jobStatus.result && <pre>{JSON.stringify(jobStatus.result, null, 2)}</pre>}
        {jobStatus.error && <span className="negative">{jobStatus.error}</span>}
      </div>)}
    </Panel>
  </>
}

function Users() {
  const { api, session } = useSession()
  const [role, setRole] = useState('')
  const [status, setStatus] = useState('')
  const [editing, setEditing] = useState<Schema<'UserSummary'> | 'new' | null>(null)
  const result = useLoad(role + '/' + status, signal => api<Schema<'UserSummary'>[]>(base + '/users' + query({ role, is_active: status }), { signal }))

  return <>
    <Panel title="Tài khoản hệ thống" className="table-panel" action={<ActionButton primary onAction={() => setEditing('new')}><Plus size={16} /> Tạo tài khoản</ActionButton>}>
      <div className="panel-toolbar">
        <SelectField label="Vai trò tài khoản" value={role} onChange={event => setRole(event.target.value)}>
          <option value="">Tất cả vai trò</option>{roles.map(item => <option key={item} value={item}>{metricLabel(item)}</option>)}
        </SelectField>
        <SelectField label="Tình trạng tài khoản" value={status} onChange={event => setStatus(event.target.value)}>
          <option value="">Mọi tình trạng</option><option value="true">Đang hoạt động</option><option value="false">Vô hiệu hóa</option>
        </SelectField>
      </div>
      {result.loading || result.error ? <LoadState {...result} /> : <DataTable items={result.data ?? []} rowKey={row => row.id} caption="Tài khoản hệ thống" columns={[
        { label: 'ID', cell: row => <span className="mono">#{row.id}</span> },
        { label: 'Tên', cell: row => <strong>{row.full_name}{row.id === session?.user.id ? ' (Bạn)' : ''}</strong> },
        { label: 'Email', cell: row => row.email },
        { label: 'Vai trò', cell: row => metricLabel(row.role) },
        { label: 'Tình trạng', cell: row => row.is_active ? 'Đang hoạt động' : 'Đã vô hiệu hóa' },
        { label: 'Thao tác', cell: row => <Button className="desk-button" variant="outline" onClick={() => setEditing(row)}>Sửa</Button> },
      ]} />}
    </Panel>
    <Dialog open={editing !== null} onOpenChange={open => { if (!open) setEditing(null) }}>
      {editing && <UserForm item={editing === 'new' ? undefined : editing} onDone={() => { setEditing(null); result.reload() }} />}
    </Dialog>
  </>
}

function UserForm({ item, onDone }: { item?: Schema<'UserSummary'>; onDone: () => void }) {
  const { api, session, setSession } = useSession()
  const [email, setEmail] = useState(item?.email ?? '')
  const [name, setName] = useState(item?.full_name ?? '')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState<Role>((item?.role as Role) ?? 'viewer')
  const [active, setActive] = useState(item?.is_active ?? true)
  const task = useTask()

  function submit(event: FormEvent) {
    event.preventDefault()
    const body = item ? { role, is_active: active, ...(password ? { password } : {}) } : { email, full_name: name.trim() || null, role, password }
    if (item && !active && item.is_active && !window.confirm('Vô hiệu hóa tài khoản ' + item.email + '?')) return
    void task.run(async () => {
      await api(base + '/users' + (item ? '/' + item.id : ''), { method: item ? 'PATCH' : 'POST', body })
      if (session && item?.id === session.user.id && (role !== item.role || active !== item.is_active || password)) setSession(null)
      onDone()
    })
  }

  return <DialogContent className="workspace-dialog">
    <DialogHeader><DialogTitle>{item ? 'Sửa tài khoản' : 'Tạo tài khoản'}</DialogTitle><DialogDescription>{item?.email ?? 'Chọn vai trò và cung cấp thông tin đăng nhập.'}</DialogDescription></DialogHeader>
    <form className="form-stack" onSubmit={submit}>
      {!item && <><label>Email<Input type="email" required maxLength={255} value={email} onChange={event => setEmail(event.target.value)} /></label>
        <label>Họ tên<Input maxLength={255} value={name} onChange={event => setName(event.target.value)} /></label></>}
      <label>Vai trò<SelectField label="Vai trò" value={role} onChange={event => setRole(event.target.value as Role)}>
        {roles.map(value => <option key={value} value={value}>{metricLabel(value)}</option>)}
      </SelectField></label>
      <label>{item ? 'Mật khẩu mới (tùy chọn)' : 'Mật khẩu'}<Input type="password" autoComplete="new-password" maxLength={72} value={password} required={!item} onChange={event => setPassword(event.target.value)} /></label>
      {item && <label className="checkbox-label"><input type="checkbox" checked={active} onChange={event => setActive(event.target.checked)} /> Tài khoản hoạt động</label>}
      <Feedback {...task} /><Button className="desk-button" type="submit" disabled={task.busy}>{item ? 'Lưu thay đổi' : 'Tạo tài khoản'}</Button>
    </form>
  </DialogContent>
}

function Audit() {
  const { api } = useSession()
  const [action, setAction] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [filter, setFilter] = useState({ action: '', date_from: '', date_to: '' })
  const [page, setPage] = useState(1)
  const [snapshot, setSnapshot] = useState<number>()
  const [detail, setDetail] = useState<Schema<'AuditEvent'> | null>(null)
  const result = useLoad(JSON.stringify(filter) + '/' + page + '/' + snapshot, signal =>
    api<Schema<'AuditPage'>>(base + '/audit-logs' + query({ ...filter, page, snapshot_id: snapshot, page_size: 20 }), { signal })
  )

  return <Panel title="Nhật ký hệ thống" className="table-panel">
    <form className="panel-toolbar wrap" onSubmit={event => {
      event.preventDefault()
      setFilter({ action: action.trim(), date_from: dateFrom, date_to: dateTo }); setPage(1); setSnapshot(undefined); result.reload()
    }}>
      <Input className="inline-input" aria-label="Thao tác" placeholder="Thao tác, ví dụ export_report" maxLength={100} value={action} onChange={event => setAction(event.target.value)} />
      <Input className="inline-input" aria-label="Từ ngày" type="date" value={dateFrom} max={dateTo || undefined} onChange={event => setDateFrom(event.target.value)} />
      <Input className="inline-input" aria-label="Đến ngày" type="date" value={dateTo} min={dateFrom || undefined} onChange={event => setDateTo(event.target.value)} />
      <Button className="desk-button" type="submit">Lọc nhật ký</Button>
    </form>
    {result.loading || result.error ? <LoadState {...result} /> : <>
      <DataTable items={result.data?.items ?? []} rowKey={row => row.id} caption="Nhật ký hệ thống" columns={[
        { label: 'Thời điểm', cell: row => date(row.created_at) },
        { label: 'Thao tác', cell: row => <strong>{row.action}</strong> },
        { label: 'Đối tượng', cell: row => row.entity_type + (row.entity_id ? ' #' + row.entity_id : '') },
        { label: 'Tài khoản', cell: row => row.user_id ? '#' + row.user_id : '—' },
        { label: 'Chi tiết', cell: row => <Button className="desk-button" variant="ghost" onClick={() => setDetail(row)}>Xem chi tiết</Button> },
      ]} />
      {result.data && <Pagination page={page} pageSize={20} total={result.data.total} onPage={next => { setSnapshot(result.data?.snapshot_id); setPage(next) }} />}
    </>}
    <Dialog open={detail !== null} onOpenChange={open => { if (!open) setDetail(null) }}>
      {detail && <DialogContent className="workspace-dialog">
        <DialogHeader><DialogTitle>{detail.action}</DialogTitle><DialogDescription>{date(detail.created_at)}{detail.request_id ? ' · ' + detail.request_id : ''}</DialogDescription></DialogHeader>
        <pre className="audit-payload">{JSON.stringify(detail.payload, null, 2)}</pre>
      </DialogContent>}
    </Dialog>
  </Panel>
}
