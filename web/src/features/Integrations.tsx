import { useEffect, useState } from "react";
import { B, Panel } from "@/components/shared/common";
import { Input } from "@/components/ui/input";
import { PhoneCall, AudioLines, ClipboardList, Check, PhoneOff, RadioTower } from "@/components/ui/icons";
import { toast } from "sonner";
import { DisclosureSummary } from "@/components/ui/disclosure";
import {
  readCredentials,
  saveCredentials,
  checkConnection,
  callerIds,
  explain,
  isPhone,
  hangup,
  webAddress,
  type Payload,
} from "@/services/voiceApi";

type FieldSpec = [
  key: string,
  label: string,
  kind?: "password" | "id" | "number" | "phone" | "url" | "modelUrl",
  example?: string,
];
const groups: { name: string; icon: typeof PhoneCall; description: string; fields: FieldSpec[] }[] = [
  {
    name: "Voximplant RU",
    icon: PhoneCall,
    description: "Исходящие номера, приложение и маршрутизация",
    fields: [
      ["voximplant_account_id", "ID аккаунта", "id"],
      ["voximplant_application_id", "ID приложения", "id"],
      ["voximplant_rule_id", "ID правила маршрутизации", "id"],
      ["voximplant_caller_id", "Номер по умолчанию", "phone", "+79990000000"],
      ["voximplant_api_key", "Ключ Platform API", "password"],
    ],
  },
  {
    name: "ElevenLabs",
    icon: AudioLines,
    description: "Голос, диалоговая модель и звук в разговоре",
    fields: [
      ["elevenlabs_api_key", "Ключ ElevenLabs", "password"],
      ["elevenlabs_voice_id", "ID голоса"],
      ["elevenlabs_llm_model", "Модель диалога", undefined, "glm-52"],
      ["elevenlabs_tts_model", "Модель синтеза", undefined, "eleven_v4_turbo"],
      ["elevenlabs_tts_speed", "Скорость речи", "number"],
      ["elevenlabs_tts_stability", "Стабильность", "number"],
      ["elevenlabs_bg_sound", "Фоновый звук"],
      ["elevenlabs_bg_volume", "Громкость фона", "number"],
      ["elevenlabs_filter_preset", "Аудиофильтр", undefined, "bright_phone"],
      ["elevenlabs_room_reverb", "Акустика", undefined, "small_room"],
    ],
  },
  {
    name: "Обработка звонков",
    icon: ClipboardList,
    description: "Извлечение данных, модель и адрес вебхуков",
    fields: [
      ["postcall_llm_base_url", "Адрес OpenAI-совместимого API", "modelUrl", "https://…/v1"],
      ["postcall_llm_model", "Модель обработки", undefined, "gpt-4o-mini"],
      ["postcall_llm_api_key", "Ключ модели обработки", "password"],
      ["public_webhook_base_url", "Публичный HTTPS-адрес бэкенда", "url", "https://…"],
    ],
  },
  {
    name: "Своя АТС Asterisk",
    icon: RadioTower,
    description: "Свой SIP-телефон, GSM-шлюз или SIP-транк через Asterisk ARI",
    fields: [
      ["asterisk_ari_url", "URL ARI", "modelUrl", "http://127.0.0.1:8088/ari"],
      ["asterisk_ari_username", "Пользователь ARI", undefined, "zvonilka"],
      ["asterisk_ari_password", "Пароль ARI", "password"],
      ["asterisk_stasis_app", "Stasis-приложение", undefined, "zvonilka-ai"],
      ["asterisk_sip_trunk", "SIP-транк / GSM-шлюз", undefined, "gsm-gateway"],
      ["asterisk_caller_id", "Ваш номер / Caller ID", undefined, "+79991234567 или 100"],
      ["asterisk_context", "Dialplan-контекст", undefined, "zvonilka-outbound"],
      ["asterisk_endpoint_template", "Шаблон канала", undefined, "PJSIP/{to}@{trunk}"],
    ],
  },
];

type Values = Record<string, string>;
const specs: FieldSpec[] = [
  ...groups.flatMap((g) => g.fields),
  ["telephony_provider", "Провайдер телефонии"],
];
function visibleSettings(raw: Payload) {
  const values: Values = {};
  for (const [key, , kind] of specs) {
    const value = raw[key];
    if (kind === "password" && raw[key + "_configured"] === false) values[key + "_missing"] = "1";
    if (kind !== "password" && (typeof value === "string" || typeof value === "number"))
      values[key] = String(value);
  }
  return values;
}

