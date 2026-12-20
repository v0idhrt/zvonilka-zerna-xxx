import {date,uid,type DB,type Row,outcomes} from '@/entities/model'
import type {CampaignConfig, Scenario, ScenarioNode,SchemaField,BusinessRule,CampaignVersion,Voice} from '@/entities/voice'
export function basic(name='Новый сценарий'):Scenario{
 const nodes:ScenarioNode[]=['Начало','Диалог','Завершение'].map((name,i)=>({name,id:uid(),type:name as ScenarioNode['type'],x:80,y:40+i*125,text:['','Здравствуйте! Удобно сейчас говорить?','Спасибо за разговор!'][i]}))
 return {id:uid(),name,nodes,edges:nodes.slice(1).map((n,i)=>({id:uid(),source:nodes[i].id,target:n.id,label:''}))}
}
export function blank(id=uid() as string):CampaignConfig{
 return {id,name:'',description:'',expected:'',goal:'',agent:'',contacts:[],scenario:basic(),schema:{fields:[],groups:[]},funnel:[],rules:[],knowledge:[],tools:[],profile:'phone',start:'00:00',end:'23:59',zone:'Europe/Moscow',parallel:2,attempts:3,interval:60,schedule:'',stop:''}
}
export function field(name='Новое поле',type:SchemaField['type']='string',example=''):SchemaField{return {id:uid(),name,type,example}}
export function template(agro:boolean):CampaignConfig{
 const c=blank(),key=agro?'agro':'lead'
 c.name=agro?'Менеджер по закупкам сельхозпродукции':'Квалификация потенциальных клиентов'
 c.goal=agro?'Уточнить наличие и условия продажи':'Выяснить потребность и срок принятия решения'
 c.expected=agro?'Предложения поставщиков':'Заинтересованные клиенты'
 c.knowledge=[key];c.tools=agro?['prices']:[]
 c.schema.fields=(agro?['Предприятие','Профиль','Готовность продавать','Срок контакта']:['Имя','Компания','Потребность','Бюджет','Срок принятия решения','Заинтересованность']).map(n=>field(n,n==='Бюджет'?'number':'string'))
 if(agro)c.schema.groups=[{id:'offers',name:'Позиции',fields:['Культура','Объём','Цена','Валюта','НДС','Качество','Отгрузка','Актуальность'].map((n,i)=>field(n,i===1||i===2?'number':'string'))}]
 c.funnel=(agro?['Нецелевой','Целевой без товара','Будет продавать позже','Перезвонить вечером','Есть товар — узнаём цены']:['Нецелевой','Не заинтересован','Требуется повторный контакт','Заинтересован','Передать менеджеру']).map((name,i)=>({name,id:key+i,color:['#71717a','#b45309','#2563eb','#0d9488','#15803d'][i],final:i===0||i===4}))
 const s=c.scenario=basic(c.name);s.id=key
 const [start,hello,end]=s.nodes
 const node=(type:ScenarioNode['type'],name:string,x:number,y:number,text='',resource='')=>{const n={id:uid(),name,type,x,y,text,resource};s.nodes.push(n);return n}
 const edge=(a:ScenarioNode,b:ScenarioNode,label='')=>s.edges.push({id:uid(),source:a.id,target:b.id,label})
 s.edges.pop()
 const branch=node('Условие','Квалификация',80,290,c.goal+'?')
 edge(hello,branch)
 end.y=970
 const reject=node('Отказ','Запрет звонков',-420,480),later=node('Перезвон','Уточнить дату',-170,480,'Когда вам перезвонить?'),info=node('Знания','Справочник',330,480,'',key)
 edge(branch,reject,'не звоните');edge(branch,later,'перезвон');edge(branch,end,'нецелевой');edge(branch,end,agro?'нет товара':'не интересно');if(agro)edge(branch,later,'позже')
 edge(branch,info,'иначе');edge(reject,end);edge(later,end)
 const collect=node('Сбор данных',c.expected,330,620,agro?'Назовите культуры, объёмы и цены':'Какая у вас потребность и бюджет?')
 edge(info,collect)
 if(agro){const api=node('API','Сверка цен',330,780,'','prices');edge(collect,api);edge(api,end,'успех');edge(api,end,'ошибка')}else edge(collect,end)
 c.rules=['нецелевой',agro?'нет товара':'не интересно','позже','перезвон',''].map((v,i):BusinessRule=>({id:uid(),priority:10-i,join:'AND',conditions:v?[{field:'intent',op:'содержит',value:v}]:[],actions:[{kind:'Этап',value:c.funnel[!agro&&i===3?2:!agro&&i===4?3:i].id},...i===0?[{kind:'Нецелевой',value:''}]:i===2||i===3?[{kind:'Перезвон',value:''}]:[]]}))
 return c
}
export function snapshot(d:DB,c:CampaignConfig):CampaignVersion{
 const agent=d.agents.find(a=>a.id===c.agent)!
 const profile=d.telephony.find(t=>t.id===c.profile)!
 const phone=c.useVoximplant?{...profile,provider:'Voximplant RU',name:c.number||'',numbers:''}:profile
 return structuredClone({id:uid(),created:date(),config:c,agent,phone,knowledge:d.voice.knowledge.filter(k=>c.knowledge.includes(k.id)),tools:d.voice.tools.filter(t=>c.tools.includes(t.id))})
}
export function migrate(d:DB){
 if(d.voice?.format===2)return d
 const a=template(true)
 const v:Voice={format:2,lists:[{id:'base',name:'Поставщики',updated:date(),contacts:d.contacts.map(t=>t.id)}],scenarios:[a].map(c=>({...c.scenario,version:1})),published:[],knowledge:[{id:'agro',name:'Справочник культур',content:'Пшеница, подсолнечник, кукуруза, ячмень. Объём в тоннах.',type:'Каталог'}],tools:[{id:'prices',name:'Сверка цен',method:'GET',url:'https://demo.invalid/prices',response:'{"currency":"RUB"}',timeout:'3000'}],versions:[],drafts:{},queue:[],attempts:{},results:[],refusals:[]}
 d.voice=v;v.published=structuredClone(v.scenarios)
 for(const row of d.campaigns){
 const c={...a,id:row.id,name:row.name,goal:row.goal,agent:row.agent,contacts:(row.audience||'').split(',').filter(Boolean),profile:d.telephony[0].id,parallel:+row.parallel||2,attempts:+row.attempts||3,interval:+row.interval||60,start:row.start||a.start,end:row.end||a.end}
 if(row.status==='Черновик'||!d.agents.some(x=>x.id===row.agent)){v.drafts[row.id]=c;row.status='Черновик';continue}
 if(row.status==='Запланирована')c.schedule=row.schedule||date(1);const version=snapshot(d,c);v.versions.push(version);row.activeVersion=version.id
 const used=new Set(d.calls.filter(x=>x.campaign===row.id).map(x=>x.contact))
 if(['Активна','На паузе','Запланирована'].includes(row.status))for(const contact of c.contacts)if(!used.has(contact))v.queue.push({id:uid(),campaign:c.id,contact,due:date(),reason:'Импорт',attempt:1,type:'Первичный'})
 }
 for(const o of d.opportunities){
 const call=d.calls.find(x=>x.id===o.call);if(!call)continue
 const group=a.schema.groups[0]
 call.business=a.funnel[4].id;call.next="manager_review"
 v.results.push({id:o.id,call:call.id,campaign:call.campaign,contact:call.contact,stage:a.funnel[4].id,next:'manager_review',decision:'active',values:{[a.schema.fields[0].id]:d.companies.find(b=>b.id===call.company)?.name||null},sources:Object.fromEntries(group.fields.slice(0,3).map((f,i)=>[o.id+f.id,{source:i===2?'7':'5',quote:[o.product,o.volume,o.price][i]}])),history:[],errors:[],items:[{item_id:o.id,group:group.id,values:Object.fromEntries(group.fields.map((f,i)=>[f.id,[o.product,+o.volume||null,+o.price||null][i]??null]))}]})
 }
 return d
}
