export interface Row {
  id: string;
  [key: string]: string;
}
export interface Entity extends Row {
  created: string;
  updated: string;
  name: string;
  status: string;
}
export interface Company extends Entity {
  inn: string;
  region: string;
  district: string;
  owner: string;
}
export interface Contact extends Entity {
  company: string;
  phone: string;
  consent: string;
}
export interface Campaign extends Entity {
  agent: string;
  audience: string;
  goal: string;
}
export interface CampaignContact extends Row {
  campaign: string;
  contact: string;
}
export interface Agent extends Entity {
  voice: string;
  scenario: string;
}
export interface Scenario extends Entity {
  agent: string;
  version: string;
}
export interface ScenarioStep extends Row {
  name: string;
  goal: string;
  instruction: string;
  condition: string;
  ending: string;
}
export interface Call extends Entity, CampaignContact {
  company: string;
  agent: string;
  duration: string;
  stage: string;
  version: string;
}
export interface CallEvent extends Row {
  call: string;
  time: string;
}
export interface TranscriptMessage extends CallEvent {
  speaker: string;
  text: string;
}
export interface ExtractedField extends Row {
  source: string;
  value: string;
}
export interface Opportunity extends Entity {
  company: string;
  contact: string;
  call: string;
  volume: string;
  price: string;
}
export interface Task extends Entity {
  company: string;
  campaign: string;
  call: string;
  due: string;
}
export interface Notification extends Entity {
  url: string;
}
export interface Insight extends Entity {
  segment: string;
  call: string;
}
export interface AssistantConversation extends Entity {
  messages: string;
}
export interface AssistantMessage extends Row {
  question: string;
  answer: string;
}
export interface User extends Entity {
  role: string;
}
export interface Organization extends Entity {
  inn: string;
}
export interface PhoneNumber extends Entity {
  provider: string;
}
export interface ConsentRecord extends Entity {
  contact: string;
}
export const keys = [
  "companies",
  "contacts",
  "opportunities",
  "tasks",
  "campaigns",
  "calls",
  "agents",
  "notifications",
  "assistant",
  "settings",
  "telephony",
  "history",
  "insights",
  "versions",
  "consents",
] as const;
export type Key = (typeof keys)[number];
export type DB = Record<Key, Row[]> & {voice:import('./voice').Voice};
export const uid = () => crypto.randomUUID();
export const range = (n: number) => Array.from({ length: n }, (_, i) => i);
export const date = (n = 0) =>
  new Date(Date.now() + n * 86400000 - new Date().getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 19);
export const day = (n = 0) => date(n).slice(0, 10);
export const duration = (s: number) =>
  [Math.floor(s / 60), s % 60].map((v) => String(v).padStart(2, "0")).join(":");
const ISO_DATE_RE =
  /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?(Z|[+-]\d{2}:?\d{2})?)?$/;
const RU_DATE_RE =
  /^(\d{2})\.(\d{2})\.(\d{4})(?:\s+(\d{2}):(\d{2})(?::(\d{2}))?)?$/;