function Settings({
  index,
  saved,
  online,
  close,
  update,
}: {
  index: number;
  saved: Values;
  online: boolean;
  close: () => void;
  update: (values: Values) => void;
}) {
  const fields: FieldSpec[] = groups[index].fields;
  const [values, set] = useState<Values>({});
  const [error, fail] = useState("");
  const [pending, busy] = useState(false);
  const [message, notify] = useState("");
  const dirty = fields.filter(
    ([k, , kind]) =>
      k in values && (kind === "password" ? !!values[k].trim() : values[k].trim() !== (saved[k] ?? "")),
  );
  async function submit() {
    if (!online || pending || !dirty.length) return;
    const changes: Payload = {};
    for (const [key, label, kind] of dirty) {
      const value = values[key].trim();
      if (kind === "id" && (!/^\d+$/.test(value) || !Number.isSafeInteger(+value) || +value < 1))
        return fail(label + " должен быть положительным целым числом.");
      if (kind === "number" && (!value || !Number.isFinite(+value)))
        return fail("Введите число в поле «" + label + "».");
      if (kind === "phone" && !isPhone(value))
        return fail("Укажите номер с кодом страны, например +79990000000.");
      if ((kind === "url" || kind === "modelUrl") && !webAddress(value, kind === "modelUrl"))
        return fail("Проверьте адрес в поле «" + label + "».");
      changes[key] = kind === "id" || kind === "number" ? Number(value) : value;
    }
    busy(true);
    fail("");
    notify("");
    try {
      await saveCredentials(changes);
      const next = { ...saved, ...visibleSettings(changes) };
      for (const key of Object.keys(changes)) delete next[key + "_missing"];
      update(next);
      set({});
      notify("Настройки сохранены на сервере.");
    } catch (e) {
      fail(explain(e));
    } finally {
      busy(false);
    }
  }
  return (
    <Panel
      side
      title={groups[index].name}
      close={() => {
        if (!pending) close();
      }}
    >
      <p>Настройки общие для всех кампаний. Заполните только те поля, которые хотите изменить.</p>
      {!online && <p role="status">Для редактирования нужен доступ к API. В симуляции ключи недоступны.</p>}
      <form
        className="stack"
        autoComplete="off"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <div className="v-fields">
          {fields.map(([key, label, kind, example]) => {
            const secret = kind === "password";
            return (
              <label
                key={key}
                className={"v-field " + (secret || kind === "url" || kind === "modelUrl" ? "wide" : "")}
              >
                <span>{label}</span>
                <Input
                  type={
                    secret ? "password" : kind === "number" ? "number" : kind === "phone" ? "tel" : "text"
                  }
                  aria-label={label}
                  autoComplete={secret ? "new-password" : "off"}
                  spellCheck={false}
                  step={kind === "number" ? "any" : undefined}
                  inputMode={kind === "id" ? "numeric" : undefined}
                  disabled={!online || pending}
                  placeholder={secret ? "Оставьте пустым, чтобы сохранить текущий ключ" : example}
                  value={values[key] ?? saved[key] ?? ""}
                  onChange={(e) => {
                    set({ ...values, [key]: e.target.value });
                    notify("");
                    fail("");
                  }}
                />
              </label>
            );
          })}
        </div>
        {index === 0 && (
          <p>
            Для внешней АТС зарегистрируйте SIP-транк и настройте SIP URI в панели Voximplant. Публичный адрес
            сервера задаётся в «Обработке звонков».
          </p>
        )}
        {index === 1 && (
          <p>
            Например, для диалога можно использовать gemini-2.0-flash или gpt-4o-mini. Доступность модели
            зависит от аккаунта ElevenLabs.
          </p>
        )}
        {index === 3 && (
          <p>
            Укажите URL ARI, пользователя и пароль из ari.conf. Для своего SIP-телефона оставьте
            SIP-транк пустым и задайте шаблон канала, например PJSIP/{"{to}"} или PJSIP/100.
          </p>
        )}
        <p>Ключ передаётся только при замене. После сохранения поле очищается.</p>
        {error && (
          <p role="alert" className="err">
            {error}
          </p>
        )}
        {message && <p role="status">{message}</p>}
        <div className="row">
          <B type="submit" disabled={!online || !dirty.length || pending}>
            {pending ? "Сохраняем…" : "Сохранить на сервере"}
          </B>
          <B type="button" variant="outline" disabled={pending} onClick={close}>
            Закрыть
          </B>
        </div>
      </form>
    </Panel>
  );
}

