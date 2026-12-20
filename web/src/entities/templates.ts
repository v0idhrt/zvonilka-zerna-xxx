import { date, uid, keys, products, stages, phrases, type DB, type Row } from "@/entities/model";
import type {
  BusinessRule,
  CampaignConfig,
  CampaignVersion,
  SchemaField,
  Scenario,
  ScenarioNode,
  Voice,
} from "@/entities/voice";

export const defaults = () =>
  JSON.stringify(
    stages.slice(1).map((name, i) => ({
      id: "s" + i,
      name,
      goal: name,
      instruction: phrases[i + 1],
      condition: "Ответ получен",
      ending: "Отказ",
    })),
  );

export function basic(name = "Новый сценарий"): Scenario {
  const nodes: ScenarioNode[] = ["Начало", "Диалог", "Завершение"].map((name, i) => ({
    name,
    id: uid(),
    type: name as ScenarioNode["type"],
    x: 80,
    y: 40 + i * 125,
    text: ["", "Здравствуйте! Удобно сейчас говорить?", "Спасибо за разговор!"][i],
  }));
  return {
    id: uid(),
    name,
    nodes,
    edges: nodes.slice(1).map((n, i) => ({
      id: uid(),
      source: nodes[i].id,
      target: n.id,
      label: "",
    })),
  };
}

export function blank(id = uid() as string): CampaignConfig {
  return {
    id,
    name: "",
    description: "",
    expected: "",
    goal: "",
    agent: "",
    contacts: [],
    scenario: basic(),
    schema: { fields: [], groups: [] },
    funnel: [],
    rules: [],
    knowledge: [],
    tools: [],
    profile: "phone",
    start: "00:00",
    end: "23:59",
    zone: "Europe/Moscow",
    parallel: 2,
    attempts: 3,
    interval: 60,
    schedule: "",
    stop: "",
  };
}

export function field(
  name = "Новое поле",
  type: SchemaField["type"] = "string",
  example = "",
): SchemaField {
  return { id: uid(), name, type, example };
}

