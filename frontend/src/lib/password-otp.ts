export type PasswordChallenge = { message: string; challenge_id: string; expires_in: number; resend_after: number }
export type PasswordVerification = { verification_token: string; expires_in: number }

export function otpDigits(value: string) { return value.replace(/[^0-9]/g, '').slice(0, 6) }

export function updateOtp(previous: string, index: number, input: string) {
  const digits = otpDigits(input)
  if (digits.length === 6) return { value: digits, focus: 5 }
  const cells = previous.padEnd(6, ' ').split('')
  cells[index] = digits[0] ?? ' '
  return { value: cells.join('').trimEnd(), focus: digits ? Math.min(index + 1, 5) : index }
}

export function secondsRemaining(deadline: number, now = Date.now()) {
  return Math.max(0, Math.ceil((deadline - now) / 1000))
}

export function otpErrorText(status: number, stage: 'issue' | 'verify' | 'save') {
  if (status === 0) return 'Không thể kết nối. Kiểm tra Wi-Fi hoặc dữ liệu di động rồi thử lại.'
  if (status === 429) return 'Bạn thao tác quá nhanh. Vui lòng chờ ít phút rồi thử lại.'
  if (stage === 'verify' && [400, 401, 403, 404, 410, 422].includes(status)) return 'Mã xác nhận không đúng hoặc đã hết hạn. Hãy kiểm tra lại hoặc gửi mã mới.'
  if (stage === 'save' && [400, 401, 403, 410].includes(status)) return 'Chưa thể cập nhật mật khẩu. Hãy kiểm tra mật khẩu mới hoặc bắt đầu lại để nhận mã mới.'
  if (stage === 'issue' && [400, 422].includes(status)) return 'Thông tin chưa đúng. Hãy kiểm tra và nhập lại.'
  return 'Chưa thể hoàn tất thao tác. Vui lòng thử lại sau ít phút.'
}
