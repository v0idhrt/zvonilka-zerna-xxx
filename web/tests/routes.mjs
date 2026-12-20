
import {chromium} from 'playwright-core'
import assert from 'node:assert/strict'
const browser=await chromium.launch({channel:'chrome',headless:true})
try{
 const page=await browser.newPage(),errors=[]
 page.setDefaultTimeout(6000)
 page.on('pageerror',e=>errors.push(e.message))
 page.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,200))})
 for(const width of [1440,390]){
 await page.setViewportSize({width,height:940})
 for(const path of ['','campaigns/k0','campaigns/new','campaigns/new?step=2','campaigns/new?step=4','agents','agents/new','telephony','telephony?tab=1','telephony?tab=2','contacts/base','telephony?tab=3','results?campaign=k0','results?campaign=k0&tab=1','results?campaign=k0&tab=2','calls','calls/z12']){
 await page.goto((process.env.BASE_URL||'http://127.0.0.1:4185')+'/'+path)
 await page.locator('h1').waitFor()
 if(!path)assert.equal(new URL(page.url()).pathname,'/campaigns')
 if(width===1440)assert.equal(await page.locator('[data-sidebar=menu-button]').count(),4)
 if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))errors.push('overflow '+width+' '+path)
 if(['','campaigns/new','telephony','results?campaign=k0','calls'].includes(path))await page.screenshot({path:'.tmp-'+width+'-'+path.split('?')[0].replace('/','-')+'.png'})
 }
 }
 assert.deepEqual(errors,[])
 console.log('Four sections, 34 route/viewport checks passed')
}finally{await browser.close()}
