import { useEffect, useState } from "react";
import type { CampaignConfig } from "@/entities/voice";
import type { Row } from "@/entities/model";
import { B, Link, Select } from "@/components/shared/common";
import { Field } from "./fields";
import { isMobile, mobileId, MobileLine } from "./MobileLine";
import { canSyncDelivery, syncDelivery, callerIds, delivery, explain, webAddress } from "@/services/voiceApi";

export function useNumbers(
  enabled: boolean,
  provider: "voximplant_ru" | "asterisk" = "voximplant_ru",
) {
  const [result, set] = useState<{ numbers: string[]; error?: string; loading: boolean }>({
    numbers: [],
    loading: true,
  });
  const [count, again] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    const control = new AbortController();
    set({ numbers: [], loading: true });
    callerIds(control.signal, provider)
      .then((numbers) => {
        if (!control.signal.aborted) set({ numbers, loading: false });
      })
      .catch((e) => {
        if (!control.signal.aborted) set({ numbers: [], error: explain(e), loading: false });
      });
    return () => control.abort();
  }, [enabled, count, provider]);
  return { ...result, refresh: () => again((n) => n + 1) };
}

function localNumbers(profile: Row) {
  return [
    ...new Set([profile.name, ...(profile.numbers || "").split(",").map((s) => s.trim())].filter(Boolean)),
  ];
}

export function deliveryError(c: CampaignConfig, profile: Row, remote: ReturnType<typeof useNumbers>) {
  const isAsterisk = c.telephonyProvider === "asterisk" || c.profile === "asterisk";
  const number = c.number || profile.name;
  if (!isMobile(c) && !isAsterisk && (!profile.id || profile.status !== "Подключён"))
    return "Подключите профиль ОАТС";
  if (isMobile(c)) {
    if (profile.id !== mobileId || c.parallel !== 1) return "Для телефона нужна одна линия на сервере";
  } else if (isAsterisk) {
    if (!number?.trim() || number === "—")
      return "Укажите исходящий номер или SIP-расширение";
  } else if (c.useVoximplant) {
    if (remote.loading) return "Загружаем номера Voximplant…";
    if (!c.number || !remote.numbers.includes(c.number))
      return "Исходящий номер недоступен. Выберите другой номер";
  } else if (!localNumbers(profile).includes(number)) {
    return "Исходящий номер недоступен. Выберите другой номер";
  }
  if (!c.zone || !c.start || c.end <= c.start) return "Проверьте часовой пояс и рабочее окно";
  if (
    ![c.parallel, c.attempts, c.interval].every((v) => Number.isSafeInteger(v) && v > 0) ||
    c.parallel > +profile.lines
  )
    return "Укажите положительные лимиты, параллельных звонков не больше " + profile.lines;
  if (!Number.isInteger(c.silenceSeconds ?? 8) || (c.silenceSeconds ?? 8) < 1)
    return "Задайте время тишины в целых секундах";
  if (c.postCallWebhook?.trim() && !webAddress(c.postCallWebhook.trim()))
    return "Для вебхука укажите HTTPS-адрес без логина и пароля";
  return "";
}

