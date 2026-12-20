import {date,fmt,uid,get,outcomes,type DB,type Row,transcript} from '@/entities/model'
import type {CampaignConfig,QueueItem,ScenarioExecution,ResultRecord} from '@/entities/voice'
import {snapshot} from '@/entities/templates'
import {step,decide,execution,invalid,mockApi,bindInputs,callbackTime,applyResponse} from './rules'
const clocks=new Map<string,Intl.DateTimeFormat>()
export function zoned(zone:string,minutes=0){
 if(!clocks.has(zone))clocks.set(zone,new Intl.DateTimeFormat('sv-SE',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit'}))
 return clocks.get(zone)!.format(Date.now()+minutes*60000).replace(' ','T')
}
export const version=(d:DB,id:string)=>d.voice.versions.find(v=>v.id===id)
export const config=(d:DB,r:Row)=>version(d,r.activeVersion)?.config||d.voice.drafts[r.id]
export function normalize(phone:string){
 let s=phone.replace(/[ ()+.-]/g,'')
 if(s.length===10)s='7'+s
 if(/^8\d{10}$/.test(s))s='7'+s.slice(1)
 return /^[1-9]\d{9,14}$/.test(s)?'+'+s:''
}
export function blocked(d:DB,t:Row,campaign=''){
 const phone=normalize(t.phone||'')
 return !phone||d.telephony.some(p=>p.stop?.split(/[,;\s]+/).some(x=>normalize(x)===phone))||d.voice.refusals.some(f=>!f.review&&f.phone===phone&&(f.decision==='refused_do_not_call'||f.campaign===campaign))
}
export function available(d:DB,t:Row,id=''){
 return t.consent==='Да'&&t.status==='Доступен'&&!t.archived&&(!t.company||!get(d.companies,t.company).archived)&&!blocked(d,t,id)
}
export function eligible(d:DB,c:CampaignConfig){
 const seen=new Set<string>()
 return d.contacts.filter(t=>{const p=normalize(t.phone);if(!c.contacts.includes(t.id)||seen.has(p)||!available(d,t,c.id))return false;seen.add(p);return true})
}
export function publish(d:DB,c:CampaignConfig){
 const v=d.voice,s=snapshot(d,c),row=get(d.campaigns,c.id)
 v.versions.unshift(s);delete v.drafts[c.id]
 Object.assign(row,{activeVersion:s.id,name:c.name,goal:c.goal,agent:c.agent,status:c.schedule>zoned(c.zone)?'Запланирована':'Активна',launched:c.schedule||zoned(c.zone),updated:date()})
 v.queue=v.queue.filter(q=>q.campaign!==c.id||c.contacts.includes(q.contact))
 for(const t of eligible(d,c)){
 if(v.queue.some(q=>q.campaign===c.id&&q.contact===t.id)||d.calls.some(x=>x.campaign===c.id&&x.contact===t.id))continue
 v.queue.push({id:uid(),campaign:c.id,contact:t.id,attempt:1,type:'Первичный',reason:'Запуск',due:c.schedule||zoned(c.zone)})
 }
}
export function waitReason(d:DB,q:QueueItem){
 const r=get(d.campaigns,q.campaign),c=config(d,r),t=get(d.contacts,q.contact)
 const profile=version(d,r.activeVersion)?.phone
 const mobile=c?.profile==='asterisk_mobile'
 if(!profile||(!mobile&&profile.status!=='Подключён'))return 'Нет подключения ОАТС'
 if(!mobile&&(![profile.name,...(profile.numbers||'').split(',').map(s=>s.trim())].includes(c.number||profile.name)||!(c.number||profile.name)))return 'Исходящий номер недоступен'
 if(!available(d,t,q.campaign))return 'Нет разрешения'
 if(!['Активна','Ожидает перезвонов'].includes(r.status))return r.status
 if(q.type==='Перезвон'&&(q.due.slice(11,16)<c.start||q.due.slice(11,16)>c.end))return 'Согласуйте время в рабочем окне'
 if(q.due>zoned(c.zone))return 'Назначено'
 const hour=zoned(c.zone).slice(11,16)
 if(hour<c.start||hour>c.end)return 'Вне рабочего окна '+c.start+'–'+c.end+' '+c.zone
 const live=d.calls.filter(x=>x.live)
 if(live.some(x=>get(d.contacts,x.contact).phone===t.phone))return 'Контакт занят'
 if(live.filter(x=>x.campaign===r.id).length>=c.parallel)return 'Лимит кампании'
 if(live.filter(x=>config(d,get(d.campaigns,x.campaign))?.profile===c.profile).length>=+profile.lines)return 'Все линии заняты'
 return ''
}
export function dial(d:DB,q:QueueItem){
 if(waitReason(d,q))return
 const r=get(d.campaigns,q.campaign),t=get(d.contacts,q.contact),id=uid()
 d.voice.queue=d.voice.queue.filter(x=>x.id!==q.id)
 d.voice.attempts[id]={...execution(),technical:'dialing',post:'pending',attempt:q.attempt,type:q.type,version:r.activeVersion}
 d.calls.unshift({id,name:t.name,campaign:r.id,company:t.company||'',contact:t.id,agent:r.agent,version:r.activeVersion,created:date(),stage:'0',duration:'0',live:'1',status:'Соединение',previous:q.previous||''})
}
function notify(d:DB,name:string,url:string){
 if(d.settings[5]?.name==='Да')d.notifications.unshift({id:uid(),created:date(),name,url,status:'Новое'})
}
export function finish(d:DB,r:Row){
 const v=d.voice,x=v.attempts[r.id],s=version(d,x.version)!,c=s.config,t=get(d.contacts,r.contact)
 if(x.post==='done')return
 if(x.technical==='dialing'||x.technical==='ringing')x.technical='rejected'
 const result=decide(c,x,x.technical),errors:string[]=[]
 if(result.tool){const tool=s.tools.find(t=>t.id===result.tool);if(tool&&!x.tools.some(t=>t.key===r.id)){const call=mockApi(bindInputs(tool,c,x),r.id);applyResponse(tool,call,c,x,x.tools.length);x.tools.push(call)}}
 for(const f of c.schema.fields)if(invalid(f,x.values[f.id]))errors.push(f.name)
 for(const i of x.items)for(const f of c.schema.groups.find(g=>g.id===i.group)?.fields||[])if(invalid(f,i.values[f.id]))errors.push(f.name)
 if(x.tools.some(t=>t.status>=400))errors.push('Ошибка API')
 if(r.manager)result.next='manager_review'
 if(result.next==='retry'&&x.attempt>=c.attempts)result.next='complete'
 let due=zoned(c.zone,c.interval)
 if(result.next==='callback_evening'){
 due=(zoned(c.zone).slice(11,16)<'18:00'?zoned(c.zone):zoned(c.zone,1440)).slice(0,10)+'T18:00:00'
 }
 if(result.next==='schedule_date'){
 const requested=callbackTime(x.intent,zoned(c.zone))
 if(requested.issue)errors.push(requested.issue)
 else if(requested.due)due=requested.due
 }
 if(errors.length&&x.technical==='answered')result.next='manager_review'
 if(result.decision!=='active')result.next='complete'
 if(result.next==='retry'||result.next==='schedule_date'||result.next==='callback_evening'){
 const type=result.next==='retry'?'Повтор':'Перезвон'
 if(!v.queue.some(q=>q.previous===r.id))v.queue.push({id:uid(),campaign:r.campaign,contact:t.id,attempt:x.attempt+1,type,due,previous:r.id,reason:x.intent||x.technical})
 notify(d,type+' '+t.name+' '+fmt(due),'/campaigns/'+r.campaign+'?tab=2')
 }
 if(x.technical==='answered'&&(result.decision!=='active'||/не интересно|отказываюсь|не устраивает/i.test(x.intent)||x.path.some(p=>c.scenario.nodes.find(n=>n.id===p.node)?.type==='Отказ'))){
 if(!v.refusals.some(f=>f.call===r.id))v.refusals.unshift({id:uid(),campaign:r.campaign,contact:t.id,call:r.id,phone:normalize(t.phone),decision:result.decision,reason:result.decision==='active'?'Уточнить отказ':result.decision==='refused_non_target'?'Нецелевой':'Запрет звонков',quote:x.intent})
 v.queue=v.queue.filter(q=>!blocked(d,get(d.contacts,q.contact),q.campaign))
 }
 if(result.next==='manager_review')notify(d,(errors.join(', ')||'Проверка')+' '+t.name,'/calls/'+r.id)
 if(x.technical==='answered'&&!v.results.some(y=>y.call===r.id))v.results.unshift({id:uid(),campaign:r.campaign,contact:t.id,call:r.id,...result,...structuredClone({values:x.values,items:x.items,sources:x.sources}),history:[],errors})
 x.post=errors.includes('Ошибка API')?'error':'done'
 Object.assign(r,{next:result.next,decision:result.decision,business:result.stage},{live:'',attention:'',updated:date(),cost:String(Math.ceil(+r.duration/12)),status:x.technical==='busy'?outcomes[5]:x.technical!=='answered'?outcomes[4]:result.decision!=='active'?outcomes[3]:result.next==='schedule_date'?outcomes[2]:result.next==='manager_review'?outcomes[8]:outcomes[0]})
}
function advance(d:DB,r:Row){
 const x=d.voice.attempts[r.id],time=Number(r.duration)+1
 r.duration=String(time)
 if(!x){if(time>=115){r.live='';r.status=outcomes[0];r.stage='6'}else r.stage=String(Math.min(6,Math.floor(time/18)+1));return}
 if(x.post==='processing'){finish(d,r);return}
 const s=version(d,x.version)!,c=s.config,t=get(d.contacts,r.contact)
 const simulation=x.type==='Перезвон'?'Да':t.simulation||''
 const ringingTime=x.attempt===1&&['тишина','автоответчик'].includes(simulation)?c.silenceSeconds??8:4
 if(time<ringingTime){x.technical='ringing';return}
 if(x.attempt===1&&['busy','no_answer','тишина','автоответчик'].includes(simulation)){x.technical=simulation==='busy'?'busy':'no_answer';finish(d,r);return}
 x.technical='answered'
 if(r.manager)return
 r.status='Разговор'
 if((time-4)%5)return
 const last=x.path.at(-1),node=c.scenario.nodes.find(n=>last?n.id===c.scenario.edges.find(e=>e.id===last.edge)?.target:n.type==='Начало')
 if(!node||x.path.length>=50){x.post='processing';return}
 const answer=node.type==='Условие'||node.type==='Диалог'?simulation||'Да':node.type==='Сбор данных'||node.field?t.answers||'':node.type==='Перезвон'?t.callback||'':''
 const next=step(c,x,node,answer,time,s.tools,s.knowledge,r.id)
 r.stage=String(x.path.length)
 if(node.type==='Передача человеку'){r.attention='Запрошен менеджер';notify(d,r.attention,'/live?id='+r.id)}
 if(!next)x.post='processing'
}
export function tick(d:DB){
 const db={...d,voice:{...d.voice},calls:d.calls.map(r=>r.live?{...r}:r),campaigns:d.campaigns.map(r=>({...r} as Row))}
 for(const r of db.calls.filter(r=>r.live&&config(db,get(db.campaigns,r.campaign))?.profile!=='asterisk_mobile'))advance(db,r)
 for(const r of db.campaigns){
 const c=config(db,r);if(!c||!r.activeVersion||c.profile==='asterisk_mobile')continue
 if(r.status==='Запланирована'&&c.schedule&&c.schedule<=zoned(c.zone))r.status='Активна'
 if(!['Активна','Ожидает перезвонов'].includes(r.status))continue
 if(c.stop&&c.stop<=date()){r.status='Остановлена';continue}
 const now=zoned(c.zone);const pending=db.voice.queue.filter(q=>q.campaign===r.id&&available(db,get(db.contacts,q.contact),r.id))
 const live=db.calls.some(x=>x.live&&x.campaign===r.id)
 if(!pending.length&&!live){r.status='Завершена';continue}
 r.status=!live&&pending.every(q=>q.due>now)?'Ожидает перезвонов':'Активна'
 const q=pending.find(q=>q.due<=now&&!waitReason(db,q)&&!db.calls.some(x=>x.live&&x.contact===q.contact))
 if(q)dial(db,q)
 }
 return db
}
