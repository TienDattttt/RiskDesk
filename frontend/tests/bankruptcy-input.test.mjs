import test from 'node:test'
import assert from 'node:assert/strict'
import { parseBankruptcyAmount } from '../src/lib/bankruptcy-input.ts'

test('Vietnamese amounts distinguish zero, missing, negatives and group separators',()=>{
  assert.equal(parseBankruptcyAmount('0'),0)
  assert.equal(parseBankruptcyAmount('1.234,56'),1234.56)
  assert.equal(parseBankruptcyAmount('-12,5'),-12.5)
  assert.equal(parseBankruptcyAmount(''),null)
  for(const value of ['2.5','1,2,3','Infinity','NaN','1e309','1 000','999999999999999999999'])
    assert.equal(parseBankruptcyAmount(value),null,value)
})
