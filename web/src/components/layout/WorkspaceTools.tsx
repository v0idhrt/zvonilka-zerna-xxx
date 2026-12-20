import { Tooltip, TooltipTrigger, TooltipContent } from "@/components/ui/tooltip";
import { useState } from "react";
import { Moon, Sun, Search, ArrowUpRight, Users, AudioLines, Pause, Play } from "@/components/ui/icons";
import { Input, Link, B, Panel } from "@/components/shared/common";
import { active } from "@/entities/model";
import { refreshWorkspace, toggle, useDB } from "@/stores/useDB";
import { BackendSettingsPanel } from "@/features/BackendSettingsPanel";

export function VoiceMark() {
  return (
    <svg
      viewBox="0 0 40 40"
      width="38"
      height="38"
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.8"
      strokeLinecap="round"
    >
      {[0, 1, 2, 3, 4].map((i) => (
        <path key={i} transform={"translate(0 " + i * 5.5 + ")"} d="M4 10 C14 -3 25 21 36 7" />
      ))}
    </svg>
  );
}

function JumpTo({ close }: { close: () => void }) {
  const [query, search] = useState("");
  const d = useDB((s) => s.d);
  const options = [
    ...d.campaigns
      .filter(active)
      .map((r) => ({ name: r.name, path: "/campaigns/" + r.id, icon: AudioLines, type: "Кампания" })),
    ...d.agents
      .filter(active)
      .map((r) => ({ name: r.name, path: "/agents/" + r.id, icon: Users, type: "ИИ-менеджер" })),
  ].filter((x) => x.name?.toLowerCase().includes(query.trim().toLowerCase()));
  return (
    <Panel title="Быстрый переход" close={close}>
      <Input
        autoFocus
        aria-label="Найти кампанию или агента"
        placeholder="Кампания или ИИ-менеджер"
        value={query}
        onChange={(e) => search(e.target.value)}
      />
      <div className="jump-list">
        {options.map(({ path, name, icon: Icon, type }) => (
          <Link key={path} to={path} onClick={close}>
            <Icon size={16} />
            <span>
              {name}
              <small>{type}</small>
            </span>
            <ArrowUpRight size={16} />
          </Link>
        ))}
        {!options.length && <p role="status">Ничего не найдено</p>}
      </div>
    </Panel>
  );
}

export function WorkspaceTools() {
  const [open, show] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [light, setLight] = useState(() => document.documentElement.dataset.theme === "light");
  const sim = useDB((s) => s.sim);
  const backendOnline = useDB((s) => s.backendOnline);
  const syncing = useDB((s) => s.syncing);
  const themeLabel = light ? "Тёмная тема" : "Светлая тема";
  const simLabel = sim ? "Приостановить симуляцию" : "Возобновить симуляцию";
  function changeTheme() {
    const next = light ? "dark" : "light";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("voice-theme", next);
    setLight(!light);
  }
  return (
    <div className="workspace-tools">
      <Tooltip delayDuration={250}>
        <TooltipTrigger asChild>
          <B
            variant="outline"
            className="sim-control"
            data-running={sim}
            onClick={toggle}
            aria-label={simLabel}
          >
            {sim ? <Pause /> : <Play />}
            <span>{sim ? "Симуляция" : "На паузе"}</span>
          </B>
        </TooltipTrigger>
        <TooltipContent sideOffset={6}>{simLabel}</TooltipContent>
      </Tooltip>
      <B
        variant="secondary"
        className="max-w-[64px] px-2 text-[10px] leading-tight whitespace-normal sm:max-w-none sm:px-3 sm:text-xs sm:whitespace-nowrap"
        data-online={backendOnline}
        title="Настройки сервера AI"
        onClick={() => setSettingsOpen(true)}
      >
        {backendOnline ? (syncing ? "Синхронизация…" : "Сервер AI · Online") : "Локальный режим"}
      </B>
      <B
        size="icon"
        variant="secondary"
        title="Быстрый переход"
        aria-label="Быстрый переход"
        onClick={() => show(true)}
      >
        <Search />
      </B>
      <B size="icon" variant="secondary" title={themeLabel} aria-label={themeLabel} onClick={changeTheme}>
        {light ? <Moon /> : <Sun />}
      </B>
      {open && <JumpTo close={() => show(false)} />}
      {settingsOpen && (
        <BackendSettingsPanel
          close={() => setSettingsOpen(false)}
          onSaved={() => void refreshWorkspace()}
        />
      )}
    </div>
  );
}
