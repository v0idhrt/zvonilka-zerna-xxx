import {Select} from "@/components/shared/common"
import { ArrowUp, ArrowDown, X } from "@/components/ui/icons";
import { Button } from "@/components/ui/button";
import { DisclosureSummary } from "@/components/ui/disclosure";

import {choices,label} from './status'
import {uid} from '@/entities/model'
import type {CampaignConfig,SchemaField,BusinessRule} from '@/entities/voice'
import {Grid} from '@/components/shared/Grid'
import {field} from '@/entities/templates'
import {Field,Check,Secondary} from './fields'
import {decide,execution,parseValue} from '@/services/rules'
import {useState} from 'react'
import {useDB} from '@/stores/useDB'
type Props={c:CampaignConfig,edit:(fn:(a:CampaignConfig)=>void)=>void}
export function schemaErrors(c:CampaignConfig){
 const errors:string[]=[]
 if(new Set(c.schema.groups.map(g=>g.name.trim().toLowerCase())).size!==c.schema.groups.length)errors.push('Названия таблиц повторяются')
 for(const fields of [c.schema.fields,...c.schema.groups.map(g=>g.fields)]){
 if(new Set(fields.map(f=>f.name.trim().toLowerCase())).size!==fields.length)errors.push('Названия полей повторяются')
 for(const f of fields)if(!f.name.trim()||!f.type||f.type==='enum'&&!f.options?.trim()||f.min&&f.max&&+f.min>+f.max)errors.push('Проверьте поле '+f.name)
 }
 if(c.schema.groups.some(g=>!g.name.trim()||!g.fields.length))errors.push('Укажите название и поля таблицы')
 return errors
}
export function Schema({c,edit}:Props){
 function list(fields:SchemaField[]){return <>{fields.map((f,i)=><details key={f.id}><DisclosureSummary>{f.name} {label(f.type)} {f.required?'Обязательное':'Необязательное'}</DisclosureSummary><details><DisclosureSummary>Идентификатор поля</DisclosureSummary><small>{f.id}</small></details><div className="v-fields">
 {(['name','type','description','unit','example',...f.type==='enum'?['options'] as const:[],...f.type==='number'?['min','max'] as const:[]] as const).map(k=><Field key={k} label={{name:'Название',type:'Тип',description:'Описание для AI',unit:'Единицы',example:'Пример',options:'Значения через запятую',min:'Минимум',max:'Максимум'}[k]} options={k==='type'?choices(['string','number','boolean','enum','datetime']):undefined} value={f[k]} on={v=>edit(()=>Object.assign(f,{[k]:v}))}/>)}
 <Check label="Обязательное" checked={!!f.required} on={v=>edit(()=>f.required=v)}/><Secondary disabled={c.rules.some(r=>r.conditions.some(x=>x.field===f.id))||c.scenario.nodes.some(n=>n.field===f.id)} on={()=>edit(()=>fields.splice(i,1))}>Удалить</Secondary></div></details>)}<Secondary on={()=>edit(()=>fields.push(field()))}>Добавить поле</Secondary></>}
 const example=(fields:SchemaField[])=>Object.fromEntries(fields.map(f=>[f.name,parseValue(f,f.example||'')]))

 const preview=c.schema.groups.length?c.schema.groups.map(g=>({id:g.id,title:g.name,fields:[...c.schema.fields,...g.fields],repeat:true})):[{id:'one',title:'Контакт',fields:c.schema.fields,repeat:false}]
 return <><details><DisclosureSummary>Что попадёт в таблицу?</DisclosureSummary><p>Прокрутите таблицу вправо, чтобы увидеть остальные поля. Общие поля заполняются один раз, каждая позиция занимает отдельную строку.</p>
 {!c.schema.fields.length&&!c.schema.groups.length&&<p>Добавьте первое поле, чтобы увидеть пример.</p>}
 {preview.map(({id,title,fields,repeat})=>{
 const cols:Record<string,string>={'№':'line'}
 for(const f of fields){
 const base=(f.name||'Поле')+(f.unit?' '+f.unit:'')
 let key=base
 for(let i=2;key in cols;i++)key=base+' '+i
 cols[key]=f.id
 }
 const samples:Record<string,string[]>={Культура:['Пшеница','Ячмень'],Объём:['100','200'],Цена:['15500','12000']}
 return fields.length?<div key={id}><h3>{title}</h3>
 <Grid compact cols={cols} rows={Array.from({length:repeat?2:1},(_,i)=>({id:String(i),line:String(i+1),...Object.fromEntries(fields.map(f=>[f.id,f.example||(c.scenario.id==='agro'&&id==='offers'?samples[f.name]?.[i]:undefined)||'—']))}))}/></div>:null
 })}
 </details><article><h2>Общие данные контакта</h2>{list(c.schema.fields)}</article>{c.schema.groups.map((g,i)=><article key={g.id}><h2>Повторяемые позиции</h2><Field label="Повторяющиеся позиции" value={g.name} on={v=>edit(()=>g.name=v)}/>{list(g.fields)}<Secondary disabled={g.fields.some(f=>c.rules.some(r=>r.conditions.some(x=>x.field===f.id)))} on={()=>edit(()=>c.schema.groups.splice(i,1))}>Удалить таблицу</Secondary></article>)}
 <Secondary on={()=>edit(()=>c.schema.groups.push({id:uid(),name:'Таблица',fields:[field()]}))}>Добавить таблицу позиций</Secondary>
 <details><DisclosureSummary>Пример и структура JSON</DisclosureSummary><pre>{JSON.stringify({...example(c.schema.fields),...Object.fromEntries(c.schema.groups.map(g=>[g.name,[example(g.fields)]]))},null,2)}</pre><pre>{JSON.stringify(c.schema,null,2)}</pre></details></>
}
function StageColor({value,onChange}:{value:string;onChange:(hex:string)=>void}) {
 const [draft,setDraft]=useState<string|null>(null)
 const hex=value.replace(/^#/,'').toUpperCase()
 function commit(){
   if(draft && /^[0-9A-F]{6}$/.test(draft) && draft!==hex) onChange('#'+draft)
   setDraft(null)
 }
 return <div className="v-field">
   <span>Цвет</span>
   <div className="stage-color">
     <input type="color" aria-label="Цвет" title="Выбрать цвет" value={value}
       onChange={e=>onChange(e.target.value)}/>
     <input type="text" aria-label="HEX-код цвета" title="HEX-код цвета" spellCheck={false}
       value={draft??hex} onFocus={e=>e.target.select()}
       onChange={e=>{
         const next=e.target.value.trim().replace(/^#/,'').toUpperCase()
         if(/^[0-9A-F]{0,6}$/.test(next))setDraft(next)
       }}
       onBlur={commit}
       onKeyDown={e=>{
         if(e.key==='Enter'){e.preventDefault();e.currentTarget.blur()}
         if(e.key==='Escape'){e.preventDefault();setDraft(null);e.currentTarget.select()}
       }}/>
   </div>
 </div>
}

export function Rules({c,edit}:Props){
 const tools=useDB(d=>d.d.voice.tools),[intent,set]=useState('')
 function move<T>(a:T[],i:number){edit(()=>{const t=a[i];a[i]=a[i-1];a[i-1]=t})}
 const [samples,update]=useState<Record<string,string>>({})
 const x=execution()
 x.intent=intent
 function inputs(fs:SchemaField[],key:string,values:typeof x.values){
 return fs.map(f=>{
 const id=key+f.id,v=samples[id]??f.example??''
 values[f.id]=parseValue(f,v)
 return <Field key={id} label={f.name} type={f.type==='number'?'number':'text'} value={v} on={value=>update({...samples,[id]:value})}/>
 })
 }
 const examples=<>{inputs(c.schema.fields,'',x.values)}{c.schema.groups.map(g=>[1,2].map(i=>{
 const item={item_id:g.id+i,group:g.id,values:{}}
 const fields=inputs(g.fields,item.item_id,item.values)
 if(Object.values(item.values).some(v=>v!=null))x.items.push(item)
 return <article key={item.item_id}><b>{g.name} {i}</b><div className="v-fields">{fields}</div></article>
 }))}</>
 const matched:string[]=[]
 const [technical,tech]=useState<import('@/entities/voice').Technical>('answered')
 const result=decide(c,x,technical,matched)
 const fields=[{id:'intent',name:'Намерение'},{id:'technical',name:'Технический результат'},{id:'refusal',name:'Отказ'},...c.schema.fields,...c.schema.groups.flatMap(g=>g.fields.map(f=>({...f,name:g.name+' '+f.name})))]
 return <><h2>Этапы воронки</h2><p>Этап описывает результат разговора. Соединение, следующее действие и отказ учитываются отдельно.</p>
 <div className="stage-line stage-head" aria-hidden="true"><span>Название</span><span>Цвет</span><span>Действие</span><span>Порядок</span></div>
 {c.funnel.map((f,i)=>{
 const refs=c.rules.flatMap((rule,n)=>rule.actions.some(a=>a.kind==='Этап'&&a.value===f.id)?[n+1]:[])
 const sources=refs.flatMap(n=>{
   const actions=c.rules[n-1].actions
   const target=actions.filter(a=>a.kind==='Этап').at(-1)
   const next=actions.filter(a=>['Перезвон','Повтор','Проверка','Завершить'].includes(a.kind)).at(-1)
   return target?.value===f.id&&next?['Правило № '+n+' '+next.kind]:[]
 })
 const inherited=!f.action&&sources.length===1&&refs.length===1
 return <div className="stage-editor" key={f.id}>
 <div className="stage-line">
 <label className="v-field"><span>Название</span><textarea aria-label="Название" rows={1} value={f.name} onChange={e=>edit(()=>f.name=e.target.value)}/></label>
 <StageColor value={f.color} onChange={v=>edit(()=>f.color=v)}/>
 <div className="stage-action">
   <label className="v-field"><span>Действие</span>
     <Select label="Действие" clearLabel="Не задано" emptyText={inherited?sources[0]:'Не задано'}
       opts={choices(['complete','schedule_date','retry','manager_review','callback_evening'])}
       v={f.action} on={v=>edit(()=>Object.assign(f,{action:v||undefined}))}/>
   </label>
   {!inherited&&sources.map(source=><small key={source}>Приоритет при совпадении {source}</small>)}
 </div>
 <div className="row"><Button size="icon" variant="outline" aria-label="Поднять этап" disabled={!i} onClick={()=>move(c.funnel,i)}><ArrowUp/></Button><Button size="icon" variant="outline" aria-label="Опустить этап" disabled={i===c.funnel.length-1} onClick={()=>move(c.funnel,i+1)}><ArrowDown/></Button></div>
 </div>
 <details><DisclosureSummary>Условия и описание{f.final?' Финал':''}</DisclosureSummary>
 <div className="v-fields"><Field label="Условие" value={f.condition} on={v=>edit(()=>f.condition=v)}/><Field label="Описание" type="textarea" value={f.description} on={v=>edit(()=>f.description=v)}/></div>
 <div className="line"><Check label="Финал" checked={!!f.final} on={v=>edit(()=>f.final=v)}/>
 {refs.length>0&&<small>Для удаления измените назначение в правилах № {refs.join(', ')}</small>}
 <Secondary disabled={!!refs.length} on={()=>edit(()=>c.funnel.splice(i,1))}>Удалить</Secondary></div></details></div>})}
 <Secondary on={()=>edit(()=>c.funnel.push({id:uid(),name:'Новый этап',color:'#2563eb'}))}>Добавить этап</Secondary>
 <h2>Правила</h2><p>Чем больше приоритет, тем раньше проверяется правило. При равенстве важен порядок в списке. «Иначе» применяется последним. Запрет звонков имеет приоритет.</p>{c.rules.map((r,i)=><article key={r.id}><div className="row"><b>№ {i+1} {r.conditions.length?'Если':'Иначе'}</b><Field label="Приоритет" type="number" value={r.priority} on={v=>edit(()=>r.priority=+v)}/><Field label="Связь" options={[{id:'AND',name:'Все условия'},{id:'OR',name:'Хотя бы одно условие'}]} value={r.join} on={v=>edit(()=>r.join=v==='AND'?'AND':'OR')}/><Button size="icon" variant="outline" aria-label="Поднять правило" title="Поднять правило" disabled={!i} onClick={()=>move(c.rules,i)}><ArrowUp/></Button><Button size="icon" variant="outline" aria-label="Опустить правило" disabled={i===c.rules.length-1} onClick={()=>move(c.rules,i+1)}><ArrowDown/></Button><Secondary on={()=>edit(()=>c.rules.splice(i,1))}>Удалить правило</Secondary></div>
 {r.conditions.map((p,j)=><div className="row" key={j}><Field label="Поле" options={fields} value={p.field} on={v=>edit(()=>{p.field=v;p.value=''})}/>{c.schema.groups.some(g=>g.fields.some(f=>f.id===p.field))&&<Field label="Строки" options={['Хотя бы одна','Все']} value={p.mode||'Хотя бы одна'} on={v=>edit(()=>p.mode=v)}/>}<Field label="Сравнение" options={['=','≠','>','<','содержит','заполнено','пусто']} value={p.op} on={v=>edit(()=>p.op=v)}/><Field label="Значение" options={p.field==='technical'?choices(['queued','dialing','ringing','answered','busy','no_answer','rejected','failed']):p.field==='refusal'?choices(['active','refused_non_target','refused_do_not_call']):undefined} value={p.value} on={v=>edit(()=>p.value=v)}/><Button size="icon" variant="outline" title="Удалить условие" aria-label="Удалить условие" onClick={()=>edit(()=>r.conditions.splice(j,1))}><X/></Button></div>)}
 <Secondary on={()=>edit(()=>r.conditions.push({field:'intent',op:'содержит',value:''}))}>Добавить условие</Secondary>
 {r.actions.map((a,j)=><div key={j} className="row"><Field label="То" options={['Этап','Повтор','Перезвон','Проверка','Нецелевой','Запретить звонки','Завершить','API']} value={a.kind} on={v=>edit(()=>{a.kind=v;a.value=''})}/>{['Этап','API'].includes(a.kind)&&<Field label="Назначить" options={a.kind==='API'?tools.filter(t=>c.tools.includes(t.id)):c.funnel} value={a.value} on={v=>edit(()=>a.value=v)}/>}<Button size="icon" variant="outline" title="Удалить действие" aria-label="Удалить действие" onClick={()=>edit(()=>r.actions.splice(j,1))}><X/></Button></div>)}
 <Secondary on={()=>edit(()=>r.actions.push({kind:'Проверка',value:''}))}>Добавить действие</Secondary></article>)}
 <Secondary on={()=>edit(()=>c.rules.push({id:uid(),join:'AND',priority:1,conditions:[],actions:[{kind:'Проверка',value:''}]}))}>Добавить правило</Secondary>
 <article><h2>Проверить правила</h2><p>Пробный ответ без звонка и отправки запросов. Пустые позиции пропускаются.</p><Field label="Исход тестового звонка" options={choices(['answered','busy','no_answer','rejected','failed'])} value={technical} on={v=>tech((v||'answered') as typeof technical)}/><Field label="Тест намерения"  value={intent} on={set}/>{examples}
 <p>Подходящие правила по порядку применения {matched.map(id=>'№ '+(1+c.rules.findIndex(r=>r.id===id))).join(', ')||'нет'}</p>
 {matched.map((id,i)=>{
 const rule=c.rules.find(r=>r.id===id)!
 return <p key={id}>{i?'Также подходит':'Первое совпадение'} приоритет {rule.priority} {rule.conditions.map(p=>(fields.find(f=>f.id===p.field)?.name||'Поле')+' '+p.op+' '+p.value).join(rule.join==='AND'?' и ':' или ')}</p>
 })}
 {result.decision==='refused_do_not_call'&&<p>Запрет звонков отменяет дальнейшие попытки независимо от приоритета.</p>}
 {matched.length>1&&<p>Совпали несколько условий. Проверьте приоритет первого правила.</p>}
 <small>Соединение {label(technical)}</small><b>Этап {c.funnel.find(f=>f.id===result.stage)?.name||'Без этапа'}</b><p>{label(result.next)} {label(result.decision)}</p></article></>
}
