import {chromium} from 'playwright-core'
import assert from 'node:assert/strict'
const browser=await chromium.launch({channel:'chrome'})
const p=await browser.newPage()
const base=process.env.BASE_URL||'http://127.0.0.1:5173'
const sheet=p.getByRole('dialog')
p.setDefaultTimeout(5000)
try{
 await p.goto(base+'/results?campaign=k0&tab=1',{waitUntil:'networkidle'})
 await p.goto(base+'/campaigns/new'); await p.fill('#name','Test'); await p.goto(base+'/results?campaign=k0&tab=1')
 // All fixtures are local to this isolated browser.
 const fixture=await p.evaluate(()=>{
 const d=JSON.parse(localStorage.getItem('agro-demo-v1'))
 const r=d.voice.results.find(r=>r.call==='z1199')
 const item=r.items[0]
 const fields=d.voice.versions.find(v=>v.config.id===r.campaign).config.schema.groups[0].fields
 const price=fields.find(f=>f.name==='Цена').id
 const volume=fields.find(f=>f.name==='Объём').id
 const call=d.calls.find(c=>c.id===r.call)
 call.answer2='Пшеница, около 15500 тонн.'
 item.values[volume]=15500
 r.sources[item.item_id+volume]={source:'5',quote:'15500'}
 r.errors=['Цена']
 d.voice.results=[r]
 window.dispatchEvent(new Event('resetVoice'))
 localStorage.setItem('agro-demo-v1',JSON.stringify(d))
 return {price,volume,item:item.item_id}
 })
 await p.reload()
 const query=p.getByLabel('Поиск по таблице')
 await query.fill('15500')
 await p.getByText('15500',{exact:true}).last().click()
 const cell=f=>sheet.locator('[id="review-'+fixture.item+f+'"]')
 assert.match(await cell(fixture.volume).locator('a').getAttribute('href'),/#source-5$/)
 assert.match(await cell(fixture.price).locator('a').getAttribute('href'),/#source-7$/)
 await cell(fixture.price).locator('input').fill('0')
 await sheet.getByLabel('Что нужно уточнить (оставить на проверке)').fill('Цена')
 await sheet.getByText('Сохранить для уточнения').click()
 await p.keyboard.press('Escape')
 assert.equal(await query.inputValue(),'15500')
 await p.getByText('Требуют проверки 1').click()
 await p.locator('tbody button').filter({hasText:'Уточнить'}).first().click()
 assert.equal(await cell(fixture.price).locator('input').inputValue(),'0')
 await cell(fixture.price).getByText(/Хотим 15500/).waitFor()
 await sheet.getByText(/15500 → 0/).waitFor()
 await sheet.getByText('Сохранить проверку').click()
 await p.keyboard.press('Escape')
 await p.getByText('Требуют проверки 0').waitFor()
 await p.evaluate(()=>{
 const d=JSON.parse(localStorage.getItem('agro-demo-v1'))
 d.calls.find(c=>c.id==='z1199').answer3='Теперь 115500 рублей'
 window.dispatchEvent(new Event('resetVoice'))
 localStorage.setItem('agro-demo-v1',JSON.stringify(d))
 })
 await p.goto(base+'/results?campaign=k0&tab=1')
 await p.locator('tbody').getByText('0',{exact:true}).first().click()
 await cell(fixture.price).getByText('Источник не подтверждён').waitFor()
 console.log('Duplicate numbers, zero, original source, review states and stale evidence passed')
}finally{await browser.close()}
