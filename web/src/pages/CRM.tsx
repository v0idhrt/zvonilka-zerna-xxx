import { useParams, useSearchParams } from "react-router-dom";
import {
  type Row,
  get,
  owners,
  products,
  oppStates,
  taskTypes,
  taskStates,
  active,
  ended,
  fmt,
  next,
  day,
  uid,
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
} from "@/components/shared/common";
import { Grid, type Cols } from "@/components/shared/Grid";
import { Import } from "@/features/import";
import { save, current, commit, useDB } from "@/stores/useDB";
import { update } from "@/services/data";
import { Pencil, Plus, Check, Archive } from "@/components/ui/icons";
import { toast } from "sonner";
import { useEffect } from "react";
type Kind = "companies" | "contacts" | "tasks" | "opportunities";
const names = {
  companies: "Предприятие",
  contacts: "Контакт",
  tasks: "Задача",
  opportunities: "Возможность",
};
function Watch({
  company,
  set,
}: {
  company: string;
  set: (s: string) => void;
}) {
  useEffect(() => set(company), [company, set]);
  return null;
}
function Edit({ kind, r, close }: { kind: Kind; r: Row; close: () => void }) {
  const d = current(),
    [co, setCo] = useState(r.company);
  const company: Fields = {
      company: ["Предприятие", d.companies.filter(active)],
    },
    owner: Fields = { owner: ["Ответственный", owners] },
    due: Fields = { due: ["Срок", "date"] };
  const calls = d.calls
    .filter((x) => x.company === co && ended(x))
    .map((c) => ({ ...c, name: fmt(c.created) + " " + c.status }));
  const links: Fields = { call: ["Исходный звонок", calls, true] };
  const fields: Record<Kind, Fields> = {
    companies: {
      name: ["Название"],
      inn: ["ИНН", undefined, true],
      region: ["Регион"],
      district: ["Район", undefined, true],
      kind: ["Тип", ["Ферма", "Холдинг", "Кооператив"]],
      product: ["Направление", products, true],
      ...owner,
      status: ["Статус", ["Активно", "На проверке"]],
    },
    contacts: {
      name: ["ФИО"],
      ...company,
      role: ["Должность"],
      phone: ["Телефон", "tel"],
      extra: ["Доп. телефон", "tel", true],
      status: ["Статус", ["Доступен", "Недоступен"]],
      consent: ["Разрешение на обзвон", ["Да", "Нет"]],
    },
    tasks: {
      name: ["Задача"],
      type: ["Тип", taskTypes],
      ...company,
      ...links,
      campaign: ["Кампания", d.campaigns, true],
      ...owner,
      ...due,
      priority: ["Приоритет", ["Высокий", "Обычный", "Низкий"]],
      status: ["Статус", taskStates],
      note: ["Описание", "textArea", true],
    },
    opportunities: {
      name: ["Тип возможности"],
      ...company,
      contact: ["Контакт", d.contacts.filter((t) => t.company === co)],
      ...links,
      product: ["Продукция", products],
      volume: ["Объём, т", "number"],
      price: ["Цена, ₽/т", "number"],
      ...owner,
      ...due,
      status: ["Статус", oppStates],
    },
  };
  return (
    <Panel title={names[kind]} close={close} side>
      {r.company && <Ref k="companies" id={r.company} />}
      {r.contact && <Ref k="contacts" id={r.contact} />}
      {r.campaign && <Ref k="campaigns" id={r.campaign} />}
      {r.call && <Ref k="calls" id={r.call} label="Открыть исходный звонок" />}
      {r.opportunity && (
        <Ref k="opportunities" id={r.opportunity} label="Открыть возможность" />
      )}
      {kind === "opportunities" && r.id && (
        <>
          <Create
            kind="tasks"
            initial={{
              company: r.company,
              call: r.call,
              opportunity: r.id,
              owner: r.owner,
            }}
          />
          {d.tasks
            .filter((t) => t.opportunity === r.id)
            .map((t) => (
              <Ref key={t.id} k="tasks" id={t.id} />
            ))}
        </>
      )}
      <Editor
        fields={fields[kind]}
        r={{
          owner: owners[0],
          type: taskTypes[0],
          due: day(1),
          priority: "Обычный",
          consent: "Нет",
          status: {
            companies: "Активно",
            contacts: "Доступен",
            tasks: taskStates[0],
            opportunities: oppStates[0],
          }[kind],
          ...r,
        }}
        submit={(x) => {
          if (
            (x.call && get(d.calls, x.call).company !== x.company) ||
            (x.contact && get(d.contacts, x.contact).company !== x.company)
          )
            return toast.error("Проверьте связи с предприятием");
          if (x.call && kind === "tasks")
            x.campaign = get(d.calls, x.call).campaign;
          save(kind, { ...x, id: x.id || uid() });
          close();
        }}
      >
        {(v) => <Watch company={v.company} set={setCo} />}
      </Editor>
    </Panel>
  );
}
export function Create({
  kind,
  initial = {},
  label,
}: {
  kind: Kind;
  initial?: Record<string, string>;
  label?: string;
}) {
  const [open, set] = useState(false);
  return (
    <>
      <B onClick={() => set(true)}>
        <Plus />
        {label || names[kind]}
      </B>
      {open && (
        <Edit kind={kind} r={{ id: "", ...initial }} close={() => set(false)} />
      )}
    </>
  );
}
export function CRM({ kind, company }: { kind: Kind; company?: string }) {
  const d = useDB((s) => s.d),
    [p, set] = useSearchParams(),
    [view, mode] = useState(0),
    [filters, filter] = useState<Record<string, string>>({}),
    [batch, batchSet] = useState<Row[]>([]),
    [edit, setEdit] = useState<Row>();
  const target = edit || d[kind].find((r) => r.id === p.get("id"));
  const states =
    kind === "tasks" ? taskStates : kind === "opportunities" ? oppStates : null;
  const data = d[kind]
    .filter(active)
    .filter((r) => !company || r.company === company)
    .map((r): Row => ({
      ...r,
      region:
        kind === "companies" ? r.region : get(d.companies, r.company).region,
      latest:
        d.calls.find(
          (c) =>
            ended(c) &&
            (kind === "contacts" ? c.contact === r.id : c.company === r.id),
        )?.id || "",
    }));
  const keys = {
    companies: ["region", "kind", "owner", "product"],
    contacts: ["region", "status", "consent"],
    tasks: ["owner", "status", "due", "priority"],
    opportunities: ["region", "product", "owner", "status"],
  }[kind];
  const rows = data.filter((r) =>
    keys.every((k) => !filters[k] || r[k] === filters[k]),
  );
  const ref = (
    k: "companies" | "contacts" | "calls" | "campaigns",
    key: string,
  ): Cols[string] => [
    (r) => (
      <Ref
        k={k}
        id={r[key]}
        label={k === "calls" ? fmt(get(d.calls, r[key]).created) : undefined}
      />
    ),
    (r) => get(d[k], r[key])[k === "calls" ? "created" : "name"],
  ];
  const base: Cols = { Предприятие: ref("companies", "company") };
  const status: Cols = {
    Статус: [(r) => <Badge s={r.status} />, (r) => r.status],
  };
  const title: Cols[string] = [
    (r) => (
      <button className="ref" onClick={() => setEdit(r)}>
        {r.name}
      </button>
    ),
    (r) => r.name,
  ];
  const cols: Record<Kind, Cols> = {
    companies: {
      Предприятие: ref("companies", "id"),
      ИНН: "inn",
      Регион: "region",
      Район: "district",
      Тип: "kind",
      Направление: "product",
      Контакты: [
        (r) => d.contacts.filter((t) => t.company === r.id).length,
        (r) => d.contacts.filter((t) => t.company === r.id).length,
      ],
      Звонок: ref("calls", "latest"),
      Результат: [
        (r) => get(d.calls, r.latest).status,
        (r) => get(d.calls, r.latest).status,
      ],
      Ответственный: "owner",
      Далее: [(r) => (r.latest ? next(get(d.calls, r.latest)) : "—")],
    },
    contacts: {
      ФИО: title,
      ...base,
      Должность: "role",
      Телефон: "phone",
      "Доп. номер": "extra",
      Регион: "region",
      ...status,
      Звонок: ref("calls", "latest"),
      Разрешение: "consent",
    },
    tasks: {
      Задача: title,
      ...status,
      Срок: "due",
      Исполнитель: "owner",
      Приоритет: "priority",
      ...base,
      Кампания: ref("campaigns", "campaign"),
      Звонок: ref("calls", "call"),
    },
    opportunities: {
      Продукция: [
        (r) => (
          <button className="ref" onClick={() => setEdit(r)}>
            {r.product}
          </button>
        ),
        (r) => r.product,
      ],
      ...base,
      ...status,
      "Объём, т": "volume",
      "Цена, ₽/т": "price",
      Контакт: ref("contacts", "contact"),
      Тип: "name",
      Регион: "region",
      Срок: "due",
      Источник: ref("calls", "call"),
      Ответственный: "owner",
    },
  };
  const controls = keys.map((k) => (
    <Select
      key={k}
      label={
        (
          {
            region: "Регион",
            kind: "Тип",
            owner: "Ответственный",
            product: "Продукция",
            status: "Статус",
            consent: "Разрешение",
            due: "Срок",
            priority: "Приоритет",
          } as Record<string, string>
        )[k]
      }
      opts={[...new Set(data.map((r) => r[k]).filter(Boolean))]}
      v={filters[k]}
      on={(v) => filter({ ...filters, [k]: v })}
    />
  ));
  const actions = (
    <>
      {states && <Switch items={["Список", "Канбан"]} value={view} on={mode} />}
      {kind === "companies" && <Import />}
      <Create kind={kind} initial={company ? { company } : {}} />
    </>
  );
  return (
    <div className="stack">
      {view && states ? <PageActions>{actions}</PageActions> : null}
      {view && states ? (
        <>
          <div className="row">{controls}</div>
          <div className="board">
            {states.map((s) => (
              <section key={s}>
                <h3>
                  {s} {rows.filter((r) => r.status === s).length}
                </h3>
                {rows
                  .filter((r) => r.status === s)
                  .map((r) => (
                    <article key={r.id}>
                      <button className="ref" onClick={() => setEdit(r)}>
                        {r.product || r.name} {r.volume && r.volume + " т"}
                      </button>
                      <Ref k="companies" id={r.company} />
                      <p>
                        {r.owner} {fmt(r.due)}
                      </p>
                      <Select
                        label="Статус"
                        required
                        opts={states}
                        v={s}
                        on={(status) => save(kind, { id: r.id, status })}
                      />
                    </article>
                  ))}
              </section>
            ))}
          </div>
        </>
      ) : (
        <Grid
          actions={actions}
          filterCount={Object.values(filters).filter(Boolean).length}
          tools={controls}
          rows={rows}
          cols={{
            ...cols[kind],
            Действия: [
              (r) => (
                <div className="row">
                  <B variant="outline" size="sm" onClick={() => setEdit(r)}>
                    <Pencil />
                  </B>
                  {kind === "tasks" && r.status !== taskStates[2] && (
                    <B
                      size="sm"
                      onClick={() =>
                        save(kind, { id: r.id, status: taskStates[2] })
                      }
                    >
                      <Check />
                    </B>
                  )}
                </div>
              ),
            ],
          }}
          bulk={
            kind === "companies"
              ? (sel) => (
                  <>
                    <B onClick={() => batchSet(sel)}>
                      В кампанию ({sel.length})
                    </B>
                    <B
                      variant="outline"
                      onClick={() => {
                        if (confirm("Архивировать предприятия?"))
                          commit(
                            sel.reduce(
                              (a, r) =>
                                update(a, kind, { id: r.id, archived: "1" }),
                              current(),
                            ),
                          );
                      }}
                    >
                      <Archive />
                    </B>
                  </>
                )
              : undefined
          }
        />
      )}
      {batch.length > 0 && (
        <Panel title="Добавить в кампанию" close={() => batchSet([])}>
          <Select
            label="Кампания"
            opts={d.campaigns.filter(active)}
            on={(id) => {
              const c = get(d.campaigns, id);
              save("campaigns", {
                id,
                audience: [
                  ...new Set([
                    ...c.audience.split(","),
                    ...d.contacts
                      .filter((t) => batch.some((b) => b.id === t.company))
                      .map((t) => t.id),
                  ]),
                ].join(","),
              });
              batchSet([]);
            }}
          />
        </Panel>
      )}
      {target && (
        <Edit
          kind={kind}
          r={target}
          close={() => {
            setEdit(undefined);
            p.delete("id");
            set(p);
          }}
        />
      )}
    </div>
  );
}
export function Company() {
  const id = useParams().id!,
    d = useDB((s) => s.d),
    r = get(d.companies, id),
    [tab, set] = useTab(),
    [edit, show] = useState(false);
  if (!r.id) return <Empty />;
  const calls = d.calls.filter((c) => c.company === id && ended(c)),
    latest = calls[0];
  const events = [
    ...calls.map((c) => ({
      id: c.id,
      created: c.created,
      name: "Звонок " + c.status,
      url: "/calls/" + c.id,
    })),
    ...(["tasks", "opportunities", "history"] as const).flatMap((k) =>
      d[k]
        .filter((x) => x.company === id)
        .map((x) => ({
          id: x.id,
          name: x.name,
          created: x.created,
          url: k === "history" ? "" : "/" + k + "?id=" + x.id,
        })),
    ),
  ].sort((a, b) => b.created.localeCompare(a.created));
  return (
    <>
      <PageActions
        desc={["ИНН " + r.inn, r.region, r.kind, r.status, r.owner].join(" ")}
      >
        <B variant="outline" onClick={() => show(true)}>
          <Pencil />
          Изменить
        </B>
        <Create
          kind="tasks"
          initial={{ company: id, call: latest?.id || "" }}
        />
        <Create
          kind="opportunities"
          initial={{
            company: id,
            call: latest?.id || "",
            contact: latest?.contact || "",
            product: latest?.product || "",
            price: latest?.price || "",
            volume: latest?.volume || "",
          }}
        />
      </PageActions>
      <Switch
        items={[
          "Обзор",
          "Контакты",
          "История взаимодействий",
          "Закупочные возможности",
          "Задачи",
          "Дополнительные данные",
        ]}
        value={tab}
        on={set}
      />
      {edit && <Edit kind="companies" r={r} close={() => show(false)} />}
      {(tab === 0 || tab === 2) && (
        <div className="two">
          {!tab && (
            <article>
              <h2>О предприятии</h2>
              <Info
                data={{
                  Район: r.district,
                  Направление: r.product,
                  "Следующий шаг": latest && next(latest),
                  Договорённости: r.note || latest?.reason,
                }}
              />
              <Editor
                r={r}
                fields={{
                  note: ["Потребности и договорённости", "textArea", true],
                }}
                submit={(x) => save("companies", x)}
              />
            </article>
          )}
          <article>
            <h2>События</h2>
            {events.slice(0, tab ? undefined : 6).map((e) => (
              <div className="line info" key={e.id}>
                {e.url ? <Link to={e.url}>{e.name}</Link> : e.name}
                <p>{fmt(e.created)}</p>
              </div>
            ))}
            {!events.length && <Empty />}
          </article>
        </div>
      )}
      {[1, 3, 4].includes(tab) && (
        <CRM
          key={tab}
          kind={tab === 1 ? "contacts" : tab === 3 ? "opportunities" : "tasks"}
          company={id}
        />
      )}
      {tab === 5 && (
        <article>
          <Editor
            fields={{ custom: [d.settings[3].name, undefined, true] }}
            r={r}
            submit={(x) => save("companies", x)}
          />
          {calls
            .filter((c) => +c.stage >= 4 && !c.reason)
            .map((c) => (
              <div className="line info" key={c.id}>
                {c.product} {c.volume} т {c.price} ₽/т
                <Ref k="calls" id={c.id} label={fmt(c.created)} />
              </div>
            ))}
        </article>
      )}
    </>
  );
}
