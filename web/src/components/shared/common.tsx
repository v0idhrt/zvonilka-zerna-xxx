import { useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select as SelectRoot,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Sheet,
  SheetContent,
  SheetTitle,
  SheetHeader,
} from "@/components/ui/sheet";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { fmtIfIsoDate, type Row, get } from "@/entities/model";
import { useDB } from "@/stores/useDB";
import { useForm, Controller } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { Form, FormItem, FormLabel } from "@/components/ui/form";
import { Inbox } from "@/components/ui/icons";
export { Button as B, Input, Link, useState };
export function PageActions({
  desc,
  children,
}: {
  desc?: string;
  children?: ReactNode;
}) {
  return (
    <div className="line heading">
      {desc && <p>{desc}</p>}
      {children}
    </div>
  );
}
export function Empty() {
  return (
    <div className="empty">
      <Inbox />
      Нет данных
    </div>
  );
}
export function Badge({ s }: { s: string }) {
  return <span className="badge">{s}</span>;
}
export function Ref({
  k,
  id,
  label,
}: {
  k:
    | "companies"
    | "calls"
    | "campaigns"
    | "agents"
    | "tasks"
    | "opportunities"
    | "contacts";
  id: string;
  label?: ReactNode;
}) {
  const r = get(
    useDB((x) => x.d[k]),
    id,
  );
  return r.id ? (
    <Link
      className="ref"
      to={
        "/" +
        k +
        (["tasks", "contacts", "opportunities"].includes(k) ? "?id=" : "/") +
        id
      }
    >
      {label || r.name || "К звонку"}
    </Link>
  ) : (
    <>—</>
  );
}
export function ConfirmModal({
  open,
  title,
  description,
  confirmLabel = "Подтвердить",
  cancelLabel = "Отмена",
  destructive = false,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  description?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  destructive?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <Dialog open={open} onOpenChange={(next) => { if (!next) onCancel(); }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          {description && <DialogDescription>{description}</DialogDescription>}
        </DialogHeader>
        <DialogFooter>
          <Button type="button" variant="outline" onClick={onCancel}>
            {cancelLabel}
          </Button>
          <Button
            type="button"
            variant={destructive ? "destructive" : "default"}
            onClick={onConfirm}
          >
            {confirmLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
export function Panel({
  title,
  close,
  children,
  side = false,
  wide = false,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
  side?: boolean;
  wide?: boolean;
}) {
  // These dialogs mount without a Radix trigger. Preserve the actual opener.
  const [origin] = useState(() => {
    const button = document.activeElement;
    const scrollers = [];
    for(let node=button?.parentElement;node;node=node.parentElement){
      if(node.scrollWidth>node.clientWidth || node.scrollHeight>node.clientHeight)
        scrollers.push({node,x:node.scrollLeft,y:node.scrollTop})
    }
    return {button,scrollers,url:location.href}
  })
  function restore(event:Event){
    if(location.href!==origin.url)return
    event.preventDefault()
    if(origin.button instanceof HTMLElement && origin.button.isConnected){
      origin.button.focus({preventScroll:true})
      for(const {node,x,y} of origin.scrollers)node.scrollTo({left:x,top:y,behavior:'instant'})
    }else{
      document.querySelector<HTMLElement>('.workspace [role="tab"][aria-selected="true"]')?.focus({preventScroll:true})
    }
  }
  return side ? (
    <Sheet open onOpenChange={close}>
      <SheetContent onCloseAutoFocus={restore}
        aria-describedby={undefined}
        className={`w-full ${wide ? "sm:max-w-3xl" : "sm:max-w-xl"} overflow-y-auto p-5`}
      >
        <SheetHeader className="p-0">
          <SheetTitle>{title}</SheetTitle>
        </SheetHeader>
        {children}
      </SheetContent>
    </Sheet>
  ) : (
    <Dialog open onOpenChange={close}>
      <DialogContent onCloseAutoFocus={restore}
        aria-describedby={undefined}
        className="max-h-[90dvh] overflow-y-auto sm:max-w-xl"
      >
        <DialogTitle>{title}</DialogTitle>
        {children}
      </DialogContent>
    </Dialog>
  );
}
export function useTab() {
  const [p, set] = useSearchParams();
  return [
    Number(p.get("tab")) || 0,
    (v: number) => {
      p.set("tab", String(v));
      set(p);
    },
  ] as const;
}
export function Switch({
  items,
  value,
  on,
}: {
  items: string[];
  value: number;
  on: (n: number) => void;
}) {
  return (
    <div className="page-tabs">
      <Tabs value={String(value)} onValueChange={(x) => on(+x)}>
        <TabsList variant="line">
          {items.map((s, i) => (
            <TabsTrigger key={s} value={String(i)}>
              {s}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>
    </div>
  );
}
export type Options = (string | Row)[];
export type Fields = Record<string, [string, (Options | string)?, boolean?]>;
export function Select({
  id,
  label,
  opts,
  v,
  on,
  required = false,
  clearLabel = label,
  emptyText = label,
}: {
  id?: string;
  label: string;
  opts: Options;
  v?: string;
  on: (s: string) => void;
  required?: boolean;
  clearLabel?: string;
  emptyText?: string;
}) {
  // Forms and the queue refresh frequently. Mount option trees only while
  // interacting, including focus for Radix's closed-trigger typeahead.
  const [open, setOpen] = useState(false);
  const [focused, setFocused] = useState(false);
  const options = new Map<string, string>();
  for (const option of opts) {
    const key = typeof option === "string" ? option : option.id;
    if (key) options.set(key, typeof option === "string" ? option : option.name || key);
  }
  const value = v && options.has(v) ? v : "";
  // Radix reserves "" for the placeholder. Prefix every key so resetting a
  // filter is a real menu action, even when IDs come from imported data.
  return (
    <SelectRoot
      required={required}
      open={open}
      onOpenChange={setOpen}
      value={required && !value ? "" : ":" + value}
      onValueChange={(key) => on(key.slice(1))}
    >
      <SelectTrigger
        id={id}
        aria-label={label}
        title={options.get(value) || emptyText}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
      >
        <SelectValue placeholder={label}>{options.get(value) || emptyText}</SelectValue>
      </SelectTrigger>
      {(open || focused) && (
        <SelectContent aria-label={label}>
          {!required && <SelectItem value=":">{clearLabel}</SelectItem>}
          {!options.size && (
            <SelectItem value="empty" disabled>
              Нет вариантов
            </SelectItem>
          )}
          {Array.from(options, ([key, text]) => (
            <SelectItem key={key} value={":" + key} textValue={text}>
              {text}
            </SelectItem>
          ))}
        </SelectContent>
      )}
    </SelectRoot>
  );
}
export function Editor({
  fields,
  r,
  submit,
  children,
  label = "Сохранить",
}: {
  fields: Fields;
  r: Row;
  submit: (x: Row) => void;
  children?: ReactNode | ((v: Row) => ReactNode);
  label?: string;
}) {
  const schema = z.object(
    Object.fromEntries(
      Object.entries(fields).map(([k, [, t, opt]]) => [
        k,
        z
          .string()
          .trim()
          .refine(
            (x) =>
              !x
                ? !!opt
                : t === "number"
                  ? +x > 0 &&
                    (!["attempts", "lines", "parallel"].includes(k) ||
                      Number.isInteger(+x))
                  : t === "email"
                    ? z.email().safeParse(x).success
                    : k === "inn"
                      ? /^([0-9]{10}|[0-9]{12})$/.test(x)
                      : k === "phone"
                        ? /^\+?[\d ()-]{10,20}$/.test(x)
                        : true,
            "Проверьте значение",
          ),
      ]),
    ),
  );
  const form = useForm<Record<string, string>>({
    defaultValues: Object.fromEntries(
      Object.keys(fields).map((k) => [k, r[k] || ""]),
    ),
    resolver: zodResolver(schema),
  });
  const vals = { ...r, ...form.watch() };
  return (
    <Form {...form}>
      <form
        className="form"
        onSubmit={form.handleSubmit((data) => {
          if (data.start && data.end && data.start >= data.end)
            return form.setError("end", { message: "Позже начала" });
          submit({ ...r, ...data });
        })}
      >
        {Object.entries(fields).map(([k, [name, t, opt]]) => (
          <FormItem className={t === "textArea" ? "wide" : ""} key={k}>
            <label htmlFor={k}>
              {name}
              {!opt ? " *" : ""}
            </label>
            <Controller
              control={form.control}
              name={k}
              render={({ field }) =>
                Array.isArray(t) ? (
                  <Select
                    id={k}
                    required={!opt}
                    label={name}
                    v={field.value}
                    on={field.onChange}
                    opts={t}
                  />
                ) : t === "textArea" ? (
                  <textarea id={k} {...field} />
                ) : (
                  <Input id={k} type={t || "text"} step="any" {...field} />
                )
              }
            />
            <small className="err">{form.formState.errors[k]?.message}</small>
          </FormItem>
        ))}
        <div className="wide stack">
          {typeof children === "function" ? children(vals) : children}
        </div>
        <Button className="wide">{label}</Button>
      </form>
    </Form>
  );
}
export function Info({ data }: { data: Record<string, ReactNode> }) {
  return (
    <div>
      {Object.entries(data).map(([k, v]) => {
        const display = typeof v === "string" ? fmtIfIsoDate(v) : v;
        return (
          <div className="line info" key={k}>
            <p>{k}</p>
            <div>{display || "—"}</div>
          </div>
        );
      })}
    </div>
  );
}