export function Hangup({ id, disabled = false }: { id?: string; disabled?: boolean }) {
  const [confirm, show] = useState(false);
  const [number, enter] = useState("");
  const [pending, busy] = useState(false);
  const [error, fail] = useState("");
  const [sent, done] = useState(false);
  const callId = id || number.trim();
  async function stop() {
    if (!callId || pending || sent) return;
    busy(true);
    fail("");
    try {
      await hangup(callId);
      done(true);
    } catch (e) {
      fail(explain(e));
    } finally {
      busy(false);
    }
  }
  return (
    <>
      <B
        variant="outline"
        disabled={disabled || (!!id && sent)}
        onClick={() => {
          fail("");
          done(false);
          enter("");
          show(true);
        }}
      >
        <PhoneOff />
        {sent && id ? "Запрос отправлен" : "Завершить звонок АТС"}
      </B>
      {confirm && (
        <Panel
          title="Завершение звонка"
          close={() => {
            if (!pending) show(false);
          }}
        >
          {sent ? (
            <p role="status">Сервер принял запрос на завершение звонка.</p>
          ) : (
            <>
              <p>Это прервёт реальный телефонный разговор. Действие нельзя отменить.</p>
              {id ? (
                <b>Звонок {id}</b>
              ) : (
                <label className="v-field">
                  ID активного звонка на сервере
                  <Input
                    autoComplete="off"
                    disabled={pending}
                    value={number}
                    onChange={(e) => enter(e.target.value)}
                  />
                </label>
              )}
              {error && (
                <p role="alert" className="err">
                  {error}
                </p>
              )}
              <B variant="destructive" disabled={!callId || pending} onClick={stop}>
                {pending ? "Отправляем…" : "Подтвердить сброс"}
              </B>
            </>
          )}
          <B variant="outline" disabled={pending} onClick={() => show(false)}>
            {sent ? "Закрыть" : "Отмена"}
          </B>
        </Panel>
      )}
    </>
  );
}

