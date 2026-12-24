import { Tooltip, TooltipTrigger, TooltipContent } from "@/components/ui/tooltip";
import { DeliverySettings, deliveryError, useNumbers } from "@/features/DeliverySettings";
import { isMobile } from "@/features/MobileLine";
import { delivery } from "@/services/voiceApi";
import { VoiceTest } from "@/features/VoiceTest";
import { DisclosureSummary } from "@/components/ui/disclosure";
import {
  B,
  ConfirmModal,
  Switch,
  Select,
  Link,
  Panel,
  Empty,
  Info,
  useState,
} from "@/components/shared/common";
import { Grid } from "@/components/shared/Grid";
import { useEffect } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useDB, change, current, save, publishMobileVersion, refreshWorkspace } from "@/stores/useDB";
import { backendApi } from "@/services/backendApi";
import { active, uid, date, get, fmt, type Row, type DB } from "@/entities/model";
import type { CampaignConfig } from "@/entities/voice";
import { blank, template } from "@/entities/templates";
import { config, version, eligible, zoned, publish, available } from "@/services/engine";
import { inspect } from "@/services/rules";
import { Field, Avatar, StatusBadge, Multi, Secondary, Check } from "@/features/fields";
import { ImportContacts } from "@/features/Audience";
import { Rules, Schema, schemaErrors } from "@/features/Schema";
import { Flow } from "@/features/Flow";
import { Resources } from "./Resources";
import {
  Plus,
  Ellipsis,
  Check as StepDone,
  CalendarClock,
  Pause,
  Play,
  Square,
  NotebookPen,
  AudioLines,
} from "@/components/ui/icons";
import { StatusTile } from "@/components/shared/Metrics";
import { Progress } from "@/components/ui/progress";
import { CampaignOverview } from "@/features/CampaignOverview";
import { toast } from "sonner";

const states = [
  "Черновик",
  "Запланирована",
  "Активна",
  "На паузе",
  "Ожидает перезвонов",
  "Завершена",
  "Остановлена",
];

function canonical(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(canonical);
  if (value && typeof value === "object") {
    return Object.fromEntries(
      Object.entries(value as Record<string, unknown>)
        .filter(([, v]) => v !== undefined)
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([k, v]) => [k, canonical(v)]),
    );
  }
  return value;
}

function sameConfig(a?: CampaignConfig, b?: CampaignConfig): boolean {
  if (!a || !b) return false;
  const { delivery: _da, ...restA } = a;
  const { delivery: _db, ...restB } = b;
  return JSON.stringify(canonical(restA)) === JSON.stringify(canonical(restB));
}

function activeDraft(d: DB, id: string): CampaignConfig | undefined {
  const dr = d.voice.drafts[id];
  if (!dr) return undefined;
  const pub = version(d, get(d.campaigns, id).activeVersion)?.config;
  if (pub && sameConfig(dr, pub)) return undefined;
  return dr;
}

function draft(db: DB, c: CampaignConfig) {
  const pub = version(db, get(db.campaigns, c.id).activeVersion)?.config;
  if (pub && sameConfig(c, pub)) {
    delete db.voice.drafts[c.id];
    return;
  }
  c.delivery = delivery(c, c.useVoximplant ? "" : get(db.telephony, c.profile).name);
  db.voice.drafts[c.id] = structuredClone(c);
  let row = get(db.campaigns, c.id);
  if (!row.id) {
    row = { id: c.id, status: "Черновик", created: date() };
    db.campaigns = [row, ...db.campaigns];
  }
  if (!row.activeVersion)
    Object.assign(row, {
      name: c.name || "Без названия",
      goal: c.goal,
      agent: c.agent,
      updated: date(),
    });
}

function CampaignAction({label, icon: Icon, slot, compact, onClick}: {
  label: string;
  icon: typeof Play;
  slot: "primary" | "stop" | "menu";
  compact: boolean;
  onClick: () => void;
}) {
  if (!compact && slot !== "menu")
    return <B variant="outline" size="sm" onClick={onClick}>{label}</B>;
  return (
    <Tooltip delayDuration={300}>
      <TooltipTrigger asChild>
        <B variant="ghost" size="icon-sm" aria-label={label} data-action={slot} onClick={onClick}>
          <Icon size={18} />
        </B>
      </TooltipTrigger>
      <TooltipContent sideOffset={6}>{label}</TooltipContent>
    </Tooltip>
  );
}

