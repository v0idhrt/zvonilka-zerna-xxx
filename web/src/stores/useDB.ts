import {tick} from "@/services/engine"
import { create } from "zustand";
import { type DB, type Key, type Row } from "@/entities/model";
import { repository, update } from "@/services/data";
import { toast } from "sonner";
import { backendApi } from "@/services/backendApi";
type State = { d: DB; sim: boolean; backendOnline: boolean; syncing: boolean };
export const useDB = create<State>(() => ({
  d: repository.load(),
  sim: localStorage.sim === "on",
  backendOnline: false,
  syncing: false,
}));
export const current = () => useDB.getState().d;
// Publish one complete version before the phone can be armed. Drain the draft autosave first.
export async function publishMobileVersion(apply: (db: DB) => void) {
  if (!useDB.getState().backendOnline) throw new Error("Нет связи с сервером");
  if (pendingSaveTimer) window.clearTimeout(pendingSaveTimer);
  pendingSaveTimer = undefined;
  while (saving) await new Promise(resolve => window.setTimeout(resolve, 25));
  const db = structuredClone(current());
  apply(db);
  const revision = ++localRevision;
  useDB.setState({syncing:true});
  try {
    const saved = await backendApi.saveWorkspace(db);
    if (!saved.db || revision !== localRevision) throw new Error("Настройки изменились. Проверьте кампанию.");
    markDirty(false);
    lastServerJson = JSON.stringify(saved.db);
    repository.save(saved.db);
    useDB.setState({d:withLiveDurations(saved.db)});
    return saved.db;
  } catch (e) {
    if (dirty()) scheduleSave();
    throw e;
  } finally { useDB.setState({syncing:false}); }
}
let localRevision=0,pendingSaveTimer:number|undefined,pollTimer:number|undefined,polling=false,saving=0,lastServerJson="";
const dirty=()=>{try{return sessionStorage.getItem("workspace-dirty")==="1"}catch{return false}};
const markDirty=(v:boolean)=>{try{if(v)sessionStorage.setItem("workspace-dirty","1");else sessionStorage.removeItem("workspace-dirty")}catch{}};
function liveElapsedSec(c: Row, nowMs: number): number {
  const base = Number(c.duration) || 0;
  const iso = c.startedAt || "";
  const parsed = iso ? Date.parse(iso) : NaN;
  if (!Number.isFinite(parsed)) return base;
  return Math.max(base, Math.max(0, Math.floor((nowMs - parsed) / 1000)));
}
function withLiveDurations(db: DB): DB {
  if (!db.calls.some((c) => !!c.live && !!c.startedAt)) return db;
  const nowMs = Date.now();
  let changed = false;
  const calls = db.calls.map((c) => {
    if (!c.live || !c.startedAt) return c;
    const next = String(liveElapsedSec(c, nowMs));
    if (next === c.duration) return c;
    changed = true;
    return { ...c, duration: next };
  });
  return changed ? { ...db, calls } : db;
}
function applyServerDb(db: DB, force = false): void {
  const raw = JSON.stringify(db);
  if (!force && raw === lastServerJson) {
    if (!useDB.getState().backendOnline) useDB.setState({ backendOnline: true });
    return;
  }
  lastServerJson = raw;
  localRevision++;
  repository.save(db);
  useDB.setState(() => ({ d: withLiveDurations(db), backendOnline: true, sim: localStorage.sim === "on" }));
}
export async function refreshWorkspace():Promise<boolean>{
  try{
    if(dirty()){
      try{
        const flushed=await backendApi.saveWorkspace(current());
        markDirty(false);
        if(flushed.db){
          applyServerDb(flushed.db, true);
          return true;
        }
      }catch{}
    }
    let ws=await backendApi.getWorkspace();
    if(!ws.initialized||!ws.db)ws=await backendApi.hydrateWorkspace(current());
    if(ws.db){
      applyServerDb(ws.db, true);
      return true;
    }
    useDB.setState({backendOnline:true});
    return false;
  }catch{
    useDB.setState({backendOnline:false,syncing:false});
    return false;
  }
}
function scheduleSave(){
  if(pendingSaveTimer)window.clearTimeout(pendingSaveTimer);
  pendingSaveTimer=window.setTimeout(()=>{
    pendingSaveTimer=undefined;
    if(!useDB.getState().backendOnline)return;
    const snapshot=useDB.getState().d,revision=localRevision;
    saving++;
    useDB.setState({syncing:true});
    void backendApi.saveWorkspace(snapshot).then((saved)=>{
      if(localRevision===revision){
        markDirty(false);
        if(saved.db)lastServerJson=JSON.stringify(saved.db);
      }
    }).catch(()=>{}).finally(()=>{
      saving=Math.max(0,saving-1);
      if(!saving)useDB.setState({syncing:false});
    });
  },450);
}
export function commit(d: DB, msg = "Сохранено") {
  const saved=repository.save(d);
  localRevision++;
  useDB.setState({ d });
  if(msg&&saved)toast.success(msg);
  if(useDB.getState().backendOnline){markDirty(true);scheduleSave();}
  return saved;
}
export const save = (k: Key, r: Row, msg?: string) =>
  commit(update(current(), k, r), msg);
