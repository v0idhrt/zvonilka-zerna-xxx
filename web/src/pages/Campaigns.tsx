import { ArrowRight } from "@/components/ui/icons";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  type Row,
  get,
  active,
  ended,
  audience,
  connected,
  success,
  sum,
  pct,
  money,
  products,
  fmt,
  uid,
  day,
} from "@/entities/model";
import {
  B,
  PageActions,
  Panel,
  Editor,
  type Fields,
  Ref,
  Switch,
  Select,
  Badge,
  useState,
  useTab,
  Info,
  Link,
  Empty,
  Input,
} from "@/components/shared/common";
import { Grid, type Cols } from "@/components/shared/Grid";
import { Import } from "@/features/import";
import { useDB, commit, current, save } from "@/stores/useDB";
import { update, dial } from "@/services/data";
import { Calls, Live } from "./Calls";
import { Analytics } from "./Reports";
import {
  Plus,
  Ellipsis,
  Pause,
  Play,
  ArrowUpRight,
} from "@/components/ui/icons";
import { toast } from "sonner";
function launch(c: Row) {
  const db = update(current(), "campaigns", { ...c, status: "Активна" });
  if (!audience(db, c).length) {
    toast.error("Нет доступных контактов");
    return false;
  }
  commit(dial(db, c), "Кампания запущена");
  return true;
}
function Actions({ r }: { r: Row }) {
  const [open, set] = useState(false),
    nav = useNavigate();
  const running = r.status === "Активна";
  const stop = (status: string) => {
    if (confirm(status + " подтвердить?")) {
      save("campaigns", { id: r.id, status });
      set(false);
    }
  };
  return (
    <div className="row">
      <B
        variant="outline"
        size="sm"
        title={running ? "Пауза" : "Запустить"}
        onClick={() =>
          running
            ? save("campaigns", { id: r.id, status: "На паузе" })
            : launch(r)
        }
      >
        {running ? <Pause /> : <Play />}
      </B>
      <B size="sm" variant="ghost" title="Действия" onClick={() => set(true)}>
        <Ellipsis />
      </B>
      {open && (
        <Panel title={r.name} close={() => set(false)}>
          <B onClick={() => nav("/campaigns/new?edit=" + r.id)}>
            Редактировать
          </B>
          <B
            variant="outline"
            onClick={() => {
              save("campaigns", {
                ...r,
                id: uid(),
                name: r.name + " копия",
                status: "Черновик",
                created: day(),
              });
              set(false);
            }}
          >
            Дублировать
          </B>
          <B variant="outline" onClick={() => stop("Завершена")}>
            Завершить
          </B>
          <B variant="outline" onClick={() => stop("Остановлена")}>
            Остановить
          </B>
          <B
            variant="destructive"
            onClick={() => {
              if (confirm("Архивировать?")) {
                save("campaigns", { id: r.id, archived: "1" });
                nav("/campaigns");
              }
            }}
          >
            Архивировать
          </B>
        </Panel>
      )}
    </div>
  );
}
export function Campaigns({ small = false }: { small?: boolean }) {
  const d = useDB((s) => s.d);
  const rows = d.campaigns
    .filter(active)
    .filter((r) => !small || r.status === "Активна")
    .map((r): Row => {
      const arr = d.calls.filter((c) => ended(c) && c.campaign === r.id),
        total = audience(d, r),
        ids = new Set(arr.map((c) => c.contact)),
        done = total.filter((t) => ids.has(t.id)).length;
      return {
        ...r,
        total: String(total.length),
        done: String(done),
        progress: pct(done, total.length),
        reach: pct(arr.filter(connected).length, arr.length),
        eff: pct(arr.filter(success).length, arr.length),
        cost: money(sum(arr, "cost")),
        ok: String(arr.filter(success).length),
        opp: String(
          d.opportunities.filter((o) => get(d.calls, o.call).campaign === r.id)
            .length,
        ),
      };
    });
  if (small)
    return (
      <div className="campaign-list">
        {!rows.length && <Empty />}
        {rows.map((r) => (
          <Link key={r.id} className="summary-row" to={"/campaigns/" + r.id}>
            <span>{r.name}</span>
            <span>
              {r.done} из {r.total}
            </span>
            <b>{r.progress}</b>
            <ArrowUpRight size={16} />
          </Link>
        ))}
      </div>
    );
  const extra: Cols = {
    Цель: "goal",
    Оператор: [
      (r) => <Ref k="agents" id={r.agent} />,
      (r) => get(d.agents, r.agent).name,
    ],
    Дозвон: "reach",
    Результативность: "eff",
    Расходы: "cost",
    Создана: [(r) => fmt(r.created), (r) => r.created],
  };
  return (
    <>
      <Grid
        actions={
          <B asChild>
            <Link to="/campaigns/new">
              <Plus />
              Создать кампанию
            </Link>
          </B>
        }
        rows={rows}
        compact={small}
        cols={{
          Кампания: [(r) => <Ref k="campaigns" id={r.id} />, (r) => r.name],
          Статус: [(r) => <Badge s={r.status} />, (r) => r.status],
          Прогресс: [
            (r) => <span className="row">{r.progress}</span>,
            (r) => parseInt(r.progress),
          ],
          Обработано: [(r) => r.done + " / " + r.total, (r) => +r.done],
          ...extra,
          Действия: [(r) => <Actions r={r} />],
        }}
      />
    </>
  );
}
function Audience({ rows }: { rows: Row[] }) {
  return (
    <Grid
      rows={rows}
      cols={{
        Контакт: "name",
        Телефон: "phone",
        Предприятие: [
          (r) => <Ref k="companies" id={r.company} />,
          (r) => get(current().companies, r.company).name,
        ],
        Разрешение: "consent",
      }}
    />
  );
}
export function Wizard() {
  const [p] = useSearchParams(),
    d = useDB((s) => s.d),
    nav = useNavigate(),
    [step, set] = useState(0),
    [test, run] = useState(false);
  const [r, change] = useState<Row>(() =>
    get(d.campaigns, p.get("edit") || "").id
      ? get(d.campaigns, p.get("edit")!)
      : {
          id: uid(),
          name: "",
          goal: "Закупка продукции",
          product: products[0],
          agent: d.agents.find(active)?.id || "",
          scenario: "Основной",
          audience: d.contacts.map((t) => t.id).join(","),
          parallel: "3",
          attempts: "3",
          interval: "60",
          budget: "20000",
          start: "09:00",
          end: "18:00",
          launch: day(),
          tone: "Деловой",
          questions: "Объём, цена, срок продажи",
          condition: "Исчерпана база",
        },
  );
  const [region, reg] = useState(""),
    [kind, seg] = useState(""),
    [q, search] = useState("");
  const contacts = audience(d, r).filter((t) => {
    const b = get(d.companies, t.company);
    return (
      (!region || region === b.region) &&
      (!kind || kind === b.kind) &&
      b.name.toLowerCase().includes(q.toLowerCase())
    );
  });
  const fields: Fields[] = [
    {
      name: ["Название"],
      goal: ["Цель"],
      product: ["Продукция", products],
      result: ["Ожидаемый результат", undefined, true],
      description: ["Описание", "textArea", true],
    },
    {},
    {
      agent: ["AI-оператор", d.agents.filter(active)],
      scenario: ["Сценарий", ["Основной", "Повторный контакт"]],
      tone: ["Тон общения"],
      variables: ["Переменные", undefined, true],
      questions: ["Вопросы", "textArea"],
    },
    {
      launch: ["Дата запуска", "date"],
      start: ["Начало", "time"],
      end: ["Окончание", "time"],
      parallel: ["Одновременные звонки", "number"],
      attempts: ["Попытки", "number"],
      interval: ["Интервал, мин", "number"],
      budget: ["Бюджет, ₽", "number"],
      condition: ["Условие завершения"],
    },
  ];
  const a = get(d.agents, r.agent);
  return (
    <>
      <PageActions
        desc={
          "Шаг " +
          (step + 1) +
          " из 5 " +
          [
            "Основная информация",
            "Аудитория",
            "AI-оператор",
            "Настройки обзвона",
            "Проверка и запуск",
          ][step]
        }
      />
      <article className="max-w-4xl">
        {step === 1 ? (
          <>
            <div className="row">
              <Select
                label="База"
                opts={[
                  { id: "all", name: "Все предприятия" },
                  ...(r.base === "import"
                    ? [{ id: "import", name: "Импортированные контакты" }]
                    : []),
                  ...d.campaigns,
                ]}
                on={(id) =>
                  change({
                    ...r,
                    base: id,
                    audience:
                      id === "all"
                        ? d.contacts.map((t) => t.id).join(",")
                        : get(d.campaigns, id).audience,
                  })
                }
                v={r.base || "all"}
              />
              <Import
                on={(ids) => {
                  change({ ...r, audience: ids.join(","), base: "import" });
                  reg("");
                  seg("");
                  search("");
                }}
              />
            </div>
            <p>
              Колонки файла — Название, ИНН, Регион, Контакт, Телефон, Согласие
              (Да/Нет). Недоступные и без разрешения исключаются.
            </p>
            <div className="row">
              <Input
                placeholder="Название предприятия"
                value={q}
                onChange={(e) => search(e.target.value)}
              />
              {["region", "kind"].map((k, i) => (
                <Select
                  key={k}
                  opts={[
                    ...new Set(d.companies.map((x) => x[k]).filter(Boolean)),
                  ]}
                  label={i ? "Сегмент" : "Регион"}
                  v={i ? kind : region}
                  on={i ? seg : reg}
                />
              ))}
            </div>
            <Audience rows={contacts} />
            <B
              disabled={!contacts.length}
              onClick={() => {
                change({ ...r, audience: contacts.map((t) => t.id).join(",") });
                set(2);
              }}
            >
              Далее
            </B>
          </>
        ) : step < 4 ? (
          <Editor
            key={step}
            r={r}
            fields={fields[step]}
            label="Далее"
            submit={(x) => {
              change(x);
              set(step + 1);
            }}
          />
        ) : (
          <>
            <Info
              data={{
                Название: r.name,
                Цель: r.goal,
                Аудитория: contacts.length,
                Оператор: a.name,
                Сценарий: r.scenario + " " + r.questions,
                Расписание: r.launch + " " + r.start + " – " + r.end,
                Линии: r.parallel,
                Бюджет: r.budget + " ₽",
              }}
            />
            <B variant="outline" onClick={() => run(true)}>
              Тестовый звонок
            </B>
            {test && (
              <div className="bubble">
                {a.name} {JSON.parse(a.scenario || "[]")[0]?.instruction}
                <p>Контакт Да, слушаю. Готовы обсудить условия.</p>
              </div>
            )}
            <B
              onClick={() => {
                if (confirm("Подтвердить запуск?") && launch(r))
                  nav("/campaigns/" + r.id);
              }}
            >
              Запустить кампанию
            </B>
            <B
              variant="outline"
              onClick={() => {
                save("campaigns", {
                  ...r,
                  status:
                    r.launch > day() ? "Запланирована" : r.status || "Черновик",
                });
                nav("/campaigns/" + r.id);
              }}
            >
              Сохранить без запуска
            </B>
          </>
        )}
        {step > 0 && (
          <B
            variant="ghost"
            onClick={() => {
              set(step - 1);
              run(false);
            }}
          >
            Назад
          </B>
        )}
      </article>
    </>
  );
}
export function Campaign() {
  const id = useParams().id!,
    d = useDB((s) => s.d),
    r = get(d.campaigns, id),
    [tab, set] = useTab();
  if (!r.id) return <Empty />;
  const calls = d.calls.filter((c) => c.campaign === id && ended(c));
  return (
    <>
      <PageActions desc={r.status + " " + r.goal}>
        <Actions r={r} />
      </PageActions>
      <Switch
        items={[
          "Обзор",
          "Аудитория",
          "Активные звонки",
          "Результаты",
          "Аналитика",
          "Сценарий",
          "Настройки",
        ]}
        value={tab}
        on={set}
      />
      {
        [
          <article>
            <Info
              data={{
                Аудитория: audience(d, r).length,
                Звонки: calls.length,
                Дозвон: pct(calls.filter(connected).length, calls.length),
                Расходы: money(sum(calls, "cost")),
                Оператор: <Ref k="agents" id={r.agent} />,
              }}
            />
          </article>,
          <Audience rows={audience(d, r)} />,
          <Live campaign={id} />,
          <Calls campaign={id} />,
          <Analytics campaign={id} />,
          <article>
            <h2>{r.scenario}</h2>
            {r.questions}
            <Link to={"/agents/" + r.agent + "?tab=3"}>
              Редактировать сценарий <ArrowRight className="inline-icon" size={16}/>
            </Link>
          </article>,
          <article>
            <Info
              data={{
                Часы: r.start + " – " + r.end,
                Линии: r.parallel,
                Бюджет: r.budget,
                Попытки: r.attempts,
                Интервал: r.interval,
              }}
            />
            <Link to={"/campaigns/new?edit=" + id}>Редактировать <ArrowRight className="inline-icon" size={16}/></Link>
          </article>,
        ][tab]
      }
    </>
  );
}
