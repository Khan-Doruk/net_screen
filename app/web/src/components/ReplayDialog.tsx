import { FileVideo, Film, FolderOpen, Play } from "lucide-react";
import { useEffect, useState } from "react";
import { api, type Recording } from "../api";
import { appMeta } from "../apps";
import { parseRecording } from "../format";
import { Button, Dialog } from "./ui";

const SPEEDS = [
  { v: 1, label: "1×", hint: "real time" },
  { v: 5, label: "5×", hint: "" },
  { v: 20, label: "20×", hint: "good for a demo" },
  { v: 0, label: "Max", hint: "as fast as possible" },
];

export function ReplayDialog({ onClose, onStart }: { onClose: () => void; onStart: (path: string, speed: number) => Promise<void> }) {
  const [list, setList] = useState<Recording[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [path, setPath] = useState<string | null>(null);
  const [speed, setSpeed] = useState(20);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api
      .replays()
      .then((r) => {
        setList(r);
        if (r.length) setPath(r[0].path);
      })
      .catch((e) => setError(String(e.message ?? e)));
  }, []);

  return (
    <Dialog
      wide
      title="Demo replay"
      subtitle="Play a saved recording as if the phones were live. Useful for a demo, or when no phone is at hand."
      icon={<Film className="size-5" />}
      onClose={onClose}
      footer={
        <>
          <div className="mr-auto flex items-center gap-2 text-sm">
            <span className="font-medium text-zinc-600 dark:text-zinc-300">Speed</span>
            <div className="flex rounded-xl bg-zinc-200/70 p-1 dark:bg-zinc-800">
              {SPEEDS.map((s) => (
                <button
                  key={s.v}
                  onClick={() => setSpeed(s.v)}
                  title={s.hint || `${s.v} times real time`}
                  className={`rounded-lg px-3 py-1.5 font-semibold transition-colors ${
                    speed === s.v ? "bg-white text-indigo-600 shadow-sm dark:bg-zinc-950 dark:text-indigo-400" : "text-zinc-500"
                  }`}
                >
                  {s.label}
                </button>
              ))}
            </div>
          </div>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            disabled={!path || busy}
            onClick={async () => {
              if (!path) return;
              setBusy(true);
              try {
                await onStart(path, speed);
                onClose();
              } catch (e) {
                setError(String((e as Error).message ?? e));
              } finally {
                setBusy(false);
              }
            }}
          >
            <Play className="size-4 fill-current" /> Start replay
          </Button>
        </>
      }
    >
      {error && <div className="mb-4 rounded-xl bg-red-50 px-4 py-3 text-sm text-red-700 dark:bg-red-500/10 dark:text-red-300">{error}</div>}
      {list == null && !error && <div className="py-10 text-center text-zinc-500">Loading recordings…</div>}
      {list && !list.length && (
        <div className="flex flex-col items-center py-10 text-center text-zinc-500">
          <FolderOpen className="mb-3 size-10 text-zinc-300 dark:text-zinc-600" />
          <div className="font-medium text-zinc-700 dark:text-zinc-200">No recordings found</div>
          <p className="mt-1 max-w-sm text-sm">
            Put <code>.pcapng</code> files in <code>data/raw</code>, or start NetScreen with{" "}
            <code>--recordings &lt;folder&gt;</code>.
          </p>
        </div>
      )}
      {list && list.length > 0 && (
        <div className="space-y-2">
          {list.map((r) => {
            const info = parseRecording(r.name);
            const meta = info ? appMeta(info.app) : null;
            const Icon = meta?.icon ?? FileVideo;
            const on = r.path === path;
            return (
              <button
                key={r.path}
                onClick={() => setPath(r.path)}
                onDoubleClick={() => setPath(r.path)}
                className={`flex w-full items-center gap-4 rounded-xl px-4 py-3 text-left ring-1 transition-colors ${
                  on
                    ? "bg-indigo-50 ring-2 ring-indigo-500 dark:bg-indigo-500/10"
                    : "ring-zinc-200 hover:bg-zinc-50 dark:ring-zinc-800 dark:hover:bg-zinc-800/60"
                }`}
              >
                <div
                  className="grid size-10 shrink-0 place-items-center rounded-xl text-white"
                  style={{ background: meta?.color ?? "#a1a1aa" }}
                >
                  <Icon className="size-5" />
                </div>
                <div className="min-w-0 flex-1">
                  {info ? (
                    <>
                      <div className="font-semibold">
                        {meta!.label} <span className="font-normal text-zinc-500">on {info.device}</span>
                      </div>
                      <div className="mt-0.5 flex flex-wrap gap-1.5 text-xs">
                        <span className="rounded-md bg-zinc-100 px-1.5 py-0.5 dark:bg-zinc-800">{info.condition}</span>
                        <span className="rounded-md bg-zinc-100 px-1.5 py-0.5 dark:bg-zinc-800">{info.when}</span>
                      </div>
                    </>
                  ) : (
                    <div className="truncate font-semibold">{r.name}</div>
                  )}
                </div>
                <div className="tabular shrink-0 text-sm text-zinc-500">{r.mb} MB</div>
              </button>
            );
          })}
        </div>
      )}
    </Dialog>
  );
}
