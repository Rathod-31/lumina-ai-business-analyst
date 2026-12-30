import Papa from 'papaparse'

export type Sheet={ name:string; fields:string[]; rows:string[][] }
export type Item={label:string; value:number; n:number}
export type Data=Sheet & {group:number;metric:number;items:Item[];total:number}
export const fmt=(v:number)=> (v/100).toLocaleString('en-IN',{maximumFractionDigits:2})
export function parse(text:string,name:string):Sheet{
  const result=Papa.parse<string[]>(text,{delimiter:',',skipEmptyLines:'greedy'})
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

export function answer(d:Data,q:string,kind:"group"|"command"|"auto"="auto"){
  const word=q.trim().toLowerCase().replace(/[?.!]+$/,'').trim()
  const metric=d.fields[d.metric],group=d.fields[d.group]
  const exact=kind==='command'?undefined:d.items.find(i=>i.label===q.trim())??
    d.items.find(i=>i.label.toLowerCase()===q.trim().toLowerCase())
  if(exact)return exact.label+' · '+metric+' = '+fmt(exact.value)+' across '+exact.n+(exact.n===1?' row.':' rows.')
  const leaders=d.items.filter(i=>i.value===d.items[0].value)
  switch(word){
    case 'total': case 'what is the total': case 'total kitna hai':
    case 'total '+metric.toLowerCase():
      return 'Total '+metric+' is '+fmt(d.total)+' across '+d.rows.length+' rows.'
    case 'highest': case 'top': case 'which group leads': case 'sabse zyada':
      return leaders.slice(0,3).map(i=>i.label).join(', ')+(leaders.length>3?' and '+(leaders.length-3)+' others':'')+
        (leaders.length>1?' tie for first at ':' leads by '+group+' with ')+fmt(d.items[0].value)+'.'
    case 'average': case 'average per row':
      return 'Average '+metric+' per row is '+fmt(d.total/d.rows.length)+' (rounded to two decimals).'
    default: throw Error('Try “Total”, “Highest”, “Average” or an exact group name. This local calculator cannot answer other questions yet.')
  }
}
