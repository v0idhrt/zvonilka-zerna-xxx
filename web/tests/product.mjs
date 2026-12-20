import { choose } from './select.mjs'
import {chromium} from 'playwright-core'
import assert from 'node:assert/strict'
const browser=await chromium.launch({channel:'chrome'})
const p=await browser.newPage({viewport:{width:1440,height:940}})
const base=process.env.BASE_URL||'http://127.0.0.1:5173'
const go=path=>p.goto(base+path)
const field=name=>p.getByLabel(name,{exact:true}).first()
const click=name=>p.getByText(name,{exact:true}).first().click()
const db=()=>p.evaluate(()=>JSON.parse(localStorage.getItem('agro-demo-v1')))
const errors=[]
p.on('pageerror',e=>errors.push(e.message))
p.setDefaultTimeout(7500)
try{
await go('/agents')
await p.locator('.agents article').first().waitFor()
assert.equal(await p.getByText('Результативность').count(),0)
assert.equal(await p.getByRole('tab',{name:'Таблица'}).count(),0)
await click('Создать агента')
await field('Имя').fill('Менеджер отдела')
assert.equal(await p.getByRole('tab').count(),3)
await field('Аватар 4').click()
await click('Сохранить агента')
await p.waitForURL('**/agents')
assert.equal((await db()).agents[0].portrait,'3')
await go('/campaigns/new?step=1')
await field('Поиск по таблице').fill('Игорь')
await p.getByText(/Выбрать найденные/).first().click()
const ids=Object.values((await db()).voice.drafts).find(c=>c.id===new URL(p.url()).searchParams.get('edit')).contacts
assert(ids.length>0)
await field('Поиск по таблице').fill('')
await field('Выбрать страницу').check()
await field('Следующая страница').click()
await field('Выбрать страницу').check()
assert((await db()).voice.drafts[new URL(p.url()).searchParams.get('edit')].contacts.length>=24)
await go('/campaigns/k0?test')
await click('Голосовой тест')
await p.getByText('Разговор через микрофон').waitFor()
assert(await p.getByRole('button',{name:'Начать разговор'}).isDisabled())
await click('Текстовая симуляция')
const reply=p.getByPlaceholder('Реплика или Поле=значение')
for(let i=0;i<8;i++){
 await reply.fill('Перезвоните в августе')
 await reply.press('Enter')
 if(!await reply.isVisible())break
}
await p.getByText(/Итог Будет продавать позже Проверить вручную/).waitFor()
await go('/campaigns/new?edit=k0&step=4')
await field('Тест намерения').fill('Нецелевой, не звоните')
for(const status of ['busy','no_answer']){
 await choose(field('Исход тестового звонка'), status==='busy'?'Занято':'Нет ответа')
 await p.getByText('Повторить попытку Нет отказа').waitFor()
 await p.getByText('Этап Без этапа').waitFor()
}
await go('/results?campaign=k0&tab=1')
await p.locator('.filter-toggle').click()
await choose(field('Следующее действие'), 'Проверить вручную')
await choose(field('Статус отказа'), 'Нет отказа')
await choose(field('Технический статус'), 'Ответил')
await p.locator('tbody button.ref').first().waitFor()
await click('Сбросить фильтры')
await go('/contacts/base')
await p.locator('tbody .ref').first().click()
await click('Редактировать')
assert.equal(await p.getByText(/Симуляция ответа/).count(),0)
await go('/campaigns')
const group=p.locator('.campaign-actions').filter({has:p.getByRole('button',{name:'Пауза',exact:true})}).first()
const menuX=(await group.locator('[data-action=menu]').boundingBox()).x
for(const menu of await p.locator('.campaign-actions [data-action=menu]').all()){
  const box=await menu.boundingBox()
  assert.equal(box.x,menuX)
  assert.equal(box.width,34)
  assert.equal(box.height,34)
}
await group.click({position:{x:38,y:17}})
assert.equal(new URL(p.url()).pathname,'/campaigns')
const groupLabel=await group.getAttribute('aria-label')
const controls=p.getByRole('group',{name:groupLabel,exact:true}).first()
await controls.getByRole('button',{name:'Пауза',exact:true}).hover()
await p.getByRole('tooltip').waitFor()
await controls.getByRole('button',{name:'Пауза',exact:true}).click()
await controls.getByRole('button',{name:'Возобновить',exact:true}).click()
await go('/calls')
const d=await db()
const call=d.calls.find(c=>c.id==='z1199')
call.live='1'
const campaign=d.campaigns.find(c=>c.id==='k0')
const cfg=d.voice.versions.find(v=>v.id===campaign.activeVersion).config
cfg.start='10:00'
cfg.end='15:00'
d.voice.queue=[{id:'delay',campaign:'k0',contact:call.contact,type:'Перезвон',reason:'По договорённости',due:'2031-02-01T18:30',attempt:2,previous:call.id}]
await p.evaluate(d=>{window.dispatchEvent(new Event('resetVoice'));localStorage.sim='off';localStorage.setItem('agro-demo-v1',JSON.stringify(d))},d)
await go('/calls/z1199')
await p.getByText(/Итог появится/).waitFor()
assert.equal(await p.locator('article').getByText('15500',{exact:true}).count(),0)
await go('/telephony?tab=1&campaign=k0')
await p.locator('tbody button.ref').first().click()
await p.getByRole('alert').filter({hasText:'Вне рабочего окна'}).waitFor()
assert(await p.getByText('Перенести',{exact:true}).isDisabled())
await p.locator('input[type=datetime-local]').fill('2031-02-01T11:00')
await click('Перенести')
assert.equal((await db()).voice.queue[0].due,'2031-02-01T11:00')
assert.deepEqual(errors,[])
console.log('Agent profiles, paged audience, August, busy, filters, pending calls and schedule conflict passed')
} catch(e){console.log(p.url(),errors,(await p.locator('body').innerText()).slice(-400));throw e}finally{await browser.close()}
