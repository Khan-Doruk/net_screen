import { Clock, Smartphone, TriangleAlert, Trophy } from "lucide-react";
import type { ReactNode } from "react";
import type { State } from "../api";
import { appMeta, countedApps } from "../apps";
import { dur } from "../format";
import { Card } from "./ui";

function Tile({ icon, label, value, sub, accent }: { icon: ReactNode; label: string; value: ReactNode; sub?: ReactNode; accent: string }) {
  return (
    <Card className="flex items-center gap-4 p-5">
      <div className="grid size-12 shrink-0 place-items-center rounded-xl" style={{ background: `${accent}1f`, color: accent }}>
        {icon}
      </div>
      <div className="min-w-0">
        <div className="text-xs font-medium uppercase tracking-wide text-zinc-500 dark:text-zinc-400">{label}</div>
        <div className="tabular truncate text-2xl font-bold">{value}</div>
        {sub && <div className="truncate text-xs text-zinc-500 dark:text-zinc-400">{sub}</div>}
      </div>
    </Card>
  );
}

export function Stats({ state }: { state: State }) {
  const apps = countedApps(state.apps);
  const online = state.phones.filter((p) => p.online).length;
  const totals: Record<string, number> = {};
  for (const p of state.phones) for (const a of apps) totals[a] = (totals[a] ?? 0) + (p.seconds[a] ?? 0);
  const total = Object.values(totals).reduce((a, b) => a + b, 0);
  const top = Object.entries(totals).sort((a, b) => b[1] - a[1])[0];
  const topMeta = top && top[1] > 0 ? appMeta(top[0]) : null;
  const alerts = state.phones.reduce((n, p) => n + p.alerts.length, 0);
  const TopIcon = topMeta?.icon ?? Trophy;

  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <Tile
        icon={<Smartphone className="size-6" />}
        label="Phones online"
        value={`${online} / ${state.phones.length}`}
        sub={online ? "sending traffic now" : "none active"}
        accent="#6366f1"
      />
      <Tile
        icon={<Clock className="size-6" />}
        label="Screen time"
        value={dur(total)}
        sub="all phones, idle not counted"
        accent="#0ea5e9"
      />
      <Tile
        icon={<TopIcon className="size-6" />}
        label="Most used app"
        value={topMeta ? topMeta.label : "–"}
        sub={topMeta ? dur(top[1]) : state.model ? "nothing yet" : "needs the model"}
        accent={topMeta?.color ?? "#a1a1aa"}
      />
      <Tile
        icon={<TriangleAlert className="size-6" />}
        label="Limit alerts"
        value={alerts}
        sub={Object.keys(state.limits).length ? `${Object.keys(state.limits).length} limits set` : "no limits set"}
        accent={alerts ? "#ef4444" : "#a1a1aa"}
      />
    </div>
  );
}
