import { Check, ChevronDown, Film, Moon, Play, Radar, RefreshCw, Square, Sun, Timer, Wifi } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Ifaces, Source } from "../api";
import { clockDur } from "../format";
import { Button } from "./ui";

function StatusPill({ source }: { source: Source | null }) {
  let tone = "idle";
  let title = "Not monitoring";
  let detail = "Press Start monitoring";
  if (source) {
    const pk = `${source.packets.toLocaleString()} packets`;
    if (source.error) {
      tone = "error";
      title = "Stopped by an error";
      detail = "See the message below";
    } else if (source.kind === "live") {
      tone = source.running ? "live" : "idle";
      title = source.running ? "Monitoring the hotspot" : "Monitoring stopped";
      detail = `${source.label ?? source.iface} · ${pk}`;
    } else {
      const file = (source.file ?? "").split(/[\\/]/).pop();
      const speed = source.speed ? `${source.speed}×` : "max speed";
      tone = source.running ? "replay" : "idle";
      title = source.running ? `Demo replay · ${speed}` : source.done ? "Demo replay finished" : "Demo replay stopped";
      detail = `${file} · ${clockDur(source.position_s)} · ${pk}`;
    }
  }
  const dot =
    tone === "live" ? "bg-emerald-500" : tone === "replay" ? "bg-sky-500" : tone === "error" ? "bg-red-500" : "bg-zinc-400";
  const pulsing = tone === "live" || tone === "replay";
  return (
    <div className="flex min-w-0 items-center gap-3 rounded-xl bg-white px-4 py-2 ring-1 ring-zinc-200 dark:bg-zinc-900 dark:ring-zinc-800">
      <span className="relative flex size-3 shrink-0">
        {pulsing && <span className={`ns-ping absolute inset-0 rounded-full ${dot}`} />}
        <span className={`relative size-3 rounded-full ${dot}`} />
      </span>
      <div className="min-w-0 leading-tight">
        <div className="text-sm font-semibold">{title}</div>
        <div className="truncate text-xs text-zinc-500 dark:text-zinc-400" title={detail}>
          {detail}
        </div>
      </div>
    </div>
  );
}

/** "Start monitoring" with a small menu to pick another network adapter. */
function StartButton({
  ifaces,
  onStart,
  onRefresh,
  busy,
}: {
  ifaces: Ifaces | null;
  onStart: (iface: string | null) => void;
  onRefresh: () => void;
  busy: boolean;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    window.addEventListener("mousedown", close);
    return () => window.removeEventListener("mousedown", close);
  }, [open]);

  const others = (ifaces?.interfaces ?? []).filter((d) => d.ipv4.length && d.name !== ifaces?.hotspot);
  const hotspot = ifaces?.interfaces.find((d) => d.name === ifaces.hotspot);

  return (
    <div ref={ref} className="relative flex">
      <Button
        variant="primary"
        className="rounded-r-none pr-3"
        onClick={() => onStart(null)}
        disabled={busy}
        title="Capture the traffic of phones connected to this laptop's Mobile hotspot"
      >
        <Play className="size-4 fill-current" /> Start monitoring
      </Button>
      <Button
        variant="primary"
        className="rounded-l-none border-l border-indigo-400/40 px-2"
        onClick={() => setOpen((o) => !o)}
        aria-label="Choose network adapter"
        title="Choose network adapter"
      >
        <ChevronDown className="size-4" />
      </Button>
      {open && (
        <div className="absolute right-0 top-full z-40 mt-2 w-96 overflow-hidden rounded-xl bg-white shadow-xl ring-1 ring-zinc-200 dark:bg-zinc-900 dark:ring-zinc-700">
          <div className="flex items-center justify-between px-4 pb-2 pt-3">
            <span className="text-xs font-semibold uppercase tracking-wide text-zinc-500">Capture on</span>
            <button
              onClick={onRefresh}
              className="flex items-center gap-1 text-xs text-indigo-600 hover:underline dark:text-indigo-400"
            >
              <RefreshCw className="size-3" /> Refresh
            </button>
          </div>
          <button
            className="flex w-full items-start gap-3 px-4 py-2.5 text-left hover:bg-zinc-100 dark:hover:bg-zinc-800"
            onClick={() => {
              setOpen(false);
              onStart(null);
            }}
          >
            <Wifi className="mt-0.5 size-4 text-emerald-500" />
            <div className="min-w-0 flex-1">
              <div className="text-sm font-medium">Mobile hotspot (recommended)</div>
              <div className="truncate text-xs text-zinc-500">
                {hotspot ? `${hotspot.description} · 192.168.137.1` : "Not found: turn on Mobile hotspot in Windows Settings"}
              </div>
            </div>
            {hotspot && <Check className="mt-0.5 size-4 text-emerald-500" />}
          </button>
          {others.length > 0 && (
            <div className="border-t border-zinc-200 py-1 dark:border-zinc-800">
              {others.map((d) => (
                <button
                  key={d.name}
                  className="flex w-full flex-col px-4 py-2 text-left hover:bg-zinc-100 dark:hover:bg-zinc-800"
                  onClick={() => {
                    setOpen(false);
                    onStart(d.name);
                  }}
                >
                  <span className="text-sm">{d.description || d.name}</span>
                  <span className="text-xs text-zinc-500">{d.ipv4.join(", ")}</span>
                </button>
              ))}
            </div>
          )}
          {ifaces?.error && <div className="px-4 py-3 text-sm text-red-600">{ifaces.error}</div>}
        </div>
      )}
    </div>
  );
}

