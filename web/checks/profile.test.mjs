import test from 'node:test'
import assert from 'node:assert/strict'
import {profile,projectSales,withoutRepeats} from '../app/profile.ts'
import {parse,analyse} from '../app/data.ts'

const inspect=text=>profile(parse(text,'test.csv'))
test('inventory IDs and codes retain leading zeros while units are summed',()=>{
  const p=inspect('SKU,Warehouse,Units,Active,Date\n001,A,12,yes,2024-02-29\n009,B,3,no,2025-01-05')
  assert.deepEqual(p.columns.map(c=>c.kind),['Identifier','Text','Number','Boolean','Date'])
  assert.deepEqual([p.group,p.metric],[1,2])
})
test('expenses, sales and inventory work in different column orders',()=>{
  for(const [csv,expected] of [
    ['Order ID,Amount,Region\n934,11.10,North\n935,-1.10,South',[2,1,1000]],
    ['Expense,Department,Approved\n-1.20,IT,true\n4.00,HR,false',[1,0,280]],
    ['Bin,Warehouse,Qty\n011,Central,8\n021,Central,2',[1,2,1000]]
  ]){
    const sheet=parse(csv,'test.csv'),p=profile(sheet)
    assert.deepEqual([p.group,p.metric,analyse(sheet,p.group,p.metric).total],expected)
  }
})
test('missing fields include delimiter-only records and whitespace',()=>{
  const p=inspect('A,B,C\n ,4,\n,,\n West ,7,')
  assert.equal(p.missing,6)
  assert.equal(p.columns[2].kind,'Empty')
  assert.match(p.columns[0].notes.join(' '),/rows 1, 2/)
  assert.match(p.columns[0].notes.join(' '),/Trim/)
})
test('bad dates, mixed numbers and excess precision are flagged',()=>{
  const p=inspect('Date,Cost,Price\n2023-02-29,free,10.999\n2024-02-29,12,11')
  assert.equal(p.columns[0].kind,'Mixed')
  assert.match(p.columns[1].notes.join(' '),/non-numeric.*1/)
  assert.match(p.columns[2].notes.join(' '),/two decimal/)
  assert.equal(p.suggested,false)
})
test('only exact repeated records are excluded on request, never the source',()=>{
  const sheet=parse('City,Amount,Note\nX,5,a\nX,5,b\nX,5,a\nX,5,a\n X,5,a','sales.csv')
  const p=profile(sheet)
  assert.deepEqual([...p.repeats],[2,3])
  assert.equal(analyse(withoutRepeats(sheet,p.repeats),0,1).total,1500)
  assert.equal(analyse(sheet,0,1).total,2500)
})
test('private export preserves quotes and signed decimals but omits other fields',()=>{
  const sheet=parse('Name,Dept,Cost\nprivate,"Sales, ""West""",+10.02\nsecret,HR,-1.00','expenses.csv')
  const text=projectSales(sheet,1,2)
  assert.equal(text,'region,amount\n"Sales, ""West""",10.02\n"HR",-1.00\n')
  assert.equal(analyse(parse(text,'projected.csv'),0,1).total,902)
})
test('private export rejects blank, unsafe or inaccurate mappings before sending',()=>{
  for(const row of ['East,1.234','East,','East,1e9','=SUM(),5',' ,1','West,12345678901234567']){
    assert.throws(()=>projectSales(parse('City,Total\n'+row,'bad.csv'),0,1))
  }
  assert.throws(()=>projectSales(parse('A,B\na,1','test.csv'),0,0))
})
test('full-size row and column counts are profiled',()=>{
  const data={fields:Array.from({length:50},(_,i)=>'Field '+i),rows:Array.from({length:10000},(_,i)=>Array(50).fill(String(i%10)))}
  const p=profile(data)
  assert.equal(p.repeats.size,9990)
  assert.equal(p.columns[49].distinct,10)
})
