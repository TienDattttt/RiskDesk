import {
  ArrowRight, ChartBar, Eye, EyeSlash, Key, ShieldCheck, MagnifyingGlass, SignIn, SlidersHorizontal, UserCircle, UserPlus,
} from '@phosphor-icons/react'
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import {
  ApiError,
  login,
  query,
  register,
  request,
  sessionFromTokenResponse,
  validatePasswordInput,
  type Schema,
  type User,
} from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { metricLabel } from '@/lib/format'
import { useRoute } from '@/lib/navigation'
import { useSession } from '@/lib/session'
import { safeNext } from '@/lib/mobile-access'
import { Feedback, LoadState, Segmented, State } from './common'

function PasswordField({
  label,
  name,
  autoComplete,
  value,
  onChange,
  readOnly,
  maxLength = 72,
  describedBy,
  required = true,
}: {
  label: string
  name: string
  autoComplete: string
  value: string
  onChange: (value: string) => void
  readOnly?: boolean
  maxLength?: number
  describedBy?: string
  required?: boolean
}) {
  const [visible, setVisible] = useState(false)
  return (
    <label>
      {label}
      <div className="inline-actions" style={{ gap: '6px' }}>
        <Input
          name={name}
          type={visible ? 'text' : 'password'}
          autoComplete={autoComplete}
          aria-describedby={describedBy}
          value={value}
          readOnly={readOnly}
          required={required}
          maxLength={maxLength}
          onChange={event => onChange(event.target.value)}
        />
        <Button
          type="button"
          variant="outline"
          size="icon"
          className="icon-button"
          aria-label={visible ? `Ẩn ${label.toLowerCase()}` : `Hiện ${label.toLowerCase()}`}
          aria-pressed={visible}
          onClick={() => setVisible(v => !v)}
        >
          {visible ? <EyeSlash size={16} aria-hidden /> : <Eye size={16} aria-hidden />}
        </Button>
      </div>
    </label>
  )
}

export function LoginPage({ header, connected }: { header: ReactNode; connected?: boolean }) {
  const { notice, setSession } = useSession()
  const route = useRoute()
  const heading = useRef<HTMLHeadingElement>(null)
  const [registering, setRegistering] = useState(route.path === '/register')
  const [forgotMode, setForgotMode] = useState(false)
  const [localNotice, setLocalNotice] = useState('')
  const registration = useLoad('auth/register', signal =>
    request<Schema<'RegistrationStatus'>>('/api/v1/auth/register', undefined, { signal }))

  useEffect(() => { setRegistering(route.path === '/register'); setForgotMode(false) }, [route.path])
  const isActivateRoute = route.path === '/activate'
  const isResetRoute = route.path === '/reset-password'
  const isForgotRoute = route.path === '/forgot-password'
  const routeToken = route.params.get('token')?.trim() ?? ''

  const viewMode = isActivateRoute
    ? 'activate'
    : isResetRoute
      ? 'reset'
      : (forgotMode || isForgotRoute)
        ? 'forgot'
        : registering
          ? 'register'
          : 'login'

  const previousView = useRef(viewMode)
  useEffect(() => {
    if (notice || localNotice || previousView.current !== viewMode) heading.current?.focus()
    previousView.current = viewMode
  }, [notice, localNotice, viewMode])

  const headingMeta: Record<typeof viewMode, { title: string; desc: string }> = {
    login: {
      title: 'Đăng nhập RiskDesk',
      desc: 'Đăng nhập để truy cập không gian làm việc.',
    },
    register: {
      title: 'Tạo tài khoản RiskDesk',
      desc: 'Tạo tài khoản thành viên để phân tích, theo dõi doanh nghiệp và xem cảnh báo.',
    },
    forgot: {
      title: 'Quên mật khẩu',
      desc: 'Nhập email tài khoản để nhận hướng dẫn đặt lại mật khẩu.',
    },
    activate: {
      title: 'Kích hoạt tài khoản RiskDesk',
      desc: 'Đặt mật khẩu lần đầu để kích hoạt tài khoản được cấp.',
    },
    reset: {
      title: 'Đặt lại mật khẩu',
      desc: 'Tạo mật khẩu mới cho tài khoản RiskDesk của bạn.',
    },
  }

  const activeNotice = viewMode === 'login' ? (localNotice || notice) : ''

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
        <div className="mobile-auth-heading">
          <span className="mobile-auth-symbol mobile-only"><ShieldCheck size={25}/></span>
          <h1 id="login-title" tabIndex={-1} ref={heading}>{headingMeta[viewMode].title}</h1>
          <p>{headingMeta[viewMode].desc}</p>
        </div>
        <div className="auth-form-surface">
        {activeNotice && <div className="login-notice" role="status">{activeNotice}</div>}

        {viewMode === 'activate' && (
          <ActivateInviteForm
            token={routeToken}
            onBackToLogin={() => {
              setLocalNotice('')
              location.hash = '#/login'
            }}
          />
        )}

        {viewMode === 'reset' && (
          <ResetPasswordForm
            token={routeToken}
            onSuccess={() => {
              setSession(null)
              setRegistering(false)
              setForgotMode(false)
              setLocalNotice('Đã đặt lại mật khẩu thành công. Vui lòng đăng nhập bằng mật khẩu mới.')
              location.hash = '#/login'
            }}
            onBackToLogin={() => {
              location.hash = '#/login'
            }}
          />
        )}

        {viewMode === 'forgot' && (
          <ForgotPasswordForm
            onBackToLogin={() => {
              setForgotMode(false)
              if (isForgotRoute) location.hash = '#/login'
            }}
          />
        )}

        {(viewMode === 'login' || viewMode === 'register') && (
          <>
            <AuthForm
              key={viewMode}
              registering={registering}
              onForgot={() => {
                setLocalNotice('')
                setForgotMode(true)
              }}
              onSwitch={registration.data?.enabled ? () => {
                setLocalNotice('')
                location.hash = (registering ? '#/login' : '#/register') + '?next=' + encodeURIComponent(safeNext(route.params.get('next')))
              } : undefined}
            />
            {registration.data?.enabled === false && <p>Liên hệ quản trị viên để được cấp tài khoản.</p>}
          </>
        )}

        <div className="login-connection connection" role="status">
          <i className={connected === undefined ? '' : connected ? 'up' : 'down'} aria-hidden />
          <span>{connected === undefined ? 'Đang kiểm tra kết nối' : connected ? 'Máy chủ sẵn sàng' : 'Máy chủ chưa sẵn sàng'}</span>
        </div>
        </div>
      </section>
    </main>
  </div>
}