export function template(agro: boolean): CampaignConfig {
  const c = blank();
  const key = agro ? "agro" : "lead";
  c.name = agro ? "Менеджер по закупкам сельхозпродукции" : "Квалификация потенциальных клиентов";
  c.goal = agro ? "Уточнить наличие и условия продажи" : "Выяснить потребность и срок принятия решения";
  c.expected = agro ? "Предложения поставщиков" : "Заинтересованные клиенты";
  c.knowledge = [key];
  c.tools = agro ? ["prices"] : [];
  c.schema.fields = (
    agro
      ? ["Предприятие", "Профиль", "Готовность продавать", "Срок контакта"]
      : ["Имя", "Компания", "Потребность", "Бюджет", "Срок принятия решения", "Заинтересованность"]
  ).map((n) => field(n, n === "Бюджет" ? "number" : "string"));
  if (agro)
    c.schema.groups = [
      {
        id: "offers",
        name: "Позиции",
        fields: ["Культура", "Объём", "Цена", "Валюта", "НДС", "Качество", "Отгрузка", "Актуальность"].map(
          (n, i) => field(n, i === 1 || i === 2 ? "number" : "string"),
        ),
      },
    ];
  c.funnel = (
    agro
      ? ["Нецелевой", "Целевой без товара", "Будет продавать позже", "Перезвонить вечером", "Есть товар — узнаём цены"]
      : ["Нецелевой", "Не заинтересован", "Требуется повторный контакт", "Заинтересован", "Передать менеджеру"]
  ).map((name, i) => ({
    name,
    id: key + i,
    color: ["#71717a", "#b45309", "#2563eb", "#0d9488", "#15803d"][i],
    final: i === 0 || i === 4,
  }));
  const s = (c.scenario = basic(c.name));
  s.id = key;
  const [start, hello, end] = s.nodes;
  const node = (
    type: ScenarioNode["type"],
    name: string,
    x: number,
    y: number,
    text = "",
    resource = "",
  ) => {
    const n = { id: uid(), name, type, x, y, text, resource };
    s.nodes.push(n);
    return n;
  };
  const edge = (a: ScenarioNode, b: ScenarioNode, label = "") =>
    s.edges.push({ id: uid(), source: a.id, target: b.id, label });
  s.edges.pop();
  const branch = node("Условие", "Квалификация", 80, 290, c.goal + "?");
  edge(hello, branch);
  end.y = 970;
  const reject = node("Отказ", "Запрет звонков", -420, 480);
  const later = node("Перезвон", "Уточнить дату", -170, 480, "Когда вам перезвонить?");
  const info = node("Знания", "Справочник", 330, 480, "", key);
  edge(branch, reject, "не звоните");
  edge(branch, later, "перезвон");
  edge(branch, end, "нецелевой");
  edge(branch, end, agro ? "нет товара" : "не интересно");
  if (agro) edge(branch, later, "позже");
  edge(branch, info, "иначе");
  edge(reject, end);
  edge(later, end);
  const collect = node(
    "Сбор данных",
    c.expected,
    330,
    620,
    agro ? "Назовите культуры, объёмы и цены" : "Какая у вас потребность и бюджет?",
  );
  edge(info, collect);
  if (agro) {
    const api = node("API", "Сверка цен", 330, 780, "", "prices");
    edge(collect, api);
    edge(api, end, "успех");
    edge(api, end, "ошибка");
  } else edge(collect, end);
  c.rules = ["нецелевой", agro ? "нет товара" : "не интересно", "позже", "перезвон", ""].map(
    (v, i): BusinessRule => ({
      id: uid(),
      priority: 10 - i,
      join: "AND",
      conditions: v ? [{ field: "intent", op: "содержит", value: v }] : [],
      actions: [
        { kind: "Этап", value: c.funnel[!agro && i === 3 ? 2 : !agro && i === 4 ? 3 : i].id },
        ...(i === 0 ? [{ kind: "Нецелевой", value: "" }] : []),
        ...(i === 2 || i === 3 ? [{ kind: "Перезвон", value: "" }] : []),
      ],
    }),
  );
  return c;
}

export function snapshot(d: DB, c: CampaignConfig): CampaignVersion {
  const agent = d.agents.find((a) => a.id === c.agent)!;
  const profile = d.telephony.find((t) => t.id === c.profile)!;
  const phone = c.useVoximplant
    ? { ...profile, provider: "Voximplant RU", name: c.number || "", numbers: "" }
    : profile;
  return structuredClone({
    id: uid(),
    created: date(),
    config: c,
    agent,
    phone,
    knowledge: d.voice.knowledge.filter((k) => c.knowledge.includes(k.id)),
    tools: d.voice.tools.filter((t) => c.tools.includes(t.id)),
  });
}

export function emptyDatabase(): DB {
  const now = date();
  const d = Object.fromEntries(keys.map((k) => [k, []])) as unknown as DB;
  d.settings = [
    { id: "profile", name: "", role: "", email: "", status: "", created: now, updated: now },
    { id: "org", name: "ЮгАгро", inn: "", status: "", created: now, updated: now },
    { id: "users", name: "Сотрудники", users: "", roles: "", status: "", created: now, updated: now },
    { id: "custom", name: "Качество зерна", status: "", created: now, updated: now },
    { id: "dict", name: products.join(", "), status: "", created: now, updated: now },
    { id: "alerts", name: "Да", status: "", created: now, updated: now },
    { id: "integration", name: "Отключены", status: "", created: now, updated: now },
    { id: "ui", name: "Обычная", status: "", created: now, updated: now },
  ];
  const voice: Voice = {
    format: 2,
    lists: [{ id: "base", name: "Поставщики", contacts: [], updated: now }],
    scenarios: [],
    published: [],
    knowledge: [],
    tools: [],
    versions: [],
    drafts: {},
    queue: [],
    attempts: {},
    results: [],
    refusals: [],
  };
  d.voice = voice;
  return d;
}