export function Actions({ r, compact = false }: { r: Row; compact?: boolean }) {
  const [open, show] = useState(false),
    [modal, setModal] = useState<null | "stop" | "resume_phone">(null),
    nav = useNavigate(),
    d = useDB((s) => s.d),
    running = ["Активна", "Ожидает перезвонов"].includes(r.status);
  const edit = "/campaigns/new?edit=" + r.id;
  const stopped = r.status === "Остановлена",
    paused = r.status === "На паузе";
  async function resumePhoneConfirmed() {
    setModal(null);
    try {
      const line = await backendApi.mobile();
      if (!line.ready) throw new Error(line.message);
      const synced = await backendApi.syncCampaignAgent(r.id);
      if (!synced.synced) throw new Error(synced.message || "Агент не синхронизирован");
      await backendApi.startDialer(r.id, 1, true);
      await refreshWorkspace();
    } catch (e) { toast.error(e instanceof Error ? e.message : "Не удалось изменить состояние обзвона"); }
  }
  async function togglePhone() {
    try {
      if (paused) {
        const line = await backendApi.mobile();
        if (!line.ready) throw new Error(line.message);
        setModal("resume_phone");
        return;
      }
      await backendApi.pauseDialer(r.id);
      await refreshWorkspace();
    } catch (e) { toast.error(e instanceof Error ? e.message : "Не удалось изменить состояние обзвона"); }
  }
  function stopConfirmed() {
    setModal(null);
    if (isMobile(config(d, r))) {
      void backendApi.pauseDialer(r.id).then(() => {
        save("campaigns", { id: r.id, status: "Остановлена" });
      }).catch(() => toast.error("Сервер не подтвердил остановку обзвона"));
      return;
    }
    save("campaigns", { id: r.id, status: "Остановлена" });
    if (useDB.getState().backendOnline) void backendApi.pauseDialer(r.id).catch(() => {});
  }
  function stop() {
    setModal("stop");
  }
  return (
    <div className={compact ? "campaign-actions" : "row"} role="group" aria-label={"Действия " + r.name}>
      {(running || paused) && (
        <CampaignAction compact={compact} slot="primary" icon={paused ? Play : Pause}
          label={paused ? "Возобновить" : "Пауза"}
          onClick={() => {
            if (isMobile(config(d, r))) return void togglePhone();
            save("campaigns", { id: r.id, status: paused ? "Активна" : "На паузе" });
            if (useDB.getState().backendOnline) {
              if (paused) void backendApi.startDialer(r.id).catch(() => {});
              else void backendApi.pauseDialer(r.id).catch(() => {});
            }
          }} />
      )}
      {(running || paused || r.status === "Запланирована") && (
        <CampaignAction compact={compact} slot="stop" icon={Square} label="Остановить" onClick={stop} />
      )}
      {(stopped || r.status === "Черновик") && (
        <CampaignAction compact={compact} slot="primary" icon={Play} label="К запуску"
          onClick={() => nav(edit + "&step=6")} />
      )}
      <CampaignAction compact={compact} slot="menu" icon={Ellipsis} label="Действия" onClick={() => show(true)} />
      {open && (
        <Panel title={r.name} close={() => show(false)}>
          <B onClick={() => nav(edit)}>Редактировать</B>
          <Secondary
            on={() => {
              const copy = {
                ...structuredClone(d.voice.drafts[r.id] || config(d, r)),
                id: uid(),
                serverId: undefined,
                name: r.name + " копия",
                schedule: "",
                stop: "",
              };
              change((d) => draft(d, copy));
              show(false);
              nav("/campaigns/new?edit=" + copy.id);
            }}
          >
            Дублировать
          </Secondary>
        </Panel>
      )}
      <ConfirmModal
        open={modal === "stop"}
        title="Остановить кампанию?"
        description="Текущие разговоры завершатся. Для повторного запуска потребуется проверить настройки."
        confirmLabel="Остановить"
        destructive
        onConfirm={stopConfirmed}
        onCancel={() => setModal(null)}
      />
      <ConfirmModal
        open={modal === "resume_phone"}
        title="Возобновить звонки с телефона?"
        description="Возобновить реальные звонки с SIM телефона по очереди кампании?"
        confirmLabel="Возобновить"
        onConfirm={() => void resumePhoneConfirmed()}
        onCancel={() => setModal(null)}
      />
    </div>
  );
}

const quickStatuses = [
  { status: "Запланирована", label: "Запланированы", tone: "blue", icon: CalendarClock },
  { status: "На паузе", label: "На паузе", tone: "peach", icon: Pause },
  { status: "Черновик", label: "Черновики", tone: "yellow", icon: NotebookPen },
  { status: "Активна", label: "Активные", tone: "mint", icon: AudioLines },
] as const;