export function fmt(v?: string): string {
  if (!v) return "—";
  const s = v.trim();
  if (!s) return "—";
  const ru = RU_DATE_RE.exec(s);
  if (ru) {
    return `${ru[1]}.${ru[2]}.${ru[3]} ${ru[4] || "00"}:${ru[5] || "00"}:${ru[6] || "00"}`;
  }
  const m = ISO_DATE_RE.exec(s);
  if (m) {
    if (m[7]) {
      const d = new Date(s);
      if (!Number.isNaN(d.getTime())) {
        const pad = (n: number) => String(n).padStart(2, "0");
        return `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
      }
    }
    return `${m[3]}.${m[2]}.${m[1]} ${m[4] || "00"}:${m[5] || "00"}:${m[6] || "00"}`;
  }
  return s;
}
export const fmtIfIsoDate = (v: string) =>
  ISO_DATE_RE.test(v.trim()) ? fmt(v) : v;
export const owners = ["Алексей Смирнов", "Ольга Белова", "Илья Соколов"];
export const outcomes = [
  "Успешный разговор",
  "Заинтересован",
  "Перезвонить позже",
  "Отказ",
  "Недозвон",
  "Занято",
  "Автоответчик",
  "Ошибка связи",
  "Переведён на менеджера",
];
export const reasons = [
  "Не устраивает цена",
  "Нет продукции",
  "Неактуальное предложение",
  "Другой контрагент",
  "Нет времени",
  "Недоверие",
  "Нет транспорта",
];
export const quotes = [
  "За такую цену мы не готовы продавать.",
  "Уже всё продали.",
  "Сейчас это неактуально.",
  "У нас договор с другим покупателем.",
  "Мне некогда, извините.",
  "Не сообщаю данные по телефону.",
  "Машин для вывоза нет.",
];
export const tips = [
  "Уточните встречную цену",
  "Уточните сроки нового урожая",
  "Пересмотрите сегмент",
  "Узнайте дату окончания договора",
  "Предложите удобное время",
  "Представьтесь и отправьте реквизиты",
  "Предложите самовывоз",
];
export const stages = [
  "Соединение",
  "Приветствие",
  "Цель звонка",
  "Квалификация",
  "Обсуждение условий",
  "Дальнейшие действия",
  "Целевой результат",
];
export const phrases = [
  "Связь установлена",
  "Добрый день! Отдел закупок. Удобно говорить?",
  "Обсуждаем закупку урожая. Рассмотрите предложение?",
  "Какой объём есть на продажу?",
  "Обсудим цену за тонну?",
  "Можем направить условия?",
  "Спасибо, передам информацию менеджеру.",
];
export const products = [
  "Пшеница",
  "Подсолнечник",
  "Кукуруза",
  "Ячмень",
  "Соя",
  "Рапс",
];
export const oppStates = [
  "Новая",
  "Требует проверки",
  "Квалифицирована",
  "В работе",
  "Ожидает повторного контакта",
  "Реализована",
  "Закрыта",
];
export const taskStates = ["К выполнению", "В работе", "Выполнена"];
export const taskTypes = [
  "Повторный звонок",
  "Проверка извлечённых данных",
  "Связаться с предприятием",
  "Проверить предложение",
  "Обработать возможность",
  "Произвольная задача",
];
export const active = (r: Row) => !r.archived;
export const get = (rows: Row[], id: string): Row =>
  rows.find((x) => x.id === id) ?? { id: "", name: "—" };
export const live = (c: Row) => !!c.live;
export const ended = (c: Row) => !live(c);
export const success = (c: Row) =>
  [0, 1, 8].some((i) => outcomes[i] === c.status);
export const connected = (c: Row) =>
  success(c) || [outcomes[2], outcomes[3]].includes(c.status);
export const pct = (a: number, b: number) =>
  Math.round((100 * a) / (b || 1)) + "%";
export const sum = (rows: Row[], key: string) =>
  rows.reduce((a, c) => a + (Number(c[key]) || 0), 0);
export const money = (n: number) => Math.round(n).toLocaleString("ru") + " ₽";
export const next = (c: Row) =>
  c.status === outcomes[3]
    ? tips[reasons.indexOf(c.reason)]
    : success(c)
      ? "Проверить предложение"
      : "Перезвонить";
export const audience = (d: DB, c: Row) =>
  d.contacts.filter(
    (t) =>
      active(t) &&
      c.audience?.split(",").includes(t.id) &&
      !!get(d.companies, t.company).id &&
      active(get(d.companies, t.company)) &&
      t.consent === "Да" &&
      t.status === "Доступен" &&
      !d.telephony[0]?.stop?.split(/[ ,;\n]+/).includes(t.phone),
  );
export function transcript(c: Row): TranscriptMessage[] {
  if (+c.stage < 1) return [];
  return stages.slice(1, +c.stage + 1).flatMap((_, i) => {
    const end = i + 1 === +c.stage;
    const answer =
      c["answer" + i] ||
      (end && c.reason
        ? quotes[reasons.indexOf(c.reason)]
        : end && c.status === outcomes[2]
          ? "Перезвоните завтра."
          : [
              "Да, слушаю.",
              "Да, какие условия?",
              c.product + ", около " + c.volume + " тонн.",
              "Хотим " + c.price + " рублей за тонну.",
              "Да, отправьте предложение.",
              "До свидания!",
            ][i]);
    return [c["phrase" + i] || phrases[i + 1], answer].map((text, j) => ({
      id: c.id + "-" + i + j,
      call: c.id,
      speaker: j ? "Контакт" : c.manager && i >= +c.manager ? "Менеджер" : "AI",
      text,
      time: String(Math.floor(((2 * i + j) * +c.duration) / (2 * +c.stage))),
    }));
  });
}
