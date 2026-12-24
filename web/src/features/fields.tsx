import { B, Input, Select } from "@/components/shared/common";
import { Badge } from "@/components/ui/badge";
import { Textarea } from "@/components/ui/textarea";
import type { Row } from "@/entities/model";
import { useEffect, useState, type ReactNode } from "react";

const TIME_24_RE = /^([01]\d|2[0-3]):([0-5]\d)$/;

function normalizeTime24(raw: string): string | null {
  const digits = raw.replace(/[^\d]/g, "");
  if (!digits) return "";
  let h = 0;
  let m = 0;
  if (raw.includes(":")) {
    const [hStr = "", mStr = ""] = raw.split(":");
    if (!hStr) return null;
    h = Number(hStr);
    m = mStr ? Number(mStr) : 0;
  } else if (digits.length <= 2) {
    h = Number(digits);
    m = 0;
  } else {
    h = Number(digits.slice(0, 2));
    m = Number(digits.slice(2, 4));
  }
  if (!Number.isFinite(h) || !Number.isFinite(m)) return null;
  h = Math.max(0, Math.min(23, Math.floor(h)));
  m = Math.max(0, Math.min(59, Math.floor(m)));
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

function Time24Input({
  id,
  label,
  value,
  placeholder = "09:00",
  on,
}: {
  id?: string;
  label: string;
  value: string;
  placeholder?: string;
  on: (s: string) => void;
}) {
  const [text, setText] = useState(value);
  useEffect(() => {
    setText(value);
  }, [value]);

  function handleChange(raw: string) {
    const cleaned = raw.replace(/[^\d:]/g, "").slice(0, 5);
    const formatted =
      !cleaned.includes(":") && cleaned.length >= 3
        ? `${cleaned.slice(0, 2)}:${cleaned.slice(2, 4)}`
        : cleaned;
    setText(formatted);
    if (!formatted) {
      on("");
    } else if (TIME_24_RE.test(formatted)) {
      on(formatted);
    }
  }

  function handleBlur() {
    if (!text.trim()) {
      setText("");
      on("");
      return;
    }
    const norm = normalizeTime24(text);
    if (norm !== null) {
      setText(norm);
      if (norm !== value) on(norm);
    } else {
      setText(value);
    }
  }

  return (
    <Input
      id={id}
      type="text"
      inputMode="numeric"
      aria-label={label}
      placeholder={placeholder}
      maxLength={5}
      autoComplete="off"
      value={text}
      onChange={(e) => handleChange(e.target.value)}
      onBlur={handleBlur}
    />
  );
}

function DateTime24Input({
  id,
  label,
  value,
  on,
}: {
  id?: string;
  label: string;
  value: string;
  on: (s: string) => void;
}) {
  const [datePart = "", rawTime = ""] = value ? value.split("T") : ["", ""];
  const timePart = rawTime.slice(0, 5);
  return (
    <div className="flex items-center gap-1.5">
      <Input
        id={id}
        type="date"
        aria-label={label + " (дата)"}
        value={datePart}
        onChange={(e) => {
          const nextDate = e.target.value;
          on(nextDate ? `${nextDate}T${TIME_24_RE.test(timePart) ? timePart : "09:00"}` : "");
        }}
      />
      <div className="w-24 shrink-0">
        <Time24Input
          label={label + " (время 24ч)"}
          placeholder="09:00"
          value={timePart}
          on={(nextTime) => {
            if (!datePart) return;
            on(nextTime ? `${datePart}T${nextTime}` : `${datePart}T09:00`);
          }}
        />
      </div>
    </div>
  );
}

export function Field({
  label,
  value,
  on,
  type = "text",
  options,
  id,
  error,
  placeholder,
  badge,
}: {
  label: string;
  value?: string | number;
  on: (s: string) => void;
  type?: string;
  options?: (string | { id: string; name?: string })[];
  id?: string;
  error?: string;
  placeholder?: string;
  badge?: ReactNode;
}) {
  const isPassword = type === "password";
  const [passwordUnlocked, setPasswordUnlocked] = useState(!isPassword);
  return (
    <label className="v-field" data-invalid={!!error}>
      <span className="flex flex-wrap items-center justify-between gap-1.5 text-xs font-medium text-foreground">
        <span>{label}</span>
        {badge}
      </span>
      {options ? (
        <Select
          id={id}
          label={label}
          clearLabel="Не выбрано"
          opts={options.map((o) =>
            typeof o === "string" ? o : { id: o.id, name: o.name || o.id },
          )}
          v={String(value ?? "")}
          on={on}
        />
      ) : type === "textarea" ? (
        <Textarea
          rows={3}
          aria-label={label}
          placeholder={placeholder}
          value={value ?? ""}
          onChange={(e) => on(e.target.value)}
        />
      ) : type === "time" ? (
        <Time24Input
          id={id}
          label={label}
          placeholder={placeholder || "09:00"}
          value={String(value ?? "")}
          on={on}
        />
      ) : type === "datetime-local" ? (
        <DateTime24Input
          id={id}
          label={label}
          value={String(value ?? "")}
          on={on}
        />
      ) : (
        <Input
          id={id}
          type={type}
          aria-label={label}
          placeholder={placeholder}
          autoComplete={isPassword ? "new-password" : "off"}
          spellCheck={isPassword ? false : undefined}
          readOnly={isPassword && !passwordUnlocked}
          data-lpignore="true"
          data-1p-ignore="true"
          data-bwignore="true"
          onFocus={isPassword ? () => setPasswordUnlocked(true) : undefined}
          onPointerDown={isPassword ? () => setPasswordUnlocked(true) : undefined}
          value={value ?? ""}
          onChange={(e) => on(e.target.value)}
        />
      )}
      {error && <small className="err">{error}</small>}
    </label>
  );
}

export function Fields({
  row,
  on,
  fields,
}: {
  row: Row;
  on: (r: Row) => void;
  fields: Record<string, string | [string, string | (string | { id: string; name?: string })[]]>;
}) {
  return (
    <div className="v-fields">
      {Object.entries(fields).map(([k, f]) => {
        const [label, type] = typeof f === "string" ? [f, "text"] : f;
        return (
          <Field
            key={k}
            label={label}
            options={Array.isArray(type) ? type : undefined}
            type={typeof type === "string" ? type : undefined}
            value={row[k]}
            on={(s) => on({ ...row, [k]: s })}
          />
        );
      })}
    </div>
  );
}

export function Check({
  label,
  on,
  checked,
}: {
  label: string;
  on: (v: boolean) => void;
  checked: boolean;
}) {
  return (
    <label className="inline-flex items-center gap-2 text-sm text-foreground cursor-pointer select-none">
      <input
        type="checkbox"
        className="size-4 rounded border-input accent-primary"
        checked={checked}
        onChange={(e) => on(e.target.checked)}
      />
      <span>{label}</span>
    </label>
  );
}

export function Multi({
  items,
  ids,
  on,
}: {
  items: { id: string; name?: string }[];
  ids: string[];
  on: (a: string[]) => void;
}) {
  if (!items.length)
    return (
      <p className="text-xs text-muted-foreground">
        Пока ничего не добавлено — создайте элемент ниже.
      </p>
    );
  return (
    <div className="flex flex-wrap gap-3">
      {items.map((r) => (
        <div
          key={r.id}
          className="rounded-md border bg-background px-3 py-1.5"
        >
          <Check
            label={r.name || r.id}
            checked={ids.includes(r.id)}
            on={(v) => on(v ? [...ids, r.id] : ids.filter((x) => x !== r.id))}
          />
        </div>
      ))}
    </div>
  );
}

export function Secondary({
  children,
  on,
  disabled,
  size = "default",
}: {
  children: ReactNode;
  on: () => void;
  disabled?: boolean;
  size?: "default" | "sm" | "xs" | "lg" | "icon";
}) {
  return (
    <B type="button" variant="outline" size={size} disabled={disabled} onClick={on}>
      {children}
    </B>
  );
}

export const portraits = [
 ["#d9e7ff","#482d2b","#ffd2ad","#335bb7"],
 ["#cdeee6","#272434","#c37b55","#165e60"],
 ["#ffdfc8","#9e4929","#ffcf9c","#9f3858"],
 ["#e6dcff","#34324c","#e2a776","#504497"],
 ["#f6dce9","#513139","#985637","#863464"],
 ["#dcebec","#946832","#fed2b4","#344e62"]
].map(([bg,hair,skin,shirt],i)=>{
 const svg=`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 80">
 <rect width="80" height="80" fill="${bg}"/>
 <path d="${['M17 57V34Q17 7 39 7T63 34V57Z','M21 39Q13 4 41 10Q66 9 58 39Z','M15 55Q7 7 42 8T64 56Z','M20 33V14L32 16Q57 0 61 24L58 39Z','M14 52Q1 39 15 25Q15 6 36 8Q55 0 62 21Q81 39 65 54Z','M19 38Q14 5 41 11Q65 8 59 38Z'][i]}" fill="${hair}"/>
 <path fill="${shirt}" d="M7 83Q11 59 40 59T73 83"/>
 <rect x="33" y="46" width="14" height="19" rx="6" fill="${skin}"/>
 <ellipse cx="40" cy="36" rx="17" ry="20" fill="${skin}"/>
 <path fill="${hair}" d="${i%2?'M21 32Q28 13 40 21Q54 26 59 16L38 12Q18 14 21 32':'M21 34Q31 32 41 20Q49 30 59 30L53 15L34 12Q22 13 21 34'}"/>
 <g fill="#292334"><circle cx="33" cy="37" r="1.7"/><circle cx="47" cy="37" r="1.7"/></g>
 <path d="M36 46Q40 50 44 46" fill="none" stroke="#743a32" stroke-width="1.6" stroke-linecap="round"/>
 ${i%3===0?'<g stroke="#312d45" stroke-width="1.4" fill="none"><circle cx="32" cy="37" r="6"/><circle cx="48" cy="37" r="6"/><path d="M38 37h4"/></g>':''}</svg>`
 return 'data:image/svg+xml;charset=utf-8,'+encodeURIComponent(svg)
})
export function Avatar({ agent }: { agent: Row }) {
  const name=agent.name||agent.id||'А'
  const index=Number(agent.portrait??(/^a\d+$/.test(agent.id)?agent.id.slice(1):Array.from(agent.id||name).reduce((a,c)=>a+c.charCodeAt(0),0)))%portraits.length
  return (
    <span className="inline-flex items-center gap-2 font-medium text-foreground">
      {agent.photo || agent.id ? (
        <img className="avatar" alt="" src={agent.photo||portraits[index]} />
      ) : (
        <span
          className="avatar"
          style={{ background: agent.color || "#e4e4e7" }}
        >
          {agent.name?.[0] || "?"}
        </span>
      )}
      <span>{agent.name}</span>
    </span>
  );
}

const statusVariant: Record<
  string,
  "default" | "secondary" | "destructive" | "outline" | "success" | "warning" | "info"
> = {
  Активна: "success",
  Подключён: "success",
  Готов: "success",
  answered: "success",
  active: "outline",
  Запланирована: "info",
  "Ожидает перезвонов": "info",
  ringing: "info",
  dialing: "info",
  "На паузе": "warning",
  "На проверке": "warning",
  manager_review: "warning",
  busy: "warning",
  no_answer: "warning",
  callback_evening: "info",
  schedule_date: "info",
  retry: "warning",
  Остановлена: "destructive",
  Ошибка: "destructive",
  failed: "destructive",
  rejected: "destructive",
  refused_do_not_call: "destructive",
  refused_non_target: "warning",
  Завершена: "secondary",
  Черновик: "warning",
  Отключён: "outline",
  complete: "secondary",
};

export function StatusBadge({
  value,
  label,
}: {
  value?: string;
  label?: string;
}) {
  const text = label || value || "—";
  const variant = (value && statusVariant[value]) || "outline";
  return <Badge data-status={value} variant={variant}>{text}</Badge>;
}
