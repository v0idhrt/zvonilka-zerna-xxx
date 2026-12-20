import { ArrowRight } from "@/components/ui/icons";
import { useParams, useNavigate } from "react-router-dom";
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
import { useDB, commit, save } from "@/stores/useDB";
import {
  type Row,
  active,
  uid,
  fmt,
  ended,
  success,
  pct,
  sum,
  money,
  live,
  date,
} from "@/entities/model";
import { defaults } from "@/entities/templates";
import { repository } from "@/services/data";
import {
  Plus,
  Bot,
  ArrowUp,
  ArrowDown,
  Trash2,
  CheckCheck,
} from "@/components/ui/icons";
const basic: Fields = {
  name: ["Название"],
  goal: ["Назначение"],
  role: ["Роль", undefined, true],
  description: ["Описание", "textArea", true],
};
export function Agents() {
  const d = useDB((s) => s.d),
    [create, show] = useState(false),
    nav = useNavigate();
  return (
    <>
      <PageActions>
        <B onClick={() => show(true)}>
          <Plus />
          Создать оператора
        </B>
      </PageActions>
      <div className="cards">
        {d.agents.filter(active).map((a) => {
          const arr = d.calls.filter((c) => ended(c) && c.agent === a.id);
          return (
            <article key={a.id}>
              <div className="line">
                <h2 className="row">
                  <Bot />
                  <Ref k="agents" id={a.id} />
                </h2>
                <Badge s={a.status} />
              </div>
              <p>
                {a.goal} Голос {a.voice}
              </p>
              <Info
                data={{
                  Звонки: arr.length,
                  Результативность: pct(arr.filter(success).length, arr.length),
                  Обновлён: fmt(a.updated),
                }}
              />
              {d.campaigns
                .filter((c) => c.agent === a.id)
                .map((c) => (
                  <Ref key={c.id} k="campaigns" id={c.id} />
                ))}
              <div className="row mt-auto">
                <B asChild>
                  <Link to={"/agents/" + a.id}>Настроить</Link>
                </B>
                <B asChild variant="outline">
                  <Link to={"/agents/" + a.id + "?tab=6"}>Тестировать</Link>
                </B>
                <B
                  variant="outline"
                  onClick={() =>
                    save("agents", {
                      ...a,
                      id: uid(),
                      name: a.name + " копия",
                      created: date(),
                    })
                  }
                >
                  Дублировать
                </B>
                <B
                  variant="ghost"
                  onClick={() => {
                    if (confirm("Архивировать оператора?"))
                      save("agents", { id: a.id, archived: "1" });
                  }}
                >
                  Архив
                </B>
              </div>
            </article>
          );
        })}
      </div>
      {create && (
        <Panel title="Новый оператор" close={() => show(false)}>
          <Editor
            fields={basic}
            r={{
              id: uid(),
              voice: "Анна",
              status: "Готов",
              version: "1",
              scenario: defaults(),
              fields: "[]",
            }}
            submit={(a) => {
              save("agents", a);
              nav("/agents/" + a.id);
            }}
          />
        </Panel>
      )}
    </>
  );
}
function Sequence({ a, k }: { a: Row; k: string }) {
  const [list, set] = useState<Row[]>(JSON.parse(a[k])),
    [edit, show] = useState<Row>();
  const step = k === "scenario";
  const fields: Fields = step
    ? {
        name: ["Этап"],
        goal: ["Цель"],
        instruction: ["Инструкции", "textArea"],
        condition: ["Условие перехода"],
        ending: ["Варианты завершения"],
      }
    : {
        name: ["Поле"],
        type: [
          "Тип",
          ["Текст", "Число", "Дата", "Выбор из списка", "Логическое значение"],
        ],
        options: ["Варианты", undefined, true],
      };
  function move(i: number, j: number) {
    const x = [...list];
    x.splice(j, 0, ...x.splice(i, 1));
    set(x);
  }
  return (
    <article>
      {list.map((r, i) => (
        <div key={r.id} className="line info">
          <button className="text-left" onClick={() => show(r)}>
            <b>
              {i + 1}. {r.name}
            </b>
            <p>{r.instruction || r.type}</p>
          </button>
          <div className="row">
            <B variant="outline" onClick={() => show(r)}>
              Изменить
            </B>
            <B variant="ghost" disabled={!i} onClick={() => move(i, i - 1)}>
              <ArrowUp />
            </B>
            <B
              variant="ghost"
              disabled={i === list.length - 1}
              onClick={() => move(i, i + 1)}
            >
              <ArrowDown />
            </B>
            <B
              variant="ghost"
              onClick={() => {
                if (confirm("Удалить?")) set(list.filter((x) => x !== r));
              }}
            >
              <Trash2 />
            </B>
          </div>
        </div>
      ))}
      <div className="row">
        <B variant="outline" onClick={() => show({ id: uid() })}>
          Добавить
        </B>
        <B
          disabled={step && !list.length}
          onClick={() =>
            save("agents", { id: a.id, [k]: JSON.stringify(list) })
          }
        >
          Сохранить изменения
        </B>
      </div>
      {edit && (
        <Panel title="Редактор" close={() => show(undefined)}>
          <Editor
            r={edit}
            fields={fields}
            submit={(x) => {
              set(
                list.includes(edit)
                  ? list.map((y) => (y === edit ? x : y))
                  : [...list, x],
              );
              show(undefined);
            }}
          />
        </Panel>
      )}
    </article>
  );
}
export function Agent() {
  const id = useParams().id,
    d = useDB((s) => s.d),
    a = d.agents.find((x) => x.id === id),
    [tab, set] = useTab(),
    [q, input] = useState(""),
    [msgs, add] = useState<string[]>([]);
  if (!a) return <Empty />;
  const fields: Fields[] = [
    basic,
    {
      voice: ["Голос", ["Анна", "Михаил", "Дарья", "Виктор", "Елена"]],
      speed: ["Темп", "number"],
      tone: ["Манера"],
      formality: ["Формальность", ["На вы", "На ты"], true],
      pause: ["Паузы, с", "number", true],
      interrupt: ["Прерывания", ["Ждать", "Продолжить"], true],
    },
    {
      prompt: ["Основной промпт", "textArea"],
      goal: ["Цель"],
      limits: ["Ограничения", "textArea", true],
      rules: ["Правила", "textArea", true],
      ban: ["Запрещено", "textArea", true],
    },
    {},
    {
      docs: ["Документы", "textArea", true],
      faq: ["FAQ", "textArea", true],
      terms: ["Условия сотрудничества", "textArea", true],
      dictionary: ["Термины", "textArea", true],
      extra: ["Дополнительно", "textArea", true],
    },
  ];
  const steps: Row[] = JSON.parse(a.scenario);
  return (
    <>
      <PageActions desc={"AI-оператор Сценарий v" + a.version} />
      <Switch
        items={[
          "Основное",
          "Голос и поведение",
          "Инструкции",
          "Сценарий",
          "База знаний",
          "Извлекаемые данные",
          "Тестирование",
        ]}
        value={tab}
        on={set}
      />
      {tab === 3 || tab === 5 ? (
        <Sequence key={tab} a={a} k={tab === 3 ? "scenario" : "fields"} />
      ) : tab === 6 ? (
        <article>
          <h2>Тестовый диалог демо</h2>
          {steps[0]?.instruction}
          {msgs.map((s, i) => (
            <div key={i} className={"bubble " + (i % 2 ? "" : "reply")}>
              {s}
            </div>
          ))}
          <form
            className="row"
            onSubmit={(e) => {
              e.preventDefault();
              if (q.trim()) {
                add([
                  ...msgs,
                  q,
                  /нет|отказ|некогда/i.test(q)
                    ? "Понял, спасибо за время."
                    : steps[msgs.length / 2 + 1]?.instruction || "Спасибо!",
                ]);
                input("");
              }
            }}
          >
            <Input
              className="flex-1"
              value={q}
              onChange={(e) => input(e.target.value)}
              placeholder="Реплика собеседника"
            />
            <B>Отправить</B>
          </form>
        </article>
      ) : (
        <article>
          <Editor
            key={tab}
            r={a}
            fields={fields[tab]}
            submit={(x) => save("agents", x)}
          />
        </article>
      )}
    </>
  );
}
export function Notifications() {
  const d = useDB((x) => x.d),
    [filter, set] = useState(""),
    [type, select] = useState(""),
    arr = d.notifications.filter(
      (n) => (!filter || n.status === filter) && (!type || n.name === type),
    );
  return (
    <>
      <PageActions>
        <B
          onClick={() =>
            commit({
              ...d,
              notifications: d.notifications.map((n) => ({
                ...n,
                status: "Прочитано",
              })),
            })
          }
        >
          <CheckCheck />
          Прочитать все
        </B>
      </PageActions>
      <div className="row">
        <Select
          label="Все статусы"
          opts={["Новое", "Прочитано"]}
          v={filter}
          on={set}
        />
        <Select
          label="Все события"
          opts={[...new Set(d.notifications.map((n) => n.name))]}
          v={type}
          on={select}
        />
      </div>
      <article>
        {arr.map((n) => (
          <Link
            className="line info"
            key={n.id}
            to={n.url}
            onClick={() =>
              save("notifications", { id: n.id, status: "Прочитано" }, "")
            }
          >
            <b>{n.name}</b>
            <span className="row">
              {fmt(n.created)}
              {n.status === "Новое" && <Badge s="Новое" />} <ArrowRight className="inline-icon" size={16}/>
            </span>
          </Link>
        ))}
        {!arr.length && <Empty />}
      </article>
    </>
  );
}
export function Settings({ phone = false }: { phone?: boolean }) {
  const d = useDB((x) => x.d),
    [tab, set] = useTab();
  const fields: Fields[] = [
    { name: ["Имя"], role: ["Роль"], email: ["Почта", "email"] },
    { name: ["Организация"], inn: ["ИНН"] },
    { users: ["Пользователи", "textArea"], roles: ["Роли", "textArea"] },
    { name: ["Название поля предприятия"] },
    { name: ["Категории продукции", "textArea"] },
    { name: ["Новые уведомления", ["Да", "Нет"]] },
    { name: ["Внешние интеграции", ["Отключены", "Тестовый режим"]] },
    { name: ["Плотность", ["Обычная", "Компактная"]] },
  ];
  const t = d.telephony[0];
  return phone ? (
    <>
      <PageActions desc="Демонстрационный провайдер без SIP-подключений" />
      <article>
        <Info
          data={{
            Провайдер: t.provider,
            Статус: t.status,
            Маркировка: t.mark,
            Линии: d.calls.filter(live).length + " / " + t.lines,
            Расходы: money(sum(d.calls, "cost")),
            Разрешение: t.consent,
          }}
        />
        <Editor
          r={t}
          fields={{
            name: ["Исходящий номер"],
            lines: ["Линии", "number"],
            start: ["С", "time"],
            end: ["До", "time"],
            record: ["Запись", ["Да", "Нет"]],
            stop: ["Стоп-лист номеров через запятую", "textArea", true],
          }}
          submit={(r) => save("telephony", r)}
        />
      </article>
    </>
  ) : (
    <>
      <Switch
        items={[
          "Профиль",
          "Организация",
          "Пользователи и роли",
          "Поля CRM",
          "Справочники",
          "Уведомления",
          "Интеграции",
          "Интерфейс",
        ]}
        value={tab}
        on={set}
      />
      <article>
        <Editor
          key={tab}
          r={d.settings[tab]}
          fields={fields[tab]}
          submit={(r) => save("settings", r)}
        />
      </article>
      <B
        className="self-start"
        variant="outline"
        onClick={() => {
          if (confirm("Сбросить все локальные изменения?")) repository.reset();
        }}
      >
        Сбросить локальные изменения
      </B>
    </>
  );
}