export function Campaigns() {
  const navigate = useNavigate();
  const [collapsed, collapse] = useState(() => window.matchMedia("(max-width: 600px)").matches);
  const d = useDB((s) => s.d),
    [status, set] = useState(""),
    [agent, filter] = useState("");
  const [params] = useSearchParams(),
    catalog = params.get("catalog");
  if (catalog === "knowledge" || catalog === "tools")
    return <Resources key={catalog} api={catalog === "tools"} />;
  const campaigns = d.campaigns.filter((r) => active(r) && (!agent || agent === r.agent));
  const rows = campaigns
    .filter((r) => !status || status === r.status)
    .map((r) => {
      const calls = d.calls.filter((x) => x.campaign === r.id),
        total = config(d, r)?.contacts.length || 0;
      return {
        ...r,
        total: String(total),
        done: String(new Set(calls.filter((x) => !x.live).map((x) => x.contact)).size),
        liveCount: String(calls.filter((x) => x.live).length),
        callbacks: String(
          d.voice.queue.filter((q) => q.campaign === r.id && q.type === "Перезвон").length,
        ),
      };
    });
  return (
    <div className="campaign-list">
      <div className="line"><h3>Быстрые фильтры</h3><button className="ref" aria-expanded={!collapsed} onClick={() => collapse(!collapsed)}>{collapsed ? "Показать" : "Свернуть"}</button></div>
      {!collapsed && <div className="metric-grid" role="group" aria-label="Быстрые фильтры кампаний">
        {quickStatuses.map(({ status: key, ...props }) => (
          <StatusTile
            key={key}
            {...props}
            total={campaigns.length}
            value={campaigns.filter((r) => r.status === key).length}
            pressed={status === key}
            onClick={() => set(status === key ? "" : key)}
          />
        ))}
      </div>}
      <Grid
        rows={rows}
        onRowClick={row => navigate(row.id)}
        actionColumn="Действия"
        filterCount={[status, agent].filter(Boolean).length}
        resetFilters={() => {
          set("");
          filter("");
        }}
        emptyHint="Создайте первую кампанию, чтобы настроить обзвон."
        tools={
          <>
            <Select label="Статус" v={status} opts={states} on={set} />
            <Select label="Агент" v={agent} opts={d.agents} on={filter} />
          </>
        }
        actions={
          <B asChild>
            <Link to="/campaigns/new">
              <Plus />
              Создать кампанию
            </Link>
          </B>
        }
        cols={{
          Кампания: [
            (r) => (
              <div><Link className="ref" to={r.id}>
                {r.name}
              </Link><div className="fold-note"><StatusBadge value={r.status}/></div></div>
            ),
            (r) => r.name,
          ],
          Агент: [(r) => <Avatar agent={get(d.agents, r.agent)} />, (r) => get(d.agents, r.agent).name],
          Статус: [(r) => <StatusBadge value={r.status} />, (r) => r.status],
          Контакты: "total",
          Прогресс: [
            (r) => (
              <div className="campaign-progress">
                <small>
                  {r.done} из {r.total}
                </small>
                <Progress aria-label="Обзвонено контактов" max={+r.total || 1} value={+r.done} />
              </div>
            ),
            (r) => +r.done,
          ],
          Активны: "liveCount",
          Перезвоны: "callbacks",
          Создана: [(r) => fmt(r.created), (r) => r.created],
          Действия: [(r) => <Actions r={r} compact />],
        }}
      />
    </div>
  );
}

function Preview({ c }: { c: CampaignConfig }) {
  const d = useDB((s) => s.d);
  return (
    <Info
      data={{
        Цель: c.goal,
        Агент: get(d.agents, c.agent).name,
        Контакты: c.contacts.length,
        Сценарий: c.scenario.name,
        Этапы: c.scenario.nodes.map((n) => n.name).join(" "),
        Поля: c.schema.fields.map((f) => f.name).join(", "),
        Таблицы: c.schema.groups.map((g) => g.name).join(", "),
        Воронка: c.funnel.map((f) => f.name).join(" "),
        Правила: c.rules.length,
        Справочники: c.knowledge.map((id) => get(d.voice.knowledge, id).name).join(", "),
        Инструменты: c.tools.map((id) => get(d.voice.tools, id).name).join(", "),
        Номер: c.number || (c.useVoximplant ? "Не выбран" : get(d.telephony, c.profile).name),
        Повторы: Math.max(0, c.attempts - 1) + " с интервалом " + c.interval + " мин",
        "Завершение при тишине": (c.silenceSeconds ?? 8) + " с",
        "Одновременные линии": c.parallel,
        "Вебхук после звонка": c.postCallWebhook || "Не задан",
        Расписание: c.start + " – " + c.end + " " + c.zone,
      }}
    />
  );
}