function AuthForm({
  registering,
  onForgot,
  onSwitch,
}: {
  registering: boolean
  onForgot: () => void
  onSwitch?: () => void
}) {
  const { setSession } = useSession()
  const route = useRoute()
  const task = useTask()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const pending = useRef<AbortController | null>(null)
  useEffect(() => () => pending.current?.abort(), [])

  function submit(event: FormEvent) {
    event.preventDefault()
    void task.run(async () => {
      if (registering) {
        if (!fullName.trim()) throw new Error('Hãy nhập họ và tên.')
        const passwordError = validatePasswordInput(password)
        if (passwordError) throw new Error(passwordError)
        if (password !== confirmPassword) throw new Error('Xác nhận mật khẩu không khớp.')
      }
      const controller = new AbortController()
      pending.current = controller
      const result = registering
        ? await register({ full_name: fullName.trim(), email: email.trim(), password }, controller.signal)
        : await login(email.trim(), password, controller.signal)
      if (!controller.signal.aborted) { setSession(result); location.hash = '#' + safeNext(route.params.get('next')) }
    })
  }

  return <>
    <form className="form-stack login-form" onSubmit={submit} aria-busy={task.busy}>
      {registering && <label>Họ và tên<Input name="name" autoComplete="name" value={fullName} readOnly={task.busy} required maxLength={255} onChange={event => setFullName(event.target.value)} /></label>}
      <label>Email<Input name="email" type="email" autoComplete="username" value={email} readOnly={task.busy} required maxLength={255} onChange={event => setEmail(event.target.value)} /></label>
      <div className="login-password">
        <PasswordField
          label="Mật khẩu"
          name="password"
          autoComplete={registering ? 'new-password' : 'current-password'}
          describedBy={registering ? 'signup-password-hint' : undefined}
          value={password}
          readOnly={task.busy}
          onChange={setPassword}
        />
        {registering && <p id="signup-password-hint" className="field-hint">Tối thiểu 8 ký tự (tối đa 72 byte UTF-8), ít nhất 2 ký tự khác nhau.</p>}
      </div>
      {registering && (
        <PasswordField
          label="Xác nhận mật khẩu"
          name="confirm_password"
          autoComplete="new-password"
          value={confirmPassword}
          readOnly={task.busy}
          onChange={setConfirmPassword}
        />
      )}
      <Feedback {...task} />
      <Button className="desk-button form-primary" type="submit" disabled={task.busy}>
        {registering ? <UserPlus size={17} aria-hidden /> : <SignIn size={17} aria-hidden />}
        {registering ? (task.busy ? 'Đang tạo tài khoản…' : 'Tạo tài khoản') : (task.busy ? 'Đang đăng nhập…' : 'Đăng nhập')}
      </Button>
    </form>
    {!registering && (
      <p className="login-switch">
        <span>Quên mật khẩu đăng nhập?</span>
        <Button variant="link" type="button" disabled={task.busy} onClick={onForgot}>Quên mật khẩu?</Button>
      </p>
    )}
    {onSwitch && <p className="login-switch">
      <span>{registering ? 'Đã có tài khoản?' : 'Chưa có tài khoản?'}</span>
      <Button variant="link" type="button" disabled={task.busy} onClick={onSwitch}>
        {registering ? 'Quay lại đăng nhập' : 'Đăng ký'}
      </Button>
    </p>}
  </>
}

