import type {Data} from './data'
import type {Profile} from './profile'

export type Plan={metrics:number[];group:number;op:'sum'|'average'|'top'|'bottom';limit:number}
export type Options={measures:number[];groups:number[]}
export function options(d:Data,p:Profile):Options{
  return {
    measures:p.columns.filter(c=>c.index===d.metric||(!c.missing&&c.metricScore>0&&
      !/(%|\b(price|ratio|rate|percent|percentage|average|avg|year|age|latitude|longitude)\b)/i.test(c.name.replace(/([a-z])([A-Z])/g,'$1 $2').replaceAll('_',' ')))).map(c=>c.index),
    groups:p.columns.filter(c=>c.index===d.group||(!c.missing&&['Text','Date','Boolean'].includes(c.kind))).map(c=>c.index)
  }
}
const norm=(s:string)=>s.trim().toLowerCase().replace(/\s+/g,' ')
const plural=(s:string)=>s.endsWith('y')?s.slice(0,-1)+'ies':s+'s'
export function plan(d:Data,opts:Options,input:string,previous?:Plan):Plan|undefined{
  const fields=d.fields.map(norm)
  const q=norm(input).replace(/[?.!]+$/,'').trim()
  const field=(s:string,pool:number[],allowPlural=false)=>{
    const hits=pool.filter(i=>fields[i]===s||(allowPlural&&plural(fields[i])===s))
    if(hits.length!==1)throw Error('Choose one of these columns: '+pool.map(i=>d.fields[i]).join(', ')+'.')
    return hits[0]
  }
  const measures=(s:string)=>{
    if(s==='')throw Error('Choose a numeric column.')
    const candidates=s.split(/\s+(?:and|aur)\s+|,\s*|\s*&\s*/)
    if(candidates.length>1&&fields.includes(s))throw Error('That header is ambiguous. Choose a single unambiguous column.')
    const indexes=candidates.map(name=>field(name,opts.measures))
    if(indexes.length>3||new Set(indexes).size!==indexes.length)throw Error('Choose up to three different numeric columns.')
    return indexes
  }
  const follow=q.match(/^(?:and |aur |what about |same )(by )?(.+)$/)
  if(follow){
    if(!previous)throw Error('Start with a grouped question, then ask a follow-up.')
    if(follow[1])return {...previous,group:field(follow[2],opts.groups,true)}
    const groupMatch=opts.groups.some(i=>fields[i]===follow[2])
    if(groupMatch&&opts.measures.some(i=>fields[i]===follow[2]))throw Error('Specify “by” before the group name.')
    if(groupMatch)return {...previous,group:field(follow[2],opts.groups)}
    return {...previous,metrics:measures(follow[2])}
  }
  const rank=q.match(/^(?:show (?:me )?)?(top|bottom) (\d+) (.+?) by (.+)$/)
  if(rank){
    return {op:rank[1]==='top'?'top':'bottom',limit:Number(rank[2]),group:field(rank[3],opts.groups,true),metrics:measures(rank[4])}
  }
  const split=q.replace(/^(?:show me |show |give me |what is the )/,'').split(' by ')
  if(split.length!==2)return
  const avg=/^(average|avg|mean) (?:of )?/.test(split[0])
  const m=split[0].replace(/^(total|sum|average|avg|mean) (?:of )?/,'')
  return {op:avg?'average':'sum',limit:5,metrics:measures(m),group:field(split[1],opts.groups,true)}
}

