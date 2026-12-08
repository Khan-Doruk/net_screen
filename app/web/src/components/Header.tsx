import { Smartphone } from "lucide-react";
import type { State } from "../api";
import { appMeta, countedApps } from "../apps";
import { dur, parseRecording } from "../format";
import { Logo } from "./Logo";
import { Button } from "./ui";

/** One phone icon per phone seen: green when connected, dim when gone, red when over a limit. */
function PhoneIcons({ state }: { state: State }) {
  if (!state.phones.length) return null;
  const apps = countedApps(state.apps);
  const total = state.phones.reduce((s, p) => s + apps.reduce((t, a) => t + (p.seconds[a] ?? 0), 0), 0);
  return (
    <div className="flex items-center gap-6 whitespace-nowrap">
      <div className="flex items-center gap-2" aria-label="Phones">
        {state.phones.map((p) => {
          const over = p.alerts.length > 0;
          const color = over ? "text-alarm" : p.online ? "text-accent glow" : "text-faint opacity-50";
          const status = over ? "over a limit" : p.online ? "connected" : "not connected";
          return (
            <a key={p.ip} href={`#phone-${p.ip}`} className={color} title={`${p.name}: ${status}`} aria-label={`${p.name}, ${status}`}>
              <Smartphone className="size-7" strokeWidth={2.2} />
            </a>
          );
        })}
      </div>
      <div className="text-muted" title="App time of all phones today">
        <span className="text-lg font-bold text-ink">{dur(total)}</span> today
      </div>
    </div>
  );
}

export function Header({
  state,
  demo,
  onBackToLive,
  onOpenReplay,
  onOpenLimits,
}: {
  state: State;
  demo: boolean;
  onBackToLive: () => void;
  onOpenReplay: () => void;
  onOpenLimits: () => void;
}) {
  const src = state.source;
  const file = (src?.file ?? "").split(/[\\/]/).pop() ?? "";
  const info = parseRecording(file);
  const what = info ? `${appMeta(info.app).label} on ${info.device}` : file;

  return (
    <header className="border-b border-line">
      <div className="mx-auto flex max-w-[1680px] flex-wrap items-center gap-x-10 gap-y-3 px-8 py-4">
        <div className="flex items-center gap-2.5 text-accent">
          <Logo compact className="glow h-7 w-9" />
          <span className="glow-text text-xl font-extrabold tracking-tight">NetScreen</span>
        </div>

        <PhoneIcons state={state} />

        <div className="ml-auto flex items-center gap-2">
          {demo ? (
            <>
              <span className="text-muted" title={file}>
                <span className="font-bold text-accent">Demo</span> {what}
                {src?.running ? "" : ", finished"}
              </span>
              <Button variant="secondary" onClick={onBackToLive}>
                Back to live
              </Button>
            </>
          ) : (
            <>
              <Button variant="ghost" onClick={onOpenLimits}>
                Limits
              </Button>
              <Button variant="ghost" onClick={onOpenReplay}>
                Demo
              </Button>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
