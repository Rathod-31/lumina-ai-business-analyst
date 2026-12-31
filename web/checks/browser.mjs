import {checkPrivate} from './private-browser.mjs'
import {chromium} from 'playwright'
import assert from 'node:assert/strict'
import {pathToFileURL} from 'node:url'
import {mkdirSync} from 'node:fs'
mkdirSync('shots',{recursive:true})
const browser=await chromium.launch({channel:'chrome'})
try {
 await checkPrivate(browser)
 await checkPrivate(browser,true)
for (const width of [1360,390,320]){
 const page=await browser.newPage({viewport:{width,height:900},reducedMotion:'reduce'})
 page.setDefaultTimeout(6000)
 const errors=[]
 page.on('pageerror',err=>errors.push(err.message))
 page.on('request',req=>{if(req.url().startsWith('http'))errors.push(req.url())})
 const button=name=>page.getByRole('button',{name,exact:true})
 const click=name=>button(name).click()
 async function snap(name){
   await page.evaluate(()=>document.fonts.ready)
   assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth),name+' overflow at '+width)
   await page.screenshot({path:'shots/'+name+width+'.png',fullPage:true})
 }
 await page.goto(pathToFileURL('Lumina.html').href)
 await button('Explore sample').waitFor()
 assert.equal(await page.locator('.hero').evaluate(el=>getComputedStyle(el).display),'grid')
 await snap('home')
 // The numbered steps must not split digits on narrow mobile screens.
 assert(await page.locator('.steps b').evaluateAll(els=>els.every(el=>{
   const range=document.createRange()
   range.selectNodeContents(el)
   const rects=Array.from(range.getClientRects()).filter(r=>r.width>0&&r.height>0)
   return rects.length>0&&Math.max(...rects.map(r=>r.top))-Math.min(...rects.map(r=>r.top))<=1
 })), 'Step number wrapped at '+width)
 // Check both the chart boundary and the actual relative bar heights.
 const expected=[421600,346800,288400,216000,163200,132000]
 const bars=await page.locator('.column').evaluateAll(els=>els.map(el=>({height:el.offsetHeight,parent:el.parentElement.offsetHeight})))
 assert.equal(bars.length,expected.length)
 for (const [i,bar] of bars.entries()){
   assert(bar.height>0 && bar.height<=bar.parent, 'Chart overflow at '+width)
   assert(Math.abs(bar.height-bar.parent*expected[i]/expected[0])<=1, 'Incorrect sample bar scale at '+width)
 }
 await click('Explore sample')
 await snap('overview')
 await click('Switch theme')
 await snap('night')
 await click('Inspect calculation')
 await page.getByText(/Mumbai · Sales/).waitFor()
 await snap('chat')
 await click('Data studio')
 await snap('data')
 const load=async text=>page.locator('input[type=file]').setInputFiles({name:'sales.csv',mimeType:'text/csv',buffer:Buffer.from(text)})
 await load('SKU,Warehouse,Units,Note\n001,Pune,8,\n001,Pune,8,\n002,Thane,4,fragile')
 await page.getByText('3 rows · 4 columns').waitFor()
 assert.equal(await page.getByLabel('Group by').inputValue(),'1')
 assert.equal(await page.getByLabel('Sum this column').inputValue(),'2')
 const repeats=page.getByRole('checkbox',{name:/Exclude exact repeats/})
 assert.equal(await repeats.isChecked(),false)
 await repeats.check()
 await page.getByText('2 rows · 4 columns').waitFor()
 await snap('inventory-profile')
 await repeats.uncheck()
 await page.getByText('3 rows · 4 columns').waitFor()
 await load('Region,Sales\nWest,100\nWest,50\nEast,200')
 await page.getByText('3 rows · 2 columns').waitFor()
 await click('Analyse data')
 await page.getByText('350',{exact:true}).waitFor()
 await page.getByLabel('Find group').fill('west')
 await page.getByText('150',{exact:true}).waitFor()
 const download=page.waitForEvent('download')
 await click('Export CSV')
 assert.equal((await download).suggestedFilename(),'Lumina-summary.csv')
 await click('Ask Lumina')
 await page.getByLabel('Ask a question').fill('West')
 await click('Send')
 await page.getByText(/West · Sales = 150/).waitFor()
 await click('Data studio')
 await load('Region,Sales\nWest,900')
 await page.getByText('1 row · 2 columns').waitFor()
 await click('Analyse data')
 await click('Ask Lumina')
 assert.equal(await page.getByText(/West · Sales = 150/).count(),0)
 await click('West')
 await page.getByText(/West · Sales = 900/).waitFor()
 await click('Data studio')
 await load('Region,Sales\nWest,bad')
 await page.getByText('bad',{exact:true}).waitFor()
 await click('Analyse data')
 await page.getByRole('alert').waitFor()
 await click('Clear data and restore sample')
 await page.getByText('240',{exact:true}).waitFor()
 assert.deepEqual(errors,[])
 console.log('PASS',width)
 await page.close()
}
}finally{await browser.close()}
