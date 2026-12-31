import test from 'node:test'
import assert from 'node:assert/strict'
import {parse,analyse,sample} from '../app/data.ts'
import {profile} from '../app/profile.ts'
import {plan,options,aggregate,examples} from '../app/analysis.ts'
import {installed,suggest} from '../app/assistant.ts'
const d=analyse(parse('Region,Sales,Profit,Category,ID,Rate\nWest,100.10,-2.05,Home,01,3\nWest,50.20,4,Tech,02,4\nEast,200,10,Home,03,8','retail.csv'),0,1)
const o=options(d,profile(d))
const ask=(q,previous)=>aggregate(d,o,plan(d,o,q,previous))
test('two measures, regrouping and checked sums',()=>{
 const first=ask('Show me Sales and Profit by Region')
 assert.match(first.reply,/East = Sales 200, Profit 10.*West = Sales 150.3, Profit 1.95/)
 assert.match(first.method,/Sales = 350.3 · Profit = 11.95/)
 const next=ask('And by Category?',first.plan)
 assert.match(next.reply,/Home = Sales 300.1, Profit 7.95/)
 assert.equal(first.plan.group,0)
 assert.match(ask('What about Profit?',next.plan).reply,/Profit by Category · Home = 7.95/)
})
test('average uses source rows and exact rounding, signed values preserved',()=>{
 assert.match(ask('Average profit by region').reply,/West = 0.98/)
 assert.match(ask('Bottom 1 categories by profit').reply,/Tech = 4/)
 assert.match(ask('Sales aur Profit by Category').reply,/Profit 7.95/)
 assert.match(ask('Top 1 regions by Sales').reply,/Showing 1 of 2/)
})
test('unknown fields, non-additive measures, invalid rankings and missing context fail closed',()=>{
 for(const q of ['ID by Region','Rate by Region','Sales by State','Top 12 Regions by Sales','Sales by Region last year','Sales and Sales by Region','And by Category?','Top 3 Regions by Sales and Profit'])assert.throws(()=>ask(q))
 assert.equal(plan(d,o,'forecast next year'),undefined)
 assert.equal(plan(d,o,'West vs East'),undefined)
 assert.throws(()=>aggregate({...d,total:1},o,plan(d,o,'Sales by Region')),/reconcile/)
})
test('sample supports alternate grouping and a follow-up',()=>{
 const opts=options(sample,profile(sample))
 const p=plan(sample,opts,'Sales by Category')
 const r=aggregate(sample,opts,p)
 assert.match(r.method,/15,68,000/)
 const next=plan(sample,opts,'And by City?',p)
 assert.match(aggregate(sample,opts,next).reply,/Mumbai = 4,21,600/)
 for(const q of examples(sample,opts))assert.ok(plan(sample,opts,q))
})
test('no browser model download on missing or unsupported devices',async()=>{
 for(const state of ['unavailable','downloadable','downloading','available']){
  assert.equal(await installed({availability:async()=>state}),state==='available')
 }
 assert.equal(await installed(),false)
 assert.equal(await installed({availability:async()=>{throw Error()}}),false)
})
test('model may only select a template, never return calculations or raw data',async()=>{
 let destroyed=0
 const choices=examples(d,o)
 const engine=raw=>({create:async()=>({prompt:async text=>{
   assert.doesNotMatch(text,/West|East|100.10|retail.csv/)
   return raw
 },destroy(){destroyed++}})})
 const signal=new AbortController().signal
 assert.equal(await suggest(engine('{"index":0}'),'sales grouped by region',choices,signal),'Sales by Region')
 for(const raw of ['{"index":-1}','{"index":500}','{"index":"0"}','{"index":0,"amount":123}']){
  assert.equal(await suggest(engine(raw),'anything',choices,signal),undefined)
 }
 await assert.rejects(suggest(engine('invalid'),'anything',choices,signal))
 await assert.rejects(suggest(engine('{"index":0}'),'anything',choices,AbortSignal.abort()))
 assert.equal(destroyed,7)
})
