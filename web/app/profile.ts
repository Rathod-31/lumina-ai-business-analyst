/** Deterministic local profiling. Never infer a replacement value for a blank. */
type Input={fields:string[];rows:string[][]}
type Kind='Identifier'|'Date'|'Number'|'Boolean'|'Text'|'Mixed'|'Empty'
const decimal=/^[+-]?\d+(?:\.\d+)?$/
const metric=/\b(amount|value|sales|revenue|profit|expenses?|cost|spend|price|units|quantity|qty|stock|balance|salary|total|count|hours|budget)\b/
const group=/\b(region|city|state|department|category|product|warehouse|channel|branch|store|vendor|team|country|type|segment|location)\b/
const identifier=/\b(id|code|sku|pin|pincode|zip|postcode|phone|mobile|serial|barcode|postal)\b/
const words=(s:string)=>s.replace(/([a-z])([A-Z])/g,'$1 $2').toLowerCase().replace(/[^a-z0-9]+/g,' ')
function iso(s:string){
  if(!/^\d{4}-\d\d-\d\d$/.test(s))return false
  const d=new Date(s+'T00:00:00Z')
  return Number.isFinite(d.getTime())&&d.toISOString().slice(0,10)===s
}
export function profile({fields,rows}:Input){
  const seen=new Set<string>()
  const repeats=new Set<number>()
  rows.forEach((r,i)=>{
    const key=JSON.stringify(r)
    if(seen.has(key))repeats.add(i)
    else seen.add(key)
  })
  const columns=fields.map((name,index)=>{
    const values=new Set<string>()
    let missing=0,numbers=0,dates=0,flags=0,padded=0,zeroPrefix=false,precision=0
    const blanks:number[]=[],badNumbers:number[]=[]
    for(let i=0;i<rows.length;i++){
      const raw=rows[i][index],s=raw.trim()
      if(!s){missing++;if(blanks.length<3)blanks.push(i+1);continue}
      if(s!==raw)padded++
      values.add(s)
      if(decimal.test(s)){
        numbers++
        if(/^0\d+$/.test(s))zeroPrefix=true
        if(/\.\d{3,}$/.test(s))precision++
      }else{
        if(badNumbers.length<3)badNumbers.push(i+1)
        if(iso(s))dates++
        if(/^(true|false|yes|no)$/i.test(s))flags++
      }
    }
    const count=rows.length-missing,header=words(name)
    const numericHint=metric.test(header),isId=identifier.test(header)||zeroPrefix
    let kind:Kind='Text'
    if(!count)kind='Empty'
    else if(isId)kind='Identifier'
    else if(numbers===count)kind='Number'
    else if(dates===count)kind='Date'
    else if(flags===count)kind='Boolean'
    else if(numbers||dates||flags)kind='Mixed'
    const notes:string[]=[]
    if(missing)notes.push(count?'Review blanks in data rows '+blanks.join(', ')+'.':'Entirely blank. Choose another column.')
    if(padded)notes.push('Trim extra spaces in '+padded+' cells before grouping.')
    if(kind==='Identifier')notes.push('Keep as text to preserve codes and leading zeros.')
    if(!isId&&count&&numbers<count&&(numericHint||numbers>count/2))
      notes.push('Check non-numeric values in data rows '+badNumbers.join(', ')+'.')
    else if(kind==='Mixed')notes.push('Review inconsistent formats before analysis.')
    if(precision&&!isId)notes.push('Review '+precision+' values with more than two decimal places.')
    return {name,index,kind,missing,distinct:values.size,notes,
      metricScore:kind==='Number'&&!precision?10+Number(numericHint)*20-Number(!!missing)*5:0,
      groupScore:count?Number(group.test(header))*20+Number(kind==='Text')*8+
        Number(values.size<count)*3-Number(!!missing)*5-Number(isId)*8: -100}
  })
  const measure=columns.filter(c=>c.metricScore>0).sort((a,b)=>b.metricScore-a.metricScore)[0]
  const dimension=columns.filter(c=>c!==measure).sort((a,b)=>b.groupScore-a.groupScore)[0]
  return {columns,repeats,missing:columns.reduce((n,c)=>n+c.missing,0),
    group:dimension.index,metric:measure?.index??(dimension.index===0?1:0),suggested:!!measure}
}
export type Profile=ReturnType<typeof profile>

export function withoutRepeats<T extends Input>(sheet:T,repeats:Set<number>){
  return {...sheet,rows:sheet.rows.filter((_,i)=>!repeats.has(i))}
}

/** Project only explicitly mapped fields into the existing two-column storage contract. */
export function projectSales(sheet:Input,groupIndex:number,metricIndex:number){
  if(groupIndex===metricIndex||!sheet.fields[groupIndex]||!sheet.fields[metricIndex])
    throw Error('Choose two different columns.')
  const lines=['region,amount']
  for(const [index,row] of sheet.rows.entries()){
    const label=row[groupIndex].trim(),amount=row[metricIndex].trim()
    if(!label||Array.from(label).length>100||/^[=+@-]|[\p{C}\p{Zl}\p{Zp}]/u.test(label))
      throw Error('Check the group in data row '+(index+1)+'. Use a plain label of 1–100 characters.')
    if(!/^[+-]?\d{1,16}(?:\.\d{1,2})?$/.test(amount))
      throw Error('Check the amount in data row '+(index+1)+'. Use a number with up to two decimals.')
    lines.push('"'+label.replaceAll('"','""')+'",'+amount.replace(/^\+/,''))
  }
  const csv=lines.join('\n')+'\n'
  if(new TextEncoder().encode(csv).length>2097152)throw Error('Mapped CSV exceeds 2 MiB.')
  return csv
}
