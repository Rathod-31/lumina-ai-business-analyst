/** Local nearest-example classifier. The training examples are synthetic header lists. */
import type {Data} from './data'
import type {Profile} from './profile'

const examples = {
  Sales:['region sales revenue channel','order customer product sales amount','invoice sales total profit customer','city sales category','order quantity product revenue discount'],
  Inventory:['warehouse sku units stock','item inventory quantity warehouse','product reorder level stock supplier','sku inventory stock location','warehouse units quantity'],
  Expenses:['expense department vendor amount','category spend budget expense','department cost expense receipt','expense reimbursement travel employee','vendor budget spend actual'],
  Workforce:['employee department salary designation','employee headcount department tenure','employee attendance hours team','staff payroll salary bonus','employee attrition role'],
  Logistics:['shipment carrier delivery delay','route transit duration shipment','delivery order dispatch freight','flight airport delay airline','origin destination distance carrier']
}
type Domain=keyof typeof examples
const tokens=(label:string)=>label.replace(/([a-z])([A-Z])/g,'$1 $2').toLowerCase()
  .split(/[^a-z0-9]+/).filter(Boolean).map(s=>s.replace(/^(expense|order|unit|employee|shipment|customer|product|delay|flight|item|invoice|supplier|receipt|warehouse|department|cost|region|carrier)s$/,'$1'))
const training=(Object.keys(examples) as Domain[]).flatMap(domain=>
  examples[domain].map(text=>({domain,terms:new Set(tokens(text))})))
const frequency=new Map<string,number>()
for(const {terms} of training)for(const term of terms)frequency.set(term,(frequency.get(term)??0)+1)
const weight=(word:string)=>Math.log((training.length+1)/(1+(frequency.get(word)??0)))**2
const norm=(terms:Set<string>)=>Math.sqrt([...terms].reduce((n,t)=>n+weight(t),0))

export function classify(fields:string[]){
  const terms=new Set(fields.flatMap(tokens).filter(t=>frequency.has(t)))
  const fallback={domain:'General',evidence:[] as string[]}
  if(!terms.size)return fallback
  const rankings=training.map(example=>{
    const evidence=[...example.terms].filter(t=>terms.has(t))
    const score=evidence.reduce((s,t)=>s+weight(t),0)/(norm(terms)*norm(example.terms))
    return {domain:example.domain,evidence,score}
  }).sort((a,b)=>b.score-a.score)
  const best=rankings[0],other=rankings.find(x=>x.domain!==best.domain)!
  const anchor=/^(sales|revenue|expense|inventory|payroll|shipment|freight|attrition)$/
  if(best.score<0.32||best.score-other.score<0.075||
     (best.evidence.length<2&&!best.evidence.some(t=>anchor.test(t))))return fallback
  return {domain:best.domain,evidence:best.evidence}
}

export function recommendations(report:Profile){
  const fields=report.columns.map(c=>c.name)
  const context=classify(fields)
  const nonAdditive=/(%|\b(price|ratio|rate|percent|percentage|average|avg|year|age|latitude|longitude)\b)/i
  const metrics=report.columns.filter(c=>c.metricScore>0&&!c.missing&&
    !nonAdditive.test(c.name.replace(/([a-z])([A-Z])/g,'$1 $2').replaceAll('_',' ')))
    .sort((a,b)=>b.metricScore-a.metricScore).slice(0,4)
  const dates=report.columns.filter(c=>c.kind==='Date'&&!c.missing&&c.distinct>=2)
  return {...context,metrics,dates}
}

export function describe(data:Data,format:(value:number)=>string){
  const {items,rows,fields,group,metric,total}=data
  const label=fields[group],measure=fields[metric]
  const leader=items[0],last=items[items.length-1]
  const high=items.filter(i=>i.value===leader.value)
  const low=items.filter(i=>i.value===last.value)
  const list=(a:typeof items)=>a.slice(0,3).map(i=>i.label).join(', ')+(a.length>3?' and '+(a.length-3)+' more':'')
  const extreme=(a:typeof items,which:string)=>list(a)+(a.length>1?' tie for the ':' has the ')+which+' total at '+format(a[0].value)+'.'
  const summary=rows.length+' '+(rows.length===1?'row':'rows')+' across '+items.length+' '+label+
    (items.length===1?' group. ':' groups. ')+measure+' totals '+format(total)+'. '+
    (items.length===1?'':extreme(high,'highest'))
  const questions=[
    {q:'What is the total '+measure+'?',reply:format(total)+' across '+rows.length+' rows.'},
    {q:'Which '+label+' has the highest '+measure+'?',reply:extreme(high,'highest')},
    {q:'Which '+label+' has the lowest '+measure+'?',reply:extreme(low,'lowest')}
  ]
  const negative=items.filter(i=>i.value<0)
  if(negative.length)questions.push({q:'Which groups have negative totals?',reply:list(negative)+' · '+negative.length+' of '+items.length+' groups.'})
  else if(total>0&&items.length>1)questions.push({q:'What share does '+leader.label+' contribute?',
    reply:format(leader.value)+' out of '+format(total)+' equals '+(100*leader.value/total).toFixed(1)+'%.'})
  const shares=total>0&&!negative.length&&items.length>1
  return {summary,questions,kpi:shares?{title:'Top group share',value:(100*leader.value/total).toFixed(1)+'%'}:
    negative.length?{title:'Negative groups',value:String(negative.length)}:{title:'Groups',value:String(items.length)}}
}

export function timeline(data:Data){
  const points=[...data.items].sort((a,b)=>a.label.localeCompare(b.label))
  if(points.length<2||points.length>366)return []
  const days=points.map(p=>Date.parse(p.label+'T00:00:00Z'))
  if(days.some((d,i)=>!Number.isFinite(d)||new Date(d).toISOString().slice(0,10)!==points[i].label))return []
  const lo=Math.min(...points.map(p=>p.value)),hi=Math.max(...points.map(p=>p.value))
  return points.map((p,i)=>({...p,x:8+384*(days[i]-days[0])/(days[days.length-1]-days[0]),
    y:lo===hi?60:110-100*(p.value-lo)/(hi-lo)}))
}
