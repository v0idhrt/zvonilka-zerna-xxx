import type { AppIcon } from "@/components/ui/icons";
import { ArrowUpRight, Check } from "@/components/ui/icons";
import { Link } from "react-router-dom";
import { Card } from "@/components/ui/card";

export type Tone = "blue" | "peach" | "yellow" | "mint";

// Decorative voice contours. Only the charts encode a series of measurements.
function Wave({ tone }: { tone: Tone }) {
  const shift = { blue: 0, peach: 20, yellow: -12, mint: 8 }[tone];
  return (
    <svg
      className="tile-wave"
      viewBox="0 0 170 80"
      preserveAspectRatio="none"
      fill="none"
      aria-hidden="true"
    >
      {Array.from({ length: 24 }, (_, i) => (
        <path
          key={i}
          d={`M-8 ${54 + i * 1.1} C${60 + shift} ${40 + i * 3},${68 + shift} ${-36 + i * 4},${103 + shift} ${28 + i * 0.5} S${151 + shift} ${82 - i * 4},185 ${i * 1.8 - 18}`}
          stroke="currentColor"
          strokeWidth=".75"
          opacity={0.12 + i * 0.012}
        />
      ))}
    </svg>
  );
}

type Metric = { label: string; value: number; icon: AppIcon };

export function StatusTile({
  label,
  value,
  icon: Icon,
  tone,
  total,
  pressed,
  onClick,
}: Metric & {
  tone: Tone;
  total: number;
  pressed: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      className="status-tile"
      data-tone={tone}
      aria-pressed={pressed}
      onClick={onClick}
    >
      <span className="tile-band">
        {label}
        {pressed ? <Check size={18} /> : <Icon size={18} />}
      </span>
      <span className="tile-body">
        <strong>{value.toLocaleString("ru-RU")}</strong>
        {total > 0 && (
          <span className="tile-ratio" title="Доля кампаний с этим статусом">
            из {total}
          </span>
        )}
        <Wave tone={tone} />
      </span>
    </button>
  );
}

export function MetricCard({
  label,
  value,
  icon: Icon,
  to,
  hint,
  featured = false,
  destination,
}: Metric & {
  to?: string;
  hint?: string;
  featured?: boolean;
  destination?: string;
}) {
  const content = (
    <>
      <span className="metric-name">{label}</span>
      <span className="metric-mark" aria-hidden="true">
        {to ? <ArrowUpRight /> : <Icon />}
      </span>
      <strong>{value.toLocaleString("ru-RU")}</strong>
      {hint && <small>{hint}</small>}
    </>
  );
  return (
    <Card className="metric-card" data-featured={featured}>
      {to ? (
        <Link
          to={to}
          title={destination}
          aria-label={destination ? label + ", " + value + ". " + destination : undefined}
        >
          {content}
        </Link>
      ) : (
        <div>{content}</div>
      )}
    </Card>
  );
}
