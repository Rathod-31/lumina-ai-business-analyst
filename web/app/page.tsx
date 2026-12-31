'use client'
import {Brief,Suggestions} from './BusinessPanels'
import {inspectCsv} from './inspect'
import {describe} from './context'
import Quality from './Quality'
import {profile,withoutRepeats} from './profile'
import {useRef,useState,useEffect,useMemo} from 'react'
import {ArrowRight,ArrowUpRight,ArrowUp,Upload,ChevronRight,ChartNoAxesCombined,Database,Sun,Moon,ShieldCheck,Layers,Check,Download,ArrowLeft,Square,FileSpreadsheet,LayoutDashboard,Sparkles,Table2,Plus} from 'lucide-react'
import {Clarify} from './Clarify'
import {plan,aggregate,options,examples,type Plan} from './analysis'
import {reveal} from './reveal'
import {route,analyse,fmt,sample,type Sheet,type Data} from './data'

function Mark(){
 return <svg width="36" height="36" viewBox="0 0 40 40" aria-hidden="true">{[0,45,90,135,180,225,270,315].map((a,i)=><path key={a} transform={'rotate('+a+' 20 20)'} fill={i===1?'#f9a863':'currentColor'} d="M18 16L15 4Q20 -2 25 4L22 16Z"/>)}</svg>
}
function Art(){
 return <svg className="art" aria-hidden="true" viewBox="0 0 600 560">
  <defs><linearGradient id="fan" x2="0.7" y2="1"><stop stopColor="#c7bfff"/><stop offset=".45" stopColor="#7966ff"/><stop offset="1" stopColor="#3523bf"/></linearGradient></defs>
  <circle cx="303" cy="287" r="250" fill="none" stroke="currentColor" opacity=".18" strokeDasharray="4 6"/>
  {Array.from({length:38},(_,i)=><path key={i} transform={'rotate('+i*9.47+' 303 287)'} d="M303 287 Q90 92 277 47 Q354 40 381 136Z" fill="url(#fan)" stroke="#e3deff" strokeWidth=".9"/>)}
  <circle cx="506" cy="112" r="19" fill="#ffaf64"/>
 </svg>
}
type Turn={q:string;reply:string;ok:boolean;method?:string;intent?:string;plan?:Plan}
const tabs=['Overview','Ask Lumina','Data studio']
const icons=[LayoutDashboard,Sparkles,Database]
export default function App(){
 const [dark,theme]=useState(false), [page,go]=useState(-1)
 const [data,setData]=useState<Data>(sample),[source,stage]=useState<Sheet>(sample)
 const [report,setReport]=useState(()=>profile(sample))
 const [omit,toggle]=useState(false)
 const sheet=useMemo(()=>omit?withoutRepeats(source,report.repeats):source,[source,report,omit])
 const [group,setGroup]=useState(0),[metric,setMetric]=useState(1)
 const [invalid,setInvalid]=useState(false)
 const [error,fail]=useState(''),[reading,read]=useState('')
 const [excluded,setExcluded]=useState(0)
 const [query,ask]=useState(''),[history,log]=useState<Turn[]>([]),[busy,status]=useState('')
 const [pending,show]=useState<Turn>()
 const [expanded,expand]=useState(false),[filter,select]=useState('')
 const upload=useRef<HTMLInputElement>(null),panel=useRef<HTMLDivElement>(null),job=useRef(0),fileJob=useRef(0)
 useEffect(()=>{try{theme(localStorage.getItem('lumina.theme')==='dark')}catch{}},[])
 useEffect(()=>{window.scrollTo(0,0)},[page])
 useEffect(()=>{if(panel.current)panel.current.scrollTop=panel.current.scrollHeight},[history,busy,page,pending])
 const names=data.fields, title=names[data.metric], dimension=names[data.group]
 const available=useMemo(()=>options(data,profile(data)),[data])
 const choices=useMemo(()=>examples(data,available),[data,available])
 const previous=history[history.length-1]?.plan
 const alternate=available.groups.find(i=>i!==data.group&&i!==data.metric)
 const second=available.measures.find(i=>i!==data.metric&&i!==data.group)
 const more=[title+' by '+dimension]
 if(previous){
   const other=available.groups.find(i=>i!==previous.group&&!previous.metrics.includes(i))
   if(other!==undefined)more.push('And by '+names[other]+'?')
   const next=available.measures.find(i=>i!==previous.group&&!previous.metrics.includes(i))
   if(next!==undefined)more.push('What about '+names[next]+'?')
 }else if(alternate!==undefined)more.push(title+' by '+names[alternate])
 if(second!==undefined)more.push(title+' and '+names[second]+' by '+dimension)
 const money=(v:number)=>(data===sample?'₹':'')+fmt(v)
 const items=data.items,leader=items[0], max=Math.max(1,...items.map(i=>Math.abs(i.value)))
 const hits=items.filter(x=>x.label.toLowerCase().includes(filter.trim().toLowerCase()))
 const share=items.every(i=>i.value>=0)&&data.total>0?(leader.value/data.total*100).toFixed(1)+'%':null
 useEffect(()=>()=>{job.current++},[])
 function cancel(){job.current++;status('');show(undefined)}
 function change(next:Data){
   cancel();fileJob.current++;read('');setData(next);setExcluded(next===sample?0:source.rows.length-next.rows.length)
   if(next===sample){toggle(false);stage(sample);setReport(profile(sample))}
   setGroup(next.group);setMetric(next.metric)
   setInvalid(false);fail('');select('');expand(false);log([]);ask('');go(0)
 }
 async function load(file:File){
   const id=++fileJob.current
   read('Reading CSV…');fail('')
   try{
    if(!file.name.toLowerCase().endsWith('.csv')||file.size>2097152)throw Error('Use a .csv file up to 2 MiB.')
    const next=await inspectCsv(file,()=>id===fileJob.current,read)
    if(!next||id!==fileJob.current)return
    setInvalid(false);toggle(false);stage(next.sheet);setReport(next.report)
    setGroup(next.group);setMetric(next.metric)
   }catch(e){if(id===fileJob.current){setInvalid(true);fail((e as Error).message)}}
   finally{if(id===fileJob.current)read('')}
 }
 function submit(q:string,kind:"group"|"command"|"auto"="auto",suggested?:string){
   if(!q.trim()||busy)return
   const id=++job.current
   ask('');show({q,reply:'',ok:false});status('Checking the selected columns…')
   requestAnimationFrame(()=>requestAnimationFrame(()=>{
     if(id!==job.current)return
     let turn:Turn
     try{
       const match=suggested??(kind==='auto'&&q.trim().endsWith('?')?describe(data,money).questions.find(x=>x.q.toLowerCase()===q.trim().toLowerCase())?.reply:undefined)
       const exact=kind==='auto'&&data.items.some(i=>i.label.toLowerCase()===q.trim().toLowerCase())
       const ranking=q.trim().match(/^(?:show (?:me )?)?(top|bottom) (\d+)$/i)
       const request=!match&&!exact&&kind!=='group'?
         plan(data,available,ranking?q.trim()+' '+dimension+' by '+title:q,previous):undefined
       const result=request?aggregate(data,available,request):match?{reply:match,intent:'Summary',method:'Compare '+title+' totals by '+dimension+'.'}:route(data,q,kind)
       turn={q,...result,ok:true}
     }catch(e){turn={q,reply:(e as Error).message,ok:false,plan:previous}}
     status(turn.intent??'Checking question…')
     reveal(turn.reply,!turn.ok||window.matchMedia('(prefers-reduced-motion: reduce)').matches,
       ()=>id===job.current,reply=>show({...turn,reply}),()=>{
         log(old=>[...old.slice(-19),turn]);show(undefined);status('')
       })
   }))
 }
 function download(){
   const field=(s:string)=>'"'+(/^[\s]*[=+@-]/.test(s)?"'":"")+s.replaceAll('"','""')+'"'
   const csv=[[field(dimension),field(title),'Rows'],...hits.map(i=>[field(i.label),(i.value/100).toFixed(2),i.n])].map(row=>row.join(',')).join('\r\n')
   const a=document.createElement('a')
   a.href=URL.createObjectURL(new Blob(['\uFEFF',csv],{type:'text/csv'}));a.download='Lumina-summary.csv';a.click()
   setTimeout(()=>URL.revokeObjectURL(a.href),2000)
 }
 const start=()=>go(0)
 return <div className={dark?'app night':'app'}>
 <header><div className="wrap bar">
 <button className="brand" onClick={()=>{cancel();go(-1)}}><Mark/>Lumina</button>
 {page>=0&&<nav>{tabs.map((t,i)=>{const Icon=icons[i];return <button key={t} aria-current={page===i?'page':undefined} onClick={()=>{if(i!==page)cancel();go(i)}}><Icon/>{t}</button>})}</nav>}
 <div className="actions"><button className="mode" aria-label="Switch theme" onClick={()=>{theme(!dark);try{localStorage.setItem('lumina.theme',dark?'light':'dark')}catch{}}}>{dark?<Sun/>:<Moon/>}</button>
 {page<0?<button className="solid small" onClick={start}>Open workspace <ArrowUpRight/></button>:<button className="solid small" onClick={()=>{cancel();go(2)}}><Plus/> Import CSV</button>}</div></div></header>
 {page<0?<main className="wrap">
 <section className="hero"><div className="intro">
 <div className="eyebrow"><span className="dot"/> SALES INTELLIGENCE</div>
 <h1>See what’s<br/>driving <em>sales.</em></h1>
 <p>Compare regions, spot your strongest markets and check the numbers behind each answer. Start with a CSV.</p>
 <div className="actions"><button className="solid" onClick={()=>{cancel();go(2)}}><Upload/> Import your CSV</button><button className="plain" onClick={start}>{data===sample?'Explore sample':'Back to workspace'} <ArrowRight/></button></div>
 <small><ShieldCheck/> Your file stays in this browser tab.</small>
 {process.env.NEXT_PUBLIC_WORKSPACE_API&&<a href="/private" style={{display:'inline-block',marginTop:18,color:'var(--brand)'}}>Sign in to a private workspace</a>}</div>
 <div className="visual"><Art/><div className="float"><div className="between"><span className="sub"><ChartNoAxesCombined/> Sample sales</span><span className="badge">INR</span></div>
 <strong>₹{fmt(sample.total)}</strong><div className="minichart">{sample.items.map((i,j)=><div key={i.label}><div className={'column c'+j} style={{height:i.value/sample.items[0].value*100+'%'}}/><small>{i.label.slice(0,3)}</small></div>)}</div></div>
 <div className="seal"><Sparkles/> Mumbai leads with ₹4,21,600</div></div></section>
 <section className="steps">{[['Bring your data','Preview rows and choose two columns.'],['Compare groups','Rank totals and inspect the underlying counts.'],['Take the results','Download the grouped totals as a CSV.']].map(([t,p],i)=><div key={t}><b>0{i+1}</b><div><h3>{t}</h3><p>{p}</p></div></div>)}</section>
 </main>:<main className="wrap work">
 <div className="between top"><div><button className="crumb" onClick={()=>{cancel();go(-1)}}><ArrowLeft/> Home</button><h2>{[data===sample?'Sales overview':'Data overview','Ask Lumina','Data studio'][page]}</h2></div>
 <button className="source" onClick={()=>{cancel();go(2)}}><FileSpreadsheet/><span>{data.name}</span><ChevronRight/></button></div>
 {page===0&&<>
 <section className="kpis">{[['Total '+title,money(data.total)],['Average per row',money(data.total/data.rows.length)],['Records',String(data.rows.length)]].map(([t,v],i)=><article className="box" key={t}><div className="between"><span>{t}</span>{i===0?<ChartNoAxesCombined/>:i===1?<Layers/>:<Table2/>}</div><strong>{v}</strong></article>)}</section>
 <Brief data={data} excluded={excluded} format={money} ask={(q,reply)=>{
   go(1);submit(q,'auto',reply)
 }}/>
 <div className="grid">
 <article className="box chart"><div className="between"><h3>{title} by {dimension}</h3><button onClick={download} disabled={!hits.length} className="link"><Download/> Export CSV</button></div>
 <div className="between filters"><input aria-label="Find group" placeholder="Find a group…" value={filter} onChange={e=>{select(e.target.value);expand(false)}}/><small>{hits.length} groups</small></div>
 <div className="bars">{hits.slice(0,expanded?200:8).map((x,i)=><button key={x.label} className="row" title={x.label+' · '+x.n+' rows'} onClick={()=>{go(1);submit(x.label,"group")}}><span>{x.label}</span><span className="track"><span style={{width:Math.abs(x.value)/max*100+'%',background:x.value<0?'#df7259':i===0?'var(--brand)':'var(--lav)'}}/></span><b>{money(x.value)}</b></button>)}</div>
 {!hits.length&&<p>No matching groups.</p>}
 {hits.length>8&&<button className="link" onClick={()=>expand(!expanded)}>{expanded?'Show fewer':'Show up to 200'}</button>}
 <small>Bars show magnitude. Select a group to inspect its total. Export includes all matching groups.</small>
 </article>
 <aside><article className="insight"><div className="eyebrow"><Sparkles/> LEADING GROUP</div><h2>{leader.label}</h2>
 <p>{leader.n} rows add up to {money(leader.value)}{share?' · '+share+' of the total':''}.{items[1]?.value===leader.value?' Tied for first.':''}</p>
 <button onClick={()=>{go(1);submit(leader.label,"group")}}>Inspect calculation <ArrowUpRight/></button></article>
 <article className="box proof"><h3><ShieldCheck/> Totals reconciled</h3><p>Sum of {items.length} groups matches the sum of {data.rows.length} rows. Check the column choice and units before relying on the result.</p><button className="link" onClick={()=>{cancel();go(2)}}>Review data <ArrowRight/></button></article></aside></div></>}
 {page===1&&<section className="box chat">
 <div className="between"><span className="sub"><Sparkles/>Local calculator</span><button className="link" onClick={()=>{cancel();log([]);ask('')}}>Clear chat</button></div>
 <div className="messages" ref={panel} aria-live="polite" aria-busy={!!busy}>
 {!pending&&!history.length&&<div className="empty"><Mark/><h2>What would you like to check?</h2><p>Ask about {title} by {dimension}. Try “Top 3”, “Sabse kam” or “Average for {leader.label}”. Try “{more[1]??more[0]}”. {alternate!==undefined&&<>Then ask “And by {dimension}?”.</>} Calculated in this tab.</p></div>}
 {history.map((h,i)=><div key={i} className="turn"><div className="question">{h.q}</div><div className="reply"><Mark/><div>{h.reply}{!h.ok&&i===history.length-1&&<Clarify key={h.q} question={h.q} choices={choices} disabled={!!busy} pick={c=>submit(c,'command')}/>}{h.ok&&<details><summary>Calculation details</summary><p>{data.name} · {h.intent} · {h.method} {excluded?excluded+' exact repeat rows excluded.':'All imported rows included.'}</p></details>}</div></div></div>)}
 {pending&&<div className="turn"><div className="question">{pending.q}</div>
 <div className="reply"><Mark/><div><small role="status">{busy}</small><div>{pending.reply}</div></div></div></div>}</div>
 <div className="suggest">{['Total','Average','Highest','Top 3',leader.label,...(items.length>1&&!items.slice(0,2).some(i=>/\s(?:vs\.?|versus|with|and|aur)\s/i.test(i.label))?['Compare '+leader.label+' vs '+items[1].label]:[])].map((v,i)=><button disabled={!!busy} key={i} onClick={()=>submit(v,i===4?"group":"command")}>{v}</button>)}</div>
 <div className="suggest" aria-label="Column questions">{more.filter(c=>history[history.length-1]?.ok!==false||!choices.slice(0,3).includes(c)).map(c=><button key={c} disabled={!!busy} onClick={()=>submit(c,'command')}>{c}</button>)}</div>
 <form onSubmit={e=>{e.preventDefault();submit(query)}}><input maxLength={200} placeholder="Ask about totals, rankings or comparisons" aria-label="Ask a question" value={query} onChange={e=>ask(e.target.value)}/>{busy?<button key="stop" type="button" aria-label="Stop" onClick={cancel}><Square/></button>:<button key="send" aria-label="Send" disabled={!query.trim()}><ArrowUp/></button>}</form>
 </section>}
 {page===2&&<section className="studio">
 <div className="box"><input ref={upload} type="file" accept=".csv" hidden onChange={e=>{const file=e.target.files?.[0];if(file)load(file);e.target.value=''}}/>
 <button className="drop" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();const f=e.dataTransfer.files[0];if(f)load(f)}} onClick={()=>upload.current?.click()}><Upload/><h3 aria-live="polite">{reading||'Choose or drop a CSV'}</h3><small>UTF-8 · 2 MiB · 10,000 rows · 50 columns</small></button>
 <p>Files stay in memory until you reset or reload. Use plain numbers with up to two decimal places in one unit.</p>
 <button className="link" onClick={()=>change(sample)}>Clear data and restore sample</button></div>
 <div className="box"><h3>{sheet.name}</h3><p>{sheet.rows.length} {sheet.rows.length===1?'row':'rows'} · {sheet.fields.length} columns</p>
 {source!==sample&&!invalid&&<Quality key={source.name} report={report} omit={omit} disabled={!!reading}
   toggle={v=>{toggle(v);fail('')}}/>}
 {source!==sample&&!invalid&&<Suggestions report={report} group={group} metric={metric} disabled={!!reading}
    onPick={(g,m)=>{setGroup(g);setMetric(m);fail('')}}/>}
 <div className="mapping">{['Group by','Sum this column'].map((t,i)=><label key={t}>{t}<select value={i?metric:group} onChange={e=>{if(!invalid)fail('');(i?setMetric:setGroup)(Number(e.target.value))}}>{i===1&&metric<0&&<option disabled value={-1}>Select a numeric column</option>}{sheet.fields.map((f,j)=><option key={j} value={j}>{f}</option>)}</select></label>)}</div>
 <div className="table"><table><thead><tr>{sheet.fields.map(f=><th key={f}>{f}</th>)}</tr></thead><tbody>{sheet.rows.slice(0,4).map((r,i)=><tr key={i}>{r.map((x,j)=><td key={j}>{x}</td>)}</tr>)}</tbody></table></div>
 {error&&<p role="alert">{error}</p>}
 <button className="solid" disabled={!!reading||invalid} onClick={()=>{try{if(metric<0)throw Error('Select a numeric column before analysis.');const next=analyse(sheet,group,metric);change(sheet===sample&&group===0&&metric===1?sample:next)}catch(e){fail((e as Error).message)}}}><Check/> Analyse data</button>
 <small>Applying a dataset clears previous questions.</small></div></section>}
 </main>}</div>
}
