import { CircleAlert, Info, TriangleAlert, WifiOff, X } from "lucide-react";
import type { ReactNode } from "react";
import type { State } from "../api";
import { appMeta } from "../apps";
import { dur } from "../format";

function Notice({
  tone,
  icon,
  children,
  onClose,
}: {
  tone: "red" | "amber" | "solid-red";
  icon: ReactNode;
  children: ReactNode;
  onClose?: () => void;
}) {
  const styles = {
    red: "bg-red-50 text-red-900 ring-red-200 dark:bg-red-500/10 dark:text-red-200 dark:ring-red-500/30",
    amber: "bg-amber-50 text-amber-900 ring-amber-200 dark:bg-amber-500/10 dark:text-amber-200 dark:ring-amber-500/25",
    "solid-red": "bg-red-600 text-white ring-red-500 ns-glow",
  }[tone];
  return (
    <div className={`flex items-start gap-3 rounded-2xl px-5 py-3.5 ring-1 ${styles}`}>
      <div className="mt-0.5 shrink-0">{icon}</div>
      <div className="min-w-0 flex-1">{children}</div>
      {onClose && (
        <button onClick={onClose} className="rounded-md p-1 opacity-70 hover:opacity-100" aria-label="Dismiss" title="Dismiss">
          <X className="size-4" />
        </button>
      )}
    </div>
  );
}

export function Notices({
  state,
  lost,
  actionError,
  onClearActionError,
  onOpenLimits,
}: {
  state: State | null;
  lost: boolean;
  actionError: string | null;
  onClearActionError: () => void;
  onOpenLimits: () => void;
}) {
  const alerts = state
    ? state.phones.flatMap((p) => p.alerts.map((a) => ({ phone: p, app: a.app })))
    : [];
  const sourceError = state?.source?.error;
  const dummy = state?.model?.trained_on && /dummy/i.test(state.model.trained_on);

  return (
    <div className="space-y-3">
      {lost && (
        <Notice tone="red" icon={<WifiOff className="size-5" />}>
          <b>Lost connection to NetScreen.</b> Is the app still running? The page reconnects by itself.
        </Notice>
      )}

      {alerts.length > 0 && (
        <Notice tone="solid-red" icon={<TriangleAlert className="size-7" />}>
          <div className="flex flex-wrap items-center gap-x-6 gap-y-1">
            <div className="text-lg font-bold">Time limit reached</div>
            <button onClick={onOpenLimits} className="text-sm font-medium underline underline-offset-2 opacity-90 hover:opacity-100">
              Manage limits
            </button>
          </div>
          <ul className="mt-1 space-y-0.5 text-base">
            {alerts.map(({ phone, app }) => (
              <li key={phone.ip + app}>
                <b>{phone.name}</b> has used <b>{appMeta(app).label}</b> for {dur(phone.seconds[app])}{" "}
                <span className="opacity-80">(limit {state!.limits[app]} min)</span>
              </li>
            ))}
          </ul>
        </Notice>
      )}

      {(sourceError || actionError) && (
        <Notice tone="red" icon={<CircleAlert className="size-5" />} onClose={actionError ? onClearActionError : undefined}>
          <b>{sourceError ? "Capture stopped:" : "That did not work:"}</b> {sourceError || actionError}
        </Notice>
      )}

      {state && !state.model && (
        <Notice tone="amber" icon={<Info className="size-5" />}>
          <b>No model loaded.</b> Phones and their traffic are shown, but not which app they use. Put the trained{" "}
          <code className="rounded bg-amber-100 px-1 dark:bg-amber-500/20">model.joblib</code> in{" "}
          <code className="rounded bg-amber-100 px-1 dark:bg-amber-500/20">app/model/</code> and restart NetScreen.
        </Notice>
      )}
      {dummy && (
        <Notice tone="amber" icon={<Info className="size-5" />}>
          <b>Test model:</b> {state!.model!.trained_on}. The app labels are random.
        </Notice>
      )}
    </div>
  );
}
