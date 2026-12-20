import {Upload} from "@/components/ui/icons"
import {B,Panel,Link,Ref,Info,Empty,useState,Input} from '@/components/shared/common'
import {Grid} from '@/components/shared/Grid'
import {Field,Fields,Secondary,Check} from './fields'
import {date,uid,get,fmt,type Row,active} from '@/entities/model'
import {change,useDB,current,commit} from '@/stores/useDB'
import {available,blocked,normalize,config} from '@/services/engine'
import {update} from '@/services/data'
import {useParams,useSearchParams,useNavigate} from 'react-router-dom'
import Papa from 'papaparse'
import {toast} from 'sonner'
import {backendApi} from '@/services/backendApi'
export function ImportContacts({list,on}:{list?:string,on?:(ids:string[])=>void}){
 const d=useDB(s=>s.d),[data,set]=useState<string[][]>([]),[map,match]=useState<number[]>([])
 const [loading,load]=useState(false),[problem,report]=useState('')
 const [issues,toggleIssues]=useState(false)
 const labels=['Телефон','Имя','Компания','Согласие','Сегмент']
 const seen=new Set<string>()
 const companies=new Map<string,Set<string>>()
 for(const cells of data.slice(1)){
 const phone=normalize(cells[map[0]]||''),company=cells[map[2]]?.trim().toLowerCase()
 if(phone&&company){const names=companies.get(phone)||new Set<string>();names.add(company);companies.set(phone,names)}
 }
 const rows=data.slice(1).map((cells,i)=>{
 const [raw,name,company,consent,segment]=map.map(i=>cells[i]||'')
 const phone=normalize(raw),old=d.contacts.find(t=>normalize(t.phone)===phone)
 const repeat=seen.has(phone);seen.add(phone)
 const allowed=/^(да|yes|1|true)$/i.test(consent)
 const names=companies.get(phone),existing=old&&get(d.companies,old.company).name?.trim().toLowerCase()
 const conflict=names&&(names.size>1||!!old&&(!existing||!names.has(existing)))
 const status=!phone?'Ошибка':conflict?'Конфликт компаний':repeat?'Повтор':old?!available(d,old)?'Исключён':'Повтор':!allowed||blocked(d,{id:'',phone})?'Исключён':'Новый'
 const extra=Object.fromEntries(data[0].flatMap((key,j)=>map.includes(j)?[]:[[key,cells[j]||'']]))
 return {id:String(i),name:name||phone,company,phone:phone||raw,consent:allowed?'Да':'Нет',segment,status,old,repeat,extra}
 })
 function accept(){
 let db=current();const ids:string[]=[],synced:{phone:string;supplier_name:string;contact_name:string}[]=[]
 for(const r of rows){
 if(r.repeat||r.status==='Ошибка'||r.status==='Конфликт компаний')continue
 synced.push({phone:normalize(r.phone)||r.phone,supplier_name:r.company||(r.old?get(d.companies,r.old.company).name:'')||'',contact_name:r.name&&r.name!==r.phone?r.name:''})
 if(r.old){ids.push(r.old.id);continue}
 const id=uid(),company=r.company?uid():''
 if(company)db=update(db,'companies',{id:company,name:r.company,status:'Активно'})
 db=update(db,'contacts',{id,name:r.name,company,phone:r.phone,consent:r.consent,segment:r.segment,status:'Доступен',extra:JSON.stringify(Object.fromEntries(Object.entries(r.extra).filter(([k])=>!['Ответ','Данные','Перезвон'].includes(k)))),simulation:r.extra['Ответ']||'',answers:r.extra['Данные']||'',callback:r.extra['Перезвон']||''})
 ids.push(id)
 }
 const target=db.voice.lists.find(l=>l.id===list)
 if(target){target.contacts=[...new Set([...target.contacts,...ids])];target.updated=date()}
 else db.voice.lists.unshift({id:uid(),name:'Импорт '+fmt(date()),contacts:ids,updated:date()})
 if(commit(db,'Импорт завершён')){
 if(useDB.getState().backendOnline&&synced.length){
 const cell=(v:string)=>'"'+v.replace(/"/g,'""')+'"'
 const csv=['phone;supplier_name;contact_name',...synced.map(c=>[c.phone,c.supplier_name,c.contact_name].map(cell).join(';'))].join('\n')
 void backendApi.importContactsCsv(csv).catch(()=>{})
 }
 set([]);on?.(ids)}
 }
 return <><label className="upload contact-import" title="Импорт CSV / Excel"><Upload size={16}/><span>Импорт CSV / Excel</span><input aria-label="Импорт CSV / Excel" className="sr-only" disabled={loading} type="file"  accept=".csv,.xlsx" onChange={async e=>{
 const f=e.target.files?.[0];e.target.value='';if(!f)return
 load(true);report('')
 try{const source=/xlsx$/i.test(f.name)?await (await import('read-excel-file')).default(f):Papa.parse<string[]>(await f.text(),{skipEmptyLines:'greedy'}).data
 const a=source.map(row=>row.map(x=>String(x??'').trim()))
 if(a.length<2)throw Error()
 toggleIssues(false);match([/телефон|phone/i,/контакт|имя|^name/i,/предприят|назван|company|компан/i,/соглас|consent/i,/segment|сегмент/i].map(re=>a[0].findIndex(x=>re.test(x))));set(a)
 }catch{report('Не удалось прочитать контакты. Проверьте заголовки и добавьте хотя бы одну строку данных, затем выберите файл снова.')}finally{load(false)}}}/></label>
 {loading&&<p role="status">Читаем файл и проверяем номера…</p>}{problem&&<p className="err" role="alert">{problem}</p>}
 {!!data.length&&<Panel side title="Сопоставление колонок" close={()=>set([])}><div className="v-fields">{labels.map((l,i)=><Field key={l} label={l} value={map[i]} options={data[0].map((name,j)=>({id:String(j),name}))} on={s=>match(map.map((v,j)=>j===i?s===''?-1:+s:v))}/>)}</div>
 <p>{['Новый','Повтор','Ошибка','Исключён','Конфликт компаний'].map(s=>s+' '+rows.filter(r=>r.status===s).length).join(' / ')}</p>
 <p>Дубликаты определяются по номеру. Проверьте компанию перед импортом. Исключённым контактам звонки недоступны.</p>
 {rows.some(r=>r.status==='Конфликт компаний')&&<p className="err">Один номер связан с разными компаниями. Эти строки пропущены. Уточните данные и загрузите их снова.</p>}
 <Secondary disabled={!rows.some(r=>r.status!=='Новый')} on={()=>{
 const csv=Papa.unparse([[...data[0],'Проверка'],...rows.filter(r=>r.status!=='Новый').map(r=>[...data[Number(r.id)+1],r.status])],{delimiter:';',escapeFormulae:true})
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['\ufeff',csv],{type:'text/csv;charset=utf-8'}));a.download='import-review.csv';a.click();URL.revokeObjectURL(a.href)
 }}>Скачать проблемные строки</Secondary>
 <Check label="Только строки для проверки" checked={issues} on={toggleIssues}/>
 <Grid rows={rows.filter(r=>!issues||r.status!=='Новый').map(r=>({name:r.name,id:r.id,company:r.company,phone:r.phone,status:r.status,detail:!normalize(r.phone)?'Неверный номер':r.repeat?'Дубликат в файле':r.status==='Исключён'?'Нет разрешения на звонок':r.old?'Уже в базе':'—'}))} cols={{Имя:'name',Телефон:'phone',Компания:'company',Проверка:'status',Причина:'detail'}}/>
 <B disabled={!rows.some(r=>r.status!=='Ошибка'&&r.status!=='Конфликт компаний')} onClick={accept}>Подтвердить импорт</B></Panel>}</>
}
export function Contacts(){
 const d=useDB(s=>s.d),{listId}=useParams(),[params,set]=useSearchParams(),nav=useNavigate(),[segment,filter]=useState(''),[edit,put]=useState<Row>(),[name,input]=useState('')
 const lists=d.voice.lists,list=lists.find(l=>l.id===listId),t=get(d.contacts,params.get('id')||'')
 const members=(ids:string[])=>d.contacts.filter(t=>ids.includes(t.id)&&active(t))
 const rows=members(list?.contacts||[])
 function custom(r:Row):Record<string,string>{try{return JSON.parse(r.extra||'{}')||{}}catch{return {Поля:r.extra}}}
 const names=[...new Set(rows.flatMap(r=>Object.keys(custom(r))))]
 const linked=(ids:string[])=>d.campaigns.filter(c=>config(d,c)?.contacts.some(id=>ids.includes(id)))
 const calls=d.calls.filter(x=>x.contact===t.id)
 const add=(ids:string[],campaign:string)=>{
 if(!campaign)return
 const c=structuredClone(d.voice.drafts[campaign]||config(d,get(d.campaigns,campaign)))
 c.contacts=[...new Set([...c.contacts,...ids])];change(d=>d.voice.drafts[campaign]=c);nav('/campaigns/new?edit='+campaign+'&step=1')
 }
 return <>{!list?<><div className="base-tools"><div className="row"><ImportContacts/></div><div className="base-create"><Input aria-label="Название базы" placeholder="Название базы" value={name} onChange={e=>input(e.target.value)}/><B disabled={!name.trim()} onClick={()=>{const id=uid();change(d=>d.voice.lists.unshift({id,name,contacts:[],updated:date()}));nav('/contacts/'+id)}}>Создать базу</B></div></div>
 <div className="cards">{lists.map(l=>{const a=members(l.contacts),count=a.filter(t=>available(d,t)).length;return <article key={l.id}><h2><Link className="ref" to={'/contacts/'+l.id}>{l.name}</Link></h2><Info data={{Контакты:a.length,Доступны:count,Исключены:a.length-count,Кампании:linked(l.contacts).length,Обновлено:fmt(l.updated)}}/></article>})}</div></>:<Grid rows={rows.filter(r=>!segment||r.segment===segment)} filterCount={segment?1:0} resetFilters={()=>filter("")} tools={<Field label="Сегмент" options={[...new Set(rows.map(r=>r.segment).filter(Boolean))]} value={segment} on={filter}/>} bulk={a=><Field label="Добавить в кампанию" options={d.campaigns.filter(active)} on={s=>add(a.map(t=>t.id),s)}/>} actions={<><ImportContacts list={list.id}/><B onClick={()=>put({id:uid(),name:'',phone:'',consent:'Нет',status:'Доступен'})}>Добавить контакт</B></>} cols={{Контакт:[r=><button className="ref" onClick={()=>set({id:r.id})}>{r.name}</button>,r=>r.name],Телефон:'phone',Компания:[r=>get(d.companies,r.company).name,r=>get(d.companies,r.company).name],Сегмент:'segment',Согласие:'consent',Обзвон:[r=>available(d,r)?'Доступен':'Исключён'],...Object.fromEntries(names.map(k=>[k,[(r:Row)=>custom(r)[k]||'—',(r:Row)=>custom(r)[k]||'']]))}}/>}
 {edit?<Panel side title="Контакт" close={()=>put(undefined)}><Fields row={edit} on={put} fields={{name:'Имя',phone:'Телефон',other:'Другие телефоны',segment:'Сегмент',consent:['Согласие',['Да','Нет']],status:['Статус',['Доступен','Недоступен']],extra:['Дополнительные поля','textarea'],notes:['Заметки','textarea']}}/><Field label="Предприятие" options={d.companies} value={edit.company} on={company=>put({...edit,company})}/>
 <B onClick={()=>{const phone=normalize(edit.phone);if(!phone||d.contacts.some(r=>r.id!==edit.id&&normalize(r.phone)===phone))return toast.error('Некорректный номер или дубликат')
 const db=update(d,'contacts',{...edit,name:edit.name||phone,phone});if(list){if(!list.contacts.includes(edit.id))list.contacts.push(edit.id);list.updated=date()}if(commit(db))put(undefined)}}>Сохранить</B></Panel>:t.id&&<Panel side title={t.name} close={()=>set({})}><Info data={{Телефон:t.phone,Другие:t.other,Компания:get(d.companies,t.company).name,Согласие:t.consent,Обзвон:available(d,t)?'Доступен':'Исключён',Поля:t.extra,Заметки:t.notes}}/><Secondary on={()=>put(t)}>Редактировать</Secondary><h3>Кампании и результаты</h3>{linked([t.id]).map(c=><Link className="ref" key={c.id} to={'/results?campaign='+c.id}>{c.name} {d.voice.results.filter(x=>x.contact===t.id&&x.campaign===c.id).length}</Link>)}{d.voice.queue.filter(q=>q.contact===t.id).map(q=><p key={q.id}>{q.type} {fmt(q.due)}</p>)}{d.voice.refusals.filter(f=>f.contact===t.id).map(f=><p key={f.id}>{f.reason} {f.quote}</p>)}<h3>История звонков</h3>{calls.map(c=><Ref key={c.id} k="calls" id={c.id} label={fmt(c.created)+' '+c.status}/>)}</Panel>}</>
}
