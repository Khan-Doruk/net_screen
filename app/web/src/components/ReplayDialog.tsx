import { Play } from "lucide-react";
import { useEffect, useState } from "react";
import { api, type Recording } from "../api";
import { appMeta } from "../apps";
import { parseRecording } from "../format";
import { Button, Dialog } from "./ui";

const SPEEDS = [
  { v: 1, label: "1×", hint: "Real time" },
  { v: 5, label: "5×", hint: "Five times faster" },
  { v: 20, label: "20×", hint: "Twenty times faster, good for a demo" },
  { v: 0, label: "Instant", hint: "As fast as the laptop can read it" },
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
        const named = r.find((x) => parseRecording(x.name));
        if (r.length) setPath((named ?? r[0]).path);
      })
      .catch((e) => setError(String(e.message ?? e)));
  }, []);

  const start = async () => {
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
  };

  return (
    <Dialog
      title="Demo replay"
      subtitle="Play a saved recording as if its phone were on the hotspot right now."
      onClose={onClose}
      footer={
        <>
          <span className="text-muted">Speed</span>
          <div className="flex rounded-md bg-sunken p-1">
            {SPEEDS.map((s) => (
              <button
                key={s.v}
                onClick={() => setSpeed(s.v)}
                title={s.hint}
                className={`rounded px-3 py-1.5 font-semibold ${speed === s.v ? "bg-raised text-ink shadow" : "text-muted hover:text-ink"}`}
              >
                {s.label}
              </button>
            ))}
          </div>
          <div className="flex-1" />
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={!path || busy} onClick={start}>
            <Play className="size-4 fill-current" /> Play recording
          </Button>
        </>
      }
    >
      {error && <div className="mb-4 border-l-4 border-alarm bg-sunken px-4 py-3">{error}</div>}
      {list == null && !error && <div className="py-10 text-muted">Looking for recordings…</div>}
      {list && !list.length && (
        <div className="py-8 text-muted">
          <div className="text-lg font-semibold text-ink">No recordings yet</div>
          Put <code>.pcapng</code> captures in <code>data/raw</code>, or start NetScreen with <code>--recordings &lt;folder&gt;</code>.
        </div>
      )}
      {list && list.length > 0 && (
        <div role="listbox" aria-label="Recordings" className="divide-y divide-line border-y border-line">
          {list.map((r) => {
            const info = parseRecording(r.name);
            const meta = info ? appMeta(info.app) : null;
            const on = r.path === path;
            return (
              <button
                key={r.path}
                role="option"
                aria-selected={on}
                onClick={() => setPath(r.path)}
                onDoubleClick={() => (setPath(r.path), start())}
                className={`flex w-full items-center gap-4 px-3 py-3.5 text-left ${on ? "bg-sunken" : "hover:bg-sunken/60"}`}
              >
                <span className={`size-4 shrink-0 rounded-full border-2 ${on ? "border-ink bg-ink" : "border-faint"}`} />
                <span className="size-3 shrink-0 rounded-full" style={{ background: meta?.color ?? "var(--ns-faint)" }} />
                <div className="min-w-0 flex-1">
                  {info ? (
                    <>
                      <div className="font-semibold">
                        {meta!.label} <span className="font-normal text-muted">on {info.device}</span>
                      </div>
                      <div className="text-sm text-faint">
                        {info.condition}, recorded {info.when}
                      </div>
                    </>
                  ) : (
                    <div className="truncate font-semibold">{r.name}</div>
                  )}
                </div>
                <span className="shrink-0 text-sm text-faint">{r.mb} MB</span>
              </button>
            );
          })}
        </div>
      )}
    </Dialog>
  );
}
