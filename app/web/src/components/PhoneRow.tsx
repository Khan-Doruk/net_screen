import { Check, Pencil, X } from "lucide-react";
import { useState } from "react";
import type { Mode, Phone, State } from "../api";
import { appMeta, countedApps } from "../apps";
import { dur } from "../format";

/**
 * The traffic shape of the last two minutes, one bar per second: download above the line,
 * upload below. Each bar takes the color of the app its 10-second window was labeled as;
 * seconds whose window is still open (or with no model) stay dim green.
 */
function Wave({ phone, windowS }: { phone: Phone; windowS: number }) {
  const { down, up, end } = phone.wave;
  const n = down.length;
  const wins = phone.timeline;
  const colorAt = (sec: number) => {
    for (let i = wins.length - 1; i >= 0; i--) {
      const w = wins[i];
      if (sec >= Math.floor(w.t) && sec < w.t + windowS) return w.app ? appMeta(w.app).color : null;
      if (w.t + windowS < sec) break;
    }
    return null;
  };
  // square-root scale: a quiet chat stays visible next to a video burst
  const peak = Math.sqrt(Math.max(30_000, ...down, ...up));
  const TOP = 72;
  const BOTTOM = 26;
  return (
    <svg
      viewBox={`0 0 ${n} ${TOP + BOTTOM + 2}`}
      preserveAspectRatio="none"
      className="block h-36 w-full"
      role="img"
      aria-label="Traffic of the last two minutes"
    >
      <rect x="0" y={TOP} width={n} height="0.6" className="fill-line" />
      {down.map((d, i) => {
        const c = colorAt(end - n + 1 + i);
        const hd = (Math.sqrt(d) / peak) * TOP;
        const hu = Math.min(BOTTOM, (Math.sqrt(up[i]) / peak) * TOP);
        return (
          <g key={i} fill={c ?? "var(--ns-faint)"}>
            {d > 0 && <rect x={i + 0.12} y={TOP - Math.max(hd, 0.8)} width="0.76" height={Math.max(hd, 0.8)} />}
            {up[i] > 0 && <rect x={i + 0.12} y={TOP + 1.4} width="0.76" height={Math.max(hu, 0.6)} opacity="0.6" />}
          </g>
        );
      })}
    </svg>
  );
}

function Usage({ phone, state }: { phone: Phone; state: State }) {
  // only the apps this phone has used; each one is keyed by its logo in its own color
  const apps = countedApps(state.apps).filter((a) => (phone.seconds[a] ?? 0) > 0);
  if (!apps.length) return null;
  return (
    <div className="flex flex-wrap gap-x-10 gap-y-2 border-t border-line px-7 py-4">
      {apps.map((a) => {
        const meta = appMeta(a);
        const used = phone.seconds[a] ?? 0;
        const limit = state.limits[a] ? state.limits[a] * 60 : null;
        const over = limit != null && used >= limit;
        return (
          <div key={a} className="flex items-center gap-2.5" title={meta.label}>
            <meta.icon className="size-5 shrink-0" style={{ color: meta.color }} />
            <span className="sr-only">{meta.label}</span>
            <span className={`font-semibold ${over ? "text-alarm" : "text-ink"}`}>{dur(used)}</span>
            {limit != null && <span className="text-faint">/ {dur(limit)}</span>}
          </div>
        );
      })}
    </div>
  );
}

const MODE_LABEL: Record<Mode, string> = {
  detecting: "Detecting…",
  plain: "Normal",
  doh: "Encrypted DNS",
  vpn: "VPN",
};

/** Connection mode, how the label was found, and inside "Social media" the likely app. */
function Details({ phone }: { phone: Phone }) {
  const likely = phone.likely ? appMeta(phone.likely) : null;
  return (
    <div className="mt-3 space-y-1.5 text-sm">
      {likely && (
        <div className="flex items-center gap-1.5" style={{ color: likely.color }}>
          <likely.icon className="size-4" />
          likely {likely.label}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span
          className={`rounded px-2 py-0.5 ring-1 ring-line ${phone.mode === "detecting" ? "ns-breathe text-faint" : "text-muted"}`}
          title="Connection mode, detected from the traffic"
        >
          {MODE_LABEL[phone.mode] ?? phone.mode}
        </span>
        {phone.method && <span className="text-faint">via {phone.method}</span>}
      </div>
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
      <form className="flex items-center gap-1" onSubmit={(e) => (e.preventDefault(), save())}>
        <input
          autoFocus
          value={edit}
          maxLength={40}
          placeholder={phone.ip}
          onChange={(e) => setEdit(e.target.value)}
          onKeyDown={(e) => e.key === "Escape" && setEdit(null)}
          className="w-52 rounded-md bg-black px-2 py-1 text-lg font-semibold outline-none ring-1 ring-muted"
          aria-label="Phone name"
        />
        <button type="submit" className="p-1 text-muted hover:text-ink" title="Save">
          <Check className="size-4" />
        </button>
        <button type="button" onClick={() => setEdit(null)} className="p-1 text-muted hover:text-ink" title="Cancel">
          <X className="size-4" />
        </button>
      </form>
    );
  }
  return (
    <button
      onClick={() => setEdit(phone.name === phone.ip ? "" : phone.name)}
      className="group flex min-w-0 items-center gap-2 text-left"
      title={`${phone.ip}. Click to rename.`}
    >
      <span className="truncate text-lg font-semibold">{phone.name}</span>
      <Pencil className="size-3.5 shrink-0 text-faint opacity-0 group-hover:opacity-100" />
    </button>
  );
}

export function PhoneRow({ phone, state, onRename }: { phone: Phone; state: State; onRename: (name: string) => void }) {
  const meta = appMeta(phone.current);
  const over = phone.alerts.length > 0;
  const headline = !phone.windows ? "Listening" : state.model ? "Unknown" : "Traffic";

  return (
    <section
      id={`phone-${phone.ip}`}
      className={`scroll-mt-6 rounded-lg bg-raised ${over ? "ring-2 ring-alarm" : "ring-1 ring-line"} ${phone.online ? "" : "opacity-50"}`}
      aria-label={phone.name}
    >
      <div className="grid items-end gap-x-10 gap-y-5 p-7 lg:grid-cols-[minmax(16rem,24rem)_1fr]">
        <div className="min-w-0">
          <Name phone={phone} onRename={onRename} />
          {phone.current ? (
            <div className="mt-6 flex h-[4.25rem] items-center" title={meta.label} style={{ color: meta.color }}>
              <meta.icon className="app-glow size-16" />
              <span className="sr-only">{meta.label}</span>
            </div>
          ) : (
            <div className="display mt-6 text-[3.4rem]" style={{ color: "var(--ns-faint)" }}>
              {headline}
            </div>
          )}
          <Details phone={phone} />
        </div>
        <Wave phone={phone} windowS={state.window_s} />
      </div>
      <Usage phone={phone} state={state} />
    </section>
  );
}
