import { type DB, type Row, get, outcomes, products, reasons, success } from "@/entities/model";

export function callData(
  d: DB,
  c: Row,
  t: Row,
  i: number,
  status: string,
  created: string,
): Row {
  const reason =
    status === outcomes[3] ? reasons[i % 10 < 4 ? 0 : 1 + (i % 6)] : "";
  const stage = reason
    ? [4, 3, 2, 2, 1, 1, 4][reasons.indexOf(reason)]
    : status === outcomes[2]
      ? 2 + (i % 3)
      : status === outcomes[7]
        ? 1
        : success({ id: "", status })
          ? 6
          : 0;
  const agent = get(d.agents, c.agent);
  return {
    id: "z" + i,
    created,
    updated: created,
    contact: t.id,
    company: t.company,
    campaign: c.id,
    agent: c.agent,
    version:
      agent.version === "2" && i % 3 === 0 && i < 2000 ? "1" : agent.version,
    product: c.product,
    price: String(
      [15500, 36500, 14300, 12600, 39000, 41000][products.indexOf(c.product)] +
        (i % 11) * 100,
    ),
    volume: String(80 + (i % 29) * 20),
    status,
    reason,
    liveDrop: status === outcomes[2] && i % 5 === 0 ? "1" : "",
    stage: String(stage),
    duration: String(stage ? stage * (10 + (i % 21)) : 0),
    cost: String(stage ? Math.ceil((stage * (10 + (i % 21))) / 12) : 0),
    ...Object.fromEntries(
      JSON.parse(agent.scenario).map((s: Row, j: number) => [
        "phrase" + j,
        j === 3 && i % 3 === 0 && i < 2000
          ? "Какая цена вас устроит?"
          : s.instruction,
      ]),
    ),
  };
}
