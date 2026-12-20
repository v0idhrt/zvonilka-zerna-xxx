import type {ItemMapping,ToolCall as ApiResult} from '@/entities/voice'
import type {BusinessRule,CampaignConfig,Scenario,SchemaField,Values,ScenarioExecution,Technical,Next,Decision,ToolCall,ScenarioNode} from '@/entities/voice'
import {uid,type Row} from '@/entities/model'
export function inspect(s:Scenario,c?:CampaignConfig){
 const errors:{id:string,message:string}[]=[]
 const start=s.nodes.filter(n=>n.type==='Начало')
 if(start.length!==1)errors.push({id:start[0]?.id||'',message:'Нужен один начальный блок'})
 const visited=new Set<string>(),stack=new Set<string>()
 function walk(id:string){
 const n=s.nodes.find(x=>x.id===id)
 if(!n)return
 if(stack.has(id)&&!n.limit)errors.push({id,message:'Задайте лимит повторов для цикла'})
 if(visited.has(id))return
 visited.add(id);stack.add(id)
 for(const e of s.edges.filter(e=>e.source===id))walk(e.target)
 stack.delete(id)
 }
 if(start.length)walk(start[0].id)
 for(const n of s.nodes){
 const fail=(message:string)=>errors.push({id:n.id,message:n.name+' '+message})
 const edges=s.edges.filter(e=>e.source===n.id)
 if(!visited.has(n.id))fail('Блок недостижим')
 if(!n.name.trim())fail('Укажите название')
 if(n.type!=='Завершение'&&!edges.length)fail('Нет перехода')
 if(n.type==='Завершение'&&edges.length)fail('Завершение должно быть последним')
 if(edges.some(e=>!s.nodes.some(x=>x.id===e.target)))fail('Неизвестный переход')
 if(n.type==='Условие'&&(edges.length<2||!edges.some(e=>e.label==='иначе')||edges.some(e=>!e.label.trim())))fail('Задайте условия и ветку «иначе»')
 if(n.type==='API'&&['успех','ошибка'].some(l=>!edges.some(e=>e.label===l)))fail('Нужны ветки «успех» и «ошибка»')
 if(['API','Знания'].includes(n.type)&&(!n.resource||c&&!(n.type==='API'?c.tools:c.knowledge).includes(n.resource)))fail('Подключите ресурс')
 if(n.field&&c&&!c.schema.fields.some(f=>f.id===n.field))fail('Проверьте поле')
 }
 if(!s.nodes.some(n=>visited.has(n.id)&&n.type==='Завершение'))errors.push({id:'',message:'Нет достижимого завершения'})
 return errors
}
export function parseValue(f:SchemaField,s:string){
 if(!s.trim())return null
 if(f.type==='number'){const v=Number(s.replace(',','.'));return Number.isFinite(v)?v:null}
 if(f.type==='boolean')return /^(да|true|1)$/i.test(s)?true:/^(нет|false|0)$/i.test(s)?false:null
 return s.trim()
}
export function invalid(f:SchemaField,v:Values[string]){
 if(v==null)return !!f.required
 if(f.type==='number')return typeof v!=='number'||!!f.min&&v<+f.min||!!f.max&&v>+f.max
 if(f.type==='datetime')return isNaN(Date.parse(String(v)))
 if(f.type==='enum')return !f.options?.split(',').map(x=>x.trim()).includes(String(v))
 return false
}
export function decide(c:CampaignConfig,x:ScenarioExecution,technical:Technical,matched?:string[]){
 let stage='',next:Next='complete',decision:Decision='active',tool=''
 const intent=x.intent.toLowerCase(),ban=/не звоните|не звонить|удалите номер/.test(intent)
 const matches=(r:BusinessRule)=>{
 const check=(p:BusinessRule['conditions'][number])=>{
 const test=(v:Values[string])=>{
 const a=String(v??'').toLowerCase(),b=p.value.toLowerCase()
 switch(p.op){case 'заполнено':return !!a;case 'пусто':return !a;case 'содержит':return a.includes(b);case '>':return !!a&&+a>+b;case '<':return !!a&&+a<+b;case '≠':return a!==b;default:return a===b}
 }
 const group=c.schema.groups.find(g=>g.fields.some(f=>f.id===p.field))
 if(group){const items=x.items.filter(i=>i.group===group.id);return items.length>0&&items[p.mode==='Все'?'every':'some'](i=>test(i.values[p.field]))}
 return test(({...x.values,intent,technical,refusal:ban?'refused_do_not_call':'active'} as Values)[p.field])
 }
 return !r.conditions.length||r.conditions[r.join==='AND'?'every':'some'](check)
 }
 const rules=[...c.rules].sort((a,b)=>Number(!a.conditions.length)-Number(!b.conditions.length)||b.priority-a.priority)
 if(matched)matched.push(...rules.filter(r=>r.conditions.length&&(technical==='answered'||r.conditions.some(p=>p.field==='technical'))&&matches(r)).map(r=>r.id))
 const actions=rules.find(matches)?.actions||[]
 for(const a of actions){
 if(a.kind==='Этап')stage=a.value
 if(a.kind==='Перезвон')next='schedule_date'
 if(a.kind==='Повтор')next='retry'
 if(a.kind==='Проверка')next='manager_review'
 if(a.kind==='Завершить')next='complete'
 if(a.kind==='Нецелевой')decision='refused_non_target'
 if(a.kind==='API'&&c.tools.includes(a.value))tool=a.value
 }
 const selected=c.funnel.find(f=>stage?f.id===stage:f.condition&&intent.includes(f.condition.toLowerCase()))
 if(selected){stage=selected.id;if(selected.action&&!actions.some(a=>['Перезвон','Повтор','Проверка','Завершить'].includes(a.kind)))next=selected.action}
 const types=x.path.map(p=>c.scenario.nodes.find(n=>n.id===p.node)?.type)
 if(types.includes('Перезвон')&&!actions.some(a=>['Завершить','Проверка'].includes(a.kind)))next='schedule_date'
 if(types.includes('Передача человеку'))next='manager_review'
 if(types.includes('Отказ')&&decision==='active')next='manager_review'
 if(technical!=='answered'){
 const technicalRule=rules.find(r=>r.conditions.some(p=>p.field==='technical')&&matches(r))
 stage='';next=technicalRule?.actions.some(a=>a.kind==='Завершить')?'complete':technicalRule?.actions.some(a=>a.kind==='Проверка')?'manager_review':'retry'
 decision='active';tool=''
 }
 if(technical==='answered'&&stage==='agro3'&&c.scenario.id==='agro'&&(!/вечер/.test(intent)||monthMention(intent))){
 stage=c.funnel.find(f=>f.id==='agro2')?.id||''
 if(next!=='manager_review')next='schedule_date'
 }
 if(technical==='answered'&&/не интересно|отказываюсь|не устраивает/.test(intent)&&decision==='active')next='manager_review'
 if(technical==='answered'&&(ban||rules.some(r=>r.conditions.length&&r.actions.some(a=>a.kind==='Запретить звонки')&&matches(r))||actions.some(a=>a.kind==='Запретить звонки'))){decision='refused_do_not_call';stage='';tool=''}
 if(decision!=='active')next='complete'
 return {stage,next,decision,tool}
}
export function bindInputs(tool:Row,c:CampaignConfig,x:ScenarioExecution){
 if(!tool.bindings)return tool
 const bindings=JSON.parse(tool.bindings) as Record<string,string>
 const values=Object.fromEntries(Object.entries(bindings).map(([key,name])=>{
 const field=c.schema.fields.find(f=>f.name===name)
 return [key,field?x.values[field.id]??null:null]
 }))
 return {...tool,parameters:JSON.stringify(values)}
}
function monthMention(intent:string){
 return intent.match(/(?:^|\s)(январ[ьея]|феврал[ьея]|март[ае]?|апрел[ьея]|ма[йея]|июн[ьея]|июл[ьея]|август[ае]?|сентябр[ьея]|октябр[ьея]|ноябр[ьея]|декабр[ьея])(?=$|[\s.,!?])/i)?.[1]
}
export function callbackTime(intent:string,now:string){
 const exact=intent.match(/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/)?.[0]
 if(exact&&exact>now){
   const timestamp=Date.parse(exact+'Z')
   if(Number.isFinite(timestamp)&&new Date(timestamp).toISOString().slice(0,16)===exact)return {due:exact}
 }
 const month=monthMention(intent)
 return {issue:month?'«'+month+'» уточнить день и время':'Уточнить дату и время'}
}
export function operationId(raw:string){
 try{
 const id=JSON.parse(raw)?.operation_id
 return typeof id==='string'?id.trim():typeof id==='number'&&Number.isFinite(id)?String(id):''
 }catch{return ''}
}
export function mockApi(t:Row,key:string,duplicate=false):ToolCall{
 const write=t.mode==='Запись',ms=Number(t.ms)||210
 const status=ms>Math.min(+t.timeout||3000,3000)?408:write&&duplicate?409:!t.url?400:Number(t.code)||200
 const missing=write&&status>=200&&status<300&&!operationId(t.response)
 return {tool_call_id:uid(),time:0,parameters:t.parameters||'',tool:t.id,status:missing?422:status,ms,key:write?key:undefined,response:status>=400?status===409?'Conflict':status===408?'Таймаут':'Ошибка запроса':t.response||'{}'}
}
export function applyResponse(tool:Row,call:ApiResult,c:CampaignConfig,x:ScenarioExecution,index:number){
 if(call.status>=400||(!tool.mapping&&!tool.itemMapping))return
 try{
 const response=JSON.parse(call.response)
 const updates:(()=>void)[]=[]
 function assign(f:SchemaField|undefined,path:string,values:Values,item=''){
 const value=path?.split('.').reduce((a,k)=>a?.[k],response)
 if(!f||value==null||typeof value==='object')throw Error()
 const parsed=parseValue(f,String(value))
 if(parsed==null||invalid(f,parsed))throw Error()
 updates.push(()=>{values[f.id]=parsed;x.sources[item+f.id]={source:'api-'+index,quote:String(value)}})
 }
 for(const line of (tool.mapping||'').split(/[;\n]/).filter(Boolean)){
 const [name,path]=line.split('=').map(a=>a.trim())
 assign(c.schema.fields.find(f=>f.name===name),path,x.values)
 }
 for(const map of JSON.parse(tool.itemMapping||'[]') as ItemMapping[]){
 const g=c.schema.groups.find(g=>g.id===map.group)
 const item=x.items.filter(i=>i.group===map.group)[map.position-1]
 if(!item||!g)throw Error()
 assign(g.fields.find(f=>f.id===map.field),map.path,item.values,item.item_id)
 }
 updates.forEach(update=>update())
 }catch{call.status=422}
}
export function step(c:CampaignConfig,x:ScenarioExecution,n:ScenarioNode,answer:string,time:number,tools:Row[],knowledge:Row[],key:string){
 const edges=c.scenario.edges.filter(e=>e.source===n.id)
 let question=n.example||n.text||n.questions||n.goal||n.name
 if(n.field&&x.values[n.field]!=null){question='Данные уже получены';answer=''}
 if(answer)x.intent+=' '+answer
 let match=x.intent.toLowerCase()
 if(n.type==='API'){
 const tool=tools.find(t=>t.id===n.resource)
 if(tool){const k=key+'-'+n.id,call=mockApi(bindInputs(tool,c,x),k,x.tools.some(t=>t.key===k));call.time=time
 const index=x.tools.length
 x.tools.push(call)
 applyResponse(tool,call,c,x,index)
 match=call.status>=400?'ошибка':'успех'
 question=(call.ms>1000?'Минуту, уточню данные. ':'')+(call.status===409?'Этот вариант уже недоступен. Уточним замену?':call.status>=400?'Не удалось получить ответ':tool.mode==='Запись'?'Демо ID операции '+operationId(call.response):tool.name+' '+call.status)}
 }
 if(n.type==='Знания')question=knowledge.find(t=>t.id===n.resource)?.content||question
 const source=String(x.path.length)
 function extract(fields:SchemaField[],text:string,values:Values,item=''){
 for(const f of fields){
 const pair=text.split(';').map(s=>s.trim()).find(s=>s.toLowerCase().startsWith(f.name.toLowerCase()+'='))
 const raw=pair?.slice(pair.indexOf('=')+1)??(n.field===f.id?answer:'')
 if(raw){values[f.id]=parseValue(f,raw);x.sources[item+f.id]={source,quote:raw}}
 else values[f.id]??=null
 }
 }
 extract(c.schema.fields,answer,x.values)
 for(const g of c.schema.groups)for(const line of answer.split('|')){
 if(!g.fields.some(f=>line.toLowerCase().includes(f.name.toLowerCase()+'=')))continue
 const item={item_id:uid(),group:g.id,values:{}}
 extract(g.fields,line,item.values,item.item_id);x.items.push(item)
 }
 const available=edges.filter(e=>{const target=c.scenario.nodes.find(t=>t.id===e.target);return !target?.limit||x.path.filter(p=>p.node===e.target).length<target.limit})
 const edge=available.find(e=>e.label&&e.label!=='иначе'&&match.includes(e.label.toLowerCase()))||available.find(e=>!e.label||e.label==='иначе')
 x.path.push({node:n.id,question,answer,time,edge:edge?.id})
 return edge?.target
}
export function execution():ScenarioExecution{return {path:[],tools:[],values:{},sources:{},items:[],intent:''}}
