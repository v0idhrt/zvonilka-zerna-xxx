import { ArrowRight } from "@/components/ui/icons";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useEffect } from "react";
import { useDB, save, toggle } from "@/stores/useDB";
import {
  get,
  type Row,
  live,
  ended,
  fmt,
  day,
  outcomes,
  reasons,
  stages,
  next,
  transcript,
  duration,
  audience,
} from "@/entities/model";
import { finish } from "@/services/data";
import {
  B,
  PageActions,
  Panel,
  Ref,
  Switch,
  Select,
  Badge,
  useState,
  Info,
  Link,
  Empty,
  Input,
  Editor,
} from "@/components/shared/common";
import { Grid } from "@/components/shared/Grid";
import { Create } from "./CRM";
import {
  Headphones,
  PhoneOff,
  Play,
  Pause,
  AudioLines,
} from "@/components/ui/icons";
export function Calls({ campaign }: { campaign?: string }) {
  const d = useDB((s) => s.d),
    [p] = useSearchParams(),
    [f, set] = useState<Record<string, string>>({
      campaign: campaign || p.get("campaign") || "",
      reason: p.get("reason") || "",
      status: p.get("status") || "",
    });
  const opts = {
    campaign: d.campaigns,
    agent: d.agents,
    status: outcomes,
    region: [...new Set(d.companies.map((x) => x.region))],
    length: ["< минуты", "≥ минуты"],
    opp: ["С возможностью", "Без возможности"],
    reason: reasons,
  };
  const rows = d.calls.filter(ended).filter(
    (c) =>
      (!f.from || c.created >= f.from) &&
      (!f.to || c.created.slice(0, 10) <= f.to) &&
      Object.keys(opts).every(
        (k) =>
          !f[k] ||
          f[k] ===
            (
              {
                region: get(d.companies, c.company).region,
                length: opts.length[+(+c.duration >= 60)],
                opp: opts.opp[+!d.opportunities.some((o) => o.call === c.id)],
              } as Record<string, string>
            )[k] ||
          f[k] === c[k],
      ),
  );
  return (
    <>
      <Grid
        filterCount={
          Object.values(f).filter(Boolean).length - (campaign ? 1 : 0)
        }
        tools={
          <>
            {["from", "to"].map((k, i) => (
              <label key={k}>
                {i ? "По" : "С"}{" "}
                <input
                  type="date"
                  value={f[k] || ""}
                  onChange={(e) => set({ ...f, [k]: e.target.value })}
                />
              </label>
            ))}
            {Object.entries(opts).map(([k, v], i) =>
              campaign && i === 0 ? null : (
                <Select
                  key={k}
                  label={
                    [
                      "Кампания",
                      "Оператор",
                      "Результат",
                      "Регион",
                      "Длительность",
                      "Возможность",
                      "Причина отказа",
                    ][i]
                  }
                  opts={v}
                  v={f[k]}
                  on={(x) => set({ ...f, [k]: x })}
                />
              ),
            )}
            <B
              variant="ghost"
              onClick={() => set({ campaign: campaign || "" })}
            >
              Сбросить
            </B>
          </>
        }
        rows={rows}
        cols={{
          "Дата и время": [
            (r) => <Ref k="calls" id={r.id} label={fmt(r.created)} />,
            (r) => r.created,
          ],
          Предприятие: [
            (r) => <Ref k="companies" id={r.company} />,
            (r) => get(d.companies, r.company).name,
          ],
          Контакт: [
            (r) => <Ref k="contacts" id={r.contact} />,
            (r) => get(d.contacts, r.contact).name,
          ],
          Результат: [(r) => <Badge s={r.status} />, (r) => r.status],
          Длительность: [(r) => duration(+r.duration), (r) => +r.duration],
          Кампания: [
            (r) => <Ref k="campaigns" id={r.campaign} />,
            (r) => get(d.campaigns, r.campaign).name,
          ],
          Оператор: [
            (r) => <Ref k="agents" id={r.agent} />,
            (r) => get(d.agents, r.agent).name,
          ],
          Далее: [next, next],
          "Цена, ₽": "cost",
        }}
      />
    </>
  );
}
function Dialogues({ c }: { c: Row }) {
  const [time, seek] = useState(0),
    [speed, set] = useState("1"),
    [playing, play] = useState(false),
    [q, search] = useState("");
  useEffect(() => {
    if (!playing) return;
    const id = setInterval(
      () => seek((t) => Math.min(+c.duration, t + 1)),
      1000 / +speed,
    );
    return () => clearInterval(id);
  }, [playing, speed, c.duration]);
  useEffect(() => {
    if (time >= +c.duration) play(false);
  }, [time, c.duration]);
  const msgs = transcript(c),
    idx = msgs.reduce((a, m, i) => (+m.time <= time ? i : a), -1);
  const fields = [
    { id: "product", name: "Культура", value: c.product, index: 5 },
    { id: "volume", name: "Объём", value: c.volume + " т", index: 5 },
    { id: "price", name: "Цена", value: c.price + " ₽/т", index: 7 },
  ].filter((x) => msgs[x.index]?.text.includes(c[x.id]));
  return (
    <>
      <article>
        <h2>Транскрипция</h2>
        {!c.live && (
          <>
            <p>Демоплеер без звука</p>
            <div className="row">
              <B
                disabled={!+c.duration}
                onClick={() => {
                  if (time >= +c.duration) seek(0);
                  play(!playing);
                }}
              >
                {playing ? <Pause /> : <Play />}
              </B>
              {duration(time)}
              <input
                className="flex-1 min-w-16"
                type="range"
                min={0}
                max={c.duration}
                value={time}
                onChange={(e) => seek(+e.target.value)}
              />
              {duration(+c.duration)}
              <Select
                required
                opts={["0.5", "1", "1.5", "2"]}
                v={speed}
                on={set}
                label="Скорость"
              />
            </div>
          </>
        )}
        <Input
          placeholder="Поиск в разговоре"
          value={q}
          onChange={(e) => search(e.target.value)}
        />
        {msgs.map(
          (m, i) =>
            m.text.toLowerCase().includes(q.toLowerCase()) && (
              <button
                key={i}
                id={"msg" + i}
                onClick={() => seek(+m.time)}
                className={
                  "bubble " +
                  (i % 2 ? "reply " : "") +
                  (i === idx ? "focusmsg" : "")
                }
              >
                <p>
                  {m.speaker} {duration(+m.time)}
                </p>
                {m.text}
              </button>
            ),
        )}
        {!msgs.length && <Empty />}
      </article>
      <article>
        <h2>Извлечённые данные</h2>
        <Grid
          compact
          rows={fields.map((x) => ({ ...x, index: String(x.index) }))}
          cols={{
            Поле: "name",
            Значение: "value",
            Проверка: [
              (r) => (
                <button
                  className="ref"
                  onClick={() =>
                    save("calls", {
                      id: c.id,
                      ["ok" + r.id]: c["ok" + r.id] ? "" : "1",
                    })
                  }
                >
                  {c["ok" + r.id] ? "Проверено" : "Проверить"}
                </button>
              ),
            ],
            Источник: [
              (r) => {
                const i = +r.index;
                return (
                  <button
                    className="ref"
                    onClick={() => {
                      search("");
                      seek(+msgs[i].time);
                      setTimeout(
                        () =>
                          document
                            .getElementById("msg" + i)
                            ?.scrollIntoView({ block: "center" }),
                        50,
                      );
                    }}
                  >
                    {duration(+msgs[i].time)}
                  </button>
                );
              },
            ],
          }}
        />
      </article>
    </>
  );
}
export function Call() {
  const id = useParams().id!,
    d = useDB((s) => s.d),
    c = get(d.calls, id);
  if (!c.id) return <Empty />;
  const initial = { call: id, company: c.company, campaign: c.campaign };
  return (
    <>
      <PageActions
        desc={fmt(c.created) + " " + duration(+c.duration) + " " + c.status}
      >
        <Create kind="tasks" initial={initial} label="Создать задачу" />
        <Create
          kind="tasks"
          initial={{ ...initial, name: "Повторный звонок" }}
          label="Перезвонить"
        />
      </PageActions>
      <div className="two">
        <div className="stack">
          <article>
            <Info
              data={{
                Предприятие: <Ref k="companies" id={c.company} />,
                Контакт: <Ref k="contacts" id={c.contact} />,
                Кампания: <Ref k="campaigns" id={c.campaign} />,
                Оператор: (
                  <Link to={"/agents/" + c.agent + "?tab=3"}>
                    {get(d.agents, c.agent).name} Сценарий v{c.version}
                  </Link>
                ),
              }}
            />
          </article>
          <article>
            <h2>AI-резюме</h2>
            <p>
              {c.status} {stages[+c.stage]}
            </p>
            <Info
              data={{
                Потребности:
                  +c.stage >= 4 ? "Продажа " + c.product : "Не уточнены",
                Договорённости:
                  +c.stage >= 5
                    ? "Отправить условия"
                    : c.status === outcomes[2]
                      ? "Перезвонить"
                      : "Нет",
                Возражения: c.reason,
                "Следующий шаг": next(c),
              }}
            />
            {d.opportunities
              .filter((o) => o.call === id)
              .map((o) => (
                <Ref key={o.id} k="opportunities" id={o.id} />
              ))}
            <Create
              kind="opportunities"
              initial={{
                ...initial,
                contact: c.contact,
                price: c.price,
                volume: c.volume,
                product: c.product,
              }}
            />
          </article>
          <article>
            <h2>Результат и заметки</h2>
            <Editor
              r={c}
              fields={{
                status: ["Результат", outcomes],
                reason: ["Причина отказа", reasons, true],
                note: ["Заметка", "textArea", true],
              }}
              submit={(r) =>
                save("calls", {
                  ...r,
                  ...Object.fromEntries(
                    transcript(c)
                      .filter((_, i) => i % 2 === 1)
                      .map((m, i) => ["answer" + i, m.text]),
                  ),
                  liveDrop: r.status === outcomes[2] ? r.liveDrop || "" : "",
                  reason:
                    r.status === outcomes[3] ? r.reason || reasons[0] : "",
                })
              }
            />
          </article>
        </div>
        <div className="stack">
          <Dialogues c={c} />
        </div>
      </div>
    </>
  );
}

