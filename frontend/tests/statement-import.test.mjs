import assert from 'node:assert/strict'
import test from 'node:test'
import { parseRatioImport, parseStatementAmount, parseStatementCsv, statementTemplate } from '../src/lib/statement-import.ts'

test('the CSV template is recognized and imports blank amounts as blank', () => {
  const imported = parseStatementCsv(statementTemplate(2025))
  assert.equal(imported.year, 2025)
  assert.equal(imported.values.total_assets, '')
  assert.equal(imported.values.ebit_lag1, '')
})

test('Excel semicolon CSV supports comma decimals, BOM, and oldest year first', () => {
  const input = '\uFEFFChỉ tiêu;2024;2025\r\nTổng tài sản;1.234,5;0\r\nEBIT;;-2,5\r\n'
  const imported = parseStatementCsv(input)
  assert.equal(imported.year, 2025)
  assert.deepEqual(imported.values, { total_assets_lag1: '1.234,5', total_assets: '0', ebit_lag1: '', ebit: '-2,5' })
  assert.equal(parseStatementAmount(imported.values.total_assets_lag1), 1234.5)
  assert.equal(parseStatementAmount(imported.values.total_assets), 0)
  assert.equal(parseStatementAmount(imported.values.ebit), -2.5)
})

test('comma CSV honors quoted decimals and refuses duplicate or unmatched rows', () => {
  const source = 'Chỉ tiêu,2025,2024\nEBIT,"(2,5)",0'
  assert.equal(parseStatementAmount(parseStatementCsv(source).values.ebit), -2.5)
  assert.throws(() => parseStatementCsv(source + '\nEBIT,2,3'))
  assert.throws(() => parseStatementCsv(source + '\nKhoản khác,2,3'))
  assert.throws(() => parseStatementCsv(source.replace('2024', '2023')))
  assert.throws(() => parseStatementCsv(source.replace('"', '')))
})

test('statement amount rejects ambiguity and distinguishes missing data from zero', () => {
  assert.equal(parseStatementAmount(''), null)
  assert.equal(parseStatementAmount('0'), 0)
  assert.equal(parseStatementAmount('1.500'), 1500)
  assert.equal(parseStatementAmount('12.345.678,5'), 12345678.5)
  assert.equal(parseStatementAmount('(2.500,5)'), -2500.5)
  assert.equal(parseStatementAmount('-0,5'), -0.5)
  assert.equal(parseStatementAmount('0,500'), 0.5)
  assert.equal(parseStatementAmount('2.500'), 2500)
  for (const invalid of ['0.500', '1.50', '1000.500', '(2.50)', '1.2345', '1.23.456', '12.5', '0.120', '12.345.6', '12 triệu']) {
    assert.ok(Number.isNaN(parseStatementAmount(invalid)), invalid)
  }
})

test('company ratio JSON preserves an explicit fiscal year and supports unlabeled legacy maps', () => {
  assert.deepEqual(parseRatioImport('{"year":2021,"features":{"roa":0}}', ['roa'], true), {
    year: 2021, entityType: undefined, ratios: { roa: 0 },
  })
  assert.equal(parseRatioImport('{"roa":0}', ['roa'], true).year, undefined)
  assert.throws(() => parseRatioImport('{"year":"latest","features":{"roa":0}}', ['roa'], true))
})
