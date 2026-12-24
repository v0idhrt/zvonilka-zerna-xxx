import {DropdownMenu} from "radix-ui"
import {AudioLines,SlidersHorizontal,Ellipsis,Archive,ClipboardList,PhoneCall} from "@/components/ui/icons"
import { DisclosureSummary } from "@/components/ui/disclosure";
import type {RepeatableGroup,ItemMapping} from '@/entities/voice'
import {ResponseExample} from '@/features/ResponseExample'
import {B,Link,Switch,useState,Input,Panel,PageActions,Empty,Info,Ref} from '@/components/shared/common'
import {FilePicker} from '@/components/shared/FilePicker'
import {KnowledgePreview} from '@/features/KnowledgePreview'
import {Grid} from '@/components/shared/Grid'
import {useParams,useNavigate,useSearchParams} from 'react-router-dom'
import {useEffect} from 'react'
import {change,useDB,save,commit,current} from '@/stores/useDB'
import {backendApi,type ElevenLabsVoiceOption} from '@/services/backendApi'
import {LiveVoiceBench} from '@/features/LiveVoiceBench'
import {Field,Fields,Avatar,Secondary,StatusBadge,portraits} from '@/features/fields'
import {date,fmt,get,uid,active,type Row} from '@/entities/model'
import {ApiTest} from '@/features/ApiTest'
import {config} from '@/services/engine'
import {toast} from 'sonner'
const AGENT_FILTER_OPTIONS=[
 {id:'low_quality_phone',name:'low_quality_phone · глухая сотовая связь (макс. телефон)'},
 {id:'phone',name:'phone · обычная телефонная линия'},
 {id:'cheap_microphone',name:'cheap_microphone · бытовой микрофон с лёгким перегрузом'},
 {id:'bright_phone',name:'bright_phone · чистая HD-гарнитура'},
 {id:'old_radio',name:'old_radio · узкая полоса lo-fi'},
 {id:'none',name:'none · студийный голос без фильтра'},
]
const AGENT_BG_OPTIONS=[
 {id:'office2',name:'office2 · живой шумный отдел закупок'},
 {id:'office1',name:'office1 · тихий офис'},
 {id:'city',name:'city · улица / дорога'},
 {id:'typing',name:'typing · клавиатура'},
 {id:'none',name:'none · без фонового шума'},
]
async function speak(text:string,r:Row){
 if(useDB.getState().backendOnline){
  let blob:Blob|undefined
  try{
   const stab=r.stability!==undefined&&String(r.stability).trim()!==''?Number(r.stability):undefined
   blob=await backendApi.previewTtsAudio({text,voice_id:r.voiceId||r.voice,speed:Number(r.speed)||1.03,stability:Number.isFinite(stab)?stab:undefined})
  }catch{blob=undefined}
  if(blob){
   const url=URL.createObjectURL(blob)
   const audio=new Audio(url)
   audio.onended=()=>URL.revokeObjectURL(url)
   void audio.play().catch(()=>{})
   return
  }
 }
 if(!window.speechSynthesis)return toast.error('Синтез речи недоступен')
 const u=new SpeechSynthesisUtterance(text);u.lang=r.lang||'ru-RU';u.rate=+r.speed||1;u.voice=speechSynthesis.getVoices().find(v=>v.name===r.voice)||null;speechSynthesis.cancel();speechSynthesis.speak(u)
}
export function Agents(){
 const d=useDB(s=>s.d),backendOnline=useDB(s=>s.backendOnline),nav=useNavigate(),{id}=useParams(),[params]=useSearchParams(),[tab,select]=useState(params.has('test')?2:0),[q,input]=useState(''),[test,ask]=useState('')
 const [r,put]=useState<Row>(()=>id&&id!=='new'?get(d.agents,id):{id:uid(),name:'',voice:'Анна',lang:'ru-RU',speed:'1',status:'Готов',intro:'Добрый день! Удобно говорить?'})
 const [elevenVoices,setElevenVoices]=useState<ElevenLabsVoiceOption[]>([])
 useEffect(()=>{
  if(!backendOnline)return
  let alive=true
  backendApi.listVoices().then(res=>{if(alive)setElevenVoices(res.voices)}).catch(()=>{})
  return()=>{alive=false}
 },[backendOnline])
 const campaigns=(a:Row)=>d.campaigns.filter(x=>x.agent===a.id&&active(x))
 const calls=(a:Row)=>d.calls.filter(x=>x.agent===a.id&&!x.live)
 const actions=(a:Row)=><div className="agent-buttons">
   <B variant="secondary" onClick={()=>nav('/agents/'+a.id+'?test')}><AudioLines/>Тестировать</B>
   <B variant="outline" onClick={()=>nav('/agents/'+a.id)}><SlidersHorizontal/>Настроить</B>
   <DropdownMenu.Root>
     <DropdownMenu.Trigger asChild><B size="icon" variant="outline" aria-label={'Ещё действия для '+a.name}><Ellipsis/></B></DropdownMenu.Trigger>
     <DropdownMenu.Portal>
       <DropdownMenu.Content className="agent-menu" align="end" sideOffset={6} collisionPadding={10}>
         <DropdownMenu.Item onSelect={()=>save('agents',{...a,id:uid(),name:a.name+' копия',created:date()})}><ClipboardList size={17}/>Дублировать</DropdownMenu.Item>
         <DropdownMenu.Item onSelect={()=>save('agents',{id:a.id,archived:'1'})}><Archive size={17}/>Архивировать</DropdownMenu.Item>
       </DropdownMenu.Content>
     </DropdownMenu.Portal>
   </DropdownMenu.Root>
 </div>
 const rows=d.agents.filter(a=>active(a)&&a.name.toLowerCase().includes(q.toLowerCase()))
 if(!id)return <><PageActions><Input placeholder="Поиск по имени" className="max-w-64" value={q} onChange={e=>input(e.target.value)}/><B asChild><Link to="new">Создать агента</Link></B></PageActions>
 <div className="cards agents">{rows.map(a=><article key={a.id}>
 <div className="agent-head"><div className="agent-name"><Avatar agent={a}/><small>{a.role||a.goal||"Роль не задана"}</small></div><StatusBadge value={a.status}/></div>

 <div className="agent-stats">{[['Кампании',campaigns(a).length],['Звонки',calls(a).length]].map(([key,value])=><div key={key}><small>{key==="Кампании"?<ClipboardList size={16}/>:<PhoneCall size={16}/>}{key}</small><b>{value||0}</b></div>)}</div>
 {actions(a)}</article>)}</div>{!rows.length&&<p>Агенты не найдены</p>}</>
 if(!r.id)return <Empty/>
 const dirty=id==='new'||JSON.stringify(r)!==JSON.stringify(get(d.agents,id))
 const answer=r.fallback||r.intro||'Здравствуйте!'
 const elevenIds=new Set(elevenVoices.map(v=>v.voice_id))
 const voiceOptions:(string|{id:string;name:string})[]=[
  ...elevenVoices.map(v=>({id:v.voice_id,name:v.name})),
  ...[...new Set(['Анна','Михаил',r.voice,...(window.speechSynthesis?.getVoices()||[]).map(v=>v.name)].filter((v):v is string=>!!v&&!elevenIds.has(v)))]
 ]
 function saveAgent(){
  const selected=elevenVoices.find(v=>v.voice_id===r.voiceId||v.voice_id===r.voice||v.name===r.voice)
  const rawCandidate=(r.voiceId||r.voice||'').trim()
  const selectedVoiceId=selected?.voice_id||(/^[a-zA-Z0-9]{20}$/.test(rawCandidate)?rawCandidate:'')
  save('agents',{...r,voiceId:selectedVoiceId,version:String(Number(r.version||0)+1)})
  nav(params.get('return')?.startsWith('/campaigns/new')?params.get('return')!:'/agents')
 }
 return <><Switch items={['Личность и поведение','Голос','Тестирование']} value={tab} on={select}/>
 <div className="line save-agent"><small role="status">{dirty?"Есть изменения":"Без изменений"}</small><B disabled={!r.name.trim()||!r.voice} onClick={saveAgent}>Сохранить агента</B></div>
 <div className="agent-editor"><div className="stack"><article className="agent-profile"><Avatar agent={r}/>
 {tab===0&&<><div className="row">{portraits.map((url,i)=><button key={i} aria-label={'Аватар '+(i+1)} aria-pressed={!r.photo&&r.portrait===String(i)} onClick={()=>put({...r,portrait:String(i),photo:''})}><img className="avatar" alt="" src={url}/></button>)}</div>
 <FilePicker variant="button" className="photo-upload" label="Загрузить фото" title="PNG, JPEG или WebP до 150 КБ" accept="image/png,image/jpeg,image/webp" onFile={f=>{if(f.size>150000||!/^image\/(png|jpeg|webp)$/.test(f.type))return toast.error('PNG, JPEG или WebP до 150 КБ');const reader=new FileReader();reader.onload=()=>put({...r,photo:String(reader.result)});reader.readAsDataURL(f)}}/></>}
 </article><article><h3>Связанные кампании {campaigns(r).length}</h3>{campaigns(r).map(c=><Ref key={c.id} k="campaigns" id={c.id}/>)}</article></div>
 <article>{tab===0&&<><h2>Профиль</h2><Fields row={r} on={put} fields={{name:'Имя',role:'Должность',description:'Описание',intro:'Представление'}}/>
 <h2>Поведение</h2><Fields row={r} on={put} fields={{tone:'Тон',limits:'Ограничения',interrupt:['Перебивания',['Разрешены','Запрещены']],fallback:'Нестандартные вопросы',transfer:'Передача человеку'}}/>
 <small>Сценарий, справочники и правила задаются отдельно в каждой кампании.</small></>}
 {tab===1&&<><h2>Голос и телефонная акустика агента</h2><p>Настройки применяются индивидуально к этому менеджеру (глобальные значения по умолчанию — в <Link className="ref" to="/telephony?tab=3">настройках сервера</Link>).</p><Field label="Голос" options={voiceOptions} value={r.voice} on={voice=>{const found=elevenVoices.find(v=>v.voice_id===voice||v.name===voice);put({...r,voice,voiceId:found?found.voice_id:(/^[a-zA-Z0-9]{20}$/.test(voice.trim())?voice.trim():'')})}}/>
 <Field label="ElevenLabs Voice ID (20 символов, если из общей библиотеки)" value={r.voiceId||(/^[a-zA-Z0-9]{20}$/.test(String(r.voice||''))?r.voice:'')} on={vid=>{const clean=vid.trim();put({...r,voiceId:clean,voice:clean||r.voice})}}/>
 <Fields row={r} on={put} fields={{gender:['Род речи агента',[{id:'female',name:'Женский (поняла / записала)'},{id:'male',name:'Мужской (понял / записал)'}]],lang:['Язык',['ru-RU','en-US']],speed:['Темп (0.7–1.2)','number'],stability:['Стабильность интонации (0.25–0.90, ниже = живее)','number'],filterPreset:['Телефонный фильтр линии',AGENT_FILTER_OPTIONS],bgSound:['Фоновый шум линии',AGENT_BG_OPTIONS],bgVolume:['Громкость шума (0.01–0.40)','number'],pause:['Пауза, мс','number']}}/>
 <Secondary on={()=>void speak(r.intro||'Здравствуйте',r)}>Прослушать голос (ElevenLabs / TTS)</Secondary></>}
 {tab===2&&<><h2>Текстовая проба</h2><p>{r.intro}</p><Field label="Реплика" value={test} on={ask}/>{test&&<p>{answer}</p>}<Secondary on={()=>void speak(answer||'Здравствуйте',r)}>Озвучить пример</Secondary>
 <h2>Голосовой тест</h2><p>Для разговора через WebRTC выберите кампанию этого агента или запустите тест ниже.</p>
 {campaigns(r).map(c=><Link className="ref" key={c.id} to={'/campaigns/'+c.id+'?test=voice'}>{c.name}</Link>)}
 {!campaigns(r).length&&<p>Сохраните агента и назначьте его кампании, чтобы запустить live WebRTC-разговор именно с этим менеджером.</p>}
 {backendOnline&&campaigns(r).length>0&&<LiveVoiceBench campaignId={campaigns(r)[0].id} agentName={r.name}/>}</>}
 </article></div>
 </>
}
function LinkedCampaigns({campaigns}: {campaigns: Row[]}) {
 const [expanded,setExpanded]=useState(false)
 if(!campaigns.length)return <small>Нет кампаний</small>
 return <div className="tool-campaigns">
   {(expanded?campaigns:campaigns.slice(0,2)).map(c=><span key={c.id} title={c.name}>{c.name}</span>)}
   {campaigns.length>2&&<button type="button" className="ref" aria-expanded={expanded}
     onClick={()=>setExpanded(!expanded)}>{expanded?'Свернуть':'Ещё '+(campaigns.length-2)}</button>}
 </div>
}

