export type Workspace = {workspace_id:string; organization_id:string; expires_at:string|null}
export type Dataset = {workspace_id:string; dataset_id:string; revision:number; filename:string}
type Listing<T> = {items:T[]; truncated:boolean}
type Total = Omit<Dataset,'filename'> & {total:string; row_count:number; region:string|null}
export type Config = {auth:string; key:string; api:string}
export class SessionExpired extends Error {}
export function configured({auth,key,api}:Config) {
  return /^https:\/\/[a-z0-9]+\.supabase\.co$/.test(auth) &&
    /^sb_publishable_[A-Za-z0-9_-]{16,256}$/.test(key) &&
    /^https:\/\/[a-z0-9-]+(?:\.[a-z0-9-]+)+$/.test(api)
}
export function connect(config:Config,signal:AbortSignal) {
  if(!configured(config)) throw Error('Private access is unavailable.')
  async function request(url:string,headers:Record<string,string>,body?:object) {
    const timed=AbortSignal.timeout(15000)
    let res:Response
    try {
      res=await fetch(url,{headers:{...headers,...(body?{'Content-Type':'application/json'}:{})},
        signal:AbortSignal.any([signal,timed]),cache:'no-store',redirect:'error',credentials:'omit',
        referrerPolicy:'no-referrer',method:body?'POST':'GET',body:body?JSON.stringify(body):undefined})
    } catch {throw Error('Connection interrupted. Please retry.')}
    if(res.status===401||res.status===403)throw new SessionExpired('Access expired. Sign in again.')
    if(res.status===429)throw Error('Too many attempts. Please try again later.')
    if(res.status===404)throw Error('This version is unavailable. Refresh your workspaces.')
    if(!res.ok)throw Error('Request failed. Check your details and retry.')
    if(res.status===204||url===auth+'logout?scope=local')return null
    return res.json().catch(()=>{throw Error('Invalid service response.')})
  }
  const auth=config.auth+'/auth/v1/'
  const base=config.api+'/api/private/workspaces'
  const bearer=(token:string)=>({Authorization:'Bearer '+token})
  const id=(s:string)=>{
    if(!/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(s))throw Error('Invalid identifier.')
    return s
  }
  return {
    async login(email:string,password:string,signup:boolean){
      const result=await request(auth+(signup?'signup':'token?grant_type=password'),
        {apikey:config.key},{email,password})
      if(signup&&!result?.access_token)return null
      if(typeof result?.access_token!=='string'||!result.access_token||
          !Number.isFinite(result.expires_in)||result.expires_in<=0)throw Error('Invalid session.')
      return {token:result.access_token as string,expires:Date.now()+result.expires_in*1000}
    },
    async logout(token:string){
      await request(auth+'logout?scope=local',{apikey:config.key,...bearer(token)},{})
    },
    async workspaces(token:string):Promise<Listing<Workspace>> {
      const result=await request(base,bearer(token))
      if(!Array.isArray(result?.items))throw Error('Invalid workspace list.')
      for(const w of result.items){id(w.workspace_id);id(w.organization_id)}
      return result
    },
    async datasets(token:string,ws:string):Promise<Listing<Dataset>> {
      const result=await request(base+'/'+id(ws)+'/datasets',bearer(token))
      if(!Array.isArray(result?.items))throw Error('Invalid version list.')
      for(const d of result.items){
        id(d.dataset_id)
        if(d.workspace_id!==ws||!Number.isSafeInteger(d.revision)||d.revision<1||
          typeof d.filename!=='string')throw Error('Invalid dataset scope.')
      }
      return result
    },
    async total(token:string,d:Dataset,region:string|null):Promise<Total>{
      const path=base+'/'+id(d.workspace_id)+'/datasets/'+id(d.dataset_id)+'/versions/'+d.revision+'/total'
      const r=await request(path,bearer(token),{region})
      if(r?.workspace_id!==d.workspace_id||r.dataset_id!==d.dataset_id||r.revision!==d.revision||
        r.region!==region||typeof r.total!=='string'||!/^[-]?\d{1,22}\.\d{2}$/.test(r.total)||
        !Number.isSafeInteger(r.row_count)||r.row_count<0||r.row_count>10000||
        (r.row_count===0&&r.total!=='0.00'))throw Error('Could not verify the returned calculation.')
      return r
    }
  }
}
