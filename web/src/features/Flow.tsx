import { DisclosureSummary } from "@/components/ui/disclosure";
import {zoned} from '@/services/engine'
import {label as statusLabel} from './status'
import {ReactFlow,Background,MiniMap,MarkerType,useNodesState,type Node} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import {useEffect,useRef,useState} from 'react'
import {useNavigate,useParams} from 'react-router-dom'
import {B,Switch,Link,Input,Empty,Panel} from '@/components/shared/common'
import {Field,Secondary} from './fields'
import {useDB,change} from '@/stores/useDB'
import {uid,fmt} from '@/entities/model'
import {blocks,type Scenario,type CampaignConfig,type ScenarioNode,type ScenarioExecution} from '@/entities/voice'
import {basic,blank} from '@/entities/templates'
import {inspect,step,execution,decide,callbackTime} from '@/services/rules'
import {toast} from 'sonner'
import { FlowControls } from './FlowControls'
import {ArrowUp,ArrowRight,Plus,Minus,Play,MessageSquare,GitBranch,ClipboardList,BookOpen,Plug,PhoneForwarded,PhoneOff,UserRound,Flag,Trash2} from '@/components/ui/icons'
const icons=[Play,MessageSquare,GitBranch,ClipboardList,BookOpen,Plug,PhoneForwarded,PhoneOff,UserRound,Flag]
export function Flow({scenario:s,on,config,paths=[],publish,version,initialTest=false,history}:{scenario:Scenario,on?:(s:Scenario)=>void,config?:CampaignConfig,paths?:ScenarioExecution[],publish?:()=>void,version?:number,initialTest?:boolean,history?:React.ReactNode}){
 const [locked,setLocked]=useState(false)
 const canvasRef=useRef<HTMLDivElement>(null)
 const v=useDB(d=>d.d.voice)
 const [mode,setMode]=useState(1),[full,expand]=useState(false),[library,toggle]=useState(true),[id,select]=useState(''),[errors,validate]=useState<ReturnType<typeof inspect>>([]),[past,back]=useState<Scenario[]>([]),[future,forward]=useState<Scenario[]>([]),[test,run]=useState(initialTest),[x,record]=useState(execution),[answer,input]=useState('')
 const n=s.nodes.find(a=>a.id===id),edge=s.edges.find(e=>e.id===id)
 const last=x.path.at(-1),current=s.nodes.find(a=>last?s.edges.find(e=>e.id===last.edge)?.target===a.id:a.type==='Начало')
 const cfg={...(config||blank()),scenario:s}
 function fact(key:string){
 const src=x.sources[key]
 if(!src)return null
 const tool=src.source.startsWith('api-')?x.tools[Number(src.source.slice(4))]:undefined
 const answer=x.path[Number(src.source)]?.answer
 return <small className="block">{tool?'Ответ API '+tool.tool_call_id:answer?'Реплика '+(Number(src.source)+1)+' «'+answer+'»':'Источник не подтверждён'}</small>
 }
 const [client,setClient]=useState('')
 const [sample,updateSample]=useState({simulation:'',answers:'',callback:''})
 const contacts=useDB(state=>state.d.contacts).filter(t=>cfg.contacts.includes(t.id))
 const decision=decide(cfg,x,'answered')
 const requested=decision.next==='schedule_date'?callbackTime(x.intent,zoned(cfg.zone||'UTC')):undefined
 const events=paths.flatMap(p=>p.path)
 function draw(){return s.nodes.map(a=>{const Icon=icons[blocks.indexOf(a.type)],count=events.filter(p=>p.node===a.id).length;return {id:a.id,position:{x:a.x,y:a.y},data:{label:<span className="flow-node-label"><Icon size={15} className="inline-icon"/><span className="flow-node-title">{a.name}{!on&&' '+count}</span>{on&&!locked&&<button type="button" className="flow-node-delete nodrag nopan" title="Удалить блок" aria-label={`Удалить блок ${a.name}`} onClick={ev=>{ev.stopPropagation();removeByIds([a.id],[])}}><Trash2 size={13}/></button>}</span>},selected:id===a.id,style:{borderColor:test&&current===a||a.id===id?'#2563eb':a.type==='Отказ'?'#dc2626':a.type==='Завершение'?'#059669':'#a1a1aa',borderWidth:a.id===id||test&&current===a?2:1,width:185}}})}
 const [nodes,setNodes,onNodesChange]=useNodesState<Node>(draw())
 useEffect(()=>setNodes(draw()),[s,id,test,current,events.length,locked])
 function update(p:Partial<Scenario>){if(!on)return;back([...past.slice(-39),s]);forward([]);on({...s,...p});validate([])}
 function patch(p:Partial<ScenarioNode>){update({nodes:s.nodes.map(a=>a===n?{...a,...p}:a)})}
 function add(type:ScenarioNode['type'],copy?:ScenarioNode){
 const node={name:type,type,text:'',x:340,y:50+s.nodes.length*90,...copy,id:uid()};if(copy)node.x+=210
 update({nodes:[...s.nodes,node]});select(node.id)
 }
 function check(){const e=inspect(s,config);validate(e);if(!e.length)toast.success('Ошибок нет');return !e.length}
 function connect(source:string,target:string){const e={id:uid(),source,target,label:''};update({edges:[...s.edges,e]});select(e.id)}
 function removeByIds(nodeIds:string[],edgeIds:string[]){
  if(!on||locked)return
  const nSet=new Set(nodeIds),eSet=new Set(edgeIds)
  if(!nSet.size&&!eSet.size)return
  update({nodes:s.nodes.filter(a=>!nSet.has(a.id)),edges:s.edges.filter(e=>!eSet.has(e.id)&&!nSet.has(e.source)&&!nSet.has(e.target))})
  if(nSet.has(id)||eSet.has(id))select('')
 }
 function remove(){removeByIds(n?[n.id]:[],edge?[edge.id]:[])}
 const panel=on?<div className="stack flow-side">
 {n?<><div className="line"><b>{n.type}</b>{!locked&&<button type="button" className="flow-side-delete" onClick={remove}><Trash2 size={14}/> Удалить</button>}</div>{([['name','Название'],['text','Инструкции'],['goal','Цель'],['example','Пример'],['questions','Вопросы'],['answers','Ответы'],['ending','Условия завершения']] as const).map(([k,l])=><Field key={k} label={l} type={k==='text'?'textarea':'text'} value={n[k]} on={a=>patch({[k]:a})}/>)}
 {config&&<Field label="Поле ответа" options={cfg.schema.fields} value={n.field} on={field=>patch({field})}/>}
 {['API','Знания'].includes(n.type)&&<Field label="Ресурс" value={n.resource} options={n.type==='API'?v.tools:v.knowledge} on={resource=>patch({resource})}/>}
 <Field label="Лимит посещений" type="number" value={n.limit} on={l=>patch({limit:Math.max(0,+l)})}/>
 {s.edges.filter(e=>e.source===id).map(e=><Secondary key={e.id} on={()=>select(e.id)}>{e.label} <ArrowRight size={15} className="inline-icon"/> {s.nodes.find(a=>a.id===e.target)?.name}</Secondary>)}
 {n.type!=='Завершение'&&<Field label="Добавить переход" options={s.nodes} on={t=>t&&connect(id,t)}/>}
 <Secondary on={()=>add(n.type,n)}>Дублировать</Secondary></>:edge?<><div className="line"><b>Переход</b>{!locked&&<button type="button" className="flow-side-delete" onClick={remove}><Trash2 size={14}/> Удалить</button>}</div><Field label="Условие перехода" value={edge.label} on={label=>update({edges:s.edges.map(e=>e===edge?{...e,label}:e)})}/><Field label="Куда" options={s.nodes} value={edge.target} on={target=>update({edges:s.edges.map(e=>e===edge?{...e,target}:e)})}/></>:<Field label="Название сценария" value={s.name} on={name=>update({name})}/>}
 {(edge||n)&&!locked&&<Secondary on={remove}>Удалить</Secondary>}
 </div>:n?<article><b>{n.name}</b>{n.text}<p>Входов {events.filter(e=>e.node===id).length}</p>{events.filter(e=>e.node===id).slice(0,5).map((e,i)=><p key={i}>{e.answer}</p>)}</article>:null
 return <div className={'stack flow-root '+(full?'fullscreen':'')}>
 <div className="row"><b>{s.name} {version?'v'+version:''}</b><Switch items={['Граф','Этапы']} value={mode} on={setMode}/>
 {on&&<><Secondary on={check}>Проверить</Secondary><Secondary on={()=>{if(test||check()){run(!test);record(execution())}}}>{test?'Закрыть тест':'Тестировать'}</Secondary>
 <details><DisclosureSummary>Ещё</DisclosureSummary><div className="row"><Secondary disabled={!past.length} on={()=>{forward([s,...future]);on(past.at(-1)!);back(past.slice(0,-1))}}>Отменить</Secondary><Secondary disabled={!future.length} on={()=>{back([...past,s]);on(future[0]);forward(future.slice(1))}}>Повторить</Secondary>
 <Secondary on={()=>update({nodes:s.nodes.map((a,i)=>({...a,x:40+(i%3)*240,y:50+Math.floor(i/3)*150}))})}>Разложить</Secondary>
 </div></details>{publish&&<B onClick={()=>check()&&publish()}>Опубликовать</B>}{history}</>}
 <Secondary on={()=>expand(!full)}>{full?'Свернуть':'На весь экран'}</Secondary></div>
 {errors.map((e,i)=><button className="err text-left" key={i} onClick={()=>select(e.id)}>{e.message}</button>)}
 {on&&<div className="row"><Secondary on={()=>toggle(!library)}>{library?<Minus/>:<Plus/>} Блоки</Secondary>{library&&blocks.map(t=><button className="ref" key={t} onClick={()=>add(t)}><Plus size={15} className="inline-icon"/> {t}</button>)}</div>}
 <div className="v-flow">
 {mode?<div className="stack min-w-0">{s.nodes.map((a,i)=><article key={a.id} className={a.id===id?'ring-1':''}><div className="line"><button className="text-left" onClick={()=>select(a.id)}>{i+1}. {a.name}</button>{on&&!locked&&<button type="button" className="flow-side-delete" title="Удалить блок" onClick={()=>removeByIds([a.id],[])}><Trash2 size={14}/></button>}</div><p>{a.text}</p>{s.edges.filter(e=>e.source===a.id).map(e=><button className="text-left ref" key={e.id} onClick={()=>select(on?e.id:e.target)}>{e.label} <ArrowRight size={15} className="inline-icon"/> {s.nodes.find(b=>b.id===e.target)?.name}</button>)}{on&&i>0&&<button onClick={()=>{const nodes=[...s.nodes];nodes.splice(i,1);nodes.splice(i-1,0,a);update({nodes})}}><ArrowUp size={15} className="inline-icon"/> Выше</button>}</article>)}</div>:<div className="canvas" ref={canvasRef}><ReactFlow nodes={nodes} onNodesChange={onNodesChange} edges={s.edges.map(e=>({...e,label:e.label+(!on?' '+events.filter(p=>p.edge===e.id).length:''),selected:e.id===id,markerEnd:{type:MarkerType.ArrowClosed}}))} nodesDraggable={!!on&&!locked} nodesConnectable={!!on&&!locked} elementsSelectable={!locked} minZoom={0.2} maxZoom={3} zoomOnScroll={false} zoomOnPinch={true} deleteKeyCode={on&&!locked?['Backspace','Delete']:null} onDelete={({nodes:dn,edges:de})=>removeByIds(dn.map(a=>a.id),de.map(e=>e.id))} onPaneClick={()=>select('')} onNodeClick={(_,a)=>select(a.id)} onEdgeClick={(_,e)=>select(e.id)} onNodeDragStop={(_,a)=>update({nodes:s.nodes.map(b=>b.id===a.id?{...b,...a.position}:b)})} onConnect={e=>connect(e.source,e.target)} fitView><Background/><FlowControls locked={locked} onLockChange={setLocked} canvasRef={canvasRef}/>{innerWidth>960&&<MiniMap/>}</ReactFlow></div>}
 {panel}</div>
 {test&&<article className={initialTest?"order-first":""}><h3>Симуляция {current?.name||'Завершено'}</h3>{x.path.map((p,i)=><div className="simulation-turn" key={i}><b>{p.question}</b><span>{p.answer}</span></div>)} {current&&<details><DisclosureSummary>Настроить ответы для теста</DisclosureSummary>
 <Field label="Взять пример из контакта" options={contacts} value={client} on={id=>{
 const t=contacts.find(t=>t.id===id);setClient(id)
 updateSample({simulation:t?.simulation||'',answers:t?.answers||'',callback:t?.callback||''})
 }}/>
 <div className="v-fields">{(['simulation','answers','callback'] as const).map((k,i)=><Field key={k} label={['Реплика клиента','Данные позиций','Время перезвона'][i]} value={sample[k]} on={value=>updateSample({...sample,[k]:value})}/>)}</div>
 <small>Данные для примера вводятся как Поле=значение. Позиции разделяются символом |. Контакт останется без изменений.</small>
 <Secondary on={()=>input(current.type==='Перезвон'?sample.callback:current.type==='Сбор данных'||current.field?sample.answers:sample.simulation)}>Подставить ответ шага</Secondary></details>}
 {current&&<form className="row"  onSubmit={e=>{e.preventDefault();const copy=structuredClone(x);step(cfg,copy,current,answer,x.path.length*5,v.tools,v.knowledge,'test');record(copy);input('')}}><span>{current.text}</span><Input placeholder="Реплика или Поле=значение" value={answer} onChange={e=>input(e.target.value)}/><B>Дальше</B></form>}<h3>Собранные данные</h3>
 {cfg.schema.fields.map(f=><p key={f.id}>{f.name} {String(x.values[f.id]??'—')}{fact(f.id)}</p>)}
 {x.items.map((item,i)=><div key={item.item_id}><b>Позиция {i+1}</b>{cfg.schema.groups.find(g=>g.id===item.group)?.fields.map(f=><p key={f.id}>{f.name} {String(item.values[f.id]??'—')}{fact(item.item_id+f.id)}</p>)}</div>)}
 <p>{current?'Предварительный итог':'Итог'} {cfg.funnel.find(f=>f.id===decision.stage)?.name||'Без этапа'} {statusLabel(requested?.issue?'manager_review':decision.next)} {statusLabel(decision.decision)}</p>
 {requested&&<p role="status">{requested.issue||('Перезвон '+fmt(requested.due)+' '+cfg.zone)}</p>}
 <details><DisclosureSummary>Технические данные и вызовы API</DisclosureSummary><pre>{JSON.stringify({поля:x.values,строки:x.items,API:x.tools,...decision},null,2)}</pre></details></article>}
 </div>
}
export function Scenarios(){
 const d=useDB(s=>s.d),v=d.voice,{id}=useParams(),nav=useNavigate(),[q,set]=useState(''),[saved,status]=useState(true)
 const s=v.scenarios.find(x=>x.id===id)
 function create(copy?:Scenario){const row={...(copy?structuredClone(copy):basic()),id:uid(),name:copy?copy.name+' копия':'Новый сценарий',version:0};change(d=>d.voice.scenarios.unshift(row));nav('/scenarios/'+row.id)}
 if(id&&!s)return <Empty/>
 if(s)return <><small>{saved?'Сохранено локально':'Не сохранено'}</small><Flow scenario={s} version={s.version} initialTest={location.search.includes('test')} on={a=>status(change(d=>{d.voice.scenarios=d.voice.scenarios.map(r=>r.id===s.id?{...a,version:s.version}:r)}))} publish={()=>change(()=>{s.version++;v.published.unshift(structuredClone(s))},'Версия опубликована')} history={<Field label="Восстановить версию" options={v.published.filter(r=>r.id===s.id).map(r=>({id:String(r.version),name:'v'+r.version}))} on={n=>{const old=v.published.find(r=>r.id===s.id&&r.version===+n);if(old)change(()=>Object.assign(s,structuredClone(old),{version:s.version}))}}/>}/></>
 return <><div className="line"><Input className="max-w-xs" placeholder="Поиск" value={q} onChange={e=>set(e.target.value)}/><B onClick={()=>create()}>Создать сценарий</B></div><div className="cards">{v.scenarios.filter(a=>a.name.toLowerCase().includes(q.toLowerCase())).map(a=><article key={a.id}><h2><Link to={a.id}>{a.name}</Link></h2><p>{a.nodes.length} блоков v{a.version}</p><div className="row"><Secondary on={()=>nav(a.id+'?test')}>Тестировать</Secondary><Secondary on={()=>create(a)}>Дублировать</Secondary><Link className="ref" to={'/campaigns/new?scenario='+a.id}>В кампанию</Link></div></article>)}</div></>
}