export function Resources({api=false,names=[],groups=[],campaignMode=false}:{api?:boolean,names?:string[],groups?:RepeatableGroup[],campaignMode?:boolean}){
 const d=useDB(s=>s.d),[p,set]=useSearchParams(),k=api?'tools':'knowledge',rows=d.voice[k],id=p.get('resource'),[tab,select]=useState(0),[query,search]=useState('')
 const [r,put]=useState<Row>({id:''})
 function closeResource(){p.delete('resource');set(p)}function open(a:Row,initialTab=0){mark({});changeGroup('');setPosition('1');pick('');choose('');setParam('');setSource('');put(a);select(initialTab);search('');p.set('resource',a.id);set(p)}
 const row=r.id===id?r:get(rows,id||'')
 const fields:Record<string,string|[string,string|string[]]>[]= [
 {name:'Название',description:'Назначение',mode:['Доступ',['Чтение','Запись']],condition:'Условия вызова'},
 {method:['HTTP-метод',['GET','POST','PUT','PATCH','DELETE']],url:'URL',query:'Query',headers:'Имена заголовков без значений',body:['Тело (демо)','textarea']},
 {auth:['Авторизация',['Нет','Bearer (макет)','API Key (макет)']]},
 {parameters:['Параметры и типы без авторизации','textarea']},
 {schema:'Схема ответа',response:['Ответ JSON','textarea'],mapping:'Сопоставление Поле=ключ JSON'},
 {timeout:['Таймаут, мс','number'],ms:['Задержка, мс','number'],code:'HTTP-статус',error:'При ошибке'}
 ]
 const advanced=['query','headers','body','parameters','schema','response','mapping']
 const [group,changeGroup]=useState(''),[position,setPosition]=useState('1')
 const selectedGroup=groups.find(g=>g.id===group)
 const links:ItemMapping[]=JSON.parse(row.itemMapping||'[]')
 const [target,pick]=useState(''),[path,choose]=useState('')
 function paths(value:unknown,prefix=''):string[]{
 if(!value||typeof value!=='object')return prefix?[prefix]:[]
 return Object.entries(value).flatMap(([k,v])=>paths(v,prefix?prefix+'.'+k:k))
 }
 let keys:string[]=[]
 try{keys=paths(JSON.parse(row?.response||'{}'))}catch{}
 const missing=(row.mapping||'').split(/[;\n]/).filter(Boolean).map(l=>l.split('=')[0].trim()).filter(n=>!names.includes(n))
 const archive:Row[]=JSON.parse(row.versions||'[]')
 const linked=(rid:string)=>d.campaigns.filter(c=>[config(d,c),d.voice.drafts[c.id]].some(cfg=>cfg&&(cfg[k].includes(rid))))
 const connections=linked(row.id)
 const malformed=(value:string)=>{try{JSON.parse(value);return false}catch{return true}}
 const badFormat=api?malformed(row.response||'{}'):row.type==='JSON'&&malformed(row.content||'')
 const [param,setParam]=useState(''),[source,setSource]=useState('')
 const [kbView,setKbView]=useState(0)
 const [revision,revise]=useState(0)
 const [lastTest,mark]=useState<Record<string,string>>({})
 function updateSettings(value:Row){revise(n=>n+1);put(value);mark({...lastTest,[row.id]:''})}
 const kbMatches=query?(row.content||'').split('\n').filter(l=>l.toLowerCase().includes(query.toLowerCase())):[]
 const kbLineCount=(row.content||'').trim()?(row.content||'').trim().split('\n').length:0

 return <><Grid rows={rows} hidden={api?["Описание","Обновлено"]:[]} actions={<B onClick={()=>{setKbView(1);open({id:uid(),name:'',method:'GET',mode:'Чтение',timeout:'3000',response:'{}',type:'Markdown'})}}>{api?'Создать инструмент':'Добавить источник'}</B>} cols={{Название:[a=>{const test=lastTest[a.id]||a.lastTest||'';return <div className="resource-name">
 <button className="ref" onClick={()=>{setKbView(a.content?.trim()?0:1);open(a)}}>{a.name}</button>
 {api&&<button type="button" className="ref tool-check" data-result={!test?'none':test.startsWith('Демо')?'success':'error'} title={test||'Нет теста'} onClick={()=>open(a,3)}>
 {test||'Проверить →'}</button>}
 </div>},a=>a.name],Тип:[a=>api?a.mode||'Чтение':a.type,a=>api?a.mode||'Чтение':a.type],Кампании:[a=><LinkedCampaigns campaigns={linked(a.id)}/>,a=>linked(a.id).length],Версия:[a=>a.version||'1',a=>+(a.version||1)],Описание:'description',Обновлено:[a=>fmt(a.updated),a=>a.updated]}}/>
 {id&&row.id&&<Panel side wide={!api} title={api?'API симуляция':(row.name||'Новый источник знаний')} close={()=>closeResource()}>
 {api?<><p>Только демонстрационные значения. Не вводите секреты.</p><Switch items={['Основное','Запрос','Ответ и сопоставление','Тестирование']} value={tab} on={select}/>
 {tab===1&&names.length>0&&<article><h3>Передать данные контакта</h3>
 <Field label="Параметр запроса" value={param} on={setParam}/><Field label="Взять значение из" options={names} value={source} on={setSource}/>
 <Secondary disabled={!/^[a-zA-Z_][a-zA-Z0-9_]*$/.test(param)||!names.includes(source)} on={()=>{
 const pairs=JSON.parse(row.bindings||'{}')
 updateSettings({...row,bindings:JSON.stringify({...pairs,[param]:source})})
 }}>Добавить параметр</Secondary></article>}
 {tab===1&&Object.entries(JSON.parse(row.bindings||'{}') as Record<string,string>).map(([key,name])=><div key={key} className="line"><span>{key} ← {name}{campaignMode&&!names.includes(name)?' поле отсутствует':''}</span><Secondary on={()=>{const pairs=JSON.parse(row.bindings);delete pairs[key];updateSettings({...row,bindings:JSON.stringify(pairs)})}}>Убрать</Secondary></div>)}
 {tab===2&&<ResponseExample raw={row.response} on={response=>updateSettings({...row,response})}/>}
 {tab===2&&api&&campaignMode&&missing.length>0&&<p className="err">Нет полей в текущей схеме {missing.join(', ')}. Исправьте сопоставление ниже.</p>}
 {tab===2&&campaignMode&&<article><h3>Заполнить поле из ответа</h3>
 <Field label="Ключ из ответа" options={keys} value={path} on={choose}/>
 <Field label="Куда записать" options={[{id:'contact',name:'Общие данные контакта'},...groups]} value={group||'contact'} on={id=>{changeGroup(id==='contact'?'':id);pick('')}}/>
 {selectedGroup?<><Field label="Номер позиции" type="number" value={position} on={setPosition}/><Field label="Поле позиции" options={selectedGroup.fields} value={target} on={pick}/>
 <small>Нумерация с 1 внутри выбранной таблицы. Если строки нет, результат уйдёт на проверку.</small>
 <Secondary disabled={!keys.includes(path)||!selectedGroup.fields.some(f=>f.id===target)||!Number.isInteger(+position)||+position<1} on={()=>{
 const next=links.filter(l=>l.group!==group||l.field!==target||l.position!==+position)
 updateSettings({...row,itemMapping:JSON.stringify([...next,{group,field:target,position:+position,path}])})
 }}>Связать поля</Secondary></>:<><Field label="Поле контакта" options={names} value={target} on={pick}/>
 <Secondary disabled={!keys.includes(path)||!names.includes(target)} on={()=>updateSettings({...row,mapping:[...(row.mapping||'').split(/[;\n]/).filter(l=>l.trim()&&l.split('=')[0].trim()!==target),target+'='+path].join(';')})}>Связать поля</Secondary></>}</article>}
 {tab===2&&links.map((l,i)=>{
 const g=groups.find(g=>g.id===l.group),field=g?.fields.find(f=>f.id===l.field)
 return <div key={i} className="line"><span>{g?.name||'Таблица'} № {l.position} {field?.name||(campaignMode?'Проверьте поле':'Поле кампании')} ← {l.path}</span>
 <Secondary on={()=>updateSettings({...row,itemMapping:JSON.stringify(links.filter((_,j)=>i!==j))})}>Убрать связь</Secondary></div>
 })}
 {tab===2&&row.mapping&&<article><h3>Предпросмотр результата</h3>
 {row.mapping.split(/[;\n]/).filter(Boolean).map((line,i)=>{
 const [name,path]=line.split('=').map(v=>v.trim())
 const value=!badFormat&&path?path.split('.').reduce((a,k)=>a?.[k],JSON.parse(row.response||'{}')):undefined
 return <div key={i} className="line"><span>{name} ← {path} {value===undefined?'Ключ не найден':String(value??'Неизвестно')}</span>
 <Secondary on={()=>updateSettings({...row,mapping:row.mapping.split(/[;\n]/).filter(Boolean).filter((_,j)=>i!==j).join(';')})}>Убрать связь</Secondary></div>
 })}</article>}
 {[ [0],[1,2,3],[4],[5] ][tab].map(i=><div key={i} className="stack">
 <Fields row={row} on={updateSettings} fields={Object.fromEntries(Object.entries(fields[i]).filter(([k])=>!advanced.includes(k)))}/>
 {Object.keys(fields[i]).some(k=>advanced.includes(k))&&<details><DisclosureSummary>{i===3?'Дополнительные параметры':'Расширенные настройки'}</DisclosureSummary>
 <Fields row={row} on={updateSettings} fields={Object.fromEntries(Object.entries(fields[i]).filter(([k])=>advanced.includes(k)))}/>
 </details>}</div>)}
 <div hidden={tab!==3}><ApiTest key={row.id+revision} row={row} report={message=>{mark(prev=>({...prev,[row.id]:message}));if(rows.some(a=>a.id===row.id)){change(db=>{const found=db.voice[k].find(a=>a.id===row.id);if(found){found.lastTest=message;found.updated=date()}})}}}/></div></>:<>
 <div className="kb-meta-grid">
  <Field label="Название" value={row.name||''} on={v=>put({...row,name:v})}/>
  <Field label="Тип" value={row.type||'Markdown'} options={['Markdown','CSV','JSON','FAQ','Текст','Каталог','Прайс-лист','Таблица','Справочник','Инструкции','Условия сотрудничества']} on={v=>put({...row,type:v})}/>
 </div>
 <Field label="Описание" value={row.description||''} on={v=>put({...row,description:v})}/>
 <div className="kb-content-section">
  <div className="kb-content-bar">
   <div><b>Содержимое</b><small>{kbLineCount?`${kbLineCount} строк · ${row.type||'Текст'}`:'Пустой документ'}</small></div>
   <Switch items={['Просмотр','Редактор']} value={kbView} on={setKbView}/>
  </div>
  {kbView===0?<KnowledgePreview content={row.content||''} type={row.type||'Markdown'}/>:
  <textarea className="kb-textarea" rows={16} spellCheck={false} value={row.content||''} onChange={e=>put({...row,content:e.target.value})} placeholder="Вставьте Markdown, CSV или текст документа..."/>}
 </div>
 <FilePicker variant="dropzone" label="Загрузить файл в базу знаний" hint="CSV, Markdown, TXT или JSON · до 2 МБ (можно перетащить)" accept=".csv,.md,.txt,.json" onFile={async f=>{if(f.size>2000000)return toast.error('До 2 МБ');const next={...row,type:({csv:'CSV',md:'Markdown',json:'JSON'} as Record<string,string>)[f.name.split('.').pop()!.toLowerCase()]||'Текст',content:await f.text()};put(next);if(useDB.getState().backendOnline&&linked(row.id).length){const old=get(rows,row.id);const{versions,...prev}=old;const updated={...next,...api?{lastTest:lastTest[row.id]??row.lastTest??''}:{},updated:date(),version:String(+old.version+1||1),versions:JSON.stringify(old.id?[prev,...archive]:[])};const db={...current(),voice:{...current().voice,[k]:[updated,...rows.filter(a=>a.id!==row.id)]}};if(commit(db,'Сохранено'))put(updated)}}}/>
 <div className="kb-search-box">
  <Field label="Тест поиска по документу" value={query} on={search}/>
  {query&&<div className="kb-search-results">
   <small>Найдено совпадений: {kbMatches.length}</small>
   {kbMatches.length?<pre className="kb-code">{kbMatches.join('\n')}</pre>:<p>Ничего не найдено</p>}
  </div>}
 </div>
 </>}
 {badFormat&&<p role="alert" className="err">Неверный формат JSON. Проверьте кавычки и скобки.</p>}
 {!!connections.length&&<div className="kb-links-box"><small>Используется в кампаниях (активные версии сохранят прежние данные до следующего запуска):</small><div className="row">{connections.map(c=><Ref key={c.id} k="campaigns" id={c.id}/>)}</div></div>}
 {!!archive.length&&<div className="row">{archive.map(a=><Secondary key={a.version} on={()=>put({...a,versions:row.versions,version:row.version})}>Загрузить v{a.version}</Secondary>)}</div>}
 <div className="kb-panel-footer">{get(rows,row.id).id?<Secondary on={()=>{if(confirm('Удалить из каталога? Снимки запущенных кампаний сохранятся.')){change(db=>db.voice[k]=rows.filter(a=>a.id!==row.id));closeResource()}}}>Удалить</Secondary>:<span/>}<B disabled={badFormat||!row.name.trim()} onClick={()=>{
 if(api&&(!/^https?:\/\/[^@\s]+$/i.test(row.url||'')||+row.timeout>3000||+row.timeout<=0||/[:=]/.test(row.headers||'')||/bearer\s+\S+|password|token=|api[_-]?key[":=]/i.test([row.url,row.query,row.body,row.response,row.parameters].join(' '))))return toast.error('Проверьте URL, заголовки, секреты и таймаут до 3000 мс')
 const old=get(rows,row.id);const {versions,...prev}=old
 const updated={...row,...api?{lastTest:lastTest[row.id]??row.lastTest??''}:{},updated:date(),version:String(+old.version+1||1),versions:JSON.stringify(old.id?[prev,...archive]:[])}
 if(change(d=>{d.voice[k]=[updated,...rows.filter(a=>a.id!==row.id)]},'Сохранено'))closeResource()
 }}>Сохранить</B></div></Panel>}</>
}
