import Papa from "papaparse";
import { toast } from "sonner";
import { uid, type Row, owners } from "@/entities/model";
import { current, commit } from "@/stores/useDB";
import { update } from "@/services/data";
import { Upload } from "@/components/ui/icons";
export function Import({ on }: { on?: (ids: string[]) => void }) {
  async function load(f: File) {
    try {
      const rows = /xlsx$/i.test(f.name)
        ? await (await import("read-excel-file")).default(f)
        : Papa.parse<string[]>(await f.text(), { skipEmptyLines: "greedy" })
            .data;
      const [header, ...body] = rows.map((r) =>
        r.map((x) => String(x ?? "").trim()),
      );
      let d = current();
      const ids: string[] = [];
      for (const r of body) {
        function col(re: RegExp) {
          return r[header.findIndex((x) => re.test(x))] || "";
        }
        const name = col(/назван|предприят|компан|^name|company/i),
          phone = col(/телефон|phone/i);
        if (!name || (phone && !/^\+?[\d ()-]{10,20}$/.test(phone)))
          throw Error();
        const company = uid();
        d = update(d, "companies", {
          id: company,
          name,
          inn: col(/инн|inn/i),
          region: col(/регион|region/i) || "Не указан",
          owner: owners[0],
          status: "Активно",
          kind: "Ферма",
        });
        if (phone) {
          const id = uid();
          d = update(d, "contacts", {
            id,
            name: col(/контакт|фио|contact/i) || "Представитель",
            company,
            phone,
            status: "Доступен",
            consent: /^(да|yes|1|true)$/i.test(col(/разреш|соглас|consent/i))
              ? "Да"
              : "Нет",
            role: "Представитель",
          });
          ids.push(id);
        }
      }
      if (!body.length) throw Error();
      commit(d, "Импортировано предприятий: " + body.length);
      on?.(ids);
    } catch {
      toast.error("Проверьте заголовки и формат телефонов");
    }
  }
  return (
    <label
      className="upload"
      title="Название, ИНН, Регион, Контакт, Телефон, Согласие (Да/Нет)"
    >
      <Upload size={16} />
      Импорт CSV / XLSX
      <input
        hidden
        type="file"
        accept=".csv,.xlsx"
        onChange={(e) => {
          if (e.target.files?.[0]) load(e.target.files[0]);
          e.target.value = "";
        }}
      />
    </label>
  );
}
