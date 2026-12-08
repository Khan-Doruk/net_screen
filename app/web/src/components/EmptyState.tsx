import { CircleCheck, CircleX, Film, Play, Radar, RefreshCw, Smartphone, Wifi } from "lucide-react";
import type { ReactNode } from "react";
import type { Ifaces, Source } from "../api";
import { Button, Card } from "./ui";

function Step({ n, icon, title, children }: { n: number; icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <div className="flex gap-4">
      <div className="grid size-10 shrink-0 place-items-center rounded-full bg-indigo-50 text-sm font-bold text-indigo-600 dark:bg-indigo-500/10 dark:text-indigo-400">
        {n}
      </div>
      <div className="min-w-0 flex-1 pt-1">
        <div className="flex items-center gap-2 font-semibold">
          {icon} {title}
        </div>
        <div className="mt-1 text-sm text-zinc-500 dark:text-zinc-400">{children}</div>
      </div>
    </div>
  );
}

export function EmptyState({
  source,
  ifaces,
  onStart,
  onRefresh,
  onOpenReplay,
}: {
  source: Source | null;
  ifaces: Ifaces | null;
  onStart: () => void;
  onRefresh: () => void;
  onOpenReplay: () => void;
}) {
  if (source?.running) {
    return (
      <Card className="flex flex-col items-center px-6 py-16 text-center">
        <div className="relative mb-6 grid size-20 place-items-center">
          <span className="ns-ping absolute inset-0 rounded-full bg-indigo-500/30" />
          <div className="relative grid size-16 place-items-center rounded-full bg-indigo-600 text-white">
            <Radar className="size-8" />
          </div>
        </div>
        <div className="text-xl font-semibold">
          {source.kind === "live" ? "Listening on the hotspot…" : "Reading the recording…"}
        </div>
        <p className="mt-2 max-w-md text-zinc-500 dark:text-zinc-400">
          {source.kind === "live"
            ? "Connect a phone to this laptop's Mobile hotspot and open any app. It shows up here as soon as it sends traffic."
            : "Phones appear as soon as their first packets are played."}
        </p>
      </Card>
    );
  }

  const hotspot = ifaces?.interfaces.find((d) => d.name === ifaces.hotspot);
  return (
    <Card className="mx-auto max-w-3xl p-8">
      <h2 className="text-2xl font-bold tracking-tight">Get started</h2>
      <p className="mt-1 text-zinc-500 dark:text-zinc-400">
        NetScreen tells which app each phone is using from the size and timing of its traffic. It never reads what is inside the
        packets.
      </p>
      <div className="mt-8 space-y-6">
        <Step n={1} icon={<Wifi className="size-4" />} title="Turn on Mobile hotspot">
          Windows Settings › Network &amp; internet › Mobile hotspot.
          <div
            className={`mt-2 flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium ${
              hotspot
                ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-400"
                : "bg-amber-50 text-amber-800 dark:bg-amber-500/10 dark:text-amber-300"
            }`}
          >
            {hotspot ? <CircleCheck className="size-4" /> : <CircleX className="size-4" />}
            <span className="min-w-0 flex-1 truncate">
              {ifaces?.error ? ifaces.error : hotspot ? `Hotspot found: ${hotspot.description}` : "Hotspot not found yet"}
            </span>
            <button onClick={onRefresh} className="flex items-center gap-1 text-xs underline-offset-2 hover:underline">
              <RefreshCw className="size-3" /> Check again
            </button>
          </div>
        </Step>
        <Step n={2} icon={<Smartphone className="size-4" />} title="Connect the phones">
          Join the hotspot's Wi-Fi from each phone you want to watch.
        </Step>
        <Step n={3} icon={<Play className="size-4" />} title="Start monitoring">
          <div className="mt-2 flex flex-wrap items-center gap-3">
            <Button variant="primary" onClick={onStart}>
              <Play className="size-4 fill-current" /> Start monitoring
            </Button>
            <span className="text-sm">or</span>
            <Button variant="secondary" onClick={onOpenReplay}>
              <Film className="size-4" /> Watch a demo replay
            </Button>
          </div>
        </Step>
      </div>
    </Card>
  );
}
