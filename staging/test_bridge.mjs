import assert from 'node:assert/strict'
import {connect} from '../web/app/private/session.ts'

const origin='https://workspace.example.org'
const auth='https://fixture123.supabase.co'
const nativeFetch=globalThis.fetch
globalThis.fetch=async(url,options)=>{
  if(url===auth+'/auth/v1/token?grant_type=password'){
    const {email}=JSON.parse(options.body)
    assert(['a@example.org','b@example.org'].includes(email))
    return Response.json({access_token:email[0]+'.token',expires_in:3600})
  }
  if(url===auth+'/auth/v1/logout?scope=local')return new Response(null,{status:204})
  assert(url.startsWith(origin+'/api/private/'))
  if(typeof options.body==='string')assert(!options.body.includes('password'))
  const response=await nativeFetch('http://127.0.0.1:'+process.argv[2]+url.slice(origin.length),options)
  assert.equal(response.headers.get('cache-control'),'no-store')
  return response
}
const api=connect({auth,key:'sb_publishable_fixture_only_example',api:origin},new AbortController().signal)
async function actor(name,total){
  const {token}=await api.login(name+'@example.org','test-only',false)
  const spaces=await api.workspaces(token)
  assert.equal(spaces.items.length,1)
  const ws=spaces.items[0].workspace_id
  const versions=await api.datasets(token,ws)
  assert.equal(versions.items.length,1)
  const version=versions.items[0]
  assert.equal((await api.total(token,version,'West')).total,total)
  assert.equal((await api.total(token,version,'Missing')).row_count,0)
  return {token,ws,version}
}
const [a,b]=await Promise.all([actor('a','150.00'),actor('b','900.00')])
assert.notEqual(a.ws,b.ws)
assert.equal(a.version.dataset_id,b.version.dataset_id)
for(const [owner,other] of [[a,b],[b,a]]){
  assert.deepEqual((await api.datasets(owner.token,other.ws)).items,[])
  await assert.rejects(api.total(owner.token,other.version,null),/unavailable/)
  const file=new File(['region,amount\nWest,12.50\n'],'sales.csv')
  const saved=await api.upload(owner.token,owner.ws,file,owner.version)
  assert.equal(saved.revision,2)
  await assert.rejects(api.upload(owner.token,owner.ws,file,owner.version),/Refresh/)
  await assert.rejects(api.upload(other.token,owner.ws,file,saved),/Refresh/)
  await assert.rejects(api.remove(other.token,saved),/Refresh/)
  await api.remove(owner.token,saved)
  await api.logout(owner.token)
}
console.log('PASS two simulated identities, real HTTP client and FastAPI, both directions isolated')
