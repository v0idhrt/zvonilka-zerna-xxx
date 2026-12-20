import { DisclosureSummary } from "@/components/ui/disclosure";
import {useEffect,useRef,useState} from 'react'
import {type Row,uid} from '@/entities/model'
import {mockApi,operationId} from '@/services/rules'
import {backendApi} from '@/services/backendApi'
import {useDB} from '@/stores/useDB'
import {Field,Secondary,Check} from './fields'

export function ApiTest({row,report}:{row:Row,report:(message:string)=>void}){
 const write=row.mode==='Запись'
 const [key]=useState(uid)
 const locked=useRef(false)
 const [busy,wait]=useState(false),[message,show]=useState(''),[conflict,setConflict]=useState(false)
 const [choice,choose]=useState(''),[approved,approve]=useState(false),[done,finish]=useState(false)
 const [serverOptions,setServerOptions]=useState<string[]>([])
 const [liveResponse,setLiveResponse]=useState('')
 const backendOnline=useDB(s=>s.backendOnline)
 const timer=useRef<number|undefined>(undefined)
 useEffect(()=>()=>window.clearTimeout(timer.current),[])
 let data:{slots?:unknown,options?:unknown}|null|undefined
 try{data=JSON.parse(row.response||'{}')}catch{}
 const alternatives=data?.options??data?.slots
 const localOptions:string[]=Array.isArray(alternatives)?[...new Set<string>(alternatives.filter((v:unknown)=>typeof v==='string'&&v.trim()))]:[]
 const options=[...new Set([...localOptions,...serverOptions])]
 const receipt=operationId(row.response)
 const bindings=JSON.parse(row.bindings||'{}')
 const payload={method:row.method,url:row.url,query:row.query,body:row.body,parameters:row.parameters,fields:bindings,replacement:choice||undefined}
 const live=backendOnline&&!(row.url||'').includes('demo.invalid')
 async function run(){
  if(locked.current||busy||done)return
  const retry=conflict&&write
  if(retry&&(!approved||!choice))return
  locked.current=true
  if(useDB.getState().backendOnline&&!(row.url||'').includes('demo.invalid')){
   wait(true)
   show('Ожидание ответа…')
   try{
    const res=await backendApi.testHttpTool({
     method:row.method||'GET',
     url:row.url,
     mode:row.mode,
     query:row.query,
     headers:row.headers,
     body:row.body,
     timeout_ms:Number(row.timeout)||3000,
     idempotency_key:key,
     replacement:retry?choice:undefined,
     mock_response:row.response,
     mock_code:Number(row.code)||undefined,
    })
    setServerOptions(res.options||[])
    setLiveResponse(res.response_text||'')
    const nextConflict=!!res.conflict||(retry&&res.status>=400)
    setConflict(nextConflict)
    const confirmed=write&&res.status>=200&&res.status<300
    let text=`HTTP ${res.status} ${res.latency_ms} мс`
    if(confirmed)text+=res.operation_id?` Запись подтверждена ${res.operation_id}`:' Запись не подтверждена нет ID операции'
    if(nextConflict)text+=' Конфликт 409'
    finish(confirmed&&!!res.operation_id)
    show(text)
    report(text)
   }catch(e){
    const text=e instanceof Error?e.message:'Ошибка запроса к серверу'
    show(text)
    report(text)
   }finally{
    locked.current=false
    wait(false)
   }
   return
  }
  const result=mockApi(retry?{...row,code:'200'}:row,key)
  wait(true)
  show('Ожидание ответа…')
  timer.current=window.setTimeout(()=>{
   locked.current=false
   wait(false)
   const status=result.status
   const text=status===409?'Конфликт 409 вариант недоступен':status===408?'Превышено время ожидания':data===undefined?'Неверный формат ответа':status===422&&write&&!receipt?'Запись не подтверждена нет ID операции':status<200||status>=300?'Ошибка '+status:write?'Демо запись подтверждена '+receipt+(choice?' '+choice:''):'Демо получен ответ'
   setConflict(status===409||retry&&status>=400)
   finish(write&&!!receipt&&status>=200&&status<300)
   show(text)
   report(text)
  },Math.min(Math.max(100,result.ms),Number(row.timeout)||3000,3000))
 }
 return <>
 <p>{live?`Серверный тест ${row.mode||'Чтение'}. Запрос выполняется через FastAPI.`:`Локальный тест ${row.mode||'Чтение'}. Запросы во внешнюю систему не отправляются.`}</p>
 <article><b>Данные запроса</b><pre>{JSON.stringify(payload,null,2)}</pre></article>
 {write&&<details><DisclosureSummary>Параметры подтверждения</DisclosureSummary>Ожидается поле operation_id в примере ответа. Ключ повтора {key}</details>}
 {conflict&&write&&!busy&&<article><h3>Согласовать замену</h3>
 {options.length?<><p>{serverOptions.length?'Варианты, предложенные сервером.':'Варианты из демонстрационного ответа.'}</p>
 <Field label="Новый вариант" options={options} value={choice} on={v=>{choose(v);approve(false)}}/>
 {choice&&<Check label={'Замена на '+choice+' согласована'} checked={approved} on={approve}/>}</>:<p>Добавьте список альтернатив options в пример ответа и повторите тест.</p>}</article>}
 <Secondary disabled={busy||done||(conflict&&write&&!approved)} on={()=>void run()}>{done?'Запись завершена':busy?'Ожидание…':conflict&&write?'Проверить замену':'Тест запроса'}</Secondary>
 <pre role="status">{message}</pre>
 {message&&!busy&&<details><DisclosureSummary>Пример ответа</DisclosureSummary><pre>{liveResponse||row.response}</pre></details>}
 </>
}
