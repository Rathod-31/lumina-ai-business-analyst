import Papa from 'papaparse'

export type Sheet={ name:string; fields:string[]; rows:string[][] }
export type Item={label:string; value:number; n:number}
export type Data=Sheet & {group:number;metric:number;items:Item[];total:number}
export const fmt=(v:number)=> (v/100).toLocaleString('en-IN',{maximumFractionDigits:2})
export function parse(text:string,name:string):Sheet{
  const result=Papa.parse<string[]>(text,{delimiter:',',skipEmptyLines:true})
  const [header,...rows]=result.data
  if(result.errors.length||text.includes('\uFFFD')||text.includes('\0')) throw Error('Use a valid UTF-8 CSV with balanced quotes.')
  const fields=header?.map(f=>f.trim())??[]
  if(fields.length<2||fields.length>50||!rows.length||rows.length>10000)
    throw Error('Choose a comma-separated file with 2–50 columns and 1–10,000 data rows.')
  if(fields.some(f=>!f||f.length>80)||new Set(fields.map(f=>f.toLowerCase())).size!==fields.length)
    throw Error('Use unique column names of 1–80 characters.')
  if(rows.some(r=>r.length!==fields.length)) throw Error('Each row must match the header width.')
  return {name,fields,rows}
}
export function analyse(sheet:Sheet,group:number,metric:number):Data{
  if(group===metric) throw Error('Choose two different columns.')
  const groups=new Map<string,Item>()
  let total=0, absolute=0
  sheet.rows.forEach((row,i)=>{
    const label=row[group].trim(),raw=row[metric].trim()
    if(!label||label.length>100)throw Error('Check data row '+(i+1)+'. Group labels must have 1–100 characters.')
    if(!/^[+-]?\d+(\.\d{1,2})?$/.test(raw))throw Error('Check data row '+(i+1)+'. Use plain numbers with up to two decimal places.')
    const [whole,fraction='']=raw.replace(/^[+-]/,'').split('.')
    const value=(Number(whole)*100+Number(fraction.padEnd(2,'0')))*(raw[0]==='-'?-1:1)
    absolute+=Math.abs(value)
    if(!Number.isSafeInteger(absolute))throw Error('Amounts exceed the supported precision.')
    const item=groups.get(label)??{label,value:0,n:0}
    item.value+=value
    item.n++
    total+=value
    groups.set(label,item)
  })
  const items=[...groups.values()].sort((a,b)=>b.value-a.value||a.label.localeCompare(b.label))
  if(items.reduce((s,x)=>s+x.value,0)!==total)throw Error('Could not reconcile grouped totals.')
  return {...sheet,group,metric,items,total}
}
const cities=['Mumbai','Bengaluru','Pune','Delhi','Chennai','Ahmedabad']
export const sample=analyse({
 name:'Retail sales · Sample',fields:['City','Sales','Category'],
 rows:[421600,346800,288400,216000,163200,132000].flatMap((v,i)=>
   Array.from({length:40},(_,j)=>[cities[i],String(v/40+((j%2?1:-1)*(j>>1)*105)),['Home','Tech','Studio'][j%3]]))
},0,1)

type Mode='group'|'command'|'auto'
const clean=(s:string)=>s.trim().toLowerCase().replace(/\s+/g,' ')
function lookup(d:Data,name:string){
  const exact=d.items.find(i=>i.label===name.trim())
  if(exact)return exact
  const key=clean(name)
  const matches=d.items.filter(i=>clean(i.label)===key)
  if(matches.length>1)throw Error('Several groups match. Use the exact spelling and capitalization from Overview.')
  return matches[0]
}

