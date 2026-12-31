import {build} from 'esbuild'
import assert from 'node:assert/strict'

export async function checkPrivate(browser,staging=false){
 const {outputFiles}=await build({
   stdin:{contents:"import {createRoot} from 'react-dom/client';import Page from './app/private/page';createRoot(document.querySelector('main')).render(<Page/>)",loader:'tsx',resolveDir:process.cwd()},
   jsx:'automatic',bundle:true,write:false,define:{
     'process.env.NODE_ENV':'"production"',
     'process.env.NEXT_PUBLIC_STAGING_ONLY':staging?'"true"':'undefined',
     'process.env.NEXT_PUBLIC_SUPABASE_URL':'"https://fixture.supabase.co"',
     'process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY':'"sb_publishable_fixture_only_example"',
     'process.env.NEXT_PUBLIC_WORKSPACE_API':'"https://api.example.org"'
   }
 })
 const id=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0')
 for(const width of [320,1360]){
   const page=await browser.newPage({viewport:{width,height:800}})
   page.setDefaultTimeout(5000)
   const errors=[],uploads=[]
   page.on('pageerror',e=>errors.push(e.message))
   await page.route('**/*',async route=>{
     const req=route.request(),url=new URL(req.url())
     const headers={'Access-Control-Allow-Origin':'*','Access-Control-Allow-Headers':'authorization,content-type,apikey','Access-Control-Allow-Methods':'GET,POST,OPTIONS'}
     const reply=json=>route.fulfill({headers,json})
     if(req.method()==='OPTIONS')return route.fulfill({headers,status:204})
     if(url.host==='ui.example.org')return route.fulfill({contentType:'text/html',body:'<main></main>'})
     if(url.host==='fixture.supabase.co'){
       if(url.pathname==='/auth/v1/signup')return reply({id:id(1)})
       if(url.pathname==='/auth/v1/logout')return route.fulfill({headers,status:204})
       if(url.pathname==='/auth/v1/token')return reply({access_token:req.postDataJSON().email[0],expires_in:3600})
     }
     const actor=req.headers().authorization==='Bearer a'?1:2
     const ws=id(actor),base='/api/private/workspaces'
     if(url.host==='api.example.org'){
       if(url.pathname===base+'/'+ws+'/csv'){
         uploads.push(req.postData())
         return reply({workspace_id:ws,dataset_id:id(5),filename:'sales.csv',revision:1})
       }
       if(url.pathname===base)return reply({items:[{workspace_id:ws,organization_id:id(100+actor),expires_at:null}]})
       if(url.pathname===base+'/'+ws+'/datasets')return reply({items:[{workspace_id:ws,dataset_id:id(5),filename:'sales.csv',revision:1}]})
       if(url.pathname===base+'/'+ws+'/datasets/'+id(5)+'/versions/1/total')
         return reply({workspace_id:ws,dataset_id:id(5),region:'West',revision:1,row_count:actor===1?2:1,total:actor===1?'150.00':'900.00'})
     }
     errors.push(url.pathname);return route.abort()
   })
   await page.goto('https://ui.example.org/')
   await page.addStyleTag({path:'app/styles.css'})
   await page.addScriptTag({content:outputFiles[0].text})
   const click=name=>page.getByRole('button',{name,exact:true}).click()
   async function fill(actor){
     await page.getByLabel('Email').fill(actor+'@example.org')
     await page.getByLabel('Password').fill('test-only-credential')
   }
   if(!staging){
     await click('Create an account');await fill('a');await click('Create account')
     await page.getByText(/Check your email/).waitFor()
   }
   for(const actor of [1,2]){
     await fill(actor===1?'a':'b');await click('Sign in')
     await page.getByRole('combobox',{name:'Workspace',exact:true}).selectOption(id(actor))
     await page.getByRole('combobox',{name:'Dataset version',exact:true}).selectOption('0')
     if(staging){
       await page.getByLabel('Sales CSV').setInputFiles({name:'sales.csv',mimeType:'text/csv',
         buffer:Buffer.from('Note,Department,Expense\nsecret,HR,15.20\nsecret,HR,15.20')})
       await page.getByRole('checkbox',{name:/Exclude exact repeats/}).check()
       assert.equal(uploads.length,actor-1)
       assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth))
       await click('Upload as new dataset')
       await page.getByText('Saved sales.csv · v1',{exact:true}).waitFor()
       assert.equal(uploads[actor-1],'region,amount\n"HR",15.20\n')
     }
     await page.getByLabel(/Exact region/).fill('West')
     await click('Calculate total')
     await page.getByText(actor===1?'150.00':'900.00',{exact:true}).waitFor()
     assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth))
     assert(await page.evaluate(()=>!localStorage.length&&!sessionStorage.length))
     await click('Sign out')
     await page.getByText('Signed out.').waitFor()
     assert.equal(await page.locator('article').count(),0)
   }
   assert.deepEqual(errors,[])
   await page.close()
   console.log('PASS private mock accounts',width)
 }
}
