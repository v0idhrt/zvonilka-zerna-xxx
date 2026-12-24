import { MobileLine, isMobile, mobileId } from "@/features/MobileLine";
import { Actions } from "./Launch";
import { Integrations } from "@/features/Integrations";
import { DisclosureSummary } from "@/components/ui/disclosure";
import { MetricCard } from "@/components/shared/Metrics";
import { ListOrdered, AudioLines, PhoneForwarded, RadioTower } from "@/components/ui/icons";
import { label as statusLabel } from "@/features/status";
import { B, Select, Link, Ref, Switch, useTab, useState, Panel } from "@/components/shared/common";
import { Grid } from "@/components/shared/Grid";
import { Field, Fields, Secondary, StatusBadge } from "@/features/fields";
import { Contacts } from "@/features/Audience";
import { useDB, change, save, refreshWorkspace } from "@/stores/useDB";
import { backendApi } from "@/services/backendApi";
import { BackendSettingsPanel } from "@/features/BackendSettingsPanel";
import { uid, get, fmt, duration, type Row } from "@/entities/model";
import { config, zoned, waitReason, dial, normalize } from "@/services/engine";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";

export function useCampaign() {
  const [p] = useSearchParams();
  return p.get("campaign") ?? sessionStorage.campaign ?? "";
}

function Profiles() {
  const d = useDB((s) => s.d),
    [r, put] = useState<Row>();
  return (
    <>
      <B
        className="self-end"
        onClick={() =>
          put({ id: uid(), name: "", provider: "", type: "SIP", lines: "2", status: "Отключён" })
        }
      >
        Добавить подключение
      </B>
      <div className="cards">
        {d.telephony.filter(t => t.id !== mobileId).map((t) => (
          <article key={t.id}>
            <h2>{t.provider}</h2>
            <p>
              {t.type || "SIP"} {t.status} симуляция
            </p>
            <p>
              {t.name} {t.lines} линий
            </p>
            <Secondary on={() => put(t)}>Настроить</Secondary>
          </article>
        ))}
      </div>
      {r && (
        <Panel side title="Подключение ОАТС симуляция" close={() => put(undefined)}>
          <p>Нет соединения с провайдером. Используйте демонстрационные данные без паролей.</p>
          <Fields
            row={r}
            on={(a) => put({ ...a, status: "Отключён" })}
            fields={{
              provider: "Название подключения",
              type: ["Тип", ["SIP", "API"]],
              host: "Адрес узла без авторизации",
              name: "CallerID / DID",
              numbers: "Другие номера через запятую",
              lines: ["Линии", "number"],
              stop: ["Стоп-лист номеров через запятую", "textarea"],
            }}
          />
          <p>{r.status}</p>
          <Secondary
            on={() =>
              put({
                ...r,
                name: r.name || "+70000000001",
                numbers: "+70000000002,+70000000003",
                status: "Отключён",
              })
            }
          >
            Получить демономера
          </Secondary>
          <Secondary
            on={() => {
              const ok =
                !!r.type &&
                !!r.provider.trim() &&
                [r.name, ...(r.numbers || "").split(",").filter(Boolean)].every((n) =>
                  normalize(n),
                ) &&
                Number.isInteger(+r.lines) &&
                +r.lines > 0 &&
                !/[@?]/.test(r.host || "");
              put({ ...r, status: ok ? "Подключён" : "Ошибка" });
              if (!ok) toast.error("Проверьте название, адрес, номера и линии");
            }}
          >
            Проверить подключение
          </Secondary>
          <Secondary
            disabled={r.status !== "Подключён"}
            on={() => toast.success("Симуляция линия доступна, исходящий номер " + r.name)}
          >
            Проверить демолинию
          </Secondary>
          <B
            disabled={r.status !== "Подключён"}
            onClick={() => {
              save("telephony", r);
              put(undefined);
            }}
          >
            Сохранить
          </B>
        </Panel>
      )}
    </>
  );
}

