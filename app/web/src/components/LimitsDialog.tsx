import { Minus, Plus, RotateCcw, Timer } from "lucide-react";
import { useState } from "react";
import { appMeta, countedApps } from "../apps";
import { Button, Dialog } from "./ui";

const PRESETS = [15, 30, 60, 120];

export function LimitsDialog({
  apps,
  limits,
  onClose,
  onSave,
  onResetClocks,
}: {
  apps: string[];
  limits: Record<string, number>;
  onClose: () => void;
  onSave: (limits: Record<string, number>) => Promise<void>;
  onResetClocks: () => Promise<void>;
}) {
  const [draft, setDraft] = useState<Record<string, number | null>>(() =>
    Object.fromEntries(countedApps(apps).map((a) => [a, limits[a] ?? null])),
  );
  const [confirmReset, setConfirmReset] = useState(false);
  const [busy, setBusy] = useState(false);
  const set = (a: string, v: number | null) => setDraft((d) => ({ ...d, [a]: v && v > 0 ? Math.min(v, 24 * 60) : null }));

  const save = async () => {
    setBusy(true);
    try {
      await onSave(Object.fromEntries(Object.entries(draft).filter(([, v]) => v)) as Record<string, number>);
      onClose();
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      wide
      title="Daily time limits"
      subtitle="When a phone spends longer than this in an app, NetScreen shows a red alert. The same limits apply to every phone."
      icon={<Timer className="size-5" />}
      onClose={onClose}
      footer={
        <>
          {confirmReset ? (
            <div className="mr-auto flex items-center gap-2 text-sm">
              <span className="font-medium">Set every phone's times to zero?</span>
              <Button
                variant="danger"
                className="px-3 py-1.5"
                onClick={async () => {
                  await onResetClocks();
                  setConfirmReset(false);
                }}
              >
                Yes, reset
              </Button>
              <Button variant="ghost" className="px-3 py-1.5" onClick={() => setConfirmReset(false)}>
                No
              </Button>
            </div>
          ) : (
            <Button
              variant="ghost"
              className="mr-auto"
              onClick={() => setConfirmReset(true)}
              title="Start counting again from zero for every phone (limits stay)"
            >
              <RotateCcw className="size-4" /> Reset all timers
            </Button>
          )}
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" onClick={save} disabled={busy}>
            Save limits
          </Button>
        </>
      }
    >
      <div className="divide-y divide-zinc-100 dark:divide-zinc-800">
        {Object.keys(draft).map((a) => {
          const meta = appMeta(a);
          const Icon = meta.icon;
          const v = draft[a];
          return (
            <div key={a} className="flex flex-wrap items-center gap-3 py-3">
              <div className="grid size-9 place-items-center rounded-lg text-white" style={{ background: meta.color }}>
                <Icon className="size-4" />
              </div>
              <div className="w-28 font-semibold">{meta.label}</div>
              <div className="flex gap-1">
                <button
                  onClick={() => set(a, null)}
                  className={`rounded-lg px-2.5 py-1 text-xs font-semibold ${
                    v == null ? "bg-zinc-800 text-white dark:bg-zinc-100 dark:text-zinc-900" : "text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
                  }`}
                >
                  No limit
                </button>
                {PRESETS.map((p) => (
                  <button
                    key={p}
                    onClick={() => set(a, p)}
                    className={`tabular rounded-lg px-2.5 py-1 text-xs font-semibold ${
                      v === p ? "bg-indigo-600 text-white" : "text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
                    }`}
                  >
                    {p < 60 ? `${p}m` : `${p / 60}h`}
                  </button>
                ))}
              </div>
              <div className="ml-auto flex items-center rounded-lg ring-1 ring-zinc-300 dark:ring-zinc-700">
                <button
                  className="p-2 text-zinc-500 hover:text-zinc-900 dark:hover:text-white"
                  onClick={() => set(a, (v ?? 0) - 5)}
                  aria-label={`5 minutes less for ${meta.label}`}
                >
                  <Minus className="size-3.5" />
                </button>
                <input
                  type="number"
                  min={0}
                  value={v ?? ""}
                  placeholder="–"
                  onChange={(e) => set(a, e.target.value === "" ? null : Number(e.target.value))}
                  className="tabular w-14 bg-transparent text-center font-semibold outline-none [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none"
                  aria-label={`${meta.label} limit in minutes`}
                />
                <button
                  className="p-2 text-zinc-500 hover:text-zinc-900 dark:hover:text-white"
                  onClick={() => set(a, (v ?? 0) + 5)}
                  aria-label={`5 minutes more for ${meta.label}`}
                >
                  <Plus className="size-3.5" />
                </button>
              </div>
              <span className="w-8 text-sm text-zinc-500">min</span>
            </div>
          );
        })}
      </div>
      <p className="mt-3 text-xs text-zinc-500">Idle time is never counted.</p>
    </Dialog>
  );
}