export function Live({ campaign }: { campaign?: string }) {
  const { d, sim } = useDB(),
    [view, mode] = useState(0),
    [p, set] = useSearchParams(),
    [listen, tune] = useState(""),
    nav = useNavigate();
  const rows = d.calls
      .filter(live)
      .filter((r) => !campaign || r.campaign === campaign),
    c = get(d.calls, p.get("id") || "");
  function open(id: string) {
    p.set("id", id);
    set(p);
  }
  function controls(r: Row) {
    return (
      <div className="row">
        <B
          variant="outline"
          title="Прослушать"
          onClick={() => {
            open(r.id);
            tune(listen === r.id ? "" : r.id);
          }}
        >
          <Headphones />
          {listen === r.id ? "Стоп" : "Слушать"}
        </B>
        <B
          disabled={!!r.manager}
          onClick={() =>
            save(
              "calls",
              {
                id: r.id,
                manager: r.stage,
                status: "Перехвачен",
                attention: "",
              },
              "Управление у менеджера",
            )
          }
        >
          {r.manager ? "Перехвачен" : "Перехватить"}
        </B>
        <B
          variant="destructive"
          title="Завершить"
          onClick={() => {
            if (confirm("Завершить звонок?")) {
              save("calls", finish(r));
              nav("/calls/" + r.id);
            }
          }}
        >
          <PhoneOff />
        </B>
      </div>
    );
  }
  const queue = d.campaigns
    .filter((x) => x.status === "Активна" && (!campaign || x.id === campaign))
    .reduce((a, x) => {
      const used = new Set(
        d.calls.filter((z) => z.campaign === x.id).map((z) => z.contact),
      );
      return a + audience(d, x).filter((t) => !used.has(t.id)).length;
    }, 0);
  const connecting = rows.filter((r) => !+r.stage).length;
  return (
    <>
      <PageActions desc="Мониторинг AI-операторов симуляция">
        <Switch items={["Карточки", "Таблица"]} value={view} on={mode} />
        <B variant="outline" onClick={toggle}>
          {sim ? <Pause /> : <Play />}
          {sim ? "Пауза симуляции" : "Включить симуляцию"}
        </B>
      </PageActions>
      <div className="metrics">
        {[
          "В разговоре",
          "Соединение",
          "В очереди",
          "Свободно линий",
          "Нужно внимание",
        ].map((s, i) => (
          <article key={s}>
            <p>{s}</p>
            <strong>
              {
                [
                  rows.length - connecting,
                  connecting,
                  queue,
                  +(d.telephony[0]?.lines || 0) - d.calls.filter(live).length,
                  rows.filter((r) => r.attention).length,
                ][i]
              }
            </strong>
          </article>
        ))}
      </div>
      {view ? (
        <Grid
          rows={rows}
          cols={{
            Предприятие: [
              (r) => (
                <button className="ref" onClick={() => open(r.id)}>
                  {get(d.companies, r.company).name}
                </button>
              ),
              (r) => get(d.companies, r.company).name,
            ],
            Статус: "status",
            Время: [(r) => duration(+r.duration), (r) => +r.duration],
            Этап: [(r) => stages[+r.stage]],
            Внимание: "attention",
            Действия: [controls],
          }}
        />
      ) : (
        <div className="cards">
          {rows.map((r) => (
            <article key={r.id}>
              <div className="line">
                <Ref k="companies" id={r.company} />
                <span className="row">
                  <AudioLines size={16} />
                  {duration(+r.duration)}
                </span>
              </div>
              <button
                className="stack text-left flex-1"
                onClick={() => open(r.id)}
              >
                <p>
                  {get(d.contacts, r.contact).name} {" "}
                  {get(d.companies, r.company).region}
                </p>
                <span>
                  {get(d.campaigns, r.campaign).name} {" "}
                  {get(d.agents, r.agent).name}
                </span>
                <span>
                  <Badge s={r.status} /> {stages[+r.stage]}
                </span>
                {transcript(r)
                  .slice(-2)
                  .map((m) => (
                    <span key={m.id}>
                      {m.speaker} {m.text}
                    </span>
                  ))}
                {+r.stage >= 3 && (
                  <b>
                    {r.product} {r.volume} т
                  </b>
                )}
                <b className="err">{r.attention}</b>
                <span className="ref">Транскрипция <ArrowRight className="inline-icon" size={16}/></span>
              </button>
              {controls(r)}
            </article>
          ))}
          {!rows.length && <Empty />}
        </div>
      )}
      {c.id && (
        <Panel
          side
          title={get(d.companies, c.company).name}
          close={() => open("")}
        >
          {c.live ? (
            <>
              <Ref k="companies" id={c.company} />
              <p>
                {c.status} {duration(+c.duration)} {stages[+c.stage]}
              </p>
              {controls(c)}
              {listen === c.id && <p>Мониторинг реплик демо без звука</p>}
              <Dialogues c={c} />
            </>
          ) : (
            <Ref
              k="calls"
              id={c.id}
              label="Звонок завершён открыть результат"
            />
          )}
        </Panel>
      )}
    </>
  );
}