function ForgotPasswordForm({ onBackToLogin }: { onBackToLogin: () => void }) {
  const [email, setEmail] = useState('')
  const [debugToken, setDebugToken] = useState<string | null>(null)
  const task = useTask()

  function submit(event: FormEvent) {
    event.preventDefault()
    void task.run(async () => {
      const trimmed = email.trim()
      if (!trimmed) throw new Error('Hãy nhập địa chỉ email của tài khoản.')
      const res = await request<Schema<'ForgotPasswordResponse'>>('/api/v1/auth/forgot-password', undefined, {
        method: 'POST',
        body: { email: trimmed } satisfies Schema<'ForgotPasswordRequest'>,
      })
      setDebugToken(res.debug_reset_token ?? null)
    }, 'Nếu email tồn tại và đã kích hoạt, hướng dẫn đặt lại mật khẩu đã được ghi nhận.')
  }

  return <>
    <form className="form-stack login-form" onSubmit={submit} aria-busy={task.busy}>
      <label>
        Email tài khoản
        <Input
          name="email"
          type="email"
          autoComplete="username"
          value={email}
          readOnly={task.busy}
          required
          maxLength={255}
          onChange={event => setEmail(event.target.value)}
        />
      </label>
      <Feedback {...task} />
      {debugToken && (
        <p className="feedback" role="status">
          Liên kết thử nghiệm:{' '}
          <a className="text-link" href={'#/reset-password?token=' + encodeURIComponent(debugToken)}>
            Mở liên kết đặt lại mật khẩu
          </a>
        </p>
      )}
      <Button className="desk-button form-primary" type="submit" disabled={task.busy}>
        <Key size={17} aria-hidden />
        {task.busy ? 'Đang gửi yêu cầu…' : 'Gửi yêu cầu đặt lại mật khẩu'}
      </Button>
    </form>
    <p className="login-switch">
      <Button variant="link" type="button" disabled={task.busy} onClick={onBackToLogin}>Quay lại đăng nhập</Button>
    </p>
  </>
}

