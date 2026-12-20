const names:Record<string,string>={
 queued:'В очереди',dialing:'Набор номера',ringing:'Идут гудки',answered:'Ответил',busy:'Занято',no_answer:'Нет ответа',rejected:'Звонок отклонён',failed:'Ошибка соединения',
 active:'Нет отказа',refused_non_target:'Нецелевой контакт',refused_do_not_call:'Запрет звонков',complete:'Завершить',retry:'Повторить попытку',callback_evening:'Перезвонить вечером',schedule_date:'Перезвонить по договорённости',manager_review:'Проверить вручную',
 string:'Текст',number:'Число',boolean:'Да или нет',enum:'Выбор из списка',datetime:'Дата и время'}
export const label=(key:string)=>names[key]||key||'—'
export const choices=(keys:string[])=>keys.map(id=>({id,name:label(id)}))
