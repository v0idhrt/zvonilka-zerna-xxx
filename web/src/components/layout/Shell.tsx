import {
  Sidebar,
  SidebarHeader,
  SidebarFooter,
  SidebarContent,
  SidebarGroup,
  SidebarInset,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  SidebarTrigger,
  useSidebar,
} from "@/components/ui/sidebar";
import { VoiceMark, WorkspaceTools } from "./WorkspaceTools";
import { Users, PhoneCall, Columns3, History, ChevronLeft } from "@/components/ui/icons";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useEffect, type ReactNode } from "react";
import { Switch, Select } from "@/components/shared/common";
import { useDB } from "@/stores/useDB";
import { get } from "@/entities/model";
const menu = [
  ["campaigns", "Агенты и кампании", Users],
  ["telephony", "Телефония и очередь", PhoneCall],
  ["results", "Результаты", Columns3],
  ["calls", "Журнал звонков", History],
] as const;
function Layout({ children }: { children: ReactNode }) {
  const { state, isMobile, setOpenMobile } = useSidebar(),
    mini = state === "collapsed" && !isMobile;
  const loc = useLocation(),
    [, path, id] = loc.pathname.split("/"),
    nav = useNavigate(),
    [p, set] = useSearchParams(),
    d = useDB((s) => s.d);
  const section = path === "agents" ? "campaigns" : path === "contacts" ? "telephony" : path;
  const page = menu.find((a) => a[0] === section) || menu[0];
  const active =
    p.get("campaign") ??
    sessionStorage.campaign ??
    (section === "results" ? d.campaigns[0]?.id : "") ??
    "";
  useEffect(() => {
    setOpenMobile(false);
    window.scrollTo(0, 0);
    if (p.has("campaign")) sessionStorage.campaign = active;
    else if (section === "results" && active) sessionStorage.campaign = active;
  }, [loc.pathname, loc.search]);
  const title = !id
    ? page[1]
    : path === "calls"
      ? "Звонок " + get(d.contacts, get(d.calls, id).contact).name
      : path === "agents"
        ? id === "new"
          ? "Новый агент"
          : get(d.agents, id).name
        : path === "contacts"
          ? d.voice.lists.find((l) => l.id === id)?.name
          : id === "new"
            ? p.has("edit")
              ? "Настройка кампании"
              : "Новая кампания"
            : get(d.campaigns, id).name;
  return (
    <>
      <Sidebar collapsible="icon">
        <SidebarHeader>
          <Link className="voice-brand" to="/campaigns" aria-label="Voice AI">
            <VoiceMark />
            {!mini && "Voice AI"}
          </Link>
        </SidebarHeader>
        <SidebarContent>
          <SidebarGroup>
            <SidebarMenu>
              {menu.map(([key, label, Icon]) => (
                <SidebarMenuItem key={key}>
                  <SidebarMenuButton asChild tooltip={label} isActive={section === key}>
                    <Link
                      aria-current={section === key ? "page" : undefined}
                      aria-label={label}
                      to={"/" + key + (key !== "campaigns" && active ? "?campaign=" + active : "")}
                    >
                      <Icon />
                      {!mini && <span>{label}</span>}
                    </Link>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              ))}
            </SidebarMenu>
          </SidebarGroup>
        </SidebarContent>
        <SidebarFooter>
          <SidebarTrigger
            title={mini ? "Развернуть меню" : "Свернуть меню"}
            aria-label={mini ? "Развернуть меню" : "Свернуть меню"}
          />
        </SidebarFooter>
      </Sidebar>
      <header className="top">
        {isMobile && <SidebarTrigger aria-label="Меню" />}
        <h1 title={title || page[1]}>{title || page[1]}</h1>
        <WorkspaceTools />
      </header>
      <SidebarInset className="min-w-0">
        <div className="workspace">
          {id && (
            <Link className="back-link" to={path === "contacts" ? "/telephony?tab=2" : "/" + path}>
              <ChevronLeft size={16} />
              {path==="campaigns" && id==="new" ? "К кампаниям" : "Назад"}
            </Link>
          )}
          {!id && section === "campaigns" && (
            <Switch
              items={["Кампании", "ИИ-менеджеры", "База знаний", "Внешние инструменты"]}
              value={
                path === "agents"
                  ? 1
                  : p.get("catalog") === "knowledge"
                    ? 2
                    : p.get("catalog") === "tools"
                      ? 3
                      : 0
              }
              on={(i) =>
                nav(
                  ["/campaigns", "/agents", "/campaigns?catalog=knowledge", "/campaigns?catalog=tools"][
                    i
                  ],
                )
              }
            />
          )}
          {!id && section !== "campaigns" && path !== "contacts" && !(section === "telephony" && p.get("tab") === "3") && (
            <div className="scope">
              <Select
                label={section === "results" ? "Выберите кампанию" : "Все кампании"}
                opts={d.campaigns}
                v={active}
                on={(v) => {
                  sessionStorage.campaign = v;
                  p.set("campaign", v);
                  set(p);
                }}
              />
            </div>
          )}
          {children}
        </div>
      </SidebarInset>
    </>
  );
}
export function Shell({ children }: { children: ReactNode }) {
  return (
    <SidebarProvider defaultOpen={document.cookie.split("; ").includes("sidebar_state=true")}>
      <Layout>{children}</Layout>
    </SidebarProvider>
  );
}
