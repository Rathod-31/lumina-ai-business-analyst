'use client'
import {useEffect,useRef,useState} from 'react'
import {parse,type Sheet} from '../data'
import Quality from '../Quality'
import {profile,projectSales,withoutRepeats,type Profile} from '../profile'
import type {Dataset} from './session'

type Props={
  latest?:Dataset
  busy:boolean
  save:(file:File,previous?:Dataset)=>void
  remove:(d:Dataset)=>void
}

export default function ImportSales({latest,busy,save,remove}:Props){
  const [preview,setPreview]=useState<{sheet:Sheet;report:Profile}>()
  const [group,setGroup]=useState(0),[metric,setMetric]=useState(-1)
  const [omit,toggle]=useState(false),[reading,read]=useState(false)
  const [error,fail]=useState('')
  const [append,setAppend]=useState(false)
  const [confirm,setConfirm]=useState(false)
  const job=useRef(0)
  useEffect(()=>()=>{job.current++},[])
  async function inspect(file:File){
    const id=++job.current
    read(true);setPreview(undefined);toggle(false);fail('');setConfirm(false)
    try{
      if(!/^[A-Za-z0-9][A-Za-z0-9 ._-]{0,95}\.csv$/i.test(file.name)||file.size>2097152)
        throw Error('Choose a CSV up to 2 MiB with a simple filename.')
      const text=await file.text()
      if(id!==job.current)return
      const sheet=parse(text,file.name),report=profile(sheet)
      setGroup(report.group);setMetric(report.suggested?report.metric:-1)
      setPreview({sheet,report})
    }catch(e){if(id===job.current)fail((e as Error).message)}
    finally{if(id===job.current)read(false)}
  }
  function submit(){
    if(!preview)return
    fail('')
    try{
      const data=omit?withoutRepeats(preview.sheet,preview.report.repeats):preview.sheet
      const text=projectSales(data,group,metric)
      save(new File([text],data.name,{type:'text/csv'}),append?latest:undefined)
    }catch(e){fail((e as Error).message)}
  }
  const locked=busy||reading||confirm
  return <section className="privateImport" aria-label="Manage private data">
    <h3>Import CSV</h3>
    <small>UTF-8 · 2 MiB · 10,000 rows · 2–50 columns</small>
    <p>Preview locally. Only the filename and the two mapped columns are sent when you save. Use synthetic data only.</p>
    <input aria-label="Sales CSV" style={{minWidth:0,width:'100%'}} type="file"
      accept=".csv,text/csv" disabled={busy||confirm} onChange={e=>{
        const file=e.target.files?.[0];if(file)inspect(file)
      }}/>
    {reading&&<p role="status">Checking columns…</p>}
    {preview&&<>
      <Quality report={preview.report} omit={omit} disabled={locked} toggle={v=>{toggle(v);fail('')}}/>
      <div className="mapping">{['Group by','Sum this column'].map((title,i)=>
        <label key={title}>{title}<select disabled={locked} value={i?metric:group} onChange={e=>{
          fail('');(i?setMetric:setGroup)(Number(e.target.value))
        }}>
          {i===1&&metric<0&&<option disabled value={-1}>Select a numeric column</option>}
          {preview.sheet.fields.map((f,j)=><option key={j} value={j}>{f}</option>)}
        </select></label>)}</div>
      {metric>=0&&group!==metric?<p>{preview.sheet.rows.length-(omit?preview.report.repeats.size:0)} rows · {preview.sheet.fields[group]} → region · {preview.sheet.fields[metric]} → amount</p>:
        <p>Choose a group and a different numeric column.</p>}
      {latest&&<label>Save as<select disabled={locked} value={append?'append':'new'} onChange={e=>setAppend(e.target.value==='append')}>
        <option value="new">New dataset</option>
        <option value="append">Version {latest.revision+1} of {latest.filename}</option>
      </select></label>}
      <button className="solid" disabled={locked||metric<0||metric===group}
        onClick={submit}>{append?'Save new version':'Upload as new dataset'}</button>
    </>}
    {error&&<p role="alert">{error}</p>}
    {latest&&(!confirm?<button className="link" disabled={busy||reading} onClick={()=>setConfirm(true)}>Delete dataset</button>:
      <div style={{display:'grid',gap:10,overflowWrap:'anywhere'}}>
        <p>Permanently delete {latest.filename} and all its versions through v{latest.revision}? This cannot be undone.</p>
        <button disabled={busy} onClick={()=>setConfirm(false)}>Cancel</button>
        <button disabled={busy} onClick={()=>{setConfirm(false);remove(latest)}}>Delete all versions</button>
      </div>)}
  </section>
}