export function toggle() {
  const sim = !useDB.getState().sim;
  localStorage.sim = sim ? "on" : "off";
  useDB.setState({ sim });
}
let resetting=false;window.addEventListener("resetVoice",()=>resetting=true);window.addEventListener("pagehide", () => {
  if (!resetting) repository.save(current());
});
let n = 0;
setInterval(() => {
  const state = useDB.getState();
  if (state.sim && !state.syncing && !polling) {
    const d = tick(current());++n;localRevision++;
    useDB.setState({ d });
    if (n % 10 === 0) repository.save(d);
    return;
  }
  if (!state.sim && state.d.calls.some((c) => !!c.live && !!c.startedAt)) {
    const updated = withLiveDurations(state.d);
    if (updated !== state.d) useDB.setState({ d: updated });
  }
}, 1000);

function nextPollDelayMs(): number {
  const state = useDB.getState();
  if (!state.backendOnline) return 4000;
  const d = state.d;
  const liveCalls = d.calls.some((c) => !!c.live);
  const activeCampaigns = d.campaigns.some((c) => c.status === "Активна" || c.status === "Ожидает перезвонов");
  return liveCalls || activeCampaigns ? 1500 : 3000;
}

function scheduleNextPoll(): void {
  if (pollTimer) window.clearTimeout(pollTimer);
  pollTimer = window.setTimeout(() => {
    pollTimer = undefined;
    void pollOnce();
  }, nextPollDelayMs());
}

async function pollOnce(): Promise<void> {
  if (document.hidden || polling) {
    scheduleNextPoll();
    return;
  }
  const state = useDB.getState();
  if (state.syncing || pendingSaveTimer || dirty()) {
    scheduleNextPoll();
    return;
  }
  polling = true;
  const revision = localRevision;
  try {
    const ws = await backendApi.getWorkspace();
    if (!ws.db) return;
    const now = useDB.getState();
    if (now.syncing || pendingSaveTimer || dirty() || localRevision !== revision) return;
    applyServerDb(ws.db);
  } catch {
    if (useDB.getState().backendOnline) useDB.setState({ backendOnline: false });
  } finally {
    polling = false;
    scheduleNextPoll();
  }
}

document.addEventListener("visibilitychange", () => {
  if (!document.hidden) void pollOnce();
});
window.addEventListener("focus", () => {
  void pollOnce();
});

export function change(fn:(d:DB)=>void,msg=""){const d={...current(),voice:{...current().voice}};fn(d);return commit(d,msg)}
void refreshWorkspace().finally(() => scheduleNextPoll());
