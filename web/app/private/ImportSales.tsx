'use client'
import {useState} from 'react'
import type {Dataset} from './session'

type Props={
  latest?:Dataset
  busy:boolean
  save:(file:File,previous?:Dataset)=>void
  remove:(d:Dataset)=>void
}

export default function ImportSales({latest,busy,save,remove}:Props){
  const [file,pick]=useState<File>()
  const [append,setAppend]=useState(false)
  const [confirm,setConfirm]=useState(false)
  return <section aria-label="Manage private data" style={{display:'grid',gap:12,borderTop:'1px solid var(--line)',paddingTop:16,minWidth:0}}>
    <h3>Import sales</h3>
    <p>UTF-8 CSV · 2 MiB · 10,000 rows per version</p>
    <small>Start with <code>region,amount</code> and use up to two decimal places. We store the filename and sales rows. Use synthetic data only.</small>
    {latest&&<label>Save as<select disabled={busy} value={append?'append':'new'} onChange={e=>setAppend(e.target.value==='append')}>
      <option value="new">New dataset</option>
      <option value="append">Version {latest.revision+1} of {latest.filename}</option>
    </select></label>}
    <input aria-label="Sales CSV" style={{maxWidth:'100%',minWidth:0,width:'100%'}} type="file"
      accept=".csv,text/csv" disabled={busy} onChange={e=>pick(e.target.files?.[0])}/>
    <button className="solid" disabled={!file||busy||confirm}
      onClick={()=>file&&save(file,append?latest:undefined)}>{append?'Save new version':'Upload as new dataset'}</button>
    {latest&&(!confirm?<button className="link" disabled={busy} onClick={()=>setConfirm(true)}>Delete dataset</button>:
      <div style={{display:'grid',gap:10,overflowWrap:'anywhere'}}>
        <p>Permanently delete {latest.filename} and all its versions through v{latest.revision}? This cannot be undone.</p>
        <button disabled={busy} onClick={()=>setConfirm(false)}>Cancel</button>
        <button disabled={busy} onClick={()=>{setConfirm(false);remove(latest)}}>Delete all versions</button>
      </div>)}
  </section>
}
