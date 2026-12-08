import test from 'node:test'
import assert from 'node:assert/strict'
import {
  bankruptcyCsvTemplate,
  parseBankruptcyAmount,
  parseBankruptcyCsv,
  validateBankruptcyFeatures,
  bankruptcyFeatureLabel,
} from '../src/lib/bankruptcy-input.ts'

test('financial abbreviations have understandable end-user labels',()=>{
  assert.equal(bankruptcyFeatureLabel('EBITDA'),'Lợi nhuận trước lãi vay, thuế và khấu hao (EBITDA)')
  assert.equal(bankruptcyFeatureLabel('EBIT'),'Lợi nhuận trước lãi vay và thuế (EBIT)')
  assert.equal(bankruptcyFeatureLabel('Tài sản ngắn hạn'),'Tài sản ngắn hạn')
})

function sampleFeatures() {
  return {
    X1: 511.267, X2: 833.107, X3: 18.373, X4: 89.031, X5: 336.018, X6: 35.163,
    X7: 128.348, X8: 372.7519, X9: 1024.333, X10: 740.998, X11: 180.447, X12: 70.658,
    X13: 191.226, X14: 163.816, X15: 201.026, X16: 1024.333, X17: 401.483, X18: 935.302,
  }
}

test('Vietnamese amounts distinguish zero, missing, negatives and group separators', () => {
  assert.equal(parseBankruptcyAmount('0'), 0)
  assert.equal(parseBankruptcyAmount('1.500'), 1500)
  assert.equal(parseBankruptcyAmount('12.345.678,5'), 12345678.5)
  assert.equal(parseBankruptcyAmount('-0,5'), -0.5)
  assert.equal(parseBankruptcyAmount('0,500'), 0.5)
  assert.equal(parseBankruptcyAmount('1.234,56'), 1234.56)
  assert.equal(parseBankruptcyAmount('-12,5'), -12.5)
  assert.equal(parseBankruptcyAmount(''), null)
  for (const value of [
    '0.500', '1.50', '1000.500', '(2.50)', '(2.500,5)', '1.2345', '1.23.456',
    '12.5', '0.120', '2.5', '1,2,3', 'Infinity', 'NaN', '1e309', '1 000', '999999999999999999999',
  ]) {
    assert.equal(parseBankruptcyAmount(value), null, value)
  }
})

test('validateBankruptcyFeatures enforces nonnegative fields and accounting bounds', () => {
  const valid = sampleFeatures()
  assert.deepEqual(validateBankruptcyFeatures(valid, 2024), {})
  assert.ok(validateBankruptcyFeatures({ ...valid, X10: -500 }, 2024).X10)
  assert.ok(validateBankruptcyFeatures({ ...valid, X8: -1 }, 2024).X8)
  assert.ok(validateBankruptcyFeatures({ ...valid, X1: 900, X10: 700 }, 2024).X1)
  assert.ok(validateBankruptcyFeatures({ ...valid, X14: 500, X17: 400 }, 2024).X14)
  assert.ok(validateBankruptcyFeatures({ ...valid, X5: 600, X1: 500 }, 2024).X5)
  assert.ok(validateBankruptcyFeatures(valid, new Date().getFullYear() + 1).year)
})

test('parseBankruptcyCsv parses mixed valid and invalid rows and rejects over 200 rows', () => {
  const base = sampleFeatures()
  const template = bankruptcyCsvTemplate([{ name: 'Alpha US', report_year: 2020, features: base }])
  const lines = template.trim().split('\r\n')
  const negRow = lines[2].replace(/^Alpha US/, 'Bad Assets').replace(';740,998;', ';-500;')
  const csv = [lines[0], lines[1], lines[2], negRow, lines[2].replace(/^Alpha US/, 'Gamma US')].join('\r\n')
  const parsed = parseBankruptcyCsv(csv)
  assert.equal(parsed.headerError, null)
  assert.equal(parsed.rows.length, 3)
  assert.equal(parsed.rows[0].error, null)
  assert.match(parsed.rows[1].error ?? '', /Tổng tài sản/)
  assert.equal(parsed.rows[2].error, null)

  const header = lines[1]
  const tooMany = [header, ...Array.from({ length: 201 }, () => lines[2])].join('\r\n')
  const rejected = parseBankruptcyCsv(tooMany)
  assert.match(rejected.headerError ?? '', /200/)
})

test('bankruptcyCsvTemplate escapes special display_name characters and formats tiny numbers without scientific notation', () => {
  const base = { ...sampleFeatures(), X3: 1e-7, X15: -2.5e-6 }
  const template = bankruptcyCsvTemplate([{ name: 'Alpha; "US" Co', report_year: 2021, features: base }])
  assert.equal(template.includes('1e-7'), false)
  assert.equal(template.includes('2.5e-6'), false)
  const parsed = parseBankruptcyCsv(template)
  assert.equal(parsed.headerError, null)
  assert.equal(parsed.rows.length, 1)
  assert.equal(parsed.rows[0].error, null)
  assert.equal(parsed.rows[0].displayName, 'Alpha; "US" Co')
  assert.equal(parsed.rows[0].features.X3, 1e-7)
  assert.equal(parsed.rows[0].features.X15, -2.5e-6)
})
