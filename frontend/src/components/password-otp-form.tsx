import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { Button } from './ui/button'
import { Input } from './ui/input'
import { PasswordField } from './password-field'
import { Feedback } from './common'
import { ApiError, request, validatePasswordInput, type RequestOptions } from '@/lib/api'
import { useSession } from '@/lib/session'
import { otpDigits, otpErrorText, secondsRemaining, updateOtp, type PasswordChallenge, type PasswordVerification } from '@/lib/password-otp'
import { passwordHint } from '@/lib/user-messages'
import './password-otp.css'

export function PasswordOtpForm({ mode, email: registeredEmail, onSuccess, onCancel }: {
  mode: 'forgot' | 'change'; email?: string; onSuccess: () => void | Promise<void>; onCancel: () => void
}) {
  const { api } = useSession()
  const id = useId()
  const [step, setStep] = useState<'issue' | 'verify' | 'save'>('issue')
  const [email, setEmail] = useState('')
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [challenge, setChallenge] = useState<PasswordChallenge | null>(null)
  const [verification, setVerification] = useState('')
  const [expiry, setExpiry] = useState(0)
  const [resendAt, setResendAt] = useState(0)
  const [now, setNow] = useState(Date.now())
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [otp, setOtp] = useState('')
  const heading = useRef<HTMLParagraphElement>(null)
  const cells = useRef<(HTMLInputElement | null)[]>([])
  const pending = useRef<AbortController | null>(null)
  const running = useRef(false)
  useEffect(() => () => pending.current?.abort(), [])
  useEffect(() => {
    if (step === 'issue') return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    const refresh = () => setNow(Date.now())
    document.addEventListener('visibilitychange', refresh)
    return () => { window.clearInterval(timer); document.removeEventListener('visibilitychange', refresh) }
  }, [step])
  useEffect(() => { heading.current?.focus(); if (step === 'verify') cells.current[0]?.focus() }, [step])
  const remaining = secondsRemaining(expiry, now)
  const resendWait = secondsRemaining(resendAt, now)

  async function post<T>(path: string, body: unknown, signal: AbortSignal) {
    const options: RequestOptions = { method: 'POST', body, signal }
    return mode === 'change' ? api<T>(path, options) : request<T>(path, undefined, options)
  }

  async function perform(stage: typeof step, action: (signal: AbortSignal) => Promise<void>) {
    if (running.current) return
    running.current = true
    setBusy(true); setError('')
    const controller = new AbortController()
    pending.current = controller
    try { await action(controller.signal) } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof ApiError ? otpErrorText(failure.status, stage) : 'Chưa thể hoàn tất thao tác. Vui lòng thử lại sau ít phút.')
    } finally {
      running.current = false
      if (!controller.signal.aborted) setBusy(false)
    }
  }

  function issue() {
    void perform('issue', async signal => {
      const result = await post<PasswordChallenge>(mode === 'forgot' ? '/api/v1/auth/forgot-password' : '/api/v1/auth/change-password/request-otp', mode === 'forgot' ? { email: email.trim() } : { current_password: currentPassword }, signal)
      if (signal.aborted) return
      const issued = Date.now()
      setChallenge(result); setOtp(''); setVerification('')
      setNow(issued); setExpiry(issued + result.expires_in * 1000); setResendAt(issued + result.resend_after * 1000)
      setStep('verify')
      cells.current[0]?.focus()
    })
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (step === 'issue') { issue(); return }
    if (secondsRemaining(expiry) === 0) { setNow(Date.now()); setError('Lần xác nhận đã hết hạn. Hãy nhận mã mới để tiếp tục.'); return }
    if (step === 'verify') {
      if (!/^[0-9]{6}$/.test(otp)) { setError('Hãy nhập đủ 6 chữ số trong email.'); return }
      void perform('verify', async signal => {
        const result = await post<PasswordVerification>(mode === 'forgot' ? '/api/v1/auth/password-reset/verify-otp' : '/api/v1/auth/change-password/verify-otp', { challenge_id: challenge?.challenge_id, otp }, signal)
        if (signal.aborted) return
        setVerification(result.verification_token); setOtp(''); setCurrentPassword('')
        setNow(Date.now()); setExpiry(Date.now() + result.expires_in * 1000); setStep('save')
      })
      return
    }
    const validation = validatePasswordInput(newPassword)
    if (validation) { setError(validation); return }
    if (newPassword !== confirmation) { setError('Xác nhận mật khẩu mới không khớp.'); return }
    void perform('save', async signal => {
      await post<void>(mode === 'forgot' ? '/api/v1/auth/reset-password' : '/api/v1/auth/change-password', { verification_token: verification, new_password: newPassword }, signal)
      if (signal.aborted) return
      setVerification(''); setNewPassword(''); setConfirmation(''); setChallenge(null)
      await onSuccess()
    })
  }

  function restart() {
    setStep('issue'); setChallenge(null); setVerification(''); setOtp(''); setNewPassword(''); setConfirmation(''); setCurrentPassword(''); setError('')
  }

  function enter(index: number, input: string) {
    const next = updateOtp(otp, index, input)
    setOtp(next.value)
    cells.current[next.focus]?.focus()
  }

  return <form className="form-stack password-otp-form" onSubmit={submit} aria-busy={busy}>
    <p className="field-hint" ref={heading} tabIndex={-1}>{step === 'issue' ? (mode === 'forgot' ? 'Bước 1/3 · Nhập email tài khoản' : 'Bước 1/3 · Xác nhận mật khẩu hiện tại') : step === 'verify' ? 'Bước 2/3 · Nhập mã xác nhận' : 'Bước 3/3 · Tạo mật khẩu mới'}</p>
    {step === 'issue' && (mode === 'forgot'
      ? <label>Email tài khoản<Input name="email" type="email" autoComplete="username" value={email} readOnly={busy} required maxLength={255} onChange={event => setEmail(event.target.value)} /></label>
      : <><p className="field-hint">Mã xác nhận sẽ được gửi đến email đã đăng ký: {registeredEmail}.</p><PasswordField label="Mật khẩu hiện tại" name="current_password" autoComplete="current-password" value={currentPassword} readOnly={busy} onChange={setCurrentPassword} /></>)}
    {step === 'verify' && <>
      <p className="field-hint">{mode === 'forgot' ? 'Nếu email thuộc tài khoản đã kích hoạt, bạn sẽ nhận được mã gồm 6 chữ số. Hãy kiểm tra cả thư rác.' : 'Nhập mã gồm 6 chữ số đã gửi đến email đã đăng ký. Hãy kiểm tra cả thư rác.'}</p>
      <fieldset className="password-otp-code" disabled={busy} aria-describedby={id + '-expiry'}>
        <legend>Mã xác nhận gồm 6 chữ số</legend>
        <div className="password-otp-cells">{Array.from({ length: 6 }, (_, index) => <Input key={index} ref={element => { cells.current[index] = element }} aria-label={`Chữ số ${index + 1} của mã xác nhận`} type="text" inputMode="numeric" autoComplete={index === 0 ? 'one-time-code' : 'off'} value={otp[index]?.trim() ?? ''} maxLength={6} disabled={remaining === 0} onFocus={event => event.currentTarget.select()} onChange={event => enter(index, event.target.value)} onPaste={event => {
          const digits = otpDigits(event.clipboardData.getData('text'))
          if (digits.length === 6) { event.preventDefault(); enter(index, digits) }
        }} onKeyDown={event => {
          if (event.key === 'Backspace' && !otp[index]?.trim() && index > 0) { event.preventDefault(); enter(index - 1, '') }
          if (event.key === 'ArrowLeft' && index > 0) { event.preventDefault(); cells.current[index - 1]?.focus() }
          if (event.key === 'ArrowRight' && index < 5) { event.preventDefault(); cells.current[index + 1]?.focus() }
        }} />)}</div>
      </fieldset>
      <p id={id + '-expiry'} className="field-hint">{remaining ? `Mã còn hiệu lực ${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, '0')}.` : 'Mã đã hết hạn. Hãy gửi mã mới.'}</p>
      <Button type="button" variant="link" disabled={busy || resendWait > 0} onClick={issue}>{resendWait ? `Gửi lại mã sau ${resendWait} giây` : 'Gửi lại mã'}</Button>
    </>}
    {step === 'save' && <>
      <PasswordField label="Mật khẩu mới" name="new_password" autoComplete="new-password" describedBy={id + '-hint'} value={newPassword} readOnly={busy || remaining === 0} onChange={setNewPassword} />
      <p id={id + '-hint'} className="field-hint">{passwordHint}</p>
      <PasswordField label="Xác nhận mật khẩu mới" name="confirm_password" autoComplete="new-password" value={confirmation} readOnly={busy || remaining === 0} onChange={setConfirmation} />
      <p className="field-hint">{remaining ? `Hoàn tất trong ${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, '0')}.` : 'Lần xác nhận đã hết hạn. Hãy bắt đầu lại để nhận mã mới.'}</p>
    </>}
    <Feedback error={error} success="" />
    <Button className="desk-button form-primary" type="submit" disabled={busy || (step !== 'issue' && remaining === 0)}>{busy ? 'Đang xử lý…' : step === 'issue' ? 'Gửi mã xác nhận' : step === 'verify' ? 'Xác nhận mã' : mode === 'forgot' ? 'Đặt lại mật khẩu' : 'Đổi mật khẩu'}</Button>
    <div className="inline-actions wrap">
      {step !== 'issue' && <Button variant="link" type="button" disabled={busy} onClick={restart}>Bắt đầu lại</Button>}
      <Button variant="link" type="button" disabled={busy} onClick={onCancel}>{mode === 'forgot' ? 'Quay lại đăng nhập' : 'Đóng'}</Button>
    </div>
  </form>
}