export function Header({
  source,
  ifaces,
  dark,
  busy,
  onToggleTheme,
  onStart,
  onStop,
  onRefreshIfaces,
  onOpenReplay,
  onOpenLimits,
}: {
  source: Source | null;
  ifaces: Ifaces | null;
  dark: boolean;
  busy: boolean;
  onToggleTheme: () => void;
  onStart: (iface: string | null) => void;
  onStop: () => void;
  onRefreshIfaces: () => void;
  onOpenReplay: () => void;
  onOpenLimits: () => void;
}) {
  const running = !!source?.running;
  return (
    <header className="sticky top-0 z-30 border-b border-zinc-200 bg-zinc-50/85 backdrop-blur dark:border-zinc-800 dark:bg-zinc-950/85">
      <div className="mx-auto flex max-w-[1600px] flex-wrap items-center gap-4 px-6 py-3">
        <div className="flex items-center gap-3">
          <div className="grid size-10 place-items-center rounded-xl bg-gradient-to-br from-indigo-500 to-fuchsia-500 text-white shadow-md shadow-indigo-500/30">
            <Radar className="size-5" />
          </div>
          <div className="leading-tight">
            <div className="text-lg font-bold tracking-tight">NetScreen</div>
            <div className="text-xs text-zinc-500 dark:text-zinc-400">Screen time from traffic shape</div>
          </div>
        </div>

        <div className="min-w-0 flex-1 basis-64">
          <StatusPill source={source} />
        </div>

        <div className="flex items-center gap-2">
          <Button variant="ghost" onClick={onOpenLimits} title="Set daily time limits per app">
            <Timer className="size-4" /> Limits
          </Button>
          <Button variant="ghost" onClick={onOpenReplay} title="Play a saved recording instead of live traffic">
            <Film className="size-4" /> Demo replay
          </Button>
          <Button
            variant="ghost"
            className="px-2.5"
            onClick={onToggleTheme}
            title={dark ? "Switch to light theme" : "Switch to dark theme"}
            aria-label="Toggle theme"
          >
            {dark ? <Sun className="size-4" /> : <Moon className="size-4" />}
          </Button>
          {running ? (
            <Button variant="danger" onClick={onStop} disabled={busy} title="Stop capturing">
              <Square className="size-4 fill-current" /> Stop
            </Button>
          ) : (
            <StartButton ifaces={ifaces} onStart={onStart} onRefresh={onRefreshIfaces} busy={busy} />
          )}
        </div>
      </div>
    </header>
  );
}
