import {useIsMobile} from "@/hooks/use-mobile"
import { ChevronLeft, ChevronRight, ArrowUpRight } from "@/components/ui/icons";
import { Hangup } from "@/features/Integrations";
import { DisclosureSummary } from "@/components/ui/disclosure";
import {choices,label} from '@/features/status'
import {B,Link,Ref,Switch,useTab,useState,Panel,Empty,Info,Select} from '@/components/shared/common'
import {Grid,type Cols} from '@/components/shared/Grid'
import {Field,Avatar,Secondary} from '@/features/fields'
import {useDB,change,refreshWorkspace} from '@/stores/useDB'
import {toast} from 'sonner'
import {backendApi} from '@/services/backendApi'
import {uid,date,get,fmt,fmtIfIsoDate,duration,transcript,outcomes,type Row,type DB} from '@/entities/model'
import type {ResultRecord,SchemaField,Values,CampaignConfig} from '@/entities/voice'
import {blocked,config,version} from '@/services/engine'
import {parseValue,invalid} from '@/services/rules'
import {useParams,useSearchParams} from 'react-router-dom'
import {useEffect,useRef} from 'react'
import {useCampaign} from './Phone'
export {Telephony} from './Phone'
const contact=(d:DB,id:string)=>get(d.contacts,id)
const link=(id:string)=>'/calls/'+id
function schema(d:DB,r:ResultRecord){return version(d,get(d.calls,r.call).version)?.config||config(d,get(d.campaigns,r.campaign))}
function containsFact(text:string,value:string){
 if(!/^\d+$/.test(value.trim()))return text.includes(value)
 return text.match(/\d+/g)?.includes(value.trim())
}
function evidence(d:DB,r:ResultRecord,key:string){
 const src=r.sources[key]
 if(!src||!src.quote?.trim())return
 if(src.source.startsWith('api-')){
 const tool=d.voice.attempts[r.call]?.tools[Number(src.source.slice(4))]
 return tool?{...src,text:'Ответ API '+src.quote+' '+tool.tool_call_id}:undefined
 }
 const x=d.voice.attempts[r.call]
 if(x){
 const step=x.path[Number(src.source)]
 if(step?.answer&&containsFact(step.answer,src.quote))return {...src,text:duration(step.time+1)+' '+step.answer}
 return
 }
 const list=transcript(get(d.calls,r.call))
 const matches=list.map((m,i)=>({...m,i})).filter(m=>m.speaker==='Контакт'&&src.quote&&m.text&&containsFact(m.text,src.quote))
 const position=r.items.find(i=>key.startsWith(i.item_id))
 const index=position?schema(d,r).schema.groups.find(g=>g.id===position.group)?.fields.findIndex(f=>position.item_id+f.id===key):undefined
 const expected=position?.group==='offers'&&index!=null&&index>=0&&index<=2?String(index===2?7:5):src.source
 const match=matches.find(m=>String(m.i)===expected)
 if(match)return {...src,source:String(match.i),text:duration(+match.time)+' '+match.text}
}
function RecordDetails({r,editable=false,focus=''}:{focus?:string,r:ResultRecord,editable?:boolean}){
 const [reason,note]=useState('')
 const d=useDB(s=>s.d),c=schema(d,r),[copy,put]=useState(()=>structuredClone(r)),[error,fail]=useState('')
 useEffect(()=>{if(focus)document.getElementById('review-'+focus)?.scrollIntoView({block:'center'})},[focus])
 function fields(fs:SchemaField[],values:Values,item=''){
 return <div className="v-fields">{fs.map(f=>{
 const key=item+f.id,value=values[f.id],source=evidence(d,r,key),href=source?link(r.call)+'#source-'+source.source:''
 return <div id={editable?"review-"+key:undefined} className={focus===key?"stack rounded-md bg-muted p-2 ring-1 ring-border":"stack"} key={f.id}>{editable?<Field label={f.name+(f.unit?' '+f.unit:'')} type={f.type==='number'?'number':f.type==='datetime'?'datetime-local':'text'} options={f.type==='enum'?f.options?.split(',').map(s=>s.trim()):f.type==='boolean'?['true','false']:undefined} value={String(value??'')} on={v=>{values[f.id]=parseValue(f,v);put({...copy})}}/>:<><small>{f.name}</small>{source&&value!=null?<Link className="ref" to={href}>{fmtIfIsoDate(String(value))} {f.unit}</Link>:<b>{value==null?'Неизвестно':fmtIfIsoDate(String(value))+' '+(f.unit||'')}</b>}</>}
 {source?<Link className="ref" to={href}>{source.text}</Link>:value!=null&&<small>Источник не подтверждён</small>}</div>
 })}</div>
 }
 return <div className="stack">{fields(c.schema.fields,copy.values)}
 {c.schema.groups.map(g=><div key={g.id} className="stack"><h3>{g.name}</h3>{copy.items.filter(i=>i.group===g.id).map((i,j)=><article key={i.item_id}><small>Строка {j+1}</small>{fields(g.fields,i.values,i.item_id)}</article>)}</div>)}
 {!!r.errors.length&&<p className="err">{r.errors.join(' ')}</p>}
 {editable&&(()=>{
  const badValue=(fs:SchemaField[],values:Values)=>fs.some(f=>values[f.id]!=null&&invalid(f,values[f.id]))
  const missingReq=(fs:SchemaField[],values:Values)=>fs.filter(f=>f.required&&values[f.id]==null).map(f=>f.name)
  const missing=[...missingReq(c.schema.fields,copy.values),...copy.items.flatMap(i=>missingReq(c.schema.groups.find(g=>g.id===i.group)?.fields||[],i.values))]
  const hasMissing=missing.length>0
  return <><Field label="Бизнес-этап" options={c.funnel} value={copy.stage} on={stage=>put({...copy,stage})}/>{r.next==='manager_review'&&<Field label="Что нужно уточнить (оставить на проверке)" value={reason} on={note}/>}
  {hasMissing&&!error&&<small className="launch-readiness-note">Часть полей не заполнена ({missing.join(', ')}) — доступно частичное сохранение.</small>}
  {error&&<p className="err">{error}</p>}<B onClick={()=>{
  if(badValue(c.schema.fields,copy.values)||copy.items.some(i=>badValue(c.schema.groups.find(g=>g.id===i.group)!.fields,i.values)))return fail('Проверьте формат, типы и диапазоны заполненных полей')
  const partial=!!reason.trim()||hasMissing
  const keepReview=!!reason.trim()||(hasMissing&&r.next==='manager_review'&&copy.stage===r.stage)
  change(()=>{const audit:string[]=[]
  function compare(before:Values,after:Values,fields:SchemaField[],item=''){
  for(const f of fields)if((before[f.id]??null)!==(after[f.id]??null))audit.push((item?'Строка '+item+' ':'')+f.name+' '+String(before[f.id]??'—')+' → '+String(after[f.id]??'—'))
  }
  compare(r.values,copy.values,c.schema.fields)
  for(const i of copy.items)compare(r.items.find(a=>a.item_id===i.item_id)!.values,i.values,c.schema.groups.find(g=>g.id===i.group)!.fields,i.item_id)
  if(copy.stage!==r.stage)audit.push('Этап → '+c.funnel.find(f=>f.id===copy.stage)?.name)
  const nextStatus=keepReview?'manager_review':(r.next==='manager_review'?'complete':r.next)
  const labelAudit=reason.trim()?' Уточнить: '+reason.trim()+' ':partial?' Частично сохранено ':' Проверено '
  Object.assign(r,structuredClone(copy),{next:nextStatus,errors:keepReview?missing.map(m=>'Не заполнено: '+m):[],history:[fmt(date())+labelAudit+audit.join(', '),...r.history]})
  const call=get(d.calls,r.call);call.business=r.stage;call.next=r.next
  put(structuredClone(r));note('');fail('')
  },reason.trim()?'Оставлено на проверке':partial?'Сохранено частично':'Результат проверен')
  }}>{reason.trim()?'Сохранить для уточнения':hasMissing?'Сохранить частично':'Сохранить проверку'}</B></>
 })()}
 {r.history.map((s,i)=><small key={i}>{s}</small>)}</div>
}
function processing(d:DB,a:Row){
 const x=d.voice.attempts[a.id]
 if(a.live||x?.post==='pending'||x?.post==='processing')return 'Обрабатывается'
 if(x?.post==='error')return 'Ошибка'
 return a.next==='manager_review'?'Требуется проверка':'Обработано'
}
function Refusals({id}:{id:string}){
 const d=useDB(s=>s.d),[selected,select]=useState('')
 const rows=d.voice.refusals.filter(f=>f.campaign===id).map(f=>({...f,created:get(d.calls,f.call).created,checked:('checked' in f?String(f.checked):'')}))
 const item=rows.find(f=>f.id===selected)
 const call=item&&get(d.calls,item.call)
 const path=item&&d.voice.attempts[item.call]?.path
 const company=(cid:string)=>get(d.companies,contact(d,cid).company).name||'—'
 return <><Grid rows={rows} cols={{
 Контакт:[r=><button className="ref" onClick={()=>select(r.id)}>{contact(d,r.contact).name}</button>,r=>contact(d,r.contact).name],
 Причина:'reason',Телефон:'phone',Предприятие:[r=>company(r.contact),r=>company(r.contact)],Дата:[r=>fmt(r.created),r=>r.created],
 Проверка:[r=><button className="ref" onClick={()=>select(r.id)}>{r.checked||'Разобрать отказ'}</button>]}}/>
 {item&&<Panel side title="Разбор отказа" close={()=>select('')}>
 <Info data={{Контакт:contact(d,item.contact).name,Телефон:item.phone,Предприятие:company(item.contact),Кампания:get(d.campaigns,id).name,Дата:fmt(item.created),Причина:item.reason}}/>
 <b>{blocked(d,contact(d,item.contact),id)?item.decision==='refused_do_not_call'?'Звонки запрещены во всех кампаниях':'Звонки ограничены в этой кампании':'Проверьте ограничения на звонки'}</b>
 <article>{item.quote||'Нет подтверждённой цитаты'}</article>
 {call?.recordingUrl?<audio controls preload="none" src={call.recordingUrl}/>:<small>Оригинальная запись недоступна</small>}
 {call&&<details><DisclosureSummary>Транскрипт</DisclosureSummary>{path?path.map((step,i)=><p key={i}>{duration(step.time)} {step.question} — {step.answer}</p>):transcript(call).map(m=><p key={m.id}>{duration(+m.time)} {m.text}</p>)}</details>}
 <Link className="ref" to={link(item.call)}>Открыть разговор <ArrowUpRight className="inline-icon" size={16}/></Link>
 <small>Проверка не меняет ограничения на звонки.</small>
 <div className="row">
 {!item.checked&&<B onClick={()=>{change(db=>Object.assign(db.voice.refusals.find(f=>f.id===item.id)!,{checked:'Проверено '+fmt(date())}));if(useDB.getState().backendOnline)void backendApi.reviewRefusal(item.id,"confirmed_stop").catch(()=>{})}}>Отметить как проверенное</B>}
 {item.review!=='returned'&&<Secondary on={()=>{if(useDB.getState().backendOnline)void backendApi.reviewRefusal(item.id,"returned_to_queue").catch(()=>{});change(db=>{const refusal=db.voice.refusals.find(f=>f.id===item.id);if(refusal)Object.assign(refusal,{review:'returned',checked:'Возвращён в очередь '+fmt(date())})})}}>Вернуть в очередь обзвона</Secondary>}
 </div>
 </Panel>}</>
}
function exportJson(data:unknown){
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));a.download='results.json';a.click();URL.revokeObjectURL(a.href)
}
export function Results(){
 const d=useDB(s=>s.d),backendOnline=useDB(s=>s.backendOnline),[p]=useSearchParams(),id=p.get('campaign')??sessionStorage.campaign??d.campaigns[0]?.id,[tab,set]=useTab(),[selected,select]=useState(''),[stage,filter]=useState(''),[review,check]=useState('')
 const [filters,setFilters]=useState<Record<string,string>>({})
 const mobile=useIsMobile()
 const [layout,view]=useState<number>()
 const listMode=(layout??(mobile?0:1))===0
 const [lane,pickLane]=useState('all')
 const board=useRef<HTMLDivElement>(null)
 const [edges,setEdges]=useState({left:false,right:false})
 useEffect(()=>{
   const el=board.current
   if(!el||listMode||tab!==0)return
   function measure(){
     if(!el)return
     setEdges({left:el.scrollLeft>1,right:el.scrollWidth-el.clientWidth-el.scrollLeft>1})
   }
   const observer=new ResizeObserver(measure)
   observer.observe(el)
   el.addEventListener('scroll',measure)
   measure()
   return ()=>{observer.disconnect();el.removeEventListener('scroll',measure)}
 },[id,listMode,tab])
 function slide(direction:number){
   const el=board.current
   if(!el||el.children.length<2)return
   const step=el.children[1].getBoundingClientRect().left-el.children[0].getBoundingClientRect().left
   el.scrollBy({left:direction*step,behavior:'smooth'})
 }
 const [focus,highlight]=useState('')
 const c=config(d,get(d.campaigns,id))

 useEffect(()=>{pickLane('all');setFilters({});filter('');check('');select('')},[id])
 if(!c)return <p>Выберите кампанию, чтобы открыть её воронку и результаты.</p>
 const all=d.voice.results.filter(x=>x.campaign===id&&processing(d,get(d.calls,x.call))!=='Обрабатывается'),pending=all.filter(x=>x.next==='manager_review'),rows=tab===3?pending:tab===0?all:all.filter(x=>(!stage||x.stage===stage)&&(!review||(x.next==='manager_review')===(review==='На проверке'))&&(!filters.next||filters.next===x.next)&&(!filters.decision||filters.decision===x.decision)&&(!filters.technical||filters.technical===axes(d,get(d.calls,x.call)).technical)),r=all.find(x=>x.id===selected)
 const latest=[...new Map([...rows].sort((a,b)=>(get(d.calls,a.call).created||'').localeCompare(get(d.calls,b.call).created||'')).map(x=>[x.contact,x])).values()]
 const stages=[...c.funnel,{id:'',name:'Без этапа',color:'#a1a1aa'}]
 const lanes=stages.map(f=>({...f,key:f.id||'none',items:latest.filter(x=>x.stage===f.id||!f.id&&!c.funnel.some(a=>a.id===x.stage))}))
 function jump(key:string){
   pickLane(key||'all')
   const el=board.current
   if(!el||listMode)return
   const target=el.children[Math.max(0,lanes.findIndex(l=>l.key===key))]
   el.scrollTo({left:target?target.getBoundingClientRect().left-el.getBoundingClientRect().left+el.scrollLeft:0,top:0})
 }
 const groups=[...new Map([c,...new Set(all.map(r=>schema(d,r)))].flatMap(a=>a.schema.groups).map(g=>[g.id,g])).values()]
 const fields=[...new Map([c,...new Set(all.map(r=>schema(d,r)))].flatMap(a=>[...a.schema.fields,...a.schema.groups.flatMap(g=>g.fields)]).map(f=>[f.id,f])).values()]
 const agro=c.scenario.id==='agro'
 const columns:Cols={}
 if(agro)columns.Предприятие=[a=><button className="ref" onClick={()=>select(a.record)}>{a.company||'Без предприятия'}</button>,a=>a.company]
 const contactColumn:Cols={Контакт:[a=><button className="ref" onClick={()=>{highlight('');select(a.record)}}>{a.name}</button>,a=>a.name]}
 if(!agro||tab===3)Object.assign(columns,contactColumn)
 if(tab===3)columns.Причина=[a=><button className="ref" onClick={()=>{highlight(a.issue);select(a.record)}}>{a.reason}</button>,a=>a.reason]
 const visible=[...Object.keys(columns),'Контакт','Этап','Далее']
 if(c.schema.groups.length>1)visible.push('Таблица')
 const primary=tab===3?[]:agro?c.schema.groups.flatMap(g=>g.fields).filter(f=>!['Валюта','Качество','Актуальность'].includes(f.name)):[...c.schema.groups.flatMap(g=>g.fields),...c.schema.fields]
 for(const f of [...primary,...fields.filter(f=>!primary.some(k=>k.id===f.id))]){
 let title=f.name+(f.unit?' '+f.unit:'')
 if(['Контакт','Причина','Предприятие','Телефон','Этап','Далее','Проверка','Таблица','Соединение','Отказ'].includes(title))title+=' (ответ)'
 if(title in columns)title+=' '+(groups.find(g=>g.fields.some(k=>k.id===f.id))?.name||'Контакт')
 const base=title
 for(let ix=2;title in columns;ix++)title=base+' '+ix
 if(primary.includes(f))visible.push(title)
 columns[title]=[a=>a[f.id]!=null&&a[f.id]!==''?<button className="ref" onClick={()=>{highlight((groups.some(g=>g.fields.some(k=>k.id===f.id))?a.id:'')+f.id);select(a.record)}}>{fmtIfIsoDate(String(a[f.id]))}</button>:'—',a=>f.type==='number'&&a[f.id]?+a[f.id]:a[f.id]]}
 Object.assign(columns,contactColumn,{Этап:'stage',Далее:'next',...agro?{}:{Предприятие:'company'},Телефон:'phone',Соединение:'technical',Отказ:'decision',Проверка:'review',Таблица:'group'})
 const data=rows.flatMap(row=>(tab!==3&&row.items.length?row.items:[null]).map(item=>{
 const t=contact(d,row.contact),values={...row.values,...item?.values}
 const due=d.voice.queue.find(q=>q.previous===row.call)?.due
 const issue=tab===3?fields.find(f=>row.errors.includes(f.name)):undefined
 const issueItem=issue?row.items.find(i=>groups.find(g=>g.id===i.group)?.fields.some(f=>f.id===issue.id)&&invalid(issue,i.values[issue.id])):undefined
 return {issue:issue?(issueItem?.item_id||'')+issue.id:'',supplier:t.company||row.contact,reason:row.history.find(h=>h.includes('Уточнить:'))||row.errors.join(' ')||'Сверить данные разговора',positions:String(tab===3?row.items.length:item?1:0),id:item?.item_id||row.id,contactId:row.contact,record:row.id,name:t.name,phone:t.phone,company:get(d.companies,t.company).name||"",stage:stages.find(s=>s.id===row.stage)?.name||'—',next:label(row.next)+(due?" "+fmt(due):""),technical:label(axes(d,get(d.calls,row.call)).technical),decision:label(row.decision),group:groups.find(g=>g.id===item?.group)?.name||'',review:row.next==='manager_review'?'На проверке':'—',...Object.fromEntries(fields.map(f=>[f.id,String(values[f.id]??'')]))}
 })).sort((a,b)=>a.company.localeCompare(b.company)||a.phone.localeCompare(b.phone))
 return <div className="stack result-view"><Switch items={['Воронка','Таблица результатов','База отказов','Требуют проверки '+pending.length]} value={tab} on={set}/>
 {tab===2?<><p>Проверка отказа не снимает ограничение на звонки.</p><Refusals id={id}/></>:tab===1||tab===3?<Grid groupBy="supplier" key={id+":"+tab} hidden={Object.keys(columns).filter(k=>!visible.includes(k))} summary={slice=><div className="line"><small>Строк {slice.length}　Контактов {new Set(slice.map(a=>a.contactId)).size}　Предприятий {new Set(slice.filter(a=>a.company).map(a=>a.supplier)).size}　Позиций {slice.reduce((n,a)=>n+Number(a.positions),0)}</small>{backendOnline&&<Secondary on={()=>window.open(backendApi.exportOffersCsvUrl(id),"_blank","noopener")}>Скачать CSV (сервер)</Secondary>}</div>} onExportJson={slice=>{
 const ids=new Set(slice.map(a=>a.id))
 const records=new Set(slice.map(a=>a.record))
 exportJson({schema:c.schema,results:rows.filter(r=>records.has(r.id)).map(r=>({...r,items:tab===3?r.items:r.items.filter(i=>ids.has(i.item_id)),sources:tab===3?r.sources:Object.fromEntries(Object.entries(r.sources).filter(([k])=>!r.items.some(i=>!ids.has(i.item_id)&&k.startsWith(i.item_id))))}))})
 }} rows={data} cols={columns} filterCount={tab===1?[stage,review,...Object.values(filters)].filter(Boolean).length:0} resetFilters={()=>{filter('');check('');setFilters({})}} emptyHint={tab===3?'Все проверки завершены. Новые спорные результаты появятся здесь.':'Результатов пока нет. Проверьте запуск кампании и очередь звонков.'} tools={tab===1&&<><Select label="Этап" opts={c.funnel.map(({id,name})=>({id,name}))} v={stage} on={filter}/><Select label="Все записи" opts={['На проверке','Без проверки']} v={review} on={check}/>
 {Object.entries({technical:['Технический статус','queued','dialing','ringing','answered','busy','no_answer','rejected','failed'],next:['Следующее действие','complete','retry','callback_evening','schedule_date','manager_review'],decision:['Статус отказа','active','refused_non_target','refused_do_not_call']}).map(([key,[name,...opts]])=><Select key={key} label={name} opts={choices(opts)} v={filters[key]} on={value=>setFilters({...filters,[key]:value})}/>)}
 </>}/>:<>
 {!all.length&&<article role="status" className="w-full"><h3>Пока нет результатов</h3><p>Здесь появятся контакты после обработки звонков.</p></article>}
 <div className="line board-tools">
 <Select required label="Этап воронки" v={lane} opts={[{id:'all',name:'Все этапы '+latest.length},...lanes.map(f=>({id:f.key,name:f.name+' '+f.items.length}))]} on={jump}/>
 <Switch items={['Список','Доска']} value={listMode?0:1} on={v=>{view(v);pickLane('all');board.current?.scrollTo(0,0)}}/>
 {!listMode&&(edges.left||edges.right)&&<div className="flex gap-2">
   <B size="icon" variant="outline" aria-label="Этапы влево" disabled={!edges.left} onClick={()=>slide(-1)}><ChevronLeft/></B>
   <B size="icon" variant="outline" aria-label="Этапы вправо" disabled={!edges.right} onClick={()=>slide(1)}><ChevronRight/></B>
 </div>}
 </div>
 <div ref={board} className={listMode?"lane-list":"lanes"}>{lanes.filter(f=>!listMode||(lane==='all'&&f.items.length>0)||lane===f.key).map(f=>
 <section key={f.key} data-empty={!f.items.length} style={listMode?{borderTopColor:f.color}:undefined}>
 <h3>{!listMode&&<i aria-hidden="true" style={{backgroundColor:f.color}}/>}<span>{f.name}</span><b>{f.items.length}</b></h3>
 <div className="lane-items">
 {!f.items.length&&<small>Нет контактов</small>}
 {f.items.map(a=>{
 const t=contact(d,a.contact),q=d.voice.queue.find(q=>q.contact===t.id&&q.campaign===id)
 return <button className="lane-contact" key={a.id} onClick={()=>select(a.id)}>
 <b>{t.name}</b><small>{t.phone}</small><span>{label(a.next)}{q&&' '+fmt(q.due)}</span>
 </button>
 })}</div></section>)}</div></>}
 {r&&(()=>{const rt=contact(d,r.contact),rq=d.voice.queue.find(q=>q.contact===r.contact&&q.campaign===id),hasScheduled=!!rq||['retry','callback_evening','schedule_date'].includes(r.next);return <Panel side title={rt.name} close={()=>{highlight('');select('')}}><Link className="ref" to={link(r.call)}>Открыть разговор и источники <ArrowUpRight className="inline-icon" size={16}/></Link><Info data={{Соединение:label(axes(d,get(d.calls,r.call)).technical),Этап:schema(d,r).funnel.find(f=>f.id===r.stage)?.name||"—",Далее:label(r.next)+(rq?' '+fmt(rq.due):''),Отказ:label(r.decision)}}/>{hasScheduled&&<Secondary on={()=>{const msg=r.next==='retry'||rq?.type==='Повтор'?'Повтор отменён':'Перезвон отменён';if(backendOnline&&rt.phone){void backendApi.cancelCallback(id,rt.phone).then(()=>refreshWorkspace()).then(()=>toast.success(msg)).catch(()=>toast.error('Не удалось отменить перезвон'))}else{change(db=>{db.voice.queue=db.voice.queue.filter(q=>!(q.contact===r.contact&&q.campaign===id));const rec=db.voice.results.find(x=>x.id===r.id);if(rec)rec.next='complete'},msg)}}}>{r.next==='retry'||rq?.type==='Повтор'?'Отменить повтор':'Отменить перезвон'}</Secondary>}<RecordDetails key={r.id} focus={focus} r={r} editable/><h3>История звонков</h3>{d.calls.filter(a=>a.campaign===id&&a.contact===r.contact).map(a=><Ref k="calls" key={a.id} id={a.id} label={fmt(a.created)+' '+a.status}/>)}</Panel>})()}</div>
}
function axes(d:DB,a:Row){
 const x=d.voice.attempts[a.id],c=version(d,a.version)?.config||config(d,get(d.campaigns,a.campaign))
 const technical=x?.technical||(['no_answer','busy','rejected','failed'][outcomes.indexOf(a.status)-4]||'answered')
 if(processing(d,a)==='Обрабатывается')return {technical:x?.technical||'В процессе',business:'—',next:'',decision:''}
 return {technical,business:c?.funnel.find(f=>f.id===a.business)?.name||'—',next:a.next||'complete',decision:a.decision||'active'}
}
export function Journal(){
 const mobile=useIsMobile()
 const d=useDB(s=>s.d),id=useCampaign(),[f,put]=useState<Row>({id:''})
 const rows=d.calls.filter(a=>!id||a.campaign===id).map((a):Row=>({...a,...axes(d,a),name:contact(d,a.contact).name,phone:contact(d,a.contact).phone}))
 const options:Record<string,[string,(Row|string)[]]>={agent:['Агент',d.agents],contact:['Контакт',d.contacts],technical:['Технический статус',['queued','dialing','ringing','answered','busy','no_answer','rejected','failed']],business:['Этап',[...new Set(rows.map(r=>r.business))]],decision:['Отказ',['active','refused_non_target','refused_do_not_call']]}
 const dateCol:Cols={Дата:[a=><Link className="ref" to={link(a.id)}>{fmt(a.created)}</Link>,a=>a.created]}
 const statusCol:Cols={Соединение:[a=><span className={a.technical==='failed'?'err':''}>{label(a.technical)}</span>,a=>label(a.technical)]}
 const contactCol:Cols={Контакт:[a=><div><Link className="ref" to={link(a.id)}>{a.name}</Link><small className="fold-note">{fmt(a.created)} {duration(+a.duration)}</small>{['Ошибка','Требуется проверка'].includes(processing(d,a))&&<small className="attention">{processing(d,a)}</small>}</div>,a=>a.name]}
 return <Grid hidden={['Обработка','Телефон','Кампания','Агент','Этап','Отказ']} filterCount={Object.values(f).filter(Boolean).length} resetFilters={()=>put({id:''})} emptyHint="Звонков пока нет. Выберите другую кампанию или проверьте очередь." rows={rows.filter(a=>(!f.from||a.created>=f.from)&&(!f.to||a.created.slice(0,10)<=f.to)&&Object.keys(options).every(k=>!f[k]||f[k]===a[k]))} tools={<>{['from','to'].map((k,i)=><Field key={k} type="date" label={i?'По':'С'} value={f[k]} on={v=>put({...f,[k]:v})}/>)}{Object.entries(options).map(([k,[label,opts]])=><Select key={k} label={label} opts={['decision','technical'].includes(k)?choices(opts as string[]):opts} v={f[k]} on={v=>put({...f,[k]:v})}/>)}</>} cols={{...(mobile?{...contactCol,...statusCol,...dateCol}:{...dateCol,...contactCol,...statusCol}),Обработка:[a=>processing(d,a),a=>processing(d,a)],Телефон:'phone',Кампания:[a=><Ref k="campaigns" id={a.campaign}/>,a=>get(d.campaigns,a.campaign).name],Агент:[a=><Avatar agent={version(d,a.version)?.agent||get(d.agents,a.agent)}/>,a=>get(d.agents,a.agent).name],Длительность:[a=>duration(+a.duration),a=>+a.duration],Этап:'business',Далее:[a=>label(a.next),a=>label(a.next)],Отказ:[a=>label(a.decision),a=>label(a.decision)]}}/>
}
export function Call(){
 const d=useDB(s=>s.d),backendOnline=useDB(s=>s.backendOnline),{id=''}=useParams(),a=get(d.calls,id),x=d.voice.attempts[id],v=version(d,a.version),r=d.voice.results.find(y=>y.call===id),q=d.voice.queue.find(q=>q.previous===id||(q.contact===a.contact&&q.campaign===a.campaign)),ax=axes(d,a)
 const audio=useRef<HTMLAudioElement>(null)
 const [failed,setFailed]=useState(false)
 const recorded=!!a.recordingUrl&&!failed
 const pending=processing(d,a)==='Обрабатывается'
 const [time,seek]=useState(0),[play,start]=useState(false)
 const messages=x?x.path.flatMap((p,i)=>[p.question,p.answer].map((text,j)=>({text,speaker:j?'Контакт':'AI',time:String(p.time+j),source:String(i)})).filter(a=>a.text)):transcript(a).map((m,i)=>({...m,source:String(i)}))
 function seekAudio(t:number,play=false){
  const el=audio.current;if(!el)return
  const apply=()=>{try{el.currentTime=t}catch{};if(play)void el.play().catch(()=>{})}
  if(el.readyState>=1)apply();else el.addEventListener('loadedmetadata',apply,{once:true})
 }
 useEffect(()=>{if(!play)return;const timer=setInterval(()=>seek(t=>t+1),1000);return ()=>clearInterval(timer)},[play])
 useEffect(()=>{if(!play)return;if(time>=+a.duration){start(false);seek(0);return}const text=messages.filter(m=>+m.time===time).map(m=>m.text).join('. ');if(text&&window.speechSynthesis){const u=new SpeechSynthesisUtterance(text);u.lang='ru-RU';speechSynthesis.speak(u)}},[time,play])
 useEffect(()=>{function locate(){if(location.hash){const target=location.hash.slice(1);const message=messages.find(m=>'source-'+m.source===target&&m.speaker==='Контакт');if(message){seek(+message.time);if(recorded)seekAudio(+message.time)}document.getElementById(target)?.scrollIntoView({block:'center'})}}locate();window.addEventListener('hashchange',locate);return ()=>{window.removeEventListener('hashchange',locate);window.speechSynthesis?.cancel()}},[id])
 if(!a.id)return <Empty/>
 return <><article>{a.live&&a.voximplant_call_id&&<Hangup key={a.id} id={a.voximplant_call_id}/>}<Info data={{Контакт:<Ref k="contacts" id={a.contact}/>,Кампания:<Ref k="campaigns" id={a.campaign}/>,Агент:<Avatar agent={v?.agent||get(d.agents,a.agent)}/>,Время:fmt(a.created),Длительность:duration(+a.duration),Соединение:label(ax.technical),Этап:ax.business,Далее:label(ax.next),Отказ:label(ax.decision),Причина:pending?'—':d.voice.refusals.find(f=>f.call===id)?.reason||a.reason||'—',Перезвон:q?fmt(q.due):'—',Постобработка:processing(d,a)}}/>{q&&<div className="row"><Secondary on={()=>{const phone=contact(d,a.contact).phone,msg=q.type==='Повтор'?'Повтор отменён':'Перезвон отменён';if(backendOnline&&phone){void backendApi.cancelCallback(a.campaign,phone).then(()=>refreshWorkspace()).then(()=>toast.success(msg)).catch(()=>toast.error('Не удалось отменить перезвон'))}else{change(db=>{db.voice.queue=db.voice.queue.filter(item=>item.id!==q.id)},msg)}}}>{q.type==='Повтор'?'Отменить повтор':'Отменить перезвон'}</Secondary></div>}</article>
 <div className="two"><article><h2>Транскрипция</h2>{recorded?<audio ref={audio} controls preload="metadata" src={a.recordingUrl} onLoadedMetadata={e=>{e.currentTarget.currentTime=time}} onError={()=>setFailed(true)}/>:<p>Оригинальная запись недоступна системное озвучивание текста</p>}
 {!recorded&&!!messages.length&&<div className="row"><Secondary on={()=>{window.speechSynthesis?.cancel();start(!play)}}>{play?'Пауза':'Воспроизвести'}</Secondary><input type="range" min={0} max={+a.duration} value={time} onChange={e=>{window.speechSynthesis?.cancel();seek(+e.target.value)}}/>{duration(time)}</div>}
 {messages.map((m,i)=><button id={m.speaker==='Контакт'?'source-'+m.source:undefined} key={i} className="info text-left" onClick={()=>{window.speechSynthesis?.cancel();seek(+m.time);if(recorded)seekAudio(+m.time,true);else start(true)}}><small>{duration(+m.time)} {m.speaker}</small><p>{m.text}</p></button>)}</article>
 <article><h2>Собранные данные</h2>{pending?<p role="status">Итог появится после завершения разговора и обработки данных.</p>:r?<RecordDetails r={r}/>:<Empty/>}<h3>Вызовы API</h3>{x?.tools.map((t,i)=><pre key={i} id={'source-api-'+i}>{JSON.stringify({name:v?.tools.find(a=>a.id===t.tool)?.name,...t},null,2)}</pre>)}{!x?.tools.length&&<p>Нет вызовов</p>}</article></div></>
}
