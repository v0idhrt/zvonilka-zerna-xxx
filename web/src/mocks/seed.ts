import {
  type DB,
  type Row,
  keys,
  range,
  day,
  date,
  owners,
  outcomes,
  products,
  reasons,
  phrases,
  stages,
  taskStates,
  taskTypes,
  oppStates,
  get,
  success,
} from "@/entities/model";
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
export function callData(
  d: DB,
  c: Row,
  t: Row,
  i: number,
  status: string,
  created: string,
): Row {
  const reason =
    status === outcomes[3] ? reasons[i % 10 < 4 ? 0 : 1 + (i % 6)] : "";
  const stage = reason
    ? [4, 3, 2, 2, 1, 1, 4][reasons.indexOf(reason)]
    : status === outcomes[2]
      ? 2 + (i % 3)
      : status === outcomes[7]
        ? 1
        : success({ id: "", status })
          ? 6
          : 0;
  const agent = get(d.agents, c.agent);
  return {
    id: "z" + i,
    created,
    updated: created,
    contact: t.id,
    company: t.company,
    campaign: c.id,
    agent: c.agent,
    version:
      agent.version === "2" && i % 3 === 0 && i < 2000 ? "1" : agent.version,
    product: c.product,
    price: String(
      [15500, 36500, 14300, 12600, 39000, 41000][products.indexOf(c.product)] +
        (i % 11) * 100,
    ),
    volume: String(80 + (i % 29) * 20),
    status,
    reason,
    liveDrop: status === outcomes[2] && i % 5 === 0 ? "1" : "",
    stage: String(stage),
    duration: String(stage ? stage * (10 + (i % 21)) : 0),
    cost: String(stage ? Math.ceil((stage * (10 + (i % 21))) / 12) : 0),
    ...Object.fromEntries(
      JSON.parse(agent.scenario).map((s: Row, j: number) => [
        "phrase" + j,
        j === 3 && i % 3 === 0 && i < 2000
          ? "Какая цена вас устроит?"
          : s.instruction,
      ]),
    ),
  };
}
export function seed(): DB {
  const d = Object.fromEntries(keys.map((k) => [k, []])) as unknown as DB;
  function row(id: string, name: string, status = "", n = 0) {
    return { id, name, status, created: date(n), updated: date(n) };
  }
  d.settings = [
    {
      ...row("profile", owners[0]),
      role: "Руководитель закупок",
      email: "alex@example.test",
    },
    { ...row("org", "Агро Закупки"), inn: "0000000000" },
    {
      ...row("users", "Сотрудники"),
      users: owners.join(", "),
      roles: "Руководитель, менеджер, аналитик",
    },
    { ...row("custom", "Качество зерна") },
    { ...row("dict", products.join(", ")) },
    { ...row("alerts", "Да") },
    { ...row("integration", "Отключены") },
    { ...row("ui", "Обычная") },
  ];
  d.telephony = [
    {
      ...row("phone", "+70000000001", "Подключён"),
      provider: "Агро Связь • Demo",
      lines: "20",
      start: "09:00",
      end: "18:00",
      record: "Да",
      mark: "Проверен",
      stop: "",
      consent: "Обязательно",
    },
  ];
  const regions = [
    "Краснодарский край",
    "Ростовская обл.",
    "Ставропольский край",
    "Воронежская обл.",
    "Белгородская обл.",
    "Алтайский край",
  ];
  d.companies = range(120).map((i) => ({
    ...row(
      "b" + i,
      ["ООО", "КФХ", "АО"][i % 3] +
        " «" +
        [
          "Золотая нива",
          "АгроВектор",
          "Колос",
          "Рассвет",
          "Степь",
          "Донские поля",
          "АгроСоюз",
          "Урожай",
          "ЗерноТрейд",
          "Луговое",
          "Родные земли",
          "Нива",
        ][i % 12] +
        [
          "",
          " Плюс",
          " Юг",
          " Агро",
          " Поле",
          " Групп",
          " Восток",
          " Ресурс",
          " Центр",
          " Сервис",
        ][Math.floor(i / 12)] +
        "»",
      "Активно",
      -100,
    ),
    inn: String(2300000000 + i * 813),
    region: regions[i % 6],
    district: [
      "Каневской",
      "Азовский",
      "Шпаковский",
      "Аннинский",
      "Ровеньский",
      "Павловский",
    ][i % 6],
    kind: ["Ферма", "Холдинг", "Кооператив"][Math.floor(i / 5) % 3],
    product: products[Math.floor(i / 7) % 6],
    owner: owners[i % 3],
  }));
  d.contacts = range(192).map((i) => ({
    ...row(
      "t" + i,
      ["Андрей", "Игорь", "Роман", "Пётр", "Сергей", "Николай", "Олег", "Иван"][
        i % 8
      ] +
        " " +
        [
          "Зорин",
          "Миронов",
          "Озеров",
          "Семенов",
          "Луговой",
          "Котов",
          "Волков",
          "Рыбаков",
          "Мельников",
          "Орлов",
          "Полевой",
          "Грачёв",
          "Кузнецов",
        ][i % 13],
      i > 187 ? "Недоступен" : "Доступен",
      -95,
    ),
    company: "b" + (i % 120),
    role: i >= 120 ? "Агроном" : "Директор",
    phone: "+70000000" + String(1000 + i),
    consent: i > 181 ? "Нет" : "Да",
  }));
  d.consents = d.contacts.map((t) => ({
    ...row("p" + t.id, t.consent),
    contact: t.id,
  }));
  d.agents = ["Анна", "Михаил", "Дарья", "Виктор", "Елена"].map((name, i) => ({
    ...row("a" + i, name, "Готов", -7 - i),
    voice: name,
    goal: [
      "Первичный контакт",
      "Закупка зерна",
      "Проверка объёмов",
      "Квалификация",
      "Повторный контакт",
    ][i],
    scenario: defaults(),
    version: "2",
    speed: "1",
    prompt: "Представьтесь, уточните наличие продукции и условия продажи.",
    tone: "Деловая",
    fields: "[]",
  }));
  d.campaigns = [
    "Закупка пшеницы Юг",
    "Подсолнечник 2026",
    "Кукуруза Поволжье",
    "Ячмень Алтай",
    "Соя Черноземье",
    "Рапс Юг",
    "Пшеница Повторный контакт",
    "Масличные культуры",
  ].map((name, i) => ({
    ...row(
      "k" + i,
      name,
      [
        "Активна",
        "Активна",
        "Активна",
        "На паузе",
        "Завершена",
        "Остановлена",
        "Черновик",
        "Запланирована",
      ][i],
      -70 + i,
    ),
    product: products[i % 6],
    agent: "a" + (i % 5),
    goal: "Уточнить объёмы и цены",
    audience: d.contacts
      .slice(0, 182)
      .map((t) => t.id)
      .join(","),
    parallel: "4",
    attempts: "3",
    budget: "25000",
    start: "09:00",
    end: "18:00",
    interval: "60",
    scenario: "Основной",
  }));
  let s = 122;
  const random = (n: number) =>
    Math.floor(((s = (s * 16807) % 2147483647) / 2147483647) * n);
  for (let j = 59; j >= 0; j--) {
    const count = j < 7 ? [35, 26, 43, 31, 23, 36, 18][j] : 12 + random(21);
    for (let l = 0; l < count; l++) {
      const i = d.calls.length,
        k = random(j < 5 ? 3 : 6),
        t = d.contacts[(random(88 + k * 14) + k * 19) % 182];
      const status =
        outcomes[
          [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 3, 3, 4, 4, 4, 5, 6, 7, 8][random(19)]
        ];
      d.calls.unshift(
        callData(
          d,
          d.campaigns[k],
          t,
          i,
          status,
          day(-j) +
            "T" +
            String(8 + Math.floor((l / count) * 10)).padStart(2, "0") +
            ":" +
            String(l % 60).padStart(2, "0") +
            ":" +
            String((i * 17) % 60).padStart(2, "0"),
        ),
      );
    }
  }
  d.opportunities = d.calls
    .filter((c) => c.status === outcomes[1])
    .map((c, i) => ({
      ...row("o" + i, "Предложение поставщика", oppStates[i % 7]),
      created: c.created,
      call: c.id,
      company: c.company,
      contact: c.contact,
      product: c.product,
      volume: c.volume,
      price: c.price,
      owner: owners[i % 3],
      due: day(7 - (i % 12)),
    }));
  d.tasks = d.opportunities.slice(0, 42).map((o, i) => ({
    ...row("task" + i, taskTypes[i % 6], taskStates[i % 3]),
    created: o.created,
    opportunity: o.id,
    company: o.company,
    call: o.call,
    campaign: get(d.calls, o.call).campaign,
    due: day((i % 10) - 2),
    owner: o.owner,
    priority: i % 4 ? "Обычный" : "Высокий",
  }));
  range(7).forEach((i) =>
    d.calls.unshift({
      ...callData(
        d,
        d.campaigns[i % 3],
        d.contacts[i],
        2000 + i,
        outcomes[0],
        date(),
      ),
      status: i === 0 ? "Соединение" : "Разговор",
      live: "1",
      stage: String(i),
      duration: String(18 * i),
      attention: i === 4 ? "Запрошен менеджер" : "",
    }),
  );
  const events = [
    "Новая закупочная возможность",
    "Нужен перехват",
    "Новая задача",
    "Срок повторного звонка",
    "Кампания завершена",
    "Кампания остановлена",
    "Снижение конверсии",
    "Новая причина отказа",
    "Превышен лимит расходов",
    "Ошибка AI-оператора",
  ];
  d.notifications = range(24).map((i) => ({
    ...row("n" + i, events[i % 10], i < 4 ? "Новое" : "Прочитано", -i / 5),
    url: [
      "/opportunities?id=o" + i,
      "/live?id=z2004",
      "/tasks?id=task" + i,
      "/tasks?id=task0",
      "/campaigns/k4",
      "/campaigns/k5",
      "/analytics",
      "/analytics?tab=1",
      "/campaigns/k5",
      "/agents/a0",
    ][i % 10],
  }));
  d.insights = range(12).map((i) => {
    const c = d.calls.filter(
      (c) => !c.live && (i % 6 === 0 ? c.status === outcomes[1] : c.reason),
    )[i];
    return {
      ...row(
        "i" + i,
        [
          "Новая возможность",
          "Проблема кампании",
          "Снижение эффективности",
          "Поведение аудитории",
          "Повторный отказ",
          "Ошибка оператора",
        ][i % 6],
      ),
      call: c.id,
      segment: get(d.companies, c.company).region,
    };
  });
  d.assistant = [
    "Как сегодня идёт обзвон?",
    "Основные причины отказов",
    "Эффективность кампаний",
  ].map((name, i) => ({
    ...row("chat" + i, name),
    messages: JSON.stringify([{ id: "m" + i, question: name }]),
  }));
  return d;
}
