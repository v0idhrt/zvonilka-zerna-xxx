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
    repository.save(saved.db);
    useDB.setState({d:saved.db});
    return saved.db;
  } catch (e) {
    if (dirty()) scheduleSave();
    throw e;
  } finally { useDB.setState({syncing:false}); }
}
let localRevision=0,pendingSaveTimer:number|undefined,polling=false,saving=0;
const dirty=()=>{try{return sessionStorage.getItem("workspace-dirty")==="1"}catch{return false}};
const markDirty=(v:boolean)=>{try{if(v)sessionStorage.setItem("workspace-dirty","1");else sessionStorage.removeItem("workspace-dirty")}catch{}};
export async function refreshWorkspace():Promise<boolean>{
  try{
    if(dirty()){
      try{
        const flushed=await backendApi.saveWorkspace(current());
        markDirty(false);
        if(flushed.db){
          const db=flushed.db;
          localRevision++;
          repository.save(db);
          useDB.setState(()=>({d:db,backendOnline:true,sim:localStorage.sim==="on"}));
          return true;
        }
      }catch{}
    }
    let ws=await backendApi.getWorkspace();
    if(!ws.initialized||!ws.db)ws=await backendApi.hydrateWorkspace(current());
    if(ws.db){
      const db=ws.db;
      localRevision++;
      repository.save(db);
      useDB.setState(()=>({d:db,backendOnline:true,sim:localStorage.sim==="on"}));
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
    void backendApi.saveWorkspace(snapshot).then(()=>{
      if(localRevision===revision)markDirty(false);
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
  if (useDB.getState().sim && !useDB.getState().syncing && !polling) {
    const d = tick(current());++n;localRevision++;
    useDB.setState({ d });
    if (n % 10 === 0) repository.save(d);
  }
}, 1000);
setInterval(() => {
  const state=useDB.getState();
  if(!state.backendOnline||state.syncing||pendingSaveTimer||polling||dirty())return;
  const d=state.d;
  const liveCalls=d.calls.some(c=>!!c.live);
  const activeCampaigns=d.campaigns.some(c=>c.status==="Активна"||c.status==="Ожидает перезвонов");
  if(!liveCalls&&!activeCampaigns)return;
  polling=true;
  const revision=localRevision;
  void backendApi.getWorkspace().then(ws=>{
    if(!ws.db)return;
    const now=useDB.getState();
    if(!now.backendOnline||now.syncing||pendingSaveTimer||localRevision!==revision)return;
    localRevision++;
    repository.save(ws.db);
    useDB.setState({d:ws.db});
  }).catch(()=>{}).finally(()=>{polling=false});
}, 5000);

export function change(fn:(d:DB)=>void,msg=""){const d={...current(),voice:{...current().voice}};fn(d);return commit(d,msg)}
void refreshWorkspace();
