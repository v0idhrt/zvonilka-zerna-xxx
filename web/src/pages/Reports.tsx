import { DisclosureSummary } from "@/components/ui/disclosure";
import {
  AreaChart,
  Area,
  ResponsiveContainer,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  PieChart,
  Pie,
  Cell,
} from "recharts";
import {
  ArrowRight,
  CalendarDays,
  Plus,
  Sparkles,
  TrendingUp,
  TrendingDown,
} from "@/components/ui/icons";
import { useDB, current } from "@/stores/useDB";
import {
  type Row,
  day,
  get,
  range,
  pct,
  fmt,
  ended,
  connected,
  live,
  sum,
  money,
  success,
  reasons,
  quotes,
  tips,
  stages,
  phrases,
  transcript,
  outcomes,
} from "@/entities/model";
import {
  B,
  PageActions,
  Ref,
  Switch,
  Select,
  Badge,
  useState,
  useTab,
  Info,
  Link,
  Empty,
} from "@/components/shared/common";
import { Grid } from "@/components/shared/Grid";
import { Campaigns } from "./Campaigns";
const periods = ["Сегодня", "7 дней", "14 дней", "30 дней"];
const nDays = (s: string) => parseInt(s) || 1;
function Period({ v, on }: { v: string; on: (s: string) => void }) {
  return (
    <label className="period">
      <CalendarDays size={16} />
      <Select label="Период" required opts={periods} v={v} on={on} />
    </label>
  );
}
const ratio = (a: number, b: number) => (b ? a / b : 0);
function metrics(rows: Row[]) {
  const arr = rows.filter(ended),
    ok = arr.filter(success),
    cost = sum(arr, "cost"),
    contacts = new Set(ok.map((c) => c.contact)).size,
    ids = new Set(arr.map((c) => c.id));
  return [
    arr.length,
    ok.length,
    rows.filter(live).length,
    Math.round(100 * ratio(arr.filter(connected).length, arr.length)),
    contacts,
    current().opportunities.filter((o) => ids.has(o.call)).length,
    cost,
    ratio(cost, contacts),
    ratio(sum(arr, "duration"), arr.length),
    ratio(cost, ok.length),
  ];
}
function KPI({
  rows,
  prev,
  more = false,
  extra = false,
}: {
  rows: Row[];
  prev: Row[];
  more?: boolean;
  extra?: boolean;
}) {
  const prior = metrics(prev);
  return (
    <div className="kpis">
      {metrics(rows)
        .map((v, i) => ({ v, i }))
        .slice(extra ? 4 : 0, more ? 10 : extra ? 8 : 4)
        .map(({ v, i }) => {
          const diff = prior[i] ? Math.round((v / prior[i] - 1) * 100) : null;
          return (
            <article key={i}>
              <div className="line">
                <span>
                  {
                    [
                      "Всего звонков",
                      "Успешные разговоры",
                      "Активные звонки",
                      "Дозвон",
                      "Квалиф. контакты",
                      "Возможности",
                      "Расходы на обзвон",
                      "Цена контакта",
                      "Ср. длительность",
                      "Цена разговора",
                    ][i]
                  }
                </span>
              </div>
              <div className="row">
                <strong>
                  {i === 3
                    ? v + "%"
                    : i === 8
                      ? Math.round(v) + " с"
                      : i >= 6
                        ? money(v)
                        : v.toLocaleString("ru")}
                </strong>
                {diff !== null ? (
                  <span className="delta" title="К предыдущему периоду">
                    {diff < 0 ? <TrendingDown /> : <TrendingUp />}
                    {Math.abs(diff)}%
                  </span>
                ) : i === 2 ? (
                  <Link className="now" to="/live">
                    В эфире
                  </Link>
                ) : (
                  <p>—</p>
                )}
              </div>
            </article>
          );
        })}
    </div>
  );
}
export function Trend({
  rows,
  n,
  mini = false,
}: {
  rows: Row[];
  n: number;
  mini?: boolean;
}) {
  const [mode, set] = useState(0);
  const data = range(n === 1 ? 12 : n).map((i) => {
    const date = day(i - n + 1),
      a = rows.filter((c) =>
        n === 1
          ? Math.floor(+c.created.slice(11, 13) / 2) === i
          : c.created.startsWith(date),
      );
    return {
      name:
        n === 1
          ? i * 2 + ":00"
          : new Date(date)
              .toLocaleDateString("ru", { day: "numeric", month: "short" })
              .replace(".", ""),
      all: [
        a.length,
        Math.round(ratio(a.filter(success).length, a.length) * 100),
        sum(a, "cost"),
        Math.round(ratio(a.filter(connected).length, a.length) * 100),
      ][mode],
      ok: a.filter(success).length,
    };
  });
  return (
    <article className="trend">
      <div className="line">
        <h2>
          {
            ["Динамика звонков", "Конверсия, %", "Расходы, ₽", "Дозвон, %"][
              mode
            ]
          }
        </h2>
        {!mini && (
          <Select
            required
            opts={["Звонки", "Конверсия", "Расходы", "Дозвон"]}
            label="Метрика"
            v={["Звонки", "Конверсия", "Расходы", "Дозвон"][mode]}
            on={(s) =>
              set(["Звонки", "Конверсия", "Расходы", "Дозвон"].indexOf(s))
            }
          />
        )}
      </div>
      {!mode && (
        <div className="row legend">
          <i />
          Всего звонков
          <i />
          Успешные
        </div>
      )}
      <div className="chart">
        <ResponsiveContainer>
          <AreaChart
            data={data}
            margin={{ top: 8, right: 15, left: -22, bottom: 0 }}
          >
            <defs>
              <linearGradient id="fillCalls" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="var(--c0)" stopOpacity={0.07} />
                <stop offset="100%" stopColor="var(--c0)" stopOpacity={0.01} />
              </linearGradient>
            </defs>
            <CartesianGrid
              vertical={false}
              strokeDasharray="4 4"
              stroke="var(--border)"
            />
            <XAxis
              dataKey="name"
              tickLine={false}
              axisLine={false}
              tickMargin={9}
              minTickGap={12}
            />
            <YAxis tickLine={false} axisLine={false} />
            <Tooltip />
            <Area
              type="monotone"
              dataKey="all"
              name={["Все звонки", "Конверсия", "Расходы", "Дозвон"][mode]}
              stroke="var(--c0)"
              strokeWidth={2}
              fill="url(#fillCalls)"
              isAnimationActive={false}
            />
            {!mode && (
              <Area
                type="monotone"
                dataKey="ok"
                name="Успешные"
                stroke="var(--c1)"
                strokeDasharray="5 5"
                strokeWidth={1.8}
                fill="none"
                isAnimationActive={false}
              />
            )}
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </article>
  );
}
function Charts({ rows, n }: { rows: Row[]; n: number }) {
  const data = ["Успешные", "Недозвон", "Отказ", "Перезвонить", "Прочие"].map(
    (name, i) => ({
      name,
      value: rows.filter(
        (c) =>
          (success(c)
            ? 0
            : (({ 4: 1, 3: 2, 2: 3 } as Record<number, number>)[
                outcomes.indexOf(c.status)
              ] ?? 4)) === i,
      ).length,
    }),
  );
  return (
    <div className="charts">
      <Trend rows={rows} n={n} />
      <article>
        <h2>Результаты звонков</h2>
        <div className="donut">
          <div className="donut-ring">
            <PieChart width={180} height={180}>
              <Pie
                data={data}
                innerRadius={65}
                outerRadius={87}
                paddingAngle={2}
                stroke="none"
                dataKey="value"
                isAnimationActive={false}
              >
                {data.map((x, i) => (
                  <Cell key={i} fill={"var(--c" + i + ")"} />
                ))}
              </Pie>
              <Tooltip />
            </PieChart>
            <div>
              <strong>{rows.length}</strong>
              <p>звонков</p>
            </div>
          </div>
          <div className="stack flex-1">
            {data.map((x, i) => (
              <div key={i} className="row legend">
                <i style={{ background: "var(--c" + i + ")" }} />
                {x.name}
                <b className="ml-auto">{pct(x.value, rows.length)}</b>
              </div>
            ))}
          </div>
        </div>
      </article>
    </div>
  );
}
function Insights({ rows, small = false }: { rows: Row[]; small?: boolean }) {
  const d = current();
  const items = d.insights
    .map((x, i) => {
      const arr = rows.filter((c) =>
          i % 6 === 0 ? c.status === outcomes[1] : c.reason,
        ),
        c = arr[i % Math.max(1, arr.length)];
      if (!c) return null;
      return (
        <div className="stack info" key={i}>
          <h3>
            {x.name} {get(d.companies, c.company).region}
          </h3>
          <span>
            {c.reason
              ? c.reason +
                " " +
                rows.filter((r) => r.reason === c.reason).length +
                " звонков"
              : c.product + " " + c.volume + " т"}
          </span>
          <p>
            {c.reason
              ? tips[reasons.indexOf(c.reason)]
              : "Уточните сроки отгрузки"}{" "}
            {fmt(c.created)}
          </p>
          <Ref
            k="calls"
            id={c.id}
            label={<>{get(d.companies, c.company).name} <ArrowRight className="inline-icon" size={16}/></>}
          />
        </div>
      );
    })
    .filter(Boolean);
  return (
    <article>
      <h2 className="row">
        <Sparkles size={18} /> AI-инсайты
      </h2>
      {items.length ? items.slice(0, small ? 3 : undefined) : <Empty />}
    </article>
  );
}
export function Dashboard() {
  const d = useDB((s) => s.d),
    [period, set] = useState("7 дней"),
    n = nDays(period),
    rows = d.calls.filter((c) => c.created >= day(1 - n)),
    prev = d.calls.filter(
      (c) => c.created >= day(1 - 2 * n) && c.created < day(1 - n),
    ),
    arr = rows.filter(ended);
  const events = [
    ...arr.slice(0, 8).map((c) => ({
      created: c.created,
      url: "/calls/" + c.id,
      name: get(d.companies, c.company).name + " " + c.status,
    })),
    ...d.notifications,
    ...d.history
      .filter((x) => x.kind === "campaigns")
      .map((x): Row => ({ ...x, url: "/campaigns/" + x.target })),
  ].sort((a, b) => b.created.localeCompare(a.created));
  return (
    <>
      <PageActions>
        <Period v={period} on={set} />
        <B asChild>
          <Link to="/campaigns/new">
            <Plus />
            Создать кампанию
          </Link>
        </B>
      </PageActions>
      <KPI rows={rows} prev={prev} />
      <Trend rows={arr} n={n} />
      <article className="campaigns-summary">
        <div className="line">
          <h2>Активные кампании</h2>
          <Link className="row ref" to="/campaigns">
            Все кампании <ArrowRight size={15} />
          </Link>
        </div>
        <Campaigns small />
      </article>
      <details className="more">
        <DisclosureSummary>Дополнительные показатели и события</DisclosureSummary>
        <KPI rows={rows} prev={prev} extra />{" "}
        <Link className="ref" to="/analytics">
          Все результаты звонков <ArrowRight className="inline-icon" size={16}/>
        </Link>
        <div className="two">
          <Insights rows={arr} small />
          <article>
            <h2>Последние события</h2>
            {events.slice(0, 8).map((x, i) => (
              <Link key={i} className="line info" to={x.url}>
                {x.name}
                <p>{fmt(x.created)}</p>
              </Link>
            ))}
          </article>
        </div>
      </details>
    </>
  );
}
function Analysis({ arr, old, tab }: { arr: Row[]; old: Row[]; tab: number }) {
  const d = current(),
    [selected, set] = useState(""),
    [step, pick] = useState(4);
  const refused = arr.filter((c) => c.reason);
  function examples(calls: Row[]) {
    return (
      <Grid
        rows={calls}
        cols={{
          Разговор: [
            (r) => <Ref k="calls" id={r.id} label={fmt(r.created)} />,
            (r) => r.created,
          ],
          Предприятие: [(r) => <Ref k="companies" id={r.company} />],
          Ответ: [(r) => transcript(r).at(-1)?.text],
          Результат: "status",
          Причина: "reason",
          Сценарий: [
            (r) => (
              <Link to={"/agents/" + r.agent + "?tab=3"}>Редактировать <ArrowRight className="inline-icon" size={16}/></Link>
            ),
          ],
        }}
      />
    );
  }
  function compare(group: string, values: string[], key: string) {
    return (
      <Grid
        compact
        rows={values.map((s, i) => {
          const a = arr.filter((c) => c[key] === s),
            b = a.filter((c) => +c.stage >= step);
          return {
            id: String(i),
            name: key === "campaign" ? get(d.campaigns, s).name : s,
            count: String(a.length),
            rate: pct(a.filter(success).length, a.length),
            reach: pct(a.filter(connected).length, a.length),
            time: Math.round(ratio(sum(a, "duration"), a.length)) + " с",
            refused: pct(a.filter((c) => c.reason).length, a.length),
            step: pct(b.filter((c) => +c.stage > step).length, b.length),
          };
        })}
        cols={{
          [group]: "name",
          Звонков: "count",
          Конверсия: "rate",
          Дозвон: "reach",
          Длительность: "time",
          Отказы: "refused",
          [stages[step] + " переход"]: "step",
        }}
      />
    );
  }
  if (tab === 1)
    return (
      <>
        <article>
          <h2>
            Причины отказов {refused.length} из {arr.length} (
            {pct(refused.length, arr.length)})
          </h2>
          <Grid
            compact
            rows={reasons.map((name, i) => {
              const count = arr.filter((c) => c.reason === name).length,
                prior = old.filter((c) => c.reason === name).length;
              return {
                id: String(i),
                name,
                count: String(count),
                share: pct(count, refused.length),
                delta: String(count - prior),
                example: quotes[i],
                tip: tips[i],
              };
            })}
            cols={{
              Причина: [
                (r) => (
                  <button className="ref" onClick={() => set(r.name)}>
                    {r.name}
                  </button>
                ),
                (r) => r.name,
              ],
              Количество: "count",
              Доля: "share",
              "Δ звонков": "delta",
              Пример: "example",
              Рекомендация: "tip",
            }}
          />
          <p>
            Новые причины {" "}
            {reasons
              .filter(
                (s) =>
                  refused.some((c) => c.reason === s) &&
                  !old.some((c) => c.reason === s),
              )
              .join(", ") || "нет"}
          </p>
        </article>
        <h2>{selected || "Все отказы"}</h2>
        {examples(refused.filter((c) => !selected || c.reason === selected))}
      </>
    );
  if (tab === 2) {
    const funnel = stages.map((name, i) => {
      const a = arr.filter(
          (c) => +c.stage >= i && (connected(c) || +c.stage > 0),
        ),
        b = a.filter((c) => +c.stage === i),
        bad = b.filter(
          (c) => c.reason || c.status === outcomes[7] || c.liveDrop,
        );
      const before = old.filter(
        (c) => +c.stage >= i && (connected(c) || +c.stage > 0),
      );
      return {
        id: String(i),
        name,
        phrase: transcript(a[0] || { id: "" })[i * 2 - 2]?.text || phrases[i],
        total: String(a.length),
        finish: String(b.length),
        bad: String(bad.length),
        drop: pct(bad.length, a.length),
        delta:
          (
            100 *
            (ratio(bad.length, a.length) -
              ratio(
                before.filter(
                  (c) =>
                    +c.stage === i &&
                    (c.reason || c.status === outcomes[7] || c.liveDrop),
                ).length,
                before.length,
              ))
          ).toFixed(1) + " п.п.",
        time:
          Math.round(
            ratio(
              a.reduce((s, c) => s + +c.duration / (+c.stage + 1), 0),
              a.length,
            ),
          ) + " с",
        rate: i === 6 ? "—" : pct(a.length - b.length, a.length),
        ok: String(b.length - bad.length),
        ref: String(b.filter((c) => c.reason).length),
        tech: String(b.filter((c) => c.status === outcomes[7]).length),
        hang: String(b.filter((c) => c.liveDrop).length),
      };
    });
    const stageCol = [
      (r: Row) => (
        <button className="ref" onClick={() => pick(+r.id)}>
          {r.name}
        </button>
      ),
      (r: Row) => +r.id,
    ] as const;
    const matches = arr.filter(
      (c) => +c.stage === step && (step || connected(c)),
    );
    const variants = funnel.slice(1).flatMap((r) => {
      const i = +r.id,
        groups = new Map<string, Row[]>();
      for (const c of arr.filter((x) => +x.stage >= i)) {
        const phrase = c["phrase" + (i - 1)] || phrases[i];
        groups.set(phrase, [...(groups.get(phrase) || []), c]);
      }
      return [...groups].map(([phrase, calls], j) => {
        const bad = calls.filter(
          (c) =>
            +c.stage === i &&
            (c.reason || c.liveDrop || c.status === outcomes[7]),
        );
        const earlier = old.filter(
          (x) =>
            +x.stage >= i && (x["phrase" + (i - 1)] || phrases[i]) === phrase,
        );
        const fraction = ratio(
          earlier.filter(
            (c) =>
              +c.stage === i &&
              (c.reason || c.liveDrop || c.status === outcomes[7]),
          ).length,
          earlier.length,
        );
        return {
          ...r,
          id: r.id + "-" + j,
          step: r.id,
          phrase,
          total: String(calls.length),
          bad: String(bad.length),
          drop: pct(bad.length, calls.length),
          delta: earlier.length
            ? (100 * (ratio(bad.length, calls.length) - fraction)).toFixed(1) +
              " п.п."
            : "—",
          example: (bad[0] || calls[0]).id,
        };
      });
    });
    return (
      <>
        <article>
          <h2>Воронка сценария</h2>
          <p>
            Время этапов оценено по длительности диалога. Нормальные завершения
            исключены из отсева.
          </p>
          <Grid
            compact
            rows={funnel}
            cols={{
              Этап: [...stageCol],
              Дошли: "total",
              Завершили: "finish",
              Отсев: "drop",
              "Ср. время": "time",
              Далее: "rate",
              Норма: "ok",
              Отказ: "ref",
              Сброс: "hang",
              Обрыв: "tech",
            }}
          />
        </article>
        <article>
          <h2>Проблемные реплики</h2>
          <Grid
            compact
            rows={variants}
            cols={{
              Этап: [
                (r) => (
                  <button className="ref" onClick={() => pick(+r.step)}>
                    {r.name}
                  </button>
                ),
                (r) => r.name,
              ],
              Пример: [(r) => <Ref k="calls" id={r.example} />],
              Формулировка: "phrase",
              Использований: "total",
              Прерываний: "bad",
              Доля: "drop",
              Динамика: "delta",
            }}
          />
        </article>
        <article>
          <h2>
            {stages[step]} {matches.length}
          </h2>
          {funnel[step].phrase}
          <p>
            AI {" "}
            {matches[0]?.reason
              ? tips[reasons.indexOf(matches[0].reason)]
              : "Сократите вопрос и проверьте удобство разговора"}
          </p>
          {examples(matches)}
        </article>
        <article>
          <h2>Сравнение версий</h2>
          {compare(
            "Версия",
            [...new Set(arr.map((c) => c.version))],
            "version",
          )}
        </article>
      </>
    );
  }
  if (tab === 3) {
    const opp = d.opportunities
      .filter((o) => arr.some((c) => c.id === o.call))
      .map((o): Row => ({ ...o, region: get(d.companies, o.company).region }));
    return (
      <>
        <article>
          <h2>
            Предложения {opp.length} {sum(opp, "volume")} т
          </h2>
          <p>
            Только данные этой выборки обзвона. Оценка всего рынка недоступна.
          </p>
          {["region", "product"].map((k) => (
            <Info
              key={k}
              data={Object.fromEntries(
                [...new Set(opp.map((o) => o[k]))].map((s) => [
                  s,
                  opp.filter((o) => o[k] === s).length,
                ]),
              )}
            />
          ))}
          <Grid
            rows={opp}
            cols={{
              Регион: "region",
              Культура: "product",
              "Цена, ₽/т": "price",
              "Объём, т": "volume",
              До: "due",
              Источник: [(r) => <Ref k="calls" id={r.call} />],
            }}
          />
        </article>
        <p>
          Заинтересованы {arr.filter((c) => c.status === outcomes[1]).length}{" "}
          против {old.filter((c) => c.status === outcomes[1]).length} ранее
        </p>
        <Info
          data={Object.fromEntries(
            reasons.map((x) => [
              x,
              refused.filter((c) => c.reason === x).length,
            ]),
          )}
        />
      </>
    );
  }
  if (tab === 4) return <Insights rows={arr} />;
  return (
    <article>
      <h2>Сравнение кампаний</h2>
      {compare(
        "Кампания",
        [...new Set(arr.map((c) => c.campaign))],
        "campaign",
      )}
      <h2>По времени суток</h2>
      <Info
        data={Object.fromEntries(
          ["Утро", "День", "Вечер"].map((x, i) => {
            const a = arr.filter(
              (c) => Math.floor(+c.created.slice(11, 13) / 6) === i + 1,
            );
            return [
              x,
              a.length +
                " звонков " +
                pct(a.filter(success).length, a.length) +
                " успешных",
            ];
          }),
        )}
      />
      <Info
        data={Object.fromEntries(
          outcomes.map((s) => [s, arr.filter((c) => c.status === s).length]),
        )}
      />
    </article>
  );
}
export function Analytics({ campaign }: { campaign?: string }) {
  const d = useDB((s) => s.d),
    [period, set] = useState("7 дней"),
    [f, filter] = useState<Record<string, string>>({
      campaign: campaign || "",
    }),
    [tab, select] = useTab(),
    [local, change] = useState(0),
    n = nDays(period),
    i = campaign ? local : tab;
  const rows = d.calls.filter((c) =>
    Object.keys(f).every(
      (k) => !f[k] || (c[k] || get(d.companies, c.company)[k]) === f[k],
    ),
  );
  const arr = rows.filter((c) => c.created >= day(1 - n)),
    old = rows.filter(
      (c) => c.created >= day(1 - 2 * n) && c.created < day(1 - n),
    );
  return (
    <>
      <div className="row">
        <Period v={period} on={set} />
        {["campaign", "agent", "region", "kind"].map((k, j) =>
          campaign && !j ? null : (
            <Select
              key={k}
              label={["Кампания", "Оператор", "Регион", "Сегмент"][j]}
              opts={
                j === 0
                  ? d.campaigns
                  : j === 1
                    ? d.agents
                    : [...new Set(d.companies.map((r) => r[k]).filter(Boolean))]
              }
              v={f[k]}
              on={(v) => filter({ ...f, [k]: v })}
            />
          ),
        )}
      </div>
      <Switch
        items={[
          "Операционная",
          "Причины отказов",
          "Сценарии и реплики",
          "Бизнес-аналитика",
          "AI-инсайты",
        ]}
        value={i}
        on={campaign ? change : select}
      />
      <p>
        {fmt(day(1 - n))} — {fmt(day())} {arr.filter(ended).length}{" "}
        завершённых звонков
      </p>
      {!i && (
        <>
          <KPI more rows={arr} prev={old} />
          <Charts rows={arr.filter(ended)} n={n} />
        </>
      )}
      <Analysis
        key={i}
        arr={arr.filter(ended)}
        old={old.filter(ended)}
        tab={i}
      />
    </>
  );
}
