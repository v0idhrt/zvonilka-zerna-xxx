import { choose } from './select.mjs'
import {chromium} from 'playwright-core'
import assert from 'node:assert/strict'
const browser=await chromium.launch({channel:'chrome'})
const p=await browser.newPage()
const base=process.env.BASE_URL||'http://127.0.0.1:5173'
const go=path=>p.goto(base+path)
p.setDefaultTimeout(5000)
try{
 await go('/campaigns/new')
 await p.fill('#name','Пустая кампания')
 const draft=new URL(p.url()).searchParams.get('edit')
 for(const width of [1440,882,390]){
  await p.setViewportSize({width,height:850})
  await go('/results?campaign='+draft+'&tab=0')
  const heading=p.getByRole('heading',{name:'Пока нет результатов'})
  await heading.waitFor()
  await p.evaluate(()=>document.fonts.ready)
  const notice=await heading.locator('..').boundingBox()
  const lanes=await p.locator('.lanes,.lane-list').boundingBox()
  assert(notice.width>=lanes.width-2 && notice.y+notice.height<=lanes.y+1)
  assert((await heading.boundingBox()).height<50)
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
 }
 await p.setViewportSize({width:1280,height:800})
 await go('/results?campaign='+draft+'&tab=1')
 await p.getByText(/Результатов пока нет/).waitFor()
 await go('/results?campaign=k0&tab=1')
 await p.locator('.filter-toggle').click()
 const stage=p.getByLabel('Этап',{exact:true})
 await choose(stage, 'Будет продавать позже')
 await choose(p.getByLabel('Все записи'), 'На проверке')
 await p.getByText('Сбросить фильтры').click()
 assert.equal(await stage.innerText(),'Этап')
 const sample=await p.evaluate(()=>JSON.parse(localStorage.getItem('agro-demo-v1')))
 const version=sample.voice.versions.find(v=>v.config.id==='k0')
 const c=version.config
 sample.campaigns.find(r=>r.id==='k0').status='Активна'
 const contact=sample.contacts.find(t=>t.consent==='Да'&&t.status==='Доступен'&&!t.archived)
 sample.voice.queue=[{id:'sample',campaign:'k0',contact:contact.id,attempt:1,type:'Первичный',reason:'Тест',due:'2020-01-01T10:00'}]
 sample.calls.forEach(a=>a.live='')
 c.parallel=3
 version.phone.lines='1'
 version.phone.name='+79990003344'
 c.number=version.phone.name
 c.start='00:00'
 c.end='23:59'
 async function check(message){
 await p.evaluate(d=>{
 window.dispatchEvent(new Event('resetVoice'))
 localStorage.setItem('agro-demo-v1',JSON.stringify(d))
 },sample)
 await go('/telephony?campaign=k0')
 await p.locator('tbody').getByText(message).first().waitFor()
 }
 version.phone.status='Отключён'
 await check('Нет подключения ОАТС')
 version.phone.status='Подключён'
 c.number='+79999999998'
 await check('Исходящий номер недоступен')
 c.number=version.phone.name
 const now=new Intl.DateTimeFormat('sv-SE',{timeZone:c.zone,hour:'2-digit'}).format(new Date())
 c.start=Number(now)<12?'15:00':'00:00'
 c.end=Number(now)<12?'16:00':'01:00'
 await check(/Вне рабочего окна/)
 c.start='00:00';c.end='23:59'
 const live=sample.calls.find(a=>a.campaign==='k0'&&a.contact!==contact.id)
 Object.assign(live,{live:'1',duration:'1'})
 await check('Все линии заняты')
 console.log('Empty states, reset filters, disconnected profile, number, time window and line capacity passed')
}catch(e){console.log((await p.locator('body').innerText()).slice(-400));throw e}finally{await browser.close()}