export function Integrations() {
  const [values, update] = useState<Values>({});
  const [active, edit] = useState<number>();
  const [error, fail] = useState("");
  const [loading, load] = useState(true);
  const [reload, retry] = useState(0);
  const [checking, check] = useState(false);
  const [checkedProvider, setCheckedProvider] = useState<
    "voximplant_ru" | "asterisk"
  >("voximplant_ru");
  const [switching, setSwitching] = useState<
    "voximplant_ru" | "asterisk" | ""
  >("");
  const [connected, mark] = useState(false);
  const [phones, show] = useState<string[]>([]);
  const [issue, warn] = useState("");
  const activeProvider =
    values.telephony_provider === "asterisk" ? "asterisk" : "voximplant_ru";
  useEffect(() => {
    const controller = new AbortController();
    load(true);
    fail("");
    update({});
    mark(false);
    warn("");
    show([]);
    readCredentials(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) update(visibleSettings(data));
      })
      .catch((e) => {
        if (!controller.signal.aborted) fail(explain(e));
      })
      .finally(() => {
        if (!controller.signal.aborted) load(false);
      });
    return () => controller.abort();
  }, [reload]);
  const online = !loading && !error;
  async function verify(provider: "voximplant_ru" | "asterisk" = "voximplant_ru") {
    check(true);
    setCheckedProvider(provider);
    warn("");
    mark(false);
    show([]);
    try {
      await checkConnection(provider);
      mark(true);
      show(await callerIds(undefined, provider));
    } catch (e) {
      warn(explain(e));
    } finally {
      check(false);
    }
  }
  async function switchProvider(provider: "voximplant_ru" | "asterisk") {
    if (!online || switching) return;
    setSwitching(provider);
    fail("");
    warn("");
    try {
      await saveCredentials({ telephony_provider: provider });
      update({ ...values, telephony_provider: provider });
      mark(false);
      toast.success(
        provider === "asterisk"
          ? "Активный провайдер: Своя АТС Asterisk"
          : "Активный провайдер: Voximplant RU",
      );
    } catch (e) {
      fail(explain(e));
    } finally {
      setSwitching("");
    }
  }
  return (
    <div className="stack integrations">
      <div className="line">
        <h2>Подключения для всех кампаний</h2>
      </div>
      <div className={error || issue ? "line consent" : "line"}>
        <p role={issue ? "alert" : "status"}>
          {loading
            ? "Проверяем доступ к API…"
            : error ||
              (issue
                ? `Проверка ${checkedProvider === "asterisk" ? "Asterisk" : "Voximplant"} ` + issue
                : `API доступен. Активный провайдер: ${
                    activeProvider === "asterisk" ? "Своя АТС Asterisk" : "Voximplant RU"
                  }. Настройки применяются на сервере.`)}
        </p>
        <B
          variant="outline"
          disabled={loading || checking}
          onClick={() => (issue ? verify() : retry(reload + 1))}
        >
          {error || issue ? "Повторить" : "Обновить"}
        </B>
      </div>

      <div className="cards">
        {groups.map(({ name, description, icon: Icon, fields }, i) => (
          <article key={name}>
            <div className="row">
              <Icon size={20} />
              <h3>{name}</h3>
            </div>
            <p>{description}</p>
            {online && fields.some(([key]) => values[key + "_missing"]) && (
              <b className="attention">Ключ не настроен</b>
            )}
            <div className="stack">
              {i === 0 && values.voximplant_caller_id && <b>{values.voximplant_caller_id}</b>}
              {i === 1 && values.elevenlabs_llm_model && <b>{values.elevenlabs_llm_model}</b>}
              {i === 2 && values.postcall_llm_model && <b>{values.postcall_llm_model}</b>}
              {i === 3 && (values.asterisk_caller_id || values.asterisk_ari_url) && (
                <b>{values.asterisk_caller_id || values.asterisk_ari_url}</b>
              )}
              <div className="row">
                <B variant="outline" disabled={loading || checking} onClick={() => edit(i)}>
                  {online
                    ? "Настроить"
                    : ["Параметры АТС", "Настройки голоса", "Поля обработки", "Настройки Asterisk"][i]}
                </B>
                {i === 0 && (
                  <>
                    <B disabled={!online || checking} onClick={() => void verify("voximplant_ru")}>
                      {checking && checkedProvider === "voximplant_ru"
                        ? "Проверяем…"
                        : "Проверить подключение"}
                    </B>
                    <B
                      variant={activeProvider === "voximplant_ru" ? "default" : "outline"}
                      disabled={!online || !!switching || activeProvider === "voximplant_ru"}
                      onClick={() => void switchProvider("voximplant_ru")}
                    >
                      {activeProvider === "voximplant_ru"
                        ? "Провайдер активен"
                        : switching === "voximplant_ru"
                          ? "Переключаем…"
                          : "Сделать активным Voximplant"}
                    </B>
                  </>
                )}
                {i === 3 && (
                  <>
                    <B disabled={!online || checking} onClick={() => void verify("asterisk")}>
                      {checking && checkedProvider === "asterisk"
                        ? "Проверяем…"
                        : "Проверить подключение"}
                    </B>
                    <B
                      variant={activeProvider === "asterisk" ? "default" : "outline"}
                      disabled={!online || !!switching || activeProvider === "asterisk"}
                      onClick={() => void switchProvider("asterisk")}
                    >
                      {activeProvider === "asterisk"
                        ? "Провайдер активен"
                        : switching === "asterisk"
                          ? "Переключаем…"
                          : "Сделать активным Asterisk"}
                    </B>
                  </>
                )}
              </div>
            </div>
          </article>
        ))}
      </div>

      {connected && (
        <article>
          <div className="row">
            <Check />
            АТС подключена
          </div>
          {!issue && <p>{phones.length ? phones.join(" ") : "Нет доступных исходящих номеров."}</p>}
        </article>
      )}
      {online && (
        <details>
          <DisclosureSummary>Управление активным звонком</DisclosureSummary>
          <p>
            Для сброса нужен ID телефонного звонка из вашей АТС (Voximplant или Asterisk). Используйте
            идентификатор из серверного журнала.
          </p>
          <Hangup />
        </details>
      )}
      {active !== undefined && (
        <Settings
          index={active}
          saved={values}
          online={online}
          close={() => edit(undefined)}
          update={(next) => {
            update(next);
            mark(false);
            warn("");
          }}
        />
      )}
    </div>
  );
}