export function Campaign() {
  const { id = "" } = useParams(),
    d = useDB((s) => s.d),
    r = get(d.campaigns, id),
    c = config(d, r);
  const [params] = useSearchParams(),
    isVoiceParam = params.get("test") === "voice" || params.has("voice"),
    [channel, switchChannel] = useState(isVoiceParam ? 1 : 0),
    [run, restart] = useState(0);
  const testing = params.has("test");
  useEffect(() => {
    if (testing) switchChannel(isVoiceParam ? 1 : 0);
  }, [testing, isVoiceParam]);
  if (!c) return <Empty />;
  const draft = activeDraft(d, id),
    sample = draft || c;
  const edit = "/campaigns/new?edit=" + id;
  if (params.has("test"))
    return (
      <>
        <div className="line">
          <h2>
            Тестирование {" "}
            {channel === 1 ? "голос" : draft ? "черновик" : "активная версия"}
          </h2>
          <Link className="ref" to={"/campaigns/" + id}>
            Вернуться к обзору
          </Link>
        </div>
        <Switch items={["Текстовая симуляция", "Голосовой тест"]} value={channel} on={switchChannel} />
        {channel === 1 ? (
          <VoiceTest key={id} selected={id} campaigns={d.campaigns.filter(active)} campaign={sample.serverId?.trim() || id} onText={() => switchChannel(0)} />
        ) : (
          <>
            <article>
              <b>{get(d.agents, sample.agent).name || "Агент не назначен"}</b>
              <p>
                Текстовая симуляция. Телефония отключена, очередь и результаты кампании не изменятся.
              </p>
              <div className="row">
                <Secondary on={() => restart(run + 1)}>Начать заново</Secondary>
                <Link className="ref" to={edit + "&step=2"}>
                  Изменить сценарий
                </Link>
              </div>
            </article>
            <Flow key={run} scenario={sample.scenario} config={sample} initialTest />
          </>
        )}
      </>
    );
  return (
    <>
      <div className="line">
        <div className="row">
          <StatusBadge value={r.status} />
          {r.activeVersion ? "Версия от " + fmt(version(d, r.activeVersion)!.created) : ""}
          {draft && " Есть черновик"}
        </div>
        <Actions r={r} />
      </div>
      <CampaignOverview campaign={id} contacts={c.contacts}>
        <article className="config-brief">
          <div className="line">
            <h2>Обзор кампании</h2>
            <B asChild variant="outline">
              <Link to={edit}>Редактировать</Link>
            </B>
          </div>
          <div className="line">
            <Avatar agent={get(d.agents, c.agent)} />
            <p>{c.goal}</p>
          </div>
          <Info
            data={{ Расписание: c.start + " – " + c.end + " " + c.zone, Сценарий: c.scenario.name }}
          />
          <details>
            <DisclosureSummary>Все настройки кампании</DisclosureSummary>
            <Preview c={c} />
          </details>
          <div className="row">
            <B asChild variant="outline">
              <Link to="?test">Тестирование</Link>
            </B>
            <B asChild variant="outline">
              <Link to="?test=voice">Голосовой тест (WebRTC)</Link>
            </B>
            <B asChild>
              <Link to={edit + "&step=6"}>Проверка и запуск</Link>
            </B>
          </div>
          {draft && r.activeVersion && (
            <div className="line">
              <p>Показана активная версия. Для теста и запуска будет использован черновик.</p>
              <Secondary
                on={() =>
                  change((db) => {
                    delete db.voice.drafts[id];
                  }, "Черновик сброшен к активной версии")
                }
              >
                Сбросить черновик
              </Secondary>
            </div>
          )}
        </article>
      </CampaignOverview>
    </>
  );
}

const steps = [
  "Основное",
  "Аудитория",
  "Сценарий и база знаний",
  "Собираемые данные",
  "Воронка и правила",
  "Внешние инструменты",
  "Телефония и запуск",
];