export function route(d:Data,q:string,kind:Mode='auto'){
  const metric=d.fields[d.metric],group=d.fields[d.group]
  const m=clean(metric),g=clean(group)
  const word=clean(q).replace(/[?.!]+$/,'').trim()
  const result=(intent:string,reply:string,method:string)=>({intent,reply,method})
  const sum='Sum of '+metric+' grouped by '+group+'.'
  const missing='Use an exact '+group+' name from Overview.'
  const single=(i:Item)=>result('Group total',i.label+' · '+metric+' = '+fmt(i.value)+' across '+i.n+(i.n===1?' row.':' rows.'),sum)
  if(kind!=='command'){
    const item=lookup(d,q)
    if(item)return single(item)
    if(kind==='group')throw Error(missing)
  }
  if(['total','what is the total','total kitna hai','total '+m,'what is the total '+m,
    'what is total '+m,'sum of '+m,'how much '+m,'total '+m+' kitna hai',m+' kitni hai'].includes(word))
    return result('Total','Total '+metric+' is '+fmt(d.total)+' across '+d.rows.length+(d.rows.length===1?' row.':' rows.'),sum)
  if(['average','average per row','average '+m,'what is the average '+m,'avg '+m,m+' ka average'].includes(word))
    return result('Average','Average '+metric+' per row is '+fmt(d.total/d.rows.length)+' (rounded to two decimals).',
      fmt(d.total)+' ÷ '+d.rows.length+' rows.')
  if(['count','row count','how many rows','how many records','kitne rows hain'].includes(word))
    return result('Count',d.rows.length+' rows across '+d.items.length+' '+group+' groups.','Count included rows and distinct group labels.')
  for(const high of [true,false]){
    const side=high?'highest':'lowest'
    if([side,high?'top':'bottom',high?'which group leads':'which group is last',high?'sabse zyada':'sabse kam',
      side+' '+m,'which '+g+' has the '+side+' '+m,'which '+g+' has '+side+' '+m,
      (high?'sabse zyada ':'sabse kam ')+m+' kis '+g+' mein hai'].includes(word)){
      const value=d.items[high?0:d.items.length-1].value
      const tied=d.items.filter(i=>i.value===value)
      return result(high?'Highest':'Lowest',tied.slice(0,3).map(i=>i.label).join(', ')+(tied.length>3?' and '+(tied.length-3)+' others':'')+
        (tied.length>1?' tie for '+side+' at ':' has the '+side+' '+metric+' at ')+fmt(value)+'.',sum+' Compare group totals including ties.')
    }
  }
  const rank=word.match(/^(?:show (?:me )?)?(top|bottom) (\d+)(?: (.+))?$/)
  const plural=g.endsWith('y')?g.slice(0,-1)+'ies':g+'s'
  if(rank&&(!rank[3]||[g,plural,'groups',g+' by '+m,plural+' by '+m,'groups by '+m].includes(rank[3]))){
    const n=Number(rank[2]),high=rank[1]==='top'
    if(n<1||n>10)throw Error('Choose a ranking from 1 to 10.')
    const sorted=high?d.items:[...d.items].sort((a,b)=>a.value-b.value||a.label.localeCompare(b.label))
    const rows=sorted.slice(0,n)
    const tie=sorted[n]&&sorted[n].value===rows[n-1].value
    return result('Ranking',metric+' by '+group+' · '+rows.map(i=>i.label+' = '+fmt(i.value)).join(' · ')+
      (tie?'. More groups tie at the cutoff.':'.'),sum+' Sort '+(high?'highest':'lowest')+' first, then by name.')
  }
  const comparison=q.trim().replace(/[?.!]+$/,'').replace(/^compare\s+/i,'').split(/\s+(?:vs\.?|versus|with|and|aur)\s+/i)
  if(comparison.length===2&&(/^(compare\s)/i.test(q.trim())||/\s(?:vs\.?|versus)\s/i.test(q))){
    const [a,b]=comparison.map(name=>lookup(d,name))
    if(!a||!b||a===b)throw Error('Choose two different groups. '+missing)
    return result('Comparison',metric+' · '+a.label+' = '+fmt(a.value)+' vs '+b.label+' = '+fmt(b.value)+'. '+
      (a.value===b.value?'Both totals are equal.':(a.value>b.value?a:b).label+' is higher by '+fmt(Math.abs(a.value-b.value))+'.'),
      sum+' Subtract the smaller total from the larger.')
  }
  for(const prefix of [m+' in ',m+' for ','total '+m+' for ','what is the '+m+' for ','what is the total '+m+' for ','total for ','share of ','average for ']){
    if(!word.startsWith(prefix))continue
    const i=lookup(d,q.trim().replace(/[?.!]+$/,'').replace(/\s+/g,' ').slice(prefix.length))
    if(!i)throw Error(missing)
    if(prefix==='share of '){
      if(d.total<=0||d.items.some(x=>x.value<0))throw Error('Share requires a positive total and no negative group totals.')
      return result('Share',i.label+' accounts for '+(100*i.value/d.total).toFixed(1)+'% of '+metric+'.',fmt(i.value)+' ÷ '+fmt(d.total)+' × 100.')
    }
    if(prefix==='average for ')return result('Group average',i.label+' · Average '+metric+' per row is '+fmt(i.value/i.n)+'.',fmt(i.value)+' ÷ '+i.n+' rows.')
    return single(i)
  }
  throw Error('I can calculate '+metric+' by '+group+'. Try “Top 3”, “Average” or two group names separated by “vs”.')
}

export function answer(d:Data,q:string,kind:Mode='auto'){return route(d,q,kind).reply}
