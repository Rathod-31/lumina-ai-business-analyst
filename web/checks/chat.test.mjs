import {test} from 'node:test'
import assert from 'node:assert/strict'
import {analyse,parse,route,sample} from '../app/data.ts'
const data=analyse(parse('Region,Sales\nWest,100\nWest,50\nEast,200\nSouth,150','test.csv'),0,1)
const ask=q=>route(data,q)
test('English and Hinglish requests route to calculations',()=>{
 assert.equal(ask('Total sales kitna hai?').reply,'Total Sales is 500 across 4 rows.')
 assert.match(ask('sabse kam').reply,/tie for lowest at 150/)
 assert.match(ask('Sabse zyada sales kis region mein hai?').reply,/East/)
 assert.match(ask('How many rows?').reply,/4 rows across 3/)
 assert.match(ask('Average Sales').reply,/125/)
})
test('comparison uses grouped values and equality',()=>{
 assert.match(ask('West vs East').reply,/East is higher by 50/)
 assert.match(ask('Compare South and West').reply,/equal/)
 assert.match(ask('Compare East aur West').reply,/East is higher by 50/)
 assert.throws(()=>ask('East vs Mumbai'))
 assert.throws(()=>ask('East vs East'))
})
test('rankings declare cutoff ties and enforce limits',()=>{
 assert.match(ask('Top 2 regions by sales').reply,/East = 200.*tie at the cutoff/)
 assert.match(ask('show me bottom 2').reply,/South = 150.*West = 150/)
 assert.match(route(sample,'Top 3 cities by Sales').reply,/Mumbai.*Bengaluru.*Pune/)
 for(const q of ['top 0','top 11','top 3 by profit','top 3 in 2025'])assert.throws(()=>ask(q))
})
test('group scope and arithmetic are explicit',()=>{
 assert.match(ask('Average for West').reply,/75/)
 assert.equal(ask('Average for West').method,'150 ÷ 2 rows.')
 assert.match(ask('Sales in West?').reply,/150 across 2 rows/)
 assert.match(ask('share of West').reply,/30.0%/)
 for(const x of [-1,0]){
  const d=analyse(parse('Region,Sales\nA,'+x+'\nB,'+(-2*x),'test.csv'),0,1)
  assert.throws(()=>route(d,'Share of A'))
 }
})
test('exact names beat command words, ambiguous groups and unsupported questions fail safely',()=>{
 const d=analyse(parse('Region,Sales\nWest,1\nWEST,2\nTotal,5','test.csv'),0,1)
 assert.equal(route(d,'Total').intent,'Group total')
 assert.equal(route(d,'Total','command').intent,'Total')
 assert.throws(()=>route(d,'west'),/Several/)
 for(const q of ['forecast sales','sales last month','total profit','average for nowhere','sales in West next year'])assert.throws(()=>route(d,q))
})

import {reveal} from '../app/reveal.ts'
test('cancelled responses cannot append to a replacement dataset or cleared chat',()=>{
 const updates=[],queue=[]
 let current=true
 reveal('West is higher by 10.',false,()=>current,v=>updates.push(v),()=>assert.fail(),fn=>queue.push(fn))
 assert.deepEqual(updates,['West '])
 current=false
 queue.shift()()
 assert.equal(queue.length,0)
 assert.equal(updates.length,1)
})
test('reduced motion skips partials and long replies have a bounded duration',()=>{
 for(const instant of [true,false]){
  const reply='sales '.repeat(400)
  let count=0,finished=0,length=0
  reveal(reply,instant,()=>true,text=>{
    assert.ok(reply.startsWith(text)&&text.length>length)
    length=text.length
    count++
  },()=>finished++,next=>next())
  assert.equal(finished,1)
  assert.equal(count,instant?0:30)
 }
})
