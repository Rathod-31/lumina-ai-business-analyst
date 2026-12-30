import test from 'node:test'
import assert from 'node:assert/strict'
import {parse,analyse,answer,sample} from '../app/data.ts'
const run=t=>analyse(parse(t,'sales.csv'),0,1)
test('same names, independent files',()=>{
 const a=run('City,Sales\nWest,100\nWest,50'), b=run('City,Sales\nWest,900')
 assert.equal(answer(a,'west'),'West · Sales = 150 across 2 rows.')
 assert.equal(b.total,90000)
 assert.throws(()=>answer(a,'what will sales be next year?'))
})
test('quoted labels, signed amounts, ties, decimal accuracy',()=>{
 const d=run('Name,Value\n"A, B",0.10\n"A, B",0.2\nC,1.30\nC,-1')
 assert.equal(d.total,60)
 assert.match(answer(d,'highest'),/tie/)
 assert.equal(sample.rows.length,240)
})
test('reject invalid data',()=>{
 for(const input of ['a,A\nx,1','a,b\nx,1.123','a,b\nx,1,2','a,b\nx,','a,b\nx,1e5','a,b\nx,99999999999999999','a,b\n,42'])assert.throws(()=>run(input))
})