function cents(raw:string){
  const s=raw.trim()
  if(!/^[+-]?\d+(?:\.\d{1,2})?$/.test(s))throw Error('Use complete numeric columns with up to two decimal places.')
  const [whole,frac='']=s.replace(/^[+-]/,'').split('.')
  return BigInt(whole+frac.padEnd(2,'0'))*(s.startsWith('-')?-1n:1n)
}
const money=(v:bigint,n=1)=>{
  const value=((v<0n?-v:v)*2n+BigInt(n))/(2n*BigInt(n))
  const fraction=(value%100n).toString().padStart(2,'0').replace(/0+$/,'')
  return (v<0n&&value?'-':'')+(value/100n).toLocaleString('en-IN')+(fraction?'.'+fraction:'')
}
export function aggregate(d:Data,opts:Options,p:Plan){
  const {metrics,group,op,limit}=p
  if(!opts.groups.includes(group)||!metrics.length||metrics.length>3||new Set(metrics).size!==metrics.length||
    metrics.some(i=>!opts.measures.includes(i)||i===group))throw Error('Select different group and measure columns.')
  if(!Number.isInteger(limit)||limit<1||limit>10)throw Error('Choose a ranking from 1 to 10.')
  if(metrics.length>1&&(op==='top'||op==='bottom'))throw Error('Choose one measure for a ranking.')
  const buckets=new Map<string,{label:string;n:number;values:bigint[]}>()
  for(const row of d.rows){
    const label=row[group].trim()
    if(!label||label.length>100)throw Error('Choose a complete grouping column with labels up to 100 characters.')
    const entry=buckets.get(label)??{label,n:0,values:metrics.map(()=>0n)}
    entry.n++
    metrics.forEach((i,k)=>entry.values[k]+=cents(row[i]))
    buckets.set(label,entry)
  }
  const rows=[...buckets.values()]
  const failed='Could not reconcile grouped results with the source rows.'
  if(rows.reduce((s,r)=>s+r.n,0)!==d.rows.length)throw Error(failed)
  const totals=metrics.map((i,k)=>{
    const raw=d.rows.reduce((s,r)=>s+cents(r[i]),0n)
    if(rows.reduce((s,r)=>s+r.values[k],0n)!==raw||i===d.metric&&raw!==BigInt(d.total))throw Error(failed)
    return d.fields[i]+' = '+money(raw)
  })
  const average=op==='average'
  rows.sort((a,b)=>{
    const diff=average?a.values[0]*BigInt(b.n)-b.values[0]*BigInt(a.n):a.values[0]-b.values[0]
    return diff===0n?a.label.localeCompare(b.label):(diff>0n?1:-1)*(op==='bottom'?1:-1)
  })
  const names=metrics.map(i=>d.fields[i])
  const title=(average?'Average ':'')+names.join(' and ')+' by '+d.fields[group]
  const shown=rows.slice(0,limit)
  const body=shown.map(r=>r.label+' = '+r.values.map((v,k)=>(metrics.length>1?names[k]+' ':'')+money(v,average?r.n:1)).join(', ')).join(' · ')
  const tail=rows.length>limit?' Showing '+limit+' of '+rows.length+' groups.':''
  const tie=rows.length>limit&&rows[limit].values[0]*BigInt(average?rows[limit-1].n:1)===rows[limit-1].values[0]*BigInt(average?rows[limit].n:1)
  return {intent:average?'Group averages':'Grouped totals',plan:p,
    reply:title+' · '+body+'.'+tail+(tie?' More groups tie at the cutoff.':''),
    method:'Checked '+d.rows.length+' rows against grouped sums. '+totals.join(' · ')+'. '+
      (average?'Divide each group sum by its row count. ':'')+'Sorted by '+names[0]+(op==='bottom'?' ascending.':' descending.')}
}
export function examples(d:Data,o:Options){
  const groups=[d.group,...o.groups.filter(i=>i!==d.group)].slice(0,4)
  const metrics=[d.metric,...o.measures.filter(i=>i!==d.metric)].slice(0,4)
  const list:string[]=[]
  for(const g of groups)for(const m of metrics){
    if(g===m)continue
    const by=d.fields[m]+' by '+d.fields[g]
    list.push(by,'Average '+by,'Top 3 '+d.fields[g]+' by '+d.fields[m])
  }
  return list.filter(q=>q.length<=200)
}
