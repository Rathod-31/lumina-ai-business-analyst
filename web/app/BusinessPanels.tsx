import {useMemo} from 'react'
import {classify,describe,recommendations,timeline} from './context'
import type {Profile} from './profile'
import type {Data} from './data'

export function Suggestions({report,group,metric,onPick,disabled,privateMode=false}:{
  report:Profile;group:number;metric:number;onPick:(group:number,metric:number)=>void;disabled:boolean;privateMode?:boolean
}){
  const info=useMemo(()=>recommendations(report),[report])
  const date=info.dates.find(d=>d.index!==metric&&d.distinct<=366)
  const label=report.columns[group].name
  return <section className="context" aria-label="Suggested analysis">
    <div className="between"><h3>{info.domain} data</h3><span>Local estimate</span></div>
    <p>{info.evidence.length?'Matched headers using '+info.evidence.join(', ')+'.':'No clear business category. Check the mapping below.'}</p>
    {!!info.metrics.length&&<>
      <strong>Suggested totals</strong>
      <div className="pickers">{info.metrics.map(m=><button key={m.index} disabled={disabled||m.index===group}
        aria-pressed={metric===m.index} onClick={()=>onPick(group,m.index)}>{m.name}</button>)}</div>
      <p>Check that the selected values can be added and use the same unit.</p>
    </>}
    {!privateMode&&metric>=0&&group!==metric&&<p>{report.columns[group].kind==='Date'&&report.columns[group].distinct>=2&&report.columns[group].distinct<=366?
      'Line chart · Follow changes over time.':'Ranked bars · Compare totals by '+label+'.'}</p>}
    {!privateMode&&date&&date.index!==group&&metric>=0&&<button className="link" disabled={disabled}
       onClick={()=>onPick(date.index,metric)}>Group by {date.name} for a trend</button>}
  </section>
}

export function Brief({data,ask,excluded,format}:{
  data:Data;ask:(q:string,reply:string)=>void;excluded:number;format:(n:number)=>string
}){
  const info=describe(data,format)
  const points=useMemo(()=>timeline(data),[data])
  return <section className="box brief" aria-label="Dataset summary">
    <div className="briefHead">
      <div><h3>{classify(data.fields).domain} summary</h3>
        <p>{info.summary}</p>
        {!!excluded&&<small>{excluded} exact repeat rows excluded.</small>}
      </div>
      <div className="briefMetric"><span>{info.kpi.title}</span><b>{info.kpi.value}</b></div>
    </div>
    {!!points.length&&<figure>
      <figcaption>{data.fields[data.metric]} by {data.fields[data.group]} · observed dates</figcaption>
      <svg viewBox="0 0 400 120" role="img" aria-label="Totals over time, earliest to latest">
        {[10,60,110].map(y=><path key={y} d={'M8 '+y+' H392'} stroke="var(--line)"/>)}
        <polyline points={points.map(p=>p.x+','+p.y).join(' ')} fill="none" stroke="var(--brand)" strokeWidth="2" strokeLinejoin="round"/>
        {points.map(p=><circle key={p.label} cx={p.x} cy={p.y} r={points.length>60?1:3} fill="var(--brand)">
          <title>{p.label+' · '+format(p.value)}</title></circle>)}
      </svg>
      <div className="between">{[points[0],points[points.length-1]].map(p=><span key={p.label}>{p.label} · {format(p.value)}</span>)}</div>
    </figure>}
    <div className="pickers">{info.questions.map(({q,reply})=><button key={q} onClick={()=>ask(q,reply)}>{q}</button>)}</div>
  </section>
}
