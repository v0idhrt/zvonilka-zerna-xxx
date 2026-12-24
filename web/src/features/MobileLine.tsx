import { useEffect, useState } from "react";
import { PhoneCall, RadioTower } from "@/components/ui/icons";
import { B } from "@/components/shared/common";
import { backendApi, type MobileStatus } from "@/services/backendApi";
import type { CampaignConfig } from "@/entities/voice";
import "./mobile-line.css";

export const mobileId = "asterisk_mobile";
export function isMobile(c?: CampaignConfig) {
  return c?.profile === mobileId || c?.telephonyProvider === mobileId;
}

const states = {
  offline: "Отключён", ready: "Готов к звонкам", connecting: "Подключение",
  busy: "Линия занята", error: "Нет связи", unconfigured: "Требуется настройка",
};

export function MobileLine({ onReady }: { onReady?: (ready: boolean) => void }) {
  const [line, setLine] = useState<MobileStatus>();
  const [error, fail] = useState("");
  const [saving, setSaving] = useState(false);
  const ready = !!line?.ready && !error && !saving;
  useEffect(() => {
    onReady?.(ready);
    return () => onReady?.(false);
  }, [ready, onReady]);
  useEffect(() => {
    if (saving) return;
    let live = true;
    let timer: number;
    async function read() {
      let delay = 3000;
      try {
        const data = await backendApi.mobile();
        if (live) { setLine(data); fail(""); }
        if (data.state === "connecting") delay = 1000;
      } catch {
        if (live) fail("Нет связи с сервером. Откройте приложение на ноутбуке с Asterisk.");
      } finally {
        if (live) timer = window.setTimeout(read, delay);
      }
    }
    void read();
    return () => { live = false; window.clearTimeout(timer); };
  }, [saving]);

  async function toggle() {
    setSaving(true);
    try {
      const result = await backendApi.mobile(line?.enabled ? "disconnect" : "connect");
      setLine(result);
      fail("");
    } catch (e) {
      fail(e instanceof Error ? e.message : "Не удалось изменить подключение");
    } finally { setSaving(false); }
  }
  const state = error ? "error" : line?.state;
  return (
    <section className="mobile-line" aria-label="Мой телефон" data-line={state}>
      <div className="mobile-device">
        <span className="mobile-receiver"><PhoneCall size={22} /></span>
        <div>
          <small>МОЙ ТЕЛЕФОН · BLUETOOTH</small>
          <h3>{line?.device || "Мобильный телефон"}</h3>
        </div>
      </div>
      <div className="mobile-signal" role="status">
        <RadioTower size={17} /> {state ? states[state] : "Проверяем связь…"}
      </div>
      <p>{error || line?.message}</p>
      <B variant={line?.enabled ? "outline" : "default"} onClick={toggle}
        disabled={saving || !line || state === "busy" || state === "unconfigured"}>
        {saving ? "Подождите…" : line?.enabled ? "Отключить" : "Подключить телефон"}
      </B>
      <small>Одна линия · SIM по умолчанию. При потере связи очередь продолжится после подключения.</small>
    </section>
  );
}
