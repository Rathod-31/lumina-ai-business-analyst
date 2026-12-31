import test from 'node:test'
import assert from 'node:assert/strict'
import {configured,connect,SessionExpired} from '../app/private/session.ts'
const config={auth:'https://fixture.supabase.co',key:'sb_publishable_fixture_only_example',api:'https://api.example.org'}
const id=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0')
const d={dataset_id:id(5),workspace_id:id(1),filename:'sales.csv',revision:1}
const api=connect(config,new AbortController().signal)
test('restrict origins and key type',()=>{
 for(const patch of [{api:'http://example.org'},{auth:config.auth+'.example.org'},{key:'sb_secret_fixture'}])
 assert.equal(configured({...config,...patch}),false)
})
test('sign up, sign in and logout never send a password to FastAPI',async t=>{
 const mock=t.mock.method(globalThis,'fetch',async(url,options)=>{
   assert.equal(options.redirect,'error')
   assert.equal(options.cache,'no-store')
   assert.ok(url.startsWith(config.auth+'/auth/v1/'))
   if(url.endsWith('/signup'))return Response.json({id:id(1)})
   if(url.endsWith('scope=local'))return new Response(null,{status:204})
   return Response.json({access_token:'sample',expires_in:3600})
 })
 assert.equal(await api.login('test@example.org','fixture',true),null)
 assert.equal((await api.login('test@example.org','fixture',false)).token,'sample')
 await api.logout('sample')
 assert.equal(mock.mock.callCount(),3)
})
test('preserve decimals and reject wrong scope, missing rows and stale credentials',async t=>{
 const row={...d,region:'West',total:'9007199254740993.01',row_count:2}
 let response=row
 t.mock.method(globalThis,'fetch',async(url,opts)=>{
   assert.equal(opts.headers.Authorization,'Bearer sample')
   assert.equal(opts.headers.apikey,undefined)
   assert.equal(url,config.api+'/api/private/workspaces/'+id(1)+'/datasets/'+id(5)+'/versions/1/total')
   return response?Response.json(response):new Response(null,{status:401})
 })
 const read=()=>api.total('sample',d,'West')
 assert.equal((await read()).total,row.total)
 for(const patch of [{workspace_id:id(2)},{dataset_id:id(6)},{revision:2},{region:null},{total:3},{row_count:0}]){
   response={...row,...patch};await assert.rejects(read,/verify/)
 }
 response=null;await assert.rejects(read,SessionExpired)
})
test('reject foreign dataset list',async t=>{
 t.mock.method(globalThis,'fetch',async()=>Response.json({items:[d]}))
 await assert.rejects(()=>api.datasets('sample',id(2)),/scope/)
})