function ActivateInviteForm({ token, onBackToLogin }: { token: string; onBackToLogin: () => void }) {
  const { setSession } = useSession()
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const task = useTask()

  function submit(event: FormEvent) {
    event.preventDefault()
    void task.run(async () => {
      if (!token) throw new Error('Liên kết kích hoạt thiếu mã token. Hãy mở đúng liên kết được quản trị viên cấp.')
      const passwordError = validatePasswordInput(newPassword)
      if (passwordError) throw new Error(passwordError)
      if (newPassword !== confirmPassword) throw new Error('Xác nhận mật khẩu không khớp.')
      const response = await request<Schema<'TokenResponse'>>('/api/v1/auth/activate-invite', undefined, {
        method: 'POST',
        body: { token, new_password: newPassword } satisfies Schema<'ActivateInviteRequest'>,
      })
      location.hash = '#/'
      setSession(sessionFromTokenResponse(response))
    })
  }

  return <>
    {!token && (
      <Feedback error="Liên kết kích hoạt không có mã token hợp lệ. Vui lòng yêu cầu quản trị viên cấp lại liên kết mới." success="" />
    )}
    <form className="form-stack login-form" onSubmit={submit} aria-busy={task.busy}>
      <PasswordField
        label="Mật khẩu mới"
        name="new_password"
        autoComplete="new-password"
        describedBy="activate-password-hint"
        value={newPassword}
        readOnly={task.busy || !token}
        onChange={setNewPassword}
      />
      <p id="activate-password-hint" className="field-hint">Tối thiểu 8 ký tự (tối đa 72 byte UTF-8), ít nhất 2 ký tự khác nhau.</p>
      <PasswordField
        label="Xác nhận mật khẩu"
        name="confirm_password"
        autoComplete="new-password"
        value={confirmPassword}
        readOnly={task.busy || !token}
        onChange={setConfirmPassword}
      />
      <Feedback {...task} />
      <Button className="desk-button form-primary" type="submit" disabled={task.busy || !token}>
        <UserPlus size={17} aria-hidden />
        {task.busy ? 'Đang kích hoạt…' : 'Kích hoạt tài khoản'}
      </Button>
    </form>
    <p className="login-switch">
      <Button variant="link" type="button" disabled={task.busy} onClick={onBackToLogin}>Quay lại đăng nhập</Button>
    </p>
  </>
}

function ResetPasswordForm({
  token,
  onSuccess,
  onBackToLogin,
}: {
  token: string
  onSuccess: () => void
  onBackToLogin: () => void
}) {
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const task = useTask()

  function submit(event: FormEvent) {
    event.preventDefault()
    void task.run(async () => {
      if (!token) throw new Error('Liên kết đặt lại mật khẩu thiếu mã token.')
      const passwordError = validatePasswordInput(newPassword)
      if (passwordError) throw new Error(passwordError)
      if (newPassword !== confirmPassword) throw new Error('Xác nhận mật khẩu không khớp.')
      await request<void>('/api/v1/auth/reset-password', undefined, {
        method: 'POST',
        body: { token, new_password: newPassword } satisfies Schema<'ResetPasswordRequest'>,
      })
      onSuccess()
    })
  }

  return <>
    {!token && (
      <Feedback error="Liên kết đặt lại mật khẩu không có mã token hợp lệ." success="" />
    )}
    <form className="form-stack login-form" onSubmit={submit} aria-busy={task.busy}>
      <PasswordField
        label="Mật khẩu mới"
        name="new_password"
        autoComplete="new-password"
        describedBy="reset-password-hint"
        value={newPassword}
        readOnly={task.busy || !token}
        onChange={setNewPassword}
      />
      <p id="reset-password-hint" className="field-hint">Tối thiểu 8 ký tự (tối đa 72 byte UTF-8), ít nhất 2 ký tự khác nhau.</p>
      <PasswordField
        label="Xác nhận mật khẩu"
        name="confirm_password"
        autoComplete="new-password"
        value={confirmPassword}
        readOnly={task.busy || !token}
        onChange={setConfirmPassword}
      />
      <Feedback {...task} />
      <Button className="desk-button form-primary" type="submit" disabled={task.busy || !token}>
        <Key size={17} aria-hidden />
        {task.busy ? 'Đang cập nhật…' : 'Đặt lại mật khẩu'}
      </Button>
    </form>
    <p className="login-switch">
      <Button variant="link" type="button" disabled={task.busy} onClick={onBackToLogin}>Quay lại đăng nhập</Button>
    </p>
  </>
}

export function AccountDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const { session } = useSession()
  return <Dialog open={open} onOpenChange={onOpenChange}>
    {open && session && <AccountDialogContents user={session.user} onClose={() => onOpenChange(false)} />}
  </Dialog>
}