export function Wizard() {
  const d = useDB((s) => s.d),
    [p, set] = useSearchParams(),
    nav = useNavigate(),
    id = p.get("edit") || "",
    i = Math.max(0, Math.min(6, Number(p.get("step")) || 0));
  const [c, put] = useState<CampaignConfig>(() =>
    structuredClone(activeDraft(d, id) || config(d, get(d.campaigns, id)) || template(true)),
  );
  const [saved, status] = useState<boolean | undefined>(),
    [list, select] = useState(""),
    [only, limit] = useState(false),
    [test, show] = useState(false);
  const campaign = get(d.campaigns, c.id),
    published = version(d, campaign.activeVersion);
  const storedDraft = activeDraft(d, c.id);
  const differsFromPublished = published ? !sameConfig(c, published.config) : true;
  const hasSavedDraft = !!storedDraft;
  const hasUnsavedLocal =
    saved === false || (storedDraft ? !sameConfig(c, storedDraft) : published ? differsFromPublished : false);
  function persist() {
    put({ ...c });
    if (published && sameConfig(c, published.config)) {
      if (d.voice.drafts[c.id]) {
        change((db) => {
          delete db.voice.drafts[c.id];
        });
      }
      status(undefined);
      return;
    }
    status(change((db) => draft(db, c)));
    if (!p.has("edit")) {
      p.set("edit", c.id);
      set(p, { replace: true });
    }
  }
  function discardDraft() {
    if (!published) return;
    put(structuredClone(published.config));
    status(undefined);
    change((db) => {
      delete db.voice.drafts[c.id];
    }, "Черновик сброшен к активной версии");
  }
  function edit(fn: (c: CampaignConfig) => void) {
    fn(c);
    persist();
  }
  function patch(values: Partial<CampaignConfig>) {
    edit((c) => Object.assign(c, values));
  }
  function go(n: number) {
    p.set("step", String(n));
    if (p.has("edit") || campaign.id || d.voice.drafts[c.id]) {
      p.set("edit", c.id);
    }
    set(p);
    window.scrollTo(0, 0);
  }
  const remoteProvider =
    c.telephonyProvider === "asterisk" || c.profile === "asterisk" ? "asterisk" : "voximplant_ru";
  const remote = useNumbers(
    i === 6 && (!!c.useVoximplant || remoteProvider === "asterisk"),
    remoteProvider,
  );
  const [attempted, attempt] = useState(false);
  const [phoneReady, setPhoneReady] = useState(false);
  const [starting, setStarting] = useState(false);
  const [launchConfirmOpen, setLaunchConfirmOpen] = useState(false);
  const mobile = isMobile(c);
  const audience = eligible(d, c),
    profile = get(d.telephony, c.profile),
    agent = get(d.agents, c.agent);
  const invalidAgent = !agent.id || !!agent.archived;
  const errors = [
    !c.name.trim() ? "Введите название" : !c.goal.trim() ? "Укажите цель обзвона" : invalidAgent ? "Выберите агента" : "",
    !audience.length ? "Выберите доступные контакты" : "",
    inspect(c.scenario, c)[0]?.message ||
      (c.knowledge.some((id) => !get(d.voice.knowledge, id).id) && "Выберите доступный справочник"),
    schemaErrors(c)[0],
    c.funnel.some((f) => !f.name.trim()) ||
    c.rules.some(
      (r) =>
        !r.actions.length ||
        r.conditions.some((x) => !x.field || !x.op || (!["заполнено", "пусто"].includes(x.op) && !x.value)) ||
        r.actions.some(
          (a) =>
            !a.kind ||
            (a.kind === "Этап" && !c.funnel.some((f) => f.id === a.value)) ||
            (a.kind === "API" && !c.tools.includes(a.value)),
        ),
    )
      ? "Проверьте этапы, условия и действия"
      : "",
    c.tools.some((id) => !get(d.voice.tools, id).id) ? "Проверьте инструменты" : "",
    deliveryError(c, profile, remote),
  ];
  const complete = (j: number) =>
    !errors[j] && [
      true,
      audience.length > 0,
      c.scenario.nodes.length > 0,
      c.schema.fields.length > 0 || c.schema.groups.some((g) => g.fields.length > 0),
      c.funnel.length > 0 || c.rules.length > 0,
      c.tools.length > 0,
      true,
    ][j];
  const members = d.contacts
    .filter(
      (t) =>
        active(t) &&
        (!list || d.voice.lists.find((l) => l.id === list)?.contacts.includes(t.id)) &&
        (!only || available(d, t, c.id)),
    )
    .map((t) => ({
      id: t.id,
      name: t.name,
      company: get(d.companies, t.company).name || "",
      phone: t.phone,
      segment: t.segment || "",
      access: available(d, t, c.id) ? "Доступен" : "Исключён",
    }));

  async function launchMobileConfirmed() {
    setLaunchConfirmOpen(false);
    if (errors.some(Boolean) || starting || !phoneReady) return;
    setStarting(true);
    try {
      const line = await backendApi.mobile();
      if (!line.ready) throw new Error(line.message);
      const db = await publishMobileVersion((db) => {
        const next = { ...c, parallel: 1, serverId: c.id, number: "", contacts: audience.map(t => t.id) };
        draft(db, next);
        publish(db, next);
        get(db.campaigns, c.id).status = "На паузе";
      });
      if (!isMobile(config(db, get(db.campaigns, c.id)))) throw new Error("Сервер не подтвердил выбор телефона");
      const sync = await backendApi.syncCampaignAgent(c.id);
      if (!sync.synced) throw new Error(sync.message || "Агент не синхронизирован");
      const started = await backendApi.startDialer(c.id, 1, true);
      if (!started.enabled) throw new Error("Обзвон остался на паузе");
      await refreshWorkspace();
      nav("/telephony?campaign=" + c.id);
      toast.success("Кампания запущена через телефон");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Не удалось запустить обзвон");
    } finally { setStarting(false); }
  }

  async function launch() {
    if (errors.some(Boolean)) return;
    if (mobile) {
      if (starting || !phoneReady) return;
      setLaunchConfirmOpen(true);
      return;
    }
    const ok = change((db) => {
      draft(db, c);
      publish(db, { ...c, number: c.number || profile.name, contacts: audience.map((t) => t.id) });
    }, "Конфигурация сохранена");
    if (ok) nav("/telephony?campaign=" + c.id);
    if (ok && useDB.getState().backendOnline) {
      const targetId = c.serverId?.trim() || c.id;
      void (async () => {
        await backendApi.saveWorkspace(current(), true);
        const sync = await backendApi.syncCampaignAgent(targetId);
        await backendApi.startDialer(targetId, c.parallel);
        toast.success(sync.message || "Агент синхронизирован с ElevenLabs и очередь запущена");
      })().catch((e) =>
        toast.error(e instanceof Error ? e.message : "Ошибка синхронизации с сервером"),
      );
    }
  }

  return (
    <>
      <div className="draft-line">
        <b>{c.name || "Без названия"}</b>
        <small role="status">
          {saved === false
            ? "Есть несохранённые изменения — повторите сохранение"
            : published
              ? differsFromPublished
                ? hasSavedDraft && !hasUnsavedLocal
                  ? "Черновик сохранён"
                  : "Есть несохранённые изменения"
                : "Без изменений"
              : hasSavedDraft && !hasUnsavedLocal
                ? "Черновик сохранён"
                : "Новый черновик"}
        </small>
        <div className="row">
          {published && (hasSavedDraft || differsFromPublished) && (
            <Secondary on={discardDraft}>Сбросить черновик</Secondary>
          )}
          <Secondary
            disabled={published ? !differsFromPublished || (hasSavedDraft && !hasUnsavedLocal) : hasSavedDraft && !hasUnsavedLocal}
            on={persist}
          >
            Сохранить черновик
          </Secondary>
        </div>
      </div>
      <div className="row draft-meta">
        <small>Агент {agent.name || "не выбран"}</small>
        <small>Состояние {campaign.status || "Черновик"}</small>
        <small>Активная версия {published ? fmt(published.created) : "нет"}</small>
        <small>Шаг {i + 1} из 7</small>
      </div>
      <div className="step-picker"><Select required label="Шаг настройки" v={String(i)} opts={steps.map((name, j) => ({ id: String(j), name: "Шаг " + (j + 1) + " из 7 " + name + (complete(j) ? " Готово" : "") }))} on={(v) => { if (v) go(+v); }} /></div>
      <div className="wizard" data-step={i}>
        <nav>
          {steps.map((s, j) => (
            <button data-complete={complete(j)} aria-label={s + (complete(j) ? " Готово" : "")} aria-current={i === j ? "step" : undefined} key={s} onClick={() => go(j)}>
              <span>{complete(j) ? <StepDone size={16} /> : j + 1}</span>
              {s}
            </button>
          ))}
        </nav>
        <div className="stack min-w-0">
          <h2>{steps[i]}</h2>
          {i === 0 && (
            <>
              <Field
                label="Шаблон"
                options={["Агрозакупки", "С нуля"]}
                value={c.scenario.id === "agro" ? "Агрозакупки" : "С нуля"}
                on={(v) => {
                  if (v)
                    patch({
                      ...(v === "Агрозакупки" ? template(true) : blank()),
                      id: c.id,
                      agent: c.agent,
                      contacts: c.contacts,
                    });
                }}
              />
              <Field error={attempted && !c.name.trim() ? "Введите название" : undefined} label="Название" id="name" value={c.name} on={(name) => patch({ name })} />
              <Field
                label="Описание"
                type="textarea"
                value={c.description}
                on={(description) => patch({ description })}
              />
              <Field error={attempted && !c.goal.trim() ? "Укажите цель обзвона" : undefined} label="Цель обзвона" value={c.goal} on={(goal) => patch({ goal })} />
              <Field
                error={attempted && invalidAgent ? "Выберите агента" : undefined}
                label="AI-агент"
                options={d.agents.filter(active)}
                value={c.agent}
                on={(agent) => patch({ agent })}
              />
              {!attempted && invalidAgent && <small>Выберите агента</small>}
              {agent.id && <Avatar agent={agent} />}
            </>
          )}
          {i === 1 && (
            <>
              <div className="line">
                <Select
                  label="Все базы"
                  opts={d.voice.lists.map(({ id, name }) => ({ id, name }))}
                  v={list}
                  on={select}
                />
                <ImportContacts
                  on={(ids) => patch({ contacts: [...new Set([...c.contacts, ...ids])] })}
                />
              </div>
              <div className="row">
                <Check label="Только доступные" checked={only} on={limit} />
                <b>К обзвону {audience.length}</b>
                <small>Исключено {c.contacts.length - audience.length}</small>
              </div>
              <Grid
                rows={members}
                selection={{ ids: c.contacts, on: (contacts) => patch({ contacts }) }}
                cols={{
                  Контакт: "name",
                  Телефон: "phone",
                  Предприятие: "company",
                  Сегмент: "segment",
                  Допуск: "access",
                }}
                summary={(slice) => (
                  <div className="row">
                    <Secondary
                      disabled={!slice.length}
                      on={() =>
                        patch({ contacts: [...new Set([...c.contacts, ...slice.map((t) => t.id)])] })
                      }
                    >
                      Выбрать найденные {slice.length}
                    </Secondary>
                    <Secondary disabled={!c.contacts.length} on={() => patch({ contacts: [] })}>
                      Снять весь выбор
                    </Secondary>
                    <small>Выбрано {c.contacts.length}</small>
                  </div>
                )}
              />
            </>
          )}
          {i === 2 && (
            <>
              <details>
                <DisclosureSummary>Цель и инструкции</DisclosureSummary>
                <Field label="Цель разговора" value={c.goal} on={(goal) => patch({ goal })} />
                <Field
                  label="Инструкции для AI и обработка возражений"
                  type="textarea"
                  value={c.instructions}
                  on={(instructions) => patch({ instructions })}
                />
              </details>
              <details>
                <DisclosureSummary>Подключённые справочники {c.knowledge.length}</DisclosureSummary>
                <Multi
                  items={d.voice.knowledge}
                  ids={c.knowledge}
                  on={(knowledge) => patch({ knowledge })}
                />
                <Resources />
              </details>
              <Flow scenario={c.scenario} config={c} on={(scenario) => patch({ scenario })} />
            </>
          )}
          {i === 3 && <Schema c={c} edit={edit} />}
          {i === 4 && <Rules c={c} edit={edit} />}
          {i === 5 && (
            <>
              <Multi items={d.voice.tools} ids={c.tools} on={(tools) => patch({ tools })} />
              <Resources
                api
                names={c.schema.fields.map((f) => f.name)}
                groups={c.schema.groups}
                campaignMode
              />
              <p>Для вызова добавьте блок API на шаге 3 или действие в правиле.</p>
            </>
          )}
          {i === 6 && (
            <>
              <article className="launch-summary"><b>{mobile ? "Мой телефон · реальные звонки" : c.telephonyProvider === "asterisk" ? "Своя АТС Asterisk" : c.useVoximplant ? "Номера Voximplant RU" : "Симуляция"} · доступно контактов {audience.length}</b>{errors.some(Boolean) && <button className="err text-left" onClick={() => go(errors.findIndex(Boolean))}>{errors.find(Boolean)}</button>}</article>
              <DeliverySettings
                c={c}
                profiles={d.telephony}
                profile={profile}
                remote={remote}
                onMobileReady={setPhoneReady}
                patch={patch}
              />
              <article className="launch-readiness">
                <div className="launch-readiness-head">
                  <div>
                    <h2>Готовность к запуску</h2>
                    <p>
                      {published && !differsFromPublished
                        ? `Активная версия «${c.name}» (без изменений)`
                        : `Новая версия из черновика «${c.name}»`}
                    </p>
                  </div>
                  <div className="launch-meta-chips">
                    <span>Агент: <b>{agent.name || "Не выбран"}</b></span>
                    <span>Линия: <b>{c.number || (!c.useVoximplant && profile.name) || "Не выбрана"}</b></span>
                    <span>
                      Окно: <b>{c.start}–{c.end}</b> · {c.zone}
                      {c.schedule ? ` · старт ${fmt(c.schedule)}` : " · сразу после запуска"}
                    </span>
                  </div>
                </div>
                <div className="launch-checklist">
                  {steps.map((step, j) => {
                    const status = errors[j]
                      ? "error"
                      : complete(j)
                        ? "done"
                        : "muted";
                    const statusLabel = errors[j]
                      ? "Нужно исправить"
                      : complete(j)
                        ? "Готово"
                        : j === 5
                          ? "Без инструментов"
                          : "Не заполнено";
                    return (
                      <button
                        type="button"
                        className="launch-step-item"
                        data-complete={complete(j)}
                        data-status={status}
                        key={step}
                        onClick={() => go(j)}
                      >
                        <b>{step}</b>
                        <span className="launch-step-badge">{statusLabel}</span>
                      </button>
                    );
                  })}
                </div>
                <div className="launch-stats">
                  <div>
                    <small>Выбрано</small>
                    <b>{c.contacts.length}</b>
                  </div>
                  <div>
                    <small>Исключено</small>
                    <b>{c.contacts.length - audience.length}</b>
                  </div>
                  <div>
                    <small>Доступно</small>
                    <b>{audience.length}</b>
                  </div>
                  <div>
                    <small>Новых в очереди</small>
                    <b>
                      {
                        audience.filter(
                          (t) =>
                            !d.voice.queue.some((q) => q.campaign === c.id && q.contact === t.id) &&
                            !d.calls.some((a) => a.campaign === c.id && a.contact === t.id),
                        ).length
                      }
                    </b>
                  </div>
                </div>
                <small className="launch-readiness-note">
                  Повторно не добавляем тех, кто уже в очереди или кому звонили в этой кампании. При
                  запуске сохранится новая версия настроек.
                </small>
              </article>
              <details open>
                <DisclosureSummary>Предпросмотр конфигурации</DisclosureSummary>
                <Preview c={c} />
              </details>
              <p>Текстовый тест воспроизводит сценарий без звонка клиенту и без добавления в очередь.</p>
              <Secondary on={() => show(!test)}>
                {test ? "Закрыть тест" : "Текстовая симуляция"}
              </Secondary>
              {test && (
                <Flow
                  scenario={c.scenario}
                  config={c}
                  on={(scenario) => patch({ scenario })}
                  initialTest
                />
              )}
            </>
          )}
          {errors.map((e, j) =>
            e && (i === 6 ? j !== errors.findIndex(Boolean) : i === j && i !== 0) ? (
              <button key={j} className="err text-left" onClick={() => go(j)}>
                {steps[j]} {e}
              </button>
            ) : null,
          )}
          <div className="line">
            {i > 0 ? (
              <Secondary on={() => go(i - 1)}>
                Назад
              </Secondary>
            ) : (
              <Secondary
                on={() => {
                  persist();
                  nav("/agents/new?return=" + encodeURIComponent("/campaigns/new?edit=" + c.id));
                }}
              >
                Создать агента
              </Secondary>
            )}
            {i < 6 ? (
              <B onClick={() => {
                if (i === 0 && errors[0]) {
                  attempt(true);
                  requestAnimationFrame(() => document.querySelector<HTMLElement>(".wizard [data-invalid=true] :is(input,button)")?.focus());
                  return;
                }
                go(i + 1);
              }}>
                Продолжить
              </B>
            ) : (
              <B disabled={starting || test || errors.some(Boolean) || (mobile && !phoneReady)} onClick={launch}>
                {starting ? "Синхронизация…" : c.schedule > zoned(c.zone || "UTC") ? "Запланировать" : mobile ? "Запустить с телефона" : "Запустить кампанию"}
              </B>
            )}
          </div>
        </div>
      </div>
      <ConfirmModal
        open={launchConfirmOpen}
        title="Начать реальные звонки?"
        description={`Начать реальные звонки с SIM телефона? Контактов в списке — ${audience.length}. Звонки тарифицируются оператором и ElevenLabs.`}
        confirmLabel="Запустить"
        onConfirm={() => void launchMobileConfirmed()}
        onCancel={() => setLaunchConfirmOpen(false)}
      />
    </>
  );
}
