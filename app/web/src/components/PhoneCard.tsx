import { ArrowDown, ArrowUp, Check, Pencil, Smartphone, X } from "lucide-react";
import { useState } from "react";
import type { Phone, State, Win } from "../api";
import { appMeta, countedApps } from "../apps";
import { dur, kb, timeOfDay } from "../format";
import { Card } from "./ui";

const SLOTS = 60;

/** Last 60 windows: bar color = app, bar height = how much traffic the window had. */
function ActivityChart({ timeline, windowS }: { timeline: Win[]; windowS: number }) {
  const [hover, setHover] = useState<number | null>(null);
  const tl = timeline.slice(-SLOTS);
  const pad = SLOTS - tl.length;
  const max = Math.max(1, ...tl.map((w) => w.kb_down + w.kb_up));
  const h = hover != null ? tl[hover - pad] : undefined;
  const minutes = Math.round((SLOTS * windowS) / 60);

  return (
    <div>
      <div className="mb-2 flex items-baseline justify-between text-xs text-zinc-500 dark:text-zinc-400">
        <span className="font-medium uppercase tracking-wide">Last {minutes} minutes</span>
        <span className="tabular min-h-4 text-right">
          {h ? (
            <>
              <span className="font-medium text-zinc-700 dark:text-zinc-200">{timeOfDay(h.t)}</span> ·{" "}
              <span style={{ color: appMeta(h.app).color }} className="font-semibold">
                {appMeta(h.app).label}
              </span>
              {h.conf != null && ` ${Math.round(h.conf * 100)}%`} · ↓{kb(h.kb_down)} ↑{kb(h.kb_up)}
            </>
          ) : (
            "hover a bar for details"
          )}
        </span>
      </div>
      <div className="flex h-16 items-end gap-[2px]" onMouseLeave={() => setHover(null)}>
        {Array.from({ length: SLOTS }, (_, i) => {
          const w = i >= pad ? tl[i - pad] : undefined;
          if (!w) return <div key={i} className="h-1 flex-1 rounded-sm bg-zinc-200 dark:bg-zinc-800" />;
          const total = w.kb_down + w.kb_up;
          const frac = 0.12 + 0.88 * (Math.log1p(total) / Math.log1p(max));
          const meta = appMeta(w.app);
          return (
            <div
              key={i}
              onMouseEnter={() => setHover(i)}
              className="flex-1 cursor-default rounded-sm transition-[height,opacity]"
              style={{
                height: `${frac * 100}%`,
                background: meta.color,
                opacity: !w.app ? 0.45 : hover == null || hover === i ? 1 : 0.55,
              }}
            />
          );
        })}
      </div>
      <div className="mt-1.5 flex justify-between text-[11px] text-zinc-400">
        <span>−{minutes} min</span>
        <span>−{Math.round(minutes / 2)} min</span>
        <span>now</span>
      </div>
    </div>
  );
}

