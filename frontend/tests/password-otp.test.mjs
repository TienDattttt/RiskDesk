import assert from 'node:assert/strict'
import test from 'node:test'
import { otpDigits, updateOtp, secondsRemaining, otpErrorText } from '../src/lib/password-otp.ts'

test('OTP paste and autofill accept six digits and preserve leading zeroes', () => {
  assert.equal(otpDigits(' 012 345\n'), '012345')
  assert.equal(otpDigits('１２３abc'), '')
  assert.equal(otpDigits('1234567'), '123456')
  assert.deepEqual(updateOtp('000000', 2, '123456'), { value: '123456', focus: 5 })
  assert.deepEqual(updateOtp('12', 2, '3'), { value: '123', focus: 3 })
})

test('OTP deadlines use wall clock, round up and stop at zero after backgrounding', () => {
  assert.equal(secondsRemaining(300000, 0), 300)
  assert.equal(secondsRemaining(300000, 299001), 1)
  assert.equal(secondsRemaining(300000, 400000), 0)
})

test('OTP errors do not disclose transport or account details', () => {
  assert.match(otpErrorText(400, 'verify'), /không đúng|hết hạn/)
  assert.match(otpErrorText(429, 'issue'), /quá nhanh/)
  assert.match(otpErrorText(0, 'verify'), /kết nối/)
  assert.doesNotMatch(otpErrorText(500, 'issue'), /API|server|backend/)
})
