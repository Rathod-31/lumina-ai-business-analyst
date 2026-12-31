import {useEffect,useRef,useState} from 'react'
import {browserEngine,installed,suggest} from './assistant'

export function Clarify({question,choices,pick,disabled}:{
  question:string;choices:string[];pick:(s:string)=>void;disabled:boolean
}){
  const [ready,setReady]=useState(false)
  const [working,setWorking]=useState(false)
  const [proposal,setProposal]=useState('')
  const [message,note]=useState('')
  const active=useRef<AbortController|null>(null)
  useEffect(()=>{
    let mounted=true
    installed(browserEngine()).then(ok=>{if(mounted)setReady(ok)})
    return ()=>{mounted=false;active.current?.abort();active.current=null}
  },[question])
  async function request(){
    const engine=browserEngine()
    if(!engine||active.current)return
    const controller=new AbortController()
    active.current=controller
    setWorking(true);note('');setProposal('')
    const timeout=setTimeout(()=>{
      if(active.current!==controller)return
      controller.abort();active.current=null;setWorking(false);note('Timed out. Choose a calculation below.')
    },8000)
    try{
      const choice=await suggest(engine,question,choices,controller.signal)
      if(active.current!==controller)return
      if(choice)setProposal(choice)
      else note('No matching suggestion. Choose a calculation below.')
    }catch{
      if(active.current===controller)note('Model unavailable. Choose a calculation below.')
    }finally{
      clearTimeout(timeout)
      if(active.current===controller){active.current=null;setWorking(false)}
    }
  }
  return <div>
    {ready&&<><p>Optional on-device AI uses this question and column names. Check the suggested calculation before running it.</p>
      <button className="link" disabled={disabled||working} onClick={request}>{working?'Finding a match…':'Suggest with on-device AI'}</button></>}
    <div role="status">{message}{proposal&&'Suggested calculation · '+proposal}</div>
    <div className="pickers">{(proposal?[proposal]:choices.slice(0,3)).map(c=>
      <button key={c} disabled={disabled} onClick={()=>pick(c)}>{proposal?'Run '+c:c}</button>)}</div>
  </div>
}