export function DeliverySettings({
  c,
  profile,
  profiles,
  remote,
  patch,
  onMobileReady,
}: {
  c: CampaignConfig;
  profile: Row;
  profiles: Row[];
  remote: ReturnType<typeof useNumbers>;
  patch: (changes: Partial<CampaignConfig>) => void;
  onMobileReady?: (ready: boolean) => void;
}) {
  const [syncing, busy] = useState(false);
  const [error, fail] = useState("");
  const [saved, mark] = useState("");
  const isAsterisk = c.telephonyProvider === "asterisk" || c.profile === "asterisk";
  const usesRemote = isAsterisk || !!c.useVoximplant;
  const mobile = isMobile(c);
  const source = mobile ? mobileId : isAsterisk ? "asterisk" : c.useVoximplant ? "vox" : "demo";
  const options = usesRemote ? remote.numbers : localNumbers(profile);
  const number = c.number || (!usesRemote ? profile.name : "");
  const nonAsteriskProfile =
    !mobile && c.profile !== "asterisk"
      ? profile
      : profiles.find((p) => p.id === "voximplant_ru") ||
        profiles.find((p) => p.id !== "asterisk") ||
        profile;
  const config = delivery(c, profile.name);
  const serverId = c.serverId?.trim() || "";
  const fingerprint = JSON.stringify([serverId, config]);
  async function send() {
    if (!serverId || syncing || deliveryError(c, profile, remote)) return;
    fail("");
    busy(true);
    try {
      await syncDelivery(serverId, config);
      mark(fingerprint);
    } catch (e) {
      fail(explain(e));
    } finally {
      busy(false);
    }
  }
  return (
    <>
      <article>
        <div className="line">
          <h3>Исходящая линия</h3>
          {usesRemote && (
            <B variant="outline" disabled={remote.loading} onClick={remote.refresh}>
              Обновить номера
            </B>
          )}
        </div>
        <div className="v-fields">
          <label className="v-field">
            <span>Источник номеров</span>
            <Select
              required
              label="Источник номеров"
              opts={[
                { id: "demo", name: "Симуляция" },
                { id: mobileId, name: "Мой телефон · Bluetooth" },
                { id: "vox", name: "Voximplant RU" },
                { id: "asterisk", name: "Своя АТС Asterisk" },
              ]}
              v={source}
              on={(v) => {
                if (v === mobileId) {
                  patch({ telephonyProvider: mobileId, profile: mobileId, useVoximplant: false,
                    number: "", parallel: 1, serverId: c.id });
                } else if (v === "asterisk") {
                  patch({
                    telephonyProvider: "asterisk",
                    useVoximplant: false,
                    profile: "asterisk",
                    number: "",
                  });
                } else if (v === "vox") {
                  patch({
                    telephonyProvider: "voximplant_ru",
                    useVoximplant: true,
                    profile: nonAsteriskProfile.id,
                    number: "",
                  });
                } else {
                  patch({
                    telephonyProvider: "voximplant_ru",
                    useVoximplant: false,
                    profile: nonAsteriskProfile.id,
                    number: nonAsteriskProfile.name,
                  });
                }
              }}
            />
          </label>
          {source === "demo" && (
            <Field
              label="Профиль ОАТС"
              options={profiles
                .filter((a) => a.id !== "asterisk" && a.id !== mobileId)
                .map((a) => ({ id: a.id, name: a.provider || a.name }))}
              value={c.profile}
              on={(id) => patch({ profile: id, number: profiles.find((a) => a.id === id)?.name })}
            />
          )}
          {mobile ? null : isAsterisk ? (
            <>
              {remote.numbers.length > 0 && (
                <label className="v-field">
                  <span>Исходящий номер или SIP-телефон</span>
                  <Select
                    label="Исходящий номер"
                    opts={remote.numbers}
                    v={c.number || ""}
                    on={(number) => patch({ number })}
                  />
                </label>
              )}
              <Field
                label={
                  remote.numbers.length > 0
                    ? "Свой Caller ID / SIP-расширение"
                    : "Исходящий номер / SIP-расширение"
                }
                placeholder={profile.name && profile.name !== "—" ? profile.name : "+79991234567 или 100"}
                value={c.number || ""}
                on={(number) => patch({ number })}
              />
            </>
          ) : (
            <label className="v-field">
              <span>Исходящий номер</span>
              <Select
                required
                label="Исходящий номер"
                opts={options}
                v={number}
                on={(number) => patch({ number })}
              />
            </label>
          )}
        </div>
        {mobile && <MobileLine onReady={onMobileReady} />}
        <div className="line">
          {usesRemote && (
            <p role="status">
              {remote.loading
                ? "Загружаем номера…"
                : remote.error
                  ? `Номера ${isAsterisk ? "Asterisk" : "Voximplant"} недоступны. ` + remote.error
                  : remote.numbers.length
                    ? `Доступно номеров ${isAsterisk ? "Asterisk" : "Voximplant"} ` + remote.numbers.length
                    : isAsterisk
                      ? "В Asterisk нет доступных номеров — укажите свой Caller ID или SIP-расширение."
                      : "В Voximplant нет доступных номеров."}
            </p>
          )}
          <Link to="/telephony?tab=3" className="ref">
            Настроить подключения
          </Link>
        </div>
        {usesRemote && (
          <Field label="ID кампании на сервере" value={c.serverId} on={(serverId) => patch({ serverId })} />
        )}
        {usesRemote && (
          <p>
            Выбор номера сохраняется в настройках кампании. Локальный запуск использует симуляцию и не звонит
            абонентам.
          </p>
        )}
      </article>
      <article>
        <h3>Расписание и повторы</h3>
        <div className="v-fields">
          <Field
            label="Часовой пояс"
            options={Intl.supportedValuesOf("timeZone")}
            value={c.zone}
            on={(zone) => patch({ zone })}
          />
          <Field label="Начало рабочего дня" type="time" value={c.start} on={(start) => patch({ start })} />
          <Field label="Конец рабочего дня" type="time" value={c.end} on={(end) => patch({ end })} />
          <Field
            label="Запланировать запуск"
            type="datetime-local"
            value={c.schedule}
            on={(schedule) => patch({ schedule })}
          />
          {!mobile && <Field
            label="Параллельные звонки"
            type="number"
            value={c.parallel || ""}
            on={(v) => patch({ parallel: +v })}
          />}
          <Field
            label="Повторы после недозвона"
            type="number"
            value={c.attempts ? config.max_retries : ""}
            on={(v) => patch({ attempts: v === "" ? 0 : Number(v) + 1 })}
          />
          <Field
            label="Интервал, мин"
            type="number"
            value={c.interval || ""}
            on={(v) => patch({ interval: +v })}
          />
          <Field
            label="Сброс при тишине, с"
            type="number"
            value={config.silence_hangup_seconds || ""}
            on={(v) => patch({ silenceSeconds: +v })}
          />
        </div>
        <p>
          {mobile ? "Один разговор за раз." : "Линий в симуляции " + profile.lines + "."} Первая попытка не входит в число повторов. Для тишины
          рекомендуем 7–10 секунд.
        </p>
        <Field
          label="Вебхук после звонка"
          type="url"
          value={c.postCallWebhook}
          on={(postCallWebhook) => patch({ postCallWebhook })}
        />
        <p>Необязательный HTTPS-адрес без секретов. В симуляции события не отправляются.</p>
      </article>
      {usesRemote &&
        (canSyncDelivery ? (
          <article>
            <h3>Настройки на сервере</h3>
            <p>
              Обновятся параметры обзвона выбранной серверной кампании. Запуск и загрузка контактов не
              выполняются.
            </p>
            <div className="row">
              <B
                disabled={
                  syncing || !serverId || !!deliveryError(c, profile, remote) || saved === fingerprint
                }
                onClick={send}
              >
                {syncing ? "Отправляем…" : "Сохранить параметры на сервере"}
              </B>
              {saved === fingerprint && <p role="status">Параметры переданы на сервер.</p>}
            </div>
            {error && (
              <p role="alert" className="err">
                {error}
              </p>
            )}
          </article>
        ) : (
          <p>
            Настройки кампании сохраняются локально. Адрес обновления кампании на сервере пока не настроен.
          </p>
        ))}
    </>
  );
}
