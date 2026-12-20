import { ArrowRight } from "@/components/ui/icons";
import { useLocation } from "react-router-dom";
import { useEffect, useRef } from "react";
import {
  Send,
  Square,
  Sparkles,
  Plus,
  Pencil,
  Trash2,
} from "@/components/ui/icons";
import { B, Input, useState, Ref, Link } from "@/components/shared/common";
import { useDB, save, current, commit } from "@/stores/useDB";
import {
  get,
  uid,
  type Row,
  ended,
  day,
  pct,
  success,
  stages,
  reasons,
} from "@/entities/model";
import { Trend } from "./Reports";
import { Grid } from "@/components/shared/Grid";
const prompts = [
  "Как сегодня идёт обзвон?",
  "Почему снизилась конверсия?",
  "Какие основные причины отказов?",
  "Какие предприятия требуют внимания?",
  "Какие кампании наиболее эффективны?",
  "Какие возможности появились сегодня?",
  "Где прерываются звонки?",
];
function report(m: Row) {
  const d = current(),
    q = m.question.toLowerCase();
  const campaign =
    d.campaigns.find((x) => q.includes(x.name.toLowerCase())) ||
    d.campaigns.find((x) => x.id === m.campaign);
  const a = d.calls.filter(
    (c) =>
      ended(c) &&
      (!campaign || campaign.id === c.campaign) &&
      (!m.company || m.company === c.company) &&
      (!m.call || m.call === c.id) &&
      (!q.includes("сегодня") || c.created.startsWith(day())),
  );
  const refusals = a.filter((c) => c.reason),
    opps = d.opportunities.filter((o) => a.some((c) => c.id === o.call));
  const unsupported =
    !campaign &&
    !/звон|кампан|эффект|контакт|предприят|конвер|отказ|возможност|этап|сегодня|покажи|итог|результат|цен|объём/.test(
      q,
    );
  const why = /отказ|снизил|прерыв|этап/.test(q),
    business = q.includes("возможност"),
    focus = why
      ? refusals
      : business
        ? a.filter((c) => opps.some((x) => x.call === c.id))
        : q.includes("внимани")
          ? a.filter((c) => c.status === "Перезвонить позже")
          : a;
  const top = reasons
    .map((name) => ({
      name,
      count: refusals.filter((c) => c.reason === name).length,
    }))
    .sort((a, b) => b.count - a.count)[0];
  const text = unsupported
    ? "В деморежиме я отвечаю на вопросы об обзвоне, кампаниях и закупках. Выберите пример ниже."
    : (campaign ? campaign.name + " " : "") +
      "Завершено звонков: " +
      a.length +
      ". Успешно: " +
      pct(a.filter(success).length, a.length) +
      ". " +
      (why
        ? "Отказов: " +
          refusals.length +
          ". " +
          (top.count
            ? "Чаще всего — «" +
              top.name +
              "» (" +
              top.count +
              "). Проверьте этап «" +
              stages[+refusals[0].stage] +
              "»."
            : "")
        : business
          ? "Найдено возможностей: " +
            opps.length +
            ". Проверьте условия поставки."
          : "Сравните результаты и уточните договорённости по звонкам ниже.");
  return { text, unsupported, focus, a, opps, business, why };
}
function Answer({ m }: { m: Row }) {
  const { text, unsupported, focus, a, opps, business, why } = report(m),
    d = current();
  return (
    <>
      <p className="bubble reply">{m.question}</p>
      <div className="row">
        <Sparkles size={17} /> <b>Agro AI</b>
      </div>
      {m.answer || text}
      {!unsupported && !m.stopped && (
        <>
          {business ? (
            opps
              .slice(0, 4)
              .map((o) => (
                <Ref
                  key={o.id}
                  k="opportunities"
                  id={o.id}
                  label={o.product + " " + o.volume + " т"}
                />
              ))
          ) : (
            <Grid
              compact
              rows={focus.slice(0, 4)}
              cols={{
                Предприятие: [(r) => <Ref k="companies" id={r.company} />],
                Звонок: [
                  (r) => (
                    <Ref k="calls" id={r.id} label={r.reason || r.status} />
                  ),
                ],
                Оператор: [(r) => <Ref k="agents" id={r.agent} />],
              }}
            />
          )}
          {/кампан|эффект/i.test(m.question) && (
            <Grid
              compact
              rows={d.campaigns
                .filter((c) => a.some((r) => r.campaign === c.id))
                .map((c) => {
                  const rows = a.filter((r) => r.campaign === c.id);
                  return {
                    ...c,
                    rate: pct(rows.filter(success).length, rows.length),
                  };
                })}
              cols={{
                Кампания: [(r) => <Ref k="campaigns" id={r.id} />],
                Конверсия: "rate",
              }}
            />
          )}
          {!why && !business && (
            <Trend mini rows={a} n={m.question.includes("сегодня") ? 1 : 7} />
          )}
          <Link
            className="ref"
            to={
              why
                ? "/analytics?tab=1"
                : business
                  ? "/opportunities"
                  : "/calls" + (m.campaign ? "?campaign=" + m.campaign : "")
            }
          >
            Подробнее <ArrowRight className="inline-icon" size={16}/>
          </Link>
        </>
      )}
    </>
  );
}
export function Assistant() {
  const chats = useDB((s) => s.d.assistant),
    [id, set] = useState(""),
    [q, input] = useState(""),
    [search, find] = useState(""),
    [stream, write] = useState(""),
    timer = useRef<number>(0),
    end = useRef<HTMLDivElement>(null);
  const [, k, entity] = useLocation().pathname.split("/"),
    context =
      k === "campaigns"
        ? "campaign"
        : k === "companies"
          ? "company"
          : k === "calls"
            ? "call"
            : "";
  const chat = get(chats, id),
    messages: Row[] = JSON.parse(chat.messages || "[]");
  useEffect(() => () => clearInterval(timer.current), []);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [stream, id, messages.length]);
  function stop() {
    clearInterval(timer.current);
    write("");
  }
  function send(question: string) {
    if (!question.trim() || stream) return;
    const key = id || uid(),
      m: Row = {
        id: uid(),
        question,
        campaign:
          current().campaigns.find((c) =>
            question.toLowerCase().includes(c.name.toLowerCase()),
          )?.id ||
          messages.at(-1)?.campaign ||
          "",
      };
    if (context && entity && entity !== "new") m[context] = entity;
    const answer = report(m).text;
    const record = {
      id: key,
      name: id ? chat.name : question.slice(0, 45),
      messages: JSON.stringify([
        ...messages,
        { ...m, answer: "Генерация остановлена", stopped: "1" },
      ]),
    };
    save("assistant", record, "");
    set(key);
    input("");
    write("…");
    let i = 0;
    timer.current = window.setInterval(() => {
      i += 4;
      write(answer.slice(0, i));
      if (i >= answer.length) {
        stop();
        save(
          "assistant",
          { ...record, messages: JSON.stringify([...messages, m]) },
          "",
        );
      }
    }, 35);
  }
  return (
    <div className="chat">
      <article>
        <B
          onClick={() => {
            stop();
            set("");
          }}
        >
          <Plus />
          Новый чат
        </B>
        <Input
          placeholder="Поиск диалогов"
          value={search}
          onChange={(e) => find(e.target.value)}
        />
        {chats
          .filter((c) => c.name.toLowerCase().includes(search.toLowerCase()))
          .map((c) => (
            <div className="row flex-nowrap!" key={c.id}>
              <button
                className="truncate flex-1 text-left"
                onClick={() => {
                  stop();
                  set(c.id);
                }}
              >
                {c.name}
              </button>
              <button
                onClick={() => {
                  const name = prompt("Название", c.name);
                  if (name?.trim()) save("assistant", { id: c.id, name });
                }}
              >
                <Pencil size={14} />
              </button>
              <button
                onClick={() => {
                  if (confirm("Удалить диалог?")) {
                    stop();
                    set("");
                    commit({
                      ...current(),
                      assistant: chats.filter((x) => x.id !== c.id),
                    });
                  }
                }}
              >
                <Trash2 size={14} />
              </button>
            </div>
          ))}
      </article>
      <article>
        <h2 className="row">
          <Sparkles size={19} /> AI-аналитик
        </h2>
        <p>
          Демонстрационный режим {" "}
          {context && entity && entity !== "new"
            ? "Контекст текущей карточки"
            : "Данные CRM"}
        </p>
        <div className="stack overflow-auto flex-1">
          {messages.map((m, i) =>
            stream && i === messages.length - 1 ? (
              <div key={m.id}>
                <p className="bubble reply">{m.question}</p>
                {stream}
              </div>
            ) : (
              <Answer key={m.id} m={m} />
            ),
          )}
          {!stream &&
            prompts.slice(0, messages.length ? 3 : 7).map((s) => (
              <button className="suggest" key={s} onClick={() => send(s)}>
                {s}
              </button>
            ))}
          <div ref={end} />
        </div>
        <form
          className="row"
          onSubmit={(e) => {
            e.preventDefault();
            if (stream) stop();
            else send(q);
          }}
        >
          <Input
            value={q}
            className="flex-1"
            placeholder="Задайте вопрос…"
            onChange={(e) => input(e.target.value)}
          />
          <B>{stream ? <Square /> : <Send />}</B>
        </form>
      </article>
    </div>
  );
}
