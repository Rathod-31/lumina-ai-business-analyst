'use client'
import ImportSales from './ImportSales'
import {useEffect,useRef,useState} from 'react'
import {configured,connect,SessionExpired,type Workspace,type Dataset} from './session'

const stagingOnly=process.env.NEXT_PUBLIC_STAGING_ONLY==='true'
const config={auth:process.env.NEXT_PUBLIC_SUPABASE_URL||'',
  key:process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY||'',
  api:process.env.NEXT_PUBLIC_WORKSPACE_API||''}
type Session={token:string;expires:number}
type Result=Awaited<ReturnType<ReturnType<typeof connect>['total']>>

export default function PrivatePage(){
  const [session,setSession]=useState<Session|null>(null)
  const [signup,setSignup]=useState(false)
  const [spaces,setSpaces]=useState<Workspace[]>([])
  const [ws,setWs]=useState('')
  const [versions,setVersions]=useState<Dataset[]>([])
  const [selection,choose]=useState('')
  const [region,filter]=useState('')
  const [result,show]=useState<Result|null>(null)
  const [busy,stage]=useState('')
  const [message,notify]=useState('')
  const [error,fail]=useState('')
  const active=useRef<AbortController|null>(null)
  function reset(){
    active.current?.abort()
    setSession(null);setSpaces([]);setWs('');setVersions([]);choose('');filter('');show(null)
    stage('');fail('');notify('');setSignup(false)
  }
  useEffect(()=>{
    function leave(){reset()}
    window.addEventListener('pagehide',leave)
    return ()=>{active.current?.abort();window.removeEventListener('pagehide',leave)}
  },[])
  useEffect(()=>{
    if(!session)return
    const timeout=setTimeout(()=>{reset();fail('Session expired. Sign in again.')},
      Math.max(0,session.expires-Date.now()))
    return ()=>clearTimeout(timeout)
  },[session])
  async function run(label:string,task:(api:ReturnType<typeof connect>,signal:AbortSignal)=>Promise<void>){
    active.current?.abort()
    const controller=new AbortController()
    active.current=controller
    stage(label);notify('');fail('');show(null)
    try{await task(connect(config,controller.signal),controller.signal)}
    catch(e){
      if(controller.signal.aborted)return
      if(e instanceof SessionExpired)reset()
      fail(e instanceof Error?e.message:'Please retry.')
    }finally{if(active.current===controller)stage('')}
  }
  async function list(api:ReturnType<typeof connect>,signal:AbortSignal,token:string){
    setWs('');setSpaces([]);setVersions([]);choose('');filter('')
    const data=await api.workspaces(token)
    if(signal.aborted)return
    setSpaces(data.items)
    if(!data.items.length)notify('No active workspace. Ask your administrator for access.')
    else if(data.truncated)notify('Showing the first 100 workspaces.')
  }
  const selected=selection===''?undefined:versions[Number(selection)]
  const newest=selected&&versions.find(d=>d.dataset_id===selected.dataset_id)
  function changeData(file?:File,previous?:Dataset){
    if(!session||!ws||(!file&&!previous))return
    const token=session.token
    run(file?'Saving sales…':'Deleting versions…',async(api,signal)=>{
      const receipt=file?await api.upload(token,ws,file,previous):undefined
      if(!file&&previous)await api.remove(token,previous)
      if(signal.aborted)return
      choose('');setVersions([]);filter('')
      const data=await api.datasets(token,ws)
      if(signal.aborted)return
      setVersions(data.items)
      if(receipt){
        const index=data.items.findIndex(d=>d.dataset_id===receipt.dataset_id&&d.revision===receipt.revision)
        if(index<0)throw Error('Upload accepted. Refresh workspaces to check the saved version.')
        choose(String(index));notify('Saved '+receipt.filename+' · v'+receipt.revision)
      }else notify('Dataset and all versions deleted.')
    })
  }
  return <div className="app"><header><div className="wrap bar">
    <a href="/" className="brand">Lumina</a>
    {session&&<button className="plain" onClick={()=>{
      reset()
      run('Signing out…',async(api,signal)=>{
        try{await api.logout(session.token);if(!signal.aborted)notify('Signed out.')}
        catch{if(!signal.aborted)fail('Local session cleared. Server sign-out could not be confirmed.')}
      })
    }}>Sign out</button>}
  </div></header>
  <main className="wrap work" style={{maxWidth:560}}>
    <section className="box" style={{display:'grid',gap:18}}>
      {stagingOnly&&<small>Staging · Test accounts and sample data only</small>}
      <h2>{session?'Private sales':signup?'Create an account':'Sign in'}</h2>
      {!configured(config)?<p>Private access is disabled in this build. <a href="/">Use the local workspace</a></p>:
      !session?<>
        <p>This session ends when you reload or leave. Your local CSV stays on the sample page.</p>
        <form style={{display:'grid',alignItems:'stretch',padding:16,gap:18}} onSubmit={e=>{
          e.preventDefault()
          const form=e.currentTarget
          const data=new FormData(form)
          const email=String(data.get('email')).trim(),password=String(data.get('password'))
          form.reset()
          run(signup?'Creating account…':'Signing in…',async(api,signal)=>{
            const next=await api.login(email,password,signup)
            if(signal.aborted)return
            if(!next){setSignup(false);notify('Check your email for confirmation, then sign in.');return}
            setSession(next);stage('Loading workspaces…');await list(api,signal,next.token)
          })
        }}>
          <label>Email<input name="email" type="email" autoComplete="email" required/></label>
          <label>Password<input name="password" type="password" required minLength={signup?12:1}
            autoComplete={signup?'new-password':'current-password'}/></label>
          {signup&&<small>Use at least 12 characters.</small>}
          <button disabled={!!busy}>{signup?'Create account':'Sign in'}</button>
        </form>
        {!stagingOnly&&<button className="link" disabled={!!busy} onClick={()=>{setSignup(!signup);notify('');fail('')}}>
          {signup?'Back to sign in':'Create an account'}</button>}
      </>:<>
        <button className="link" disabled={!!busy} onClick={()=>run('Refreshing…',(api,s)=>list(api,s,session.token))}>Refresh workspaces</button>
        <label>Workspace<select disabled={!!busy} value={ws} onChange={e=>{
          const value=e.target.value
          setWs(value);choose('');setVersions([]);filter('');show(null);notify('');fail('')
          if(value)run('Loading versions…',async(api,signal)=>{
            const data=await api.datasets(session.token,value)
            if(signal.aborted)return
            setVersions(data.items)
            if(!data.items.length)notify('No accessible versions. Refresh to check access.')
            else if(data.truncated)notify('Showing the first 100 versions.')
          })
        }}><option value="">Choose a workspace</option>
        {spaces.map(w=><option key={w.workspace_id} value={w.workspace_id}>{w.workspace_id}</option>)}</select></label>
        {!!versions.length&&<label>Dataset version<select disabled={!!busy} value={selection}
          onChange={e=>{choose(e.target.value);filter('');show(null);fail('')}}>
          <option value="">Choose a version</option>
          {versions.map((d,i)=><option key={i} value={i}>{d.filename} · v{d.revision} · {d.dataset_id}</option>)}
        </select></label>}
        {selected&&<>
          <label>Exact region (optional)<input disabled={!!busy} maxLength={100} placeholder="All regions" value={region}
            onChange={e=>{filter(e.target.value);show(null);fail('')}}/></label>
          <button className="solid" disabled={!!busy} onClick={()=>run('Calculating total…',async(api,signal)=>{
            const data=await api.total(session.token,selected,region.trim()||null)
            if(!signal.aborted)show(data)
          })}>Calculate total</button>
        </>}
        {result&&selected&&<article aria-live="polite"><h3>{selected.filename} · v{result.revision}</h3>
          <strong>{result.total}</strong><p>{result.region??'All regions'} · {result.row_count} rows · source units</p></article>}
        {ws&&stagingOnly&&<ImportSales key={ws+':'+selection+':'+versions.length}
          busy={!!busy} latest={newest} save={changeData} remove={d=>changeData(undefined,d)}/>}
      </>}
      {(busy||message)&&<p role="status">{busy||message}</p>}
      {error&&<p role="alert">{error}</p>}
    </section>
  </main></div>
}
