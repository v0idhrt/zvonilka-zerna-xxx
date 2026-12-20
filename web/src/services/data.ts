import {demo} from "@/mocks/demo"
import {migrate} from "@/mocks/templates"
import {
  type DB,
  type Key,
  type Row,
  date,
  uid,
  get,
  live,
  audience,
  outcomes,
} from "@/entities/model";
import { seed, callData } from "@/mocks/seed";
import { toast } from "sonner";
const storage = "agro-demo-v1";
interface Repository {
  load(): DB;
  save(d: DB): boolean;
  reset(): void;
}
export const repository: Repository = {
  load() {
    try {
      const raw=localStorage.getItem(storage);
      if (!raw) return demo();
      const db = migrate(JSON.parse(raw));
      // Update only known generated names in existing demo workspaces.
      const names = ["Закупка пшеницы Юг", "Подсолнечник 2026", "Кукуруза Поволжье",
        "Ячмень Алтай", "Соя Черноземье", "Рапс Юг", "Пшеница Повторный контакт"];
      for (const campaign of db.campaigns) {
        if (!/^k[0-6]$/.test(campaign.id)) continue;
        const name = names[Number(campaign.id.slice(1))];
        const clean = (row?: Row | {name?: string}) => {
          if (row?.name?.replace(" \u00b7 ", " ") === name) row.name = name;
        };
        clean(campaign);
        clean(db.voice.drafts[campaign.id]);
        for (const version of db.voice.versions) {
          if (version.config.id === campaign.id) clean(version.config);
        }
      }
      return db;
    } catch {
      return demo();
    }
  },
  save(d) {
    try {
      localStorage.setItem(storage, JSON.stringify(d));return true;
    } catch {
      toast.error("Недостаточно места для локального сохранения");return false;
    }
  },
  reset() {
    window.dispatchEvent(new Event("resetVoice"));localStorage.removeItem("sim");
    localStorage.removeItem(storage);
    location.assign("/campaigns");
  },
};
export function update(d: DB, k: Key, r: Row): DB {
  const old = get(d[k], r.id);
  const item: Row = {
    created: date(),
    ...(old.id ? old : {}),
    ...r,
    updated: date(),
    id: r.id || uid(),
  };
  const db = {
    ...d,
    [k]: old.id
      ? d[k].map((x) => (x.id === item.id ? item : x))
      : [item, ...d[k]],
  };
  if (k === "contacts" && item.consent !== old.consent)
    db.consents = [
      { id: uid(), contact: item.id, name: item.consent, created: date() },
      ...d.consents,
    ];
  if (k === "agents" && old.id && old.scenario !== item.scenario) {
    db.versions = [{ ...old, id: uid(), agent: old.id }, ...d.versions];
    item.version = String(+old.version + 1);
  }
  if (k !== "assistant" && k !== "notifications")
    db.history = [
      {
        id: uid(),
        created: date(),
        company: item.company || (k === "companies" ? item.id : ""),
        target: item.id,
        kind: k,
        name:
          (old.id ? "Изменено " : "Создано ") +
          (item.name ||
            (
              { calls: "Звонок", telephony: "Телефония" } as Record<
                string,
                string
              >
            )[k] ||
            "") +
          (item.status ? " " + item.status : ""),
      },
      ...d.history,
    ].slice(0, 500);
  const name = !old.id
    ? (
        {
          tasks: "Новая задача",
          opportunities: "Новая закупочная возможность",
        } as Partial<Record<Key, string>>
      )[k]
    : k === "campaigns" && old.status !== item.status
      ? "Кампания " + item.status
      : "";
  if (name && d.settings[5].name === "Да")
    db.notifications = [
      {
        id: uid(),
        name,
        created: date(),
        status: "Новое",
        url: "/" + k + (k === "campaigns" ? "/" : "?id=") + item.id,
      },
      ...d.notifications,
    ];
  return db;
}
export function finish(c: Row): Row {
  return {
    ...c,
    live: "",
    attention: "",
    status: c.manager
      ? outcomes[8]
      : +c.stage >= 5
        ? outcomes[0]
        : +c.stage
          ? outcomes[2]
          : outcomes[4],
    cost: String(Math.ceil(+c.duration / 12)),
    updated: date(),
  };
}
export function dial(d: DB, c: Row) {
  const calls = d.calls.filter((x) => x.campaign === c.id);
  if (
    d.calls.filter(live).length >= +d.telephony[0].lines ||
    calls.filter(live).length >= +c.parallel
  )
    return d;
  const t = audience(d, c).find(
    (t) =>
      !calls.some((x) => x.contact === t.id) &&
      !d.calls.some((x) => x.live && x.contact === t.id),
  );
  if (!t) return d;
  return {
    ...d,
    calls: [
      {
        ...callData(d, c, t, d.calls.length, outcomes[0], date()),
        id: uid(),
        version: get(d.agents, c.agent).version,
        status: "Соединение",
        live: "1",
        duration: "0",
        stage: "0",
      },
      ...d.calls,
    ],
  };
}
export function tick(d: DB, n: number) {
  let db = {
    ...d,
    calls: d.calls.map((c) => {
      if (!c.live) return c;
      const duration = String(+c.duration + 1);
      const stage = Math.min(6, Math.floor(+duration / 18) + 1);
      if (!c.manager && +duration > 115) return finish(c);
      return {
        ...c,
        duration,
        stage: +duration < 4 ? "0" : String(stage),
        status: c.manager
          ? "Перехвачен"
          : +duration < 4
            ? "Соединение"
            : "Разговор",
        attention:
          !c.manager && stage === 4 && +c.volume > 300
            ? "Запрошен менеджер"
            : "",
      };
    }),
  };
  if (n % 10 === 0)
    for (const c of d.campaigns.filter(
      (c) => !c.archived && c.status === "Активна",
    )) {
      const calls = db.calls.filter((x) => x.campaign === c.id);
      const spent = calls.reduce((a, x) => a + (Number(x.cost) || 0), 0);
      if (c.budget && spent >= Number(c.budget)) {
        db = update(db, "campaigns", { id: c.id, status: "Остановлена" });
        continue;
      }
      const done = new Set(calls.map((x) => x.contact));
      if (!calls.some(live) && audience(db, c).every((t) => done.has(t.id))) {
        db = update(db, "campaigns", { id: c.id, status: "Завершена" });
        continue;
      }
      db = dial(db, c);
    }
  if (d.settings[5].name === "Да")
    for (const call of db.calls.filter(
      (x) => x.live && x.attention && !get(d.calls, x.id).attention,
    )) {
      db.notifications = [
        {
          id: uid(),
          name: "Нужен перехват",
          status: "Новое",
          url: "/live?id=" + call.id,
          created: date(),
        },
        ...db.notifications,
      ];
    }
  return db;
}
