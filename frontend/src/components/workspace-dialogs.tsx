import { ArrowRight, ChartBar, MagnifyingGlass, SignIn, SlidersHorizontal, UserPlus } from '@phosphor-icons/react'
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { login, query, register, request, type Schema } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { useSession } from '@/lib/session'
import { Feedback, LoadState, State } from './common'

export function LoginPage({ header, connected }: { header: ReactNode; connected?: boolean }) {
  const { notice } = useSession()
  const heading = useRef<HTMLHeadingElement>(null)
  const [registering, setRegistering] = useState(false)
  const previousForm = useRef(registering)
  const registration = useLoad('auth/register', signal =>
    request<Schema<'RegistrationStatus'>>('/api/v1/auth/register', undefined, { signal }))
  useEffect(() => {
    if (notice || previousForm.current !== registering) heading.current?.focus()
    previousForm.current = registering
  }, [notice, registering])

  return <div className="login-shell">
    <header className="login-header">{header}</header>
    <main className="login-layout">
      <div className="login-intro">
        <p className="login-intro-heading">Phân tích tài chính doanh nghiệp</p>
        <p className="login-intro-description">Tra cứu, so sánh và theo dõi doanh nghiệp niêm yết trên HOSE và HNX.</p>
        <ul className="login-capabilities">
          <li><MagnifyingGlass size={20} aria-hidden /> Báo cáo tài chính và so sánh doanh nghiệp</li>
          <li><SlidersHorizontal size={20} aria-hidden /> Sàng lọc theo chỉ tiêu tài chính</li>
          <li><ChartBar size={20} aria-hidden /> Dự báo kiệt quệ tài chính</li>
        </ul>
      </div>
      <section className="login-panel" aria-labelledby="login-title">
        <div>
          <h1 id="login-title" tabIndex={-1} ref={heading}>{registering ? 'Tạo tài khoản RiskDesk' : 'Đăng nhập RiskDesk'}</h1>
          <p>{registering ? 'Tạo tài khoản Người xem để tra cứu báo cáo và xem biểu đồ phân tích.' : 'Đăng nhập để truy cập không gian làm việc.'}</p>
        </div>
        {notice && !registering && <div className="login-notice" role="status">{notice}</div>}
        <AuthForm key={String(registering)} registering={registering}
          onSwitch={registration.data?.enabled ? () => setRegistering(value => !value) : undefined} />
        {registration.data?.enabled === false && <p>Liên hệ quản trị viên để được cấp tài khoản.</p>}
        <div className="login-connection connection" role="status">
          <i className={connected === undefined ? '' : connected ? 'up' : 'down'} aria-hidden />
          <span>{connected === undefined ? 'Đang kiểm tra kết nối' : connected ? 'Máy chủ sẵn sàng' : 'Máy chủ chưa sẵn sàng'}</span>
        </div>
      </section>
    </main>
  </div>
}

function AuthForm({ registering, onSwitch }: { registering: boolean; onSwitch?: () => void }) {
  const { setSession } = useSession()
  const task = useTask()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const pending = useRef<AbortController | null>(null)
  useEffect(() => () => pending.current?.abort(), [])

  function submit(event: FormEvent) {
    event.preventDefault()
    void task.run(async () => {
      if (registering) {
        if (!fullName.trim()) throw new Error('Hãy nhập họ và tên.')
        if (!password.trim() || Array.from(password).length < 8 || new TextEncoder().encode(password).length > 72) {
          throw new Error('Mật khẩu cần ít nhất 8 ký tự và tối đa 72 byte.')
        }
      }
      const controller = new AbortController()
      pending.current = controller
      const result = registering
        ? await register({ full_name: fullName.trim(), email: email.trim(), password }, controller.signal)
        : await login(email.trim(), password, controller.signal)
      if (!controller.signal.aborted) setSession(result)
    })
  }
  return <><form className="form-stack login-form" onSubmit={submit} aria-busy={task.busy}>
    {registering && <label>Họ và tên<Input name="name" autoComplete="name" value={fullName} readOnly={task.busy} required maxLength={255} onChange={event => setFullName(event.target.value)} /></label>}
    <label>Email<Input name="email" type="email" autoComplete="username" value={email} readOnly={task.busy} required maxLength={255} onChange={event => setEmail(event.target.value)} /></label>
    <div className="login-password">
      <label>Mật khẩu<Input name="password" type="password" autoComplete={registering ? 'new-password' : 'current-password'}
        aria-describedby={registering ? 'signup-password-hint' : undefined} value={password} readOnly={task.busy} required
        maxLength={72} onChange={event => setPassword(event.target.value)} /></label>
      {registering && <p id="signup-password-hint" className="field-hint">Ít nhất 8 ký tự.</p>}
    </div>
    <Feedback {...task} />
    <Button className="desk-button form-primary" type="submit" disabled={task.busy}>
      {registering ? <UserPlus size={17} aria-hidden /> : <SignIn size={17} aria-hidden />}
      {registering ? (task.busy ? 'Đang tạo tài khoản…' : 'Tạo tài khoản') : (task.busy ? 'Đang đăng nhập…' : 'Đăng nhập')}
    </Button>
  </form>
    {onSwitch && <p className="login-switch">
      <span>{registering ? 'Đã có tài khoản?' : 'Chưa có tài khoản?'}</span>
      <Button variant="link" type="button" disabled={task.busy} onClick={onSwitch}>
        {registering ? 'Quay lại đăng nhập' : 'Đăng ký'}
      </Button>
    </p>}
  </>
}

export function SearchDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  return <Dialog open={open} onOpenChange={onOpenChange}>
    {open && <SearchContents onClose={() => onOpenChange(false)} />}
  </Dialog>
}

function SearchContents({ onClose }: { onClose: () => void }) {
  const { api } = useSession()
  const [input, setInput] = useState('')
  const [search, setSearch] = useState('')
  useEffect(() => {
    const timer = window.setTimeout(() => setSearch(input.trim()), 220)
    return () => window.clearTimeout(timer)
  }, [input])
  const result = useLoad(search, async signal => {
    if (!search) return []
    return (await api<Schema<'CompanyList'>>('/api/v1/companies' + query({ search, page_size: 8 }), { signal })).items
  })

  return <DialogContent className="workspace-dialog search-dialog">
    <DialogHeader><DialogTitle>Tìm doanh nghiệp</DialogTitle><DialogDescription>Tìm theo mã chứng khoán hoặc tên doanh nghiệp.</DialogDescription></DialogHeader>
    <div className="search-input"><MagnifyingGlass size={18} aria-hidden /><Input aria-label="Mã hoặc tên doanh nghiệp" placeholder="Nhập mã hoặc tên doanh nghiệp" value={input} maxLength={120} onChange={event => setInput(event.target.value)}
      onKeyDown={event => {
        if (event.key === 'Enter' && search === input.trim() && result.data?.[0]) {
          location.hash = '/companies/' + encodeURIComponent(result.data[0].ticker)
          onClose()
        }
      }} /></div>
    {search && search === input.trim() && (result.loading || result.error ? <LoadState {...result} />
      : result.data?.length ? <ul className="search-results">{result.data.map(item => <li key={item.ticker}>
        <a href={'#/companies/' + encodeURIComponent(item.ticker)} onClick={onClose}><strong>{item.ticker}</strong><span>{item.name}</span><small>{item.exchange}</small><ArrowRight size={15} /></a>
      </li>)}</ul> : <State title="Không tìm thấy doanh nghiệp." />)}
  </DialogContent>
}
