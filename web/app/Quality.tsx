import type {Profile} from './profile'

export default function Quality({report,omit,toggle,disabled=false}:{
  report:Profile;omit:boolean;toggle:(value:boolean)=>void;disabled?:boolean
}){
  const {columns,missing,repeats}=report
  const issues=columns.filter(c=>c.notes.length)
  return <section className="quality" aria-label="Data quality">
    <div className="between"><h3>Data quality</h3><span>Local preview</span></div>
    <div className="qualityCounts">
      {[[columns.length,'Columns'],[missing,'Blank cells'],[repeats.size,'Repeat rows']].map(([n,label])=>
        <div key={label}><b>{n}</b>{label}</div>)}
    </div>
    {!!repeats.size&&<>
      <p>Identical rows can be separate transactions. Review before excluding them.</p>
      <label><input type="checkbox" disabled={disabled} checked={omit} onChange={e=>toggle(e.target.checked)}/>
        Exclude exact repeats and keep the first row</label>
    </>}
    {!report.suggested&&<p>No clear amount column. Check for IDs, units or mixed formats before summing.</p>}
    <details open={columns.length<=6}>
      <summary>Column profile</summary>
      <div className="qualityGrid">
        {columns.map(c=><div key={c.index}><strong>{c.name}</strong><span>{c.kind}</span>
          <p>{c.distinct} distinct · {c.missing} blank</p></div>)}
      </div>
    </details>
    {!!issues.length&&<details open={issues.length<=3}>
      <summary>Cleaning suggestions ({issues.length})</summary>
      {issues.map(c=><p key={c.index}><strong>{c.name}</strong> · {c.notes.join(' ')}</p>)}
    </details>}
  </section>
}
