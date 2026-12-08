import { Minus, Plus } from "lucide-react";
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
      title="Daily limits"
      subtitle="Minutes each phone may spend in an app. Past that, NetScreen shows a red alert for that phone."
      onClose={onClose}
      footer={
        <>
          {confirmReset ? (
            <div className="flex items-center gap-3">
              <span>Set every phone's app time back to zero?</span>
              <Button variant="danger" onClick={async () => (await onResetClocks(), setConfirmReset(false))}>
                Reset times
              </Button>
              <Button variant="ghost" onClick={() => setConfirmReset(false)}>
                Keep them
              </Button>
            </div>
          ) : (
            <Button variant="ghost" onClick={() => setConfirmReset(true)} title="Start counting from zero; the limits stay">
              Reset app times
            </Button>
          )}
          <div className="flex-1" />
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" onClick={save} disabled={busy}>
            Save limits
          </Button>
        </>
      }
    >
      <div className="divide-y divide-line border-y border-line">
        {Object.keys(draft).map((a) => {
          const meta = appMeta(a);
          const v = draft[a];
          const chip = (active: boolean) =>
            `rounded px-2.5 py-1 text-sm font-semibold ${active ? "bg-ink text-ground" : "text-muted hover:text-ink"}`;
          return (
            <div key={a} className="flex flex-wrap items-center gap-x-6 gap-y-2 py-3.5">
              <div className="flex w-36 items-center gap-2.5">
                <span className="size-3 rounded-full" style={{ background: meta.color }} />
                <span className="text-lg font-semibold">{meta.label}</span>
              </div>
              <div className="flex gap-1">
                <button className={chip(v == null)} onClick={() => set(a, null)}>
                  No limit
                </button>
                {PRESETS.map((p) => (
                  <button key={p} className={chip(v === p)} onClick={() => set(a, p)}>
                    {p < 60 ? `${p} min` : `${p / 60} h`}
                  </button>
                ))}
              </div>
              <div className="ml-auto flex items-center gap-2">
                <div className="flex items-center rounded-md bg-sunken">
                  <button className="p-2 text-muted hover:text-ink" onClick={() => set(a, (v ?? 0) - 5)} aria-label={`5 minutes less for ${meta.label}`}>
                    <Minus className="size-3.5" />
                  </button>
                  <input
                    type="number"
                    min={0}
                    value={v ?? ""}
                    placeholder="none"
                    onChange={(e) => set(a, e.target.value === "" ? null : Number(e.target.value))}
                    className="w-16 bg-transparent text-center text-lg font-semibold outline-none [appearance:textfield] placeholder:text-faint [&::-webkit-inner-spin-button]:appearance-none"
                    aria-label={`${meta.label} limit in minutes`}
                  />
                  <button className="p-2 text-muted hover:text-ink" onClick={() => set(a, (v ?? 0) + 5)} aria-label={`5 minutes more for ${meta.label}`}>
                    <Plus className="size-3.5" />
                  </button>
                </div>
                <span className="w-8 text-muted">min</span>
              </div>
            </div>
          );
        })}
      </div>
      <p className="mt-4 text-sm text-faint">Idle time is never counted.</p>
    </Dialog>
  );
}
