import type { ReactNode } from "react";
import { Users, ListOrdered, PhoneCall, PhoneForwarded } from "@/components/ui/icons";
import { day, fmt, outcomes, type Row } from "@/entities/model";
import { useDB } from "@/stores/useDB";
import { MetricCard } from "@/components/shared/Metrics";
import { Card } from "@/components/ui/card";

function DailyCalls({ calls }: { calls: Row[] }) {
  const days = Array.from({ length: 7 }, (_, i) => day(i - 6));
  const values = days.map((key) => calls.filter((r) => r.created?.startsWith(key)).length);
  const max = Math.max(...values, 1);
  return (
    <Card className="call-chart">
      <div className="line">
        <h2>Звонки по дням</h2>
        <p>Последние 7 дней</p>
      </div>
      <div className="call-bars">
        {days.map((key, i) => (
          <div key={key} className="call-day">
            <div className="bar-track">
              <div className="call-bar" style={{ height: (values[i] / max) * 100 + "%" }}>
                <span>{values[i]}</span>
              </div>
            </div>
            <time dateTime={key}>{fmt(key).slice(0, 5)}</time>
          </div>
        ))}
      </div>
    </Card>
  );
}

function CallMix({ calls }: { calls: Row[] }) {
  const attempts = useDB((s) => s.d.voice.attempts);
  const groups = [
    { name: "Ответили", tone: "blue", count: 0 },
    { name: "Нет ответа", tone: "peach", count: 0 },
    { name: "Занято", tone: "yellow", count: 0 },
    { name: "Другие исходы", tone: "mint", count: 0 },
  ];
  for (const row of calls) {
    const type = attempts[row.id]?.technical;
    const code = type
      ? ["answered", "no_answer", "busy"].indexOf(type)
      : [0, 0, 0, 0, 1, 2, 3, 3, 0][outcomes.indexOf(row.status)];
    groups[code >= 0 ? code : 3].count++;
  }
  let end = 0;
  const slices = groups
    .filter((g) => g.count)
    .map((g) => {
      const start = end;
      end += (g.count / calls.length) * 100;
      return "var(--brand-" + g.tone + ") " + start + "% " + end + "%";
    });
  return (
    <Card className="call-chart">
      <div className="line">
        <h2>Соединение</h2>
        <p>Завершённые попытки</p>
      </div>
      {!calls.length ? (
        <p className="empty">Пока нет завершённых звонков</p>
      ) : (
        <div className="call-mix">
          <div className="call-donut" style={{ background: "conic-gradient(" + slices.join(",") + ")" }}>
            <strong>{calls.length.toLocaleString("ru-RU")}</strong>
          </div>
          <dl>
            {groups.map((g) => (
              <div key={g.tone}>
                <dt>
                  <i data-tone={g.tone} />
                  {g.name}
                </dt>
                <dd>{g.count.toLocaleString("ru-RU")}</dd>
              </div>
            ))}
          </dl>
        </div>
      )}
    </Card>
  );
}

export function CampaignOverview({
  campaign,
  contacts,
  children,
}: {
  campaign: string;
  contacts: string[];
  children: ReactNode;
}) {
  const d = useDB((s) => s.d);
  const calls = d.calls.filter((a) => a.campaign === campaign);
  const finished = calls.filter((a) => !a.live);
  const queue = d.voice.queue.filter((q) => q.campaign === campaign);
  const reached = new Set(finished.map((a) => a.contact));
  const query = "?campaign=" + encodeURIComponent(campaign);
  return (
    <> <small>Итоги за всё время очередь и перезвоны на текущий момент</small><div className="campaign-overview">
      <div className="metric-grid">
        <MetricCard
          featured
          label="Всего звонков"
          value={calls.length}
          icon={PhoneCall}
          to={"/calls" + query}
          hint={finished.length+" завершено "+(calls.length-finished.length)+" в работе"}
        />
        <MetricCard
          label="Обзвонено контактов"
          value={contacts.filter((id) => reached.has(id)).length}
          icon={Users}
          to={"/results" + query}
          destination="Результаты"
          hint={"Из " + contacts.length + " в базе"}
        />
        <MetricCard
          label="В очереди"
          value={queue.length}
          icon={ListOrdered}
          to={"/telephony" + query}
          hint="Ожидают звонка"
        />
        <MetricCard
          label="Перезвоны"
          value={queue.filter((q) => q.type === "Перезвон").length}
          icon={PhoneForwarded}
          to={"/telephony" + query + "&tab=1"}
          hint="По договорённости"
        />
      </div>
      <DailyCalls calls={calls} />
      <CallMix calls={finished} />
      {children}
    </div></>
  );
}