function Usage({ phone, state }: { phone: Phone; state: State }) {
  const apps = countedApps(state.apps).filter((a) => (phone.seconds[a] ?? 0) > 0 || state.limits[a]);
  if (!apps.length) {
    return (
      <div className="rounded-xl bg-zinc-50 px-4 py-3 text-sm text-zinc-500 dark:bg-zinc-800/50 dark:text-zinc-400">
        {state.model ? "No app time yet." : "App times need the model."}
      </div>
    );
  }
  const maxUsed = Math.max(60, ...apps.map((a) => phone.seconds[a] ?? 0));
  return (
    <div className="space-y-3">
      {apps.map((a) => {
        const meta = appMeta(a);
        const used = phone.seconds[a] ?? 0;
        const limit = state.limits[a] ? state.limits[a] * 60 : null;
        const over = limit != null && used >= limit;
        const frac = Math.min(1, limit ? used / limit : used / maxUsed);
        const Icon = meta.icon;
        return (
          <div key={a}>
            <div className="mb-1 flex items-center gap-2 text-sm">
              <Icon className="size-4" style={{ color: meta.color }} />
              <span className="font-medium">{meta.label}</span>
              {over && (
                <span className="rounded-full bg-red-600 px-2 py-0.5 text-[11px] font-bold uppercase text-white">over limit</span>
              )}
              <span className={`tabular ml-auto ${over ? "font-bold text-red-600 dark:text-red-400" : "text-zinc-600 dark:text-zinc-300"}`}>
                {dur(used)}
                {limit != null && <span className="font-normal text-zinc-400"> / {dur(limit)}</span>}
              </span>
            </div>
            <div className="h-2.5 overflow-hidden rounded-full bg-zinc-100 dark:bg-zinc-800">
              <div
                className="h-full rounded-full transition-[width] duration-500"
                style={{ width: `${frac * 100}%`, background: over ? "#dc2626" : meta.color }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}

function Name({ phone, onRename }: { phone: Phone; onRename: (name: string) => void }) {
  const [edit, setEdit] = useState<string | null>(null);
  if (edit != null) {
    const save = () => {
      onRename(edit.trim());
      setEdit(null);
    };
    return (
      <form
        className="flex items-center gap-1"
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
      >
        <input
          autoFocus
          value={edit}
          maxLength={40}
          onChange={(e) => setEdit(e.target.value)}
          onKeyDown={(e) => e.key === "Escape" && setEdit(null)}
          className="w-48 rounded-lg bg-zinc-100 px-2 py-1 text-base font-semibold outline-none ring-2 ring-indigo-500 dark:bg-zinc-800"
          aria-label="Phone name"
        />
        <button type="submit" className="rounded-md p-1 text-emerald-600 hover:bg-emerald-50 dark:hover:bg-emerald-500/10" title="Save">
          <Check className="size-4" />
        </button>
        <button type="button" onClick={() => setEdit(null)} className="rounded-md p-1 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800" title="Cancel">
          <X className="size-4" />
        </button>
      </form>
    );
  }
  return (
    <button
      onClick={() => setEdit(phone.name === phone.ip ? "" : phone.name)}
      className="group flex min-w-0 items-center gap-2 text-left"
      title="Rename this phone"
    >
      <span className="truncate text-base font-semibold">{phone.name}</span>
      <Pencil className="size-3.5 shrink-0 text-zinc-400 opacity-60 group-hover:opacity-100" />
    </button>
  );
}

export function PhoneCard({ phone, state, onRename }: { phone: Phone; state: State; onRename: (name: string) => void }) {
  const meta = appMeta(phone.current);
  const Icon = meta.icon;
  const recent = phone.timeline.slice(-3).filter((w) => w.app === phone.current && w.conf != null);
  const conf = recent.length ? recent.reduce((s, w) => s + (w.conf ?? 0), 0) / recent.length : null;
  const over = phone.alerts.length > 0;

  let headline = meta.label;
  let caption = conf != null ? `${Math.round(conf * 100)}% confident` : "";
  if (!phone.current) {
    headline = !phone.windows ? "Listening…" : state.model ? "Unknown" : "Traffic only";
    caption = !phone.windows ? `first result after ${state.window_s} s` : state.model ? "" : "no model loaded";
  }

  return (
    <Card className={`overflow-hidden ${over ? "ring-2 ring-red-500 dark:ring-red-500" : ""} ${phone.online ? "" : "opacity-60"}`}>
      <div className="flex items-center gap-3 border-b border-zinc-100 px-5 py-3.5 dark:border-zinc-800">
        <Smartphone className="size-5 shrink-0 text-zinc-400" />
        <div className="min-w-0 flex-1">
          <Name phone={phone} onRename={onRename} />
          {phone.name !== phone.ip && <div className="tabular text-xs text-zinc-500">{phone.ip}</div>}
        </div>
        <span
          className={`flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ${
            phone.online
              ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-400"
              : "bg-zinc-100 text-zinc-500 dark:bg-zinc-800"
          }`}
        >
          <span className={`size-1.5 rounded-full ${phone.online ? "bg-emerald-500" : "bg-zinc-400"}`} />
          {phone.online ? "Online" : "Offline"}
        </span>
      </div>

      <div className="space-y-5 p-5">
        <div className="flex items-center gap-4 rounded-2xl p-4" style={{ background: `${meta.color}17` }}>
          <div
            className="grid size-16 shrink-0 place-items-center rounded-2xl text-white shadow-lg"
            style={{ background: phone.current ? meta.color : "#a1a1aa", boxShadow: `0 8px 20px -8px ${meta.color}` }}
          >
            <Icon className="size-8" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="text-xs font-medium uppercase tracking-wide text-zinc-500 dark:text-zinc-400">Using now</div>
            <div className="truncate text-3xl font-bold tracking-tight">{headline}</div>
            {caption && (
              <div className="mt-1 flex items-center gap-2 text-sm text-zinc-600 dark:text-zinc-300">
                {conf != null && (
                  <span className="h-1.5 w-20 overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-700">
                    <span className="block h-full rounded-full" style={{ width: `${conf * 100}%`, background: meta.color }} />
                  </span>
                )}
                {caption}
              </div>
            )}
          </div>
          <div className="tabular shrink-0 text-right text-sm" title={`Traffic in the last ${state.window_s} seconds`}>
            <div className="flex items-center justify-end gap-1 font-semibold">
              <ArrowDown className="size-3.5 text-sky-500" />
              {kb(phone.last?.kb_down)}
            </div>
            <div className="flex items-center justify-end gap-1 text-zinc-500">
              <ArrowUp className="size-3.5 text-violet-500" />
              {kb(phone.last?.kb_up)}
            </div>
            <div className="mt-0.5 text-[11px] text-zinc-400">last {state.window_s} s</div>
          </div>
        </div>

        <ActivityChart timeline={phone.timeline} windowS={state.window_s} />

        <div>
          <div className="mb-3 text-xs font-medium uppercase tracking-wide text-zinc-500 dark:text-zinc-400">Time per app</div>
          <Usage phone={phone} state={state} />
        </div>
      </div>
    </Card>
  );
}
