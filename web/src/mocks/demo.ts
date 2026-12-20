import {seed} from './seed'
import {migrate} from './templates'
import {dial,tick,config,zoned} from '@/services/engine'
import {get,date} from '@/entities/model'

// Run example conversations through the same engine as user-created campaigns.
export function demo(){
 const d=migrate(seed()),r=d.campaigns[0],c=config(d,r)
 const start=c.start,end=c.end
 c.start='00:00';c.end='23:59'
 const examples=['Нецелевой','Нет товара','Позже','Перезвоните','Есть товар','Не звоните']
 const queue=d.voice.queue.filter(q=>q.campaign===r.id).slice(0,examples.length)
 const live=d.calls.filter(a=>a.live)
 d.calls=d.calls.filter(a=>!a.live)
 for(const [i,q] of queue.entries()){
 const t=get(d.contacts,q.contact)
 t.simulation=examples[i]
 if(i===2||i===3)t.callback=zoned(c.zone,1440+i*30)
 if(i===4)t.answers='Культура=Пшеница;Объём=40;Цена=15000;НДС=Включён;Отгрузка=Самовывоз|Культура=Ячмень;Объём=12;Цена=12500;НДС=Без НДС;Отгрузка=Доставка'
 q.due=zoned(c.zone)
 dial(d,q)
 // Advance only this sample call without dispatching other campaigns.
 const status=d.campaigns.map(a=>a.status)
 d.campaigns.forEach(a=>a.status='На паузе')
 for(let j=0;j<40&&d.calls[0].live;j++)Object.assign(d,tick(d))
 d.campaigns.forEach((a,i)=>a.status=status[i])
 }
 c.start=start;c.end=end
 d.calls.unshift(...live)
 return d
}
