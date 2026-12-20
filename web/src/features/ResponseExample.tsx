import {useState} from 'react'
import {Field,Secondary} from './fields'

export function ResponseExample({raw,on}:{raw:string,on:(response:string)=>void}){
 const [name,setName]=useState(''),[value,setValue]=useState(''),[type,setType]=useState('Текст')
 let example:Record<string,unknown>
 try{
   example=JSON.parse(raw||'{}')
   if(!example||typeof example!=='object'||Array.isArray(example))return <p>Для такого ответа используйте расширенные настройки.</p>
 }catch{return <p>Проверьте пример ответа в расширенных настройках.</p>}
 const key=name.trim()
 const parsed=type==='Число'?Number(value.replace(',','.')):type==='Список'?value.split(',').map(s=>s.trim()).filter(Boolean):value.trim()
 const invalid=!key||/[.;=]/.test(key)||!value.trim()||typeof parsed==='number'&&!Number.isFinite(parsed)||Array.isArray(parsed)&&!parsed.length
 return <article>
 <h3>Пример ответа</h3>
 <p>Добавьте значения для локального теста. Существующий ключ можно обновить.</p>
 <div className="v-fields">
 <Field label="Название ключа" value={name} on={setName}/>
 <Field label="Тип значения" options={['Текст','Число','Список']} value={type} on={setType}/>
 <Field label={type==='Список'?'Варианты через запятую':'Пример значения'} value={value} on={setValue}/>
 </div>
 <Secondary disabled={invalid} on={()=>{
   on(JSON.stringify({...example,[key]:parsed}));setName('');setValue('')
 }}>{Object.hasOwn(example,key)?'Обновить значение':'Добавить значение'}</Secondary>
 {Object.entries(example).map(([k,v])=><div className="line" key={k}>
 <span>{k} {Array.isArray(v)?v.join(', '):typeof v==='object'&&v?'Вложенные поля':String(v)}</span>
 <Secondary on={()=>{const copy={...example};delete copy[k];on(JSON.stringify(copy))}}>Удалить значение</Secondary>
 </div>)}
 </article>
}