function AccountDialogContents({ user, onClose }: { user: User; onClose: () => void }) {
  const { api, updateUser, logout } = useSession()
  const [tab, setTab] = useState<'profile' | 'password'>('profile')
  const [fullName, setFullName] = useState(user.full_name)
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const profileTask = useTask()
  const passwordTask = useTask()

  function saveProfile(event: FormEvent) {
    event.preventDefault()
    void profileTask.run(async () => {
      const trimmed = fullName.trim()
      if (!trimmed) throw new Error('Hãy nhập họ và tên.')
      const updated = await api<User>('/api/v1/users/me', {
        method: 'PATCH',
        body: { full_name: trimmed } satisfies Schema<'ProfilePatch'>,
      })
      updateUser(updated)
    }, 'Đã cập nhật hồ sơ cá nhân.')
  }

  function changePassword(event: FormEvent) {
    event.preventDefault()
    void passwordTask.run(async () => {
      if (!currentPassword) throw new Error('Hãy nhập mật khẩu hiện tại.')
      const passwordError = validatePasswordInput(newPassword)
      if (passwordError) throw new Error(passwordError)
      if (newPassword === currentPassword) throw new Error('Mật khẩu mới phải khác mật khẩu hiện tại.')
      if (newPassword !== confirmPassword) throw new Error('Xác nhận mật khẩu mới không khớp.')
      try {
        await api<void>('/api/v1/auth/change-password', {
          method: 'POST',
          body: {
            current_password: currentPassword,
            new_password: newPassword,
          } satisfies Schema<'ChangePasswordRequest'>,
        })
      } catch (error) {
        if (error instanceof ApiError && error.status === 400) {
          throw new Error('Mật khẩu hiện tại không đúng.')
        }
        throw error
      }
      onClose()
      await logout('Đã đổi mật khẩu thành công. Vui lòng đăng nhập lại bằng mật khẩu mới.')
    })
  }

  return <DialogContent className="workspace-dialog account-dialog">
    <DialogHeader>
      <DialogTitle className="inline-actions"><UserCircle size={20} aria-hidden /> Tài khoản cá nhân</DialogTitle>
      <DialogDescription>{user.email} · {metricLabel(user.role)}</DialogDescription>
    </DialogHeader>
    <Segmented
      label="Thiết lập tài khoản"
      value={tab}
      options={[
        { value: 'profile', label: 'Hồ sơ cá nhân' },
        { value: 'password', label: 'Đổi mật khẩu' },
      ]}
      onChange={setTab}
    />
    {tab === 'profile' ? (
      <form className="form-stack" onSubmit={saveProfile}>
        <label>
          Email
          <Input value={user.email} readOnly aria-readonly="true" />
        </label>
        <label>
          Vai trò
          <Input value={metricLabel(user.role)} readOnly aria-readonly="true" />
        </label>
        <label>
          Họ và tên
          <Input
            name="full_name"
            value={fullName}
            maxLength={255}
            readOnly={profileTask.busy}
            required
            onChange={event => setFullName(event.target.value)}
          />
        </label>
        <Feedback {...profileTask} />
        <div className="inline-actions wrap">
          <Button className="desk-button" type="submit" disabled={profileTask.busy}>
            {profileTask.busy ? 'Đang lưu…' : 'Lưu hồ sơ'}
          </Button>
          <Button className="desk-button" type="button" variant="ghost" onClick={onClose}>Đóng</Button>
        </div>
      </form>
    ) : (
      <form className="form-stack" onSubmit={changePassword}>
        <PasswordField
          label="Mật khẩu hiện tại"
          name="current_password"
          autoComplete="current-password"
          value={currentPassword}
          readOnly={passwordTask.busy}
          onChange={setCurrentPassword}
        />
        <PasswordField
          label="Mật khẩu mới"
          name="new_password"
          autoComplete="new-password"
          describedBy="account-password-hint"
          value={newPassword}
          readOnly={passwordTask.busy}
          onChange={setNewPassword}
        />
        <p id="account-password-hint" className="field-hint">Tối thiểu 8 ký tự (tối đa 72 byte UTF-8), ít nhất 2 ký tự khác nhau.</p>
        <PasswordField
          label="Xác nhận mật khẩu mới"
          name="confirm_password"
          autoComplete="new-password"
          value={confirmPassword}
          readOnly={passwordTask.busy}
          onChange={setConfirmPassword}
        />
        <Feedback {...passwordTask} />
        <div className="inline-actions wrap">
          <Button className="desk-button" type="submit" disabled={passwordTask.busy}>
            {passwordTask.busy ? 'Đang đổi mật khẩu…' : 'Đổi mật khẩu'}
          </Button>
          <Button className="desk-button" type="button" variant="ghost" onClick={onClose}>Đóng</Button>
        </div>
      </form>
    )}
  </DialogContent>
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