export function Telephony() {
  const d = useDB((s) => s.d),
    sim = useDB((s) => s.sim),
    backendOnline = useDB((s) => s.backendOnline),
    [tab, set] = useTab(),
    id = useCampaign();
  const [omnichannelOpen, setOmnichannelOpen] = useState(false);
  const queue = d.voice.queue.filter((q) => !id || q.campaign === id),
    calls = d.calls.filter((x) => x.live && (!id || x.campaign === id)),
    callbacks = queue.filter((q) => q.type === "Перезвон");
  const [edit, select] = useState(""),
    [due, time] = useState(""),
    item = queue.find((q) => q.id === edit);
  const mobileCampaigns = d.campaigns.filter(r => (!id || r.id === id) && r.activeVersion && isMobile(config(d, r)));
  const [phoneReady, setPhoneReady] = useState(false);
  const mobileItem = item && mobileCampaigns.some(r => r.id === item.campaign);
  const [kind, pick] = useState("");
  function conflict(campaign: string, value: string) {
    const c = config(d, get(d.campaigns, campaign));
    const hh = value.slice(11, 16);
    return hh && c && (hh < c.start || hh > c.end)
      ? "Вне рабочего окна " + c.start + "–" + c.end + " " + c.zone
      : "";
  }
  const rows: Row[] = [
    ...(tab
      ? []
      : calls.map((x) => ({
          id: x.id,
          contact: x.contact,
          campaign: x.campaign,
          type: d.voice.attempts[x.id]?.type || "Первичный",
          status: "На линии " + x.status + " " + duration(+x.duration),
          attempt: String(d.voice.attempts[x.id]?.attempt || 1),
          due: x.created,
          live: "1",
        }))),
    ...(tab ? callbacks : queue).map((q) => ({
      ...q,
      attempt: String(q.attempt),
      status:
        (q.type === "Перезвон" && conflict(q.campaign, q.due)) ||
        (!sim && !backendOnline ? "Симуляция приостановлена" : waitReason(d, q) || "В очереди"),
    })),
  ];
  const zones = new Map(d.campaigns.map((c) => [c.id, config(d, c)?.zone]));
  const zone = zones.get(rows.find((r) => !r.live)?.campaign || rows[0]?.campaign);
  const timeLabel = (r: Row) =>
    fmt(r.due) + (zones.get(r.campaign) && zones.get(r.campaign) !== zone ? " " + zones.get(r.campaign) : "");
  return (
    <>
      {tab !== 3 && (
        <div className="metric-grid">
          <MetricCard label="В очереди" value={queue.length} hint={"Из них перезвонов " + callbacks.length} icon={ListOrdered} featured />
          <MetricCard label="Активные звонки" value={calls.length} icon={AudioLines} />
          <MetricCard label="Перезвоны" value={callbacks.length} icon={PhoneForwarded} />
          <MetricCard
            label="Доступные линии"
            value={id && mobileCampaigns.length ? Number(phoneReady) : Math.max(
              0,
              Number(phoneReady) + d.telephony.reduce((n, t) => n + (t.status === "Подключён" ? +t.lines : 0), 0) -
                d.calls.filter((x) => x.live && !isMobile(config(d, get(d.campaigns, x.campaign)))).length,
            )}
            icon={RadioTower}
          />
        </div>
      )}
      <Switch
        items={["Очередь", "Перезвоны", "Контактные базы", "Подключения"]}
        value={tab}
        on={set}
      />
      {(tab === 3 || (tab < 2 && mobileCampaigns.length > 0)) && (
        <MobileLine onReady={setPhoneReady} />
      )}
      {tab < 2 && mobileCampaigns.map((r) => {
        const remaining = queue.filter((q) => q.campaign === r.id).length;
        return (
          <article className="line mobile-campaign-row" key={r.id}>
            <div className="mobile-campaign-meta">
              <Link className="ref" to={"/campaigns/" + r.id}>{r.name}</Link>
              <p>
                <StatusBadge value={r.status} />
                <span>Осталось в очереди — {remaining}</span>
              </p>
            </div>
            <div className="mobile-campaign-actions">
              <Actions r={r} />
            </div>
          </article>
        );
      })}
      {tab === 3 ? (
        <>
          <Integrations />
          {backendOnline && (
            <details>
              <DisclosureSummary>
                Мессенджеры, Pyrogram / Green-API и персональные аккаунты менеджеров
              </DisclosureSummary>
              <div className="stack">
                <p>
                  Настройка единого или персонального Telegram (Pyrogram MTProto), WhatsApp
                  (Green-API) и SMTP-почты для отправки условий из звонка.
                </p>
                <div className="row">
                  <Secondary on={() => setOmnichannelOpen(true)}>
                    Открыть настройки мессенджеров и профилей
                  </Secondary>
                </div>
              </div>
            </details>
          )}
          <details>
            <DisclosureSummary>Локальные профили симуляции</DisclosureSummary>
            <div className="stack">
              <Profiles />
            </div>
          </details>
          {omnichannelOpen && (
            <BackendSettingsPanel
              initialTab={2}
              close={() => setOmnichannelOpen(false)}
              onSaved={() => void refreshWorkspace()}
            />
          )}
        </>
      ) : tab === 2 ? (
        <Contacts />
      ) : (
        <>
          <small>Время {zone || "по кампании"} перезвоны входят в очередь</small>
          <Grid
            hidden={["Причина"]}
            rows={rows.filter((r) => tab !== 0 || !kind || r.type === kind)}
            emptyHint={
              tab === 1
                ? "Перезвонов пока нет. Договорённости с точной датой появятся здесь."
                : "Очередь пуста. Проверьте выбранную кампанию и время запуска."
            }
            actions={
              tab === 0 && (
                <Select
                  label="Все типы звонков"
                  opts={[
                    { id: "Первичный", name: "Первичные" },
                    { id: "Повтор", name: "Технические повторы" },
                    { id: "Перезвон", name: "По договорённости" },
                  ]}
                  v={kind}
                  on={pick}
                />
              )
            }
            cols={{
              Контакт: [
                (r) => (
                  <>
                    {r.live ? (
                      <Link className="ref" to={"/calls/" + r.id}>
                        {get(d.contacts, r.contact).name}
                      </Link>
                    ) : (
                      <button
                        className="ref"
                        onClick={() => {
                          select(r.id);
                          time(r.due.slice(0, 16));
                        }}
                      >
                        {get(d.contacts, r.contact).name}
                      </button>
                    )}
                    <small className="fold-note">
                      {r.type === "Перезвон"
                        ? "Перезвон " + timeLabel(r)
                        : r.type === "Повтор"
                          ? "Повтор попытка " + r.attempt
                          : r.type}
                    </small>
                  </>
                ),
                (r) => get(d.contacts, r.contact).name,
              ],
              Статус: [
                (r) => (r.live ? <b className="live-pill">{r.status}</b> : r.status),
                (r) => r.status,
              ],
              Тип: [
                (r) =>
                  r.type === "Повтор"
                    ? "Автоповтор"
                    : r.type === "Перезвон"
                      ? "По договорённости"
                      : r.type,
                (r) => r.type,
              ],
              Причина: [(r) => statusLabel(r.reason), (r) => statusLabel(r.reason)],
              Телефон: [(r) => get(d.contacts, r.contact).phone, (r) => get(d.contacts, r.contact).phone],
              Кампания: [(r) => <Ref k="campaigns" id={r.campaign} />, (r) => get(d.campaigns, r.campaign).name],
              Агент: [(r) => get(d.agents, get(d.campaigns, r.campaign).agent).name],
              Номер: [
                (r) => {
                  const c = config(d, get(d.campaigns, r.campaign));
                  return c?.number || get(d.telephony, c?.profile).name;
                },
              ],
              Попытка: [
                (r) => r.attempt + " из " + config(d, get(d.campaigns, r.campaign))?.attempts,
                (r) => +r.attempt,
              ],
              Время: [timeLabel, (r) => r.due],
              Последний: [(r) => get(d.calls, r.previous).status || "—"],
            }}
          />
        </>
      )}
      {item && (
        <Panel
          side
          title={item.type + " " + get(d.contacts, item.contact).name}
          close={() => select("")}
        >
          <Ref k="campaigns" id={item.campaign} />
          <p>{statusLabel(item.reason)}</p>
          {mobileItem ? (
            <>
              <p>{item.type} · Попытка {item.attempt} · {fmt(item.due)}</p>
              <p>Телефон набирает по одному номеру в рабочее время кампании.</p>
              <Actions r={get(d.campaigns, item.campaign)} />
              <Secondary
                on={() => {
                  const phone = get(d.contacts, item.contact).phone;
                  const labelText =
                    item.type === "Перезвон"
                      ? "Перезвон отменён"
                      : item.type === "Повтор"
                        ? "Повтор отменён"
                        : "Звонок отменён";
                  if (backendOnline && phone) {
                    void backendApi
                      .cancelCallback(item.campaign, phone)
                      .then(() => refreshWorkspace())
                      .then(() => toast.success(labelText))
                      .catch(() => toast.error("Не удалось отменить перезвон на сервере"));
                  } else {
                    change((db) => (db.voice.queue = db.voice.queue.filter((q) => q.id !== edit)), labelText);
                  }
                  select("");
                }}
              >
                {item.type === "Перезвон" ? "Отменить перезвон" : item.type === "Повтор" ? "Отменить повтор" : "Отменить звонок"}
              </Secondary>
            </>
          ) : <>
          {conflict(item.campaign, due) && (
            <p role="alert" className="err">
              {conflict(item.campaign, due)}. Согласуйте другое время с клиентом.
            </p>
          )}
          <b>
            {!sim && !backendOnline
              ? "Симуляция приостановлена"
              : waitReason(d, item) || "Готов к звонку"}
          </b>
          <p>
            Попытка {item.attempt} {item.type} {fmt(item.due)}
          </p>
          {item.previous && <Ref k="calls" id={item.previous} label="Предыдущий разговор" />}
          <Field
            label={"Время " + config(d, get(d.campaigns, item.campaign)).zone}
            type="datetime-local"
            value={due}
            on={time}
          />
          <B
            disabled={
              !due ||
              due <= zoned(config(d, get(d.campaigns, item.campaign)).zone) ||
              !!conflict(item.campaign, due)
            }
            onClick={() => {
              change(() => (item.due = due), "Время изменено");
              select("");
            }}
          >
            Перенести
          </B>
          <Secondary
            on={() => {
              const q = { ...item, due: zoned(config(d, get(d.campaigns, item.campaign)).zone) },
                reason = waitReason(d, q),
                online = useDB.getState().backendOnline;
              if (reason || (!sim && !online))
                return toast.error(reason || "Симуляция приостановлена");
              change((db) => dial(db, q));
              if (online) {
                const t = get(d.contacts, item.contact);
                void backendApi
                  .dialTelephony({
                    campaign_id: item.campaign,
                    to: t.phone,
                    supplier_name: t.name,
                  })
                  .then(() => refreshWorkspace())
                  .catch(() => {});
              }
              select("");
            }}
          >
            Запустить сейчас
          </Secondary>
          <Secondary
            on={() => {
              const phone = get(d.contacts, item.contact).phone;
              change((db) => (db.voice.queue = db.voice.queue.filter((q) => q.id !== edit)), "Звонок отменён");
              if (backendOnline && phone) {
                void backendApi
                  .cancelCallback(item.campaign, phone)
                  .then(() => refreshWorkspace())
                  .catch(() => {});
              }
              select("");
            }}
          >
            Отменить звонок
          </Secondary>
          </>}
        </Panel>
      )}
    </>
  );
}
