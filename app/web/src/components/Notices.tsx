import type { State } from "../api";
import { appMeta } from "../apps";
import { dur } from "../format";

/** Over-limit alarm: the loudest thing on the page, and only there when it matters. */
export function LimitAlarm({ state }: { state: State }) {
  const alerts = state.phones.flatMap((p) => p.alerts.map((a) => ({ phone: p, app: a.app })));
  if (!alerts.length) return null;
  return (
    <div role="alert" className="bg-alarm text-white">
      <ul className="mx-auto max-w-[1680px] space-y-0.5 px-8 py-3 text-lg font-semibold">
        {alerts.map(({ phone, app }) => (
          <li key={phone.ip + app}>
            {phone.name}: {appMeta(app).label} over the limit ({dur(phone.seconds[app])} of {dur((state.limits[app] ?? 0) * 60)})
          </li>
        ))}
      </ul>
    </div>
  );
}
