import test from 'node:test'
import assert from 'node:assert/strict'
import {classify,recommendations,describe,timeline} from '../app/context.ts'
import {profile} from '../app/profile.ts'
import {parse,analyse,fmt} from '../app/data.ts'

const sheet=text=>parse(text,'test.csv')
const data=text=>analyse(sheet(text),0,1)

test('header matches include evidence, generic and conflicted fields stay general',()=>{
  for(const [names,expected] of [
    ['Region Sales','Sales'],['SKU Warehouse Units','Inventory'],
    ['Department Expense','Expenses'],['EmployeeID Department Salary','Workforce'],
    ['Route Flight Delay','Logistics'],['Region Amount','General'],['Sales Expenses','General'],
    ['A B','General']
  ]){
    const result=classify(names.split(' '))
    assert.equal(result.domain,expected)
    assert.equal(result.evidence.length===0,expected==='General')
  }
})
test('only complete additive measures and changing dates are suggested',()=>{
  const r=recommendations(profile(sheet('Date,SKU,UnitPrice,Units,Tax_Rate,Cost,Year\n2026-01-01,001,5,8,10,,2026\n2026-01-02,002,6,9,20,14,2026')))
  assert.deepEqual(r.metrics.map(m=>m.name),['Units'])
  assert.deepEqual(r.dates.map(m=>m.name),['Date'])
})
test('summary and questions use grouped cents and preserve ties',()=>{
  const info=describe(data('Region,Sales\nA,0.1\nA,0.2\nB,0.30\nC,0.15'),fmt)
  assert.match(info.summary,/4 rows across 3 Region groups. Sales totals 0.75/)
  assert.match(info.questions[1].reply,/tie for the highest total at 0.3/)
  assert.equal(info.questions[2].reply,'C has the lowest total at 0.15.')
  assert.equal(info.kpi.value,'40.0%')
})
test('negative, zero and single groups do not produce misleading shares',()=>{
  for(const rows of ['A,-1\nB,3','A,0\nB,0','A,2']){
    const info=describe(data('Region,Sales\n'+rows),fmt)
    assert.ok(!info.questions.some(q=>q.q.includes('share')))
    assert.equal(info.kpi.title,rows.includes('-')?'Negative groups':'Groups')
  }
})
test('time series respects calendar gaps and flat lines, rejects invalid dates',()=>{
  const points=timeline(data('Date,Sales\n2026-01-05,4\n2026-01-01,4\n2026-01-02,4'))
  assert.deepEqual(points.map(p=>p.x),[8,104,392])
  assert.ok(points.every(p=>p.y===60))
  assert.deepEqual(timeline(data('Date,Sales\n2026-02-29,3\n2026-03-01,4')),[])
})
