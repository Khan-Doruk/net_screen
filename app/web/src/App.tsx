import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Ifaces, type State } from "./api";
import { APP_META, UNLABELED } from "./apps";
import { EmptyState } from "./components/EmptyState";
import { Header } from "./components/Header";
import { LimitsDialog } from "./components/LimitsDialog";
import { Notices } from "./components/Notices";
import { PhoneCard } from "./components/PhoneCard";
import { ReplayDialog } from "./components/ReplayDialog";
import { Stats } from "./components/Stats";

function useTheme() {
  // dark by default; the light theme is there for a bright room or a washed-out projector
  const [dark, setDark] = useState(() => localStorage.getItem("netscreen-theme") !== "light");
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    document.documentElement.style.colorScheme = dark ? "dark" : "light";
    localStorage.setItem("netscreen-theme", dark ? "dark" : "light");
  }, [dark]);
  return [dark, () => setDark((d) => !d)] as const;
}

function Legend({ apps }: { apps: string[] }) {
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-zinc-600 dark:text-zinc-400">
      {[...apps.map((a) => APP_META[a] ?? { ...UNLABELED, label: a }), UNLABELED].map((m) => (
        <span key={m.label} className="flex items-center gap-1.5">
          <span className="size-3 rounded-[4px]" style={{ background: m.color, opacity: m === UNLABELED ? 0.45 : 1 }} />
          {m.label}
        </span>
      ))}
    </div>
  );
}

export default function App() {
  const [dark, toggleTheme] = useTheme();
  const [state, setState] = useState<State | null>(null);
  const [lost, setLost] = useState(false);
  const [ifaces, setIfaces] = useState<Ifaces | null>(null);
  const [dialog, setDialog] = useState<"replay" | "limits" | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const failures = useRef(0);

  const refresh = useCallback(async () => {
    try {
      const s = await api.state();
      failures.current = 0;
      setLost(false);
      setState(s);
    } catch {
      if (++failures.current >= 2) setLost(true);
    }
  }, []);

  const loadIfaces = useCallback(() => {
    api
      .interfaces()
      .then(setIfaces)
      .catch((e) => setIfaces({ interfaces: [], hotspot: null, error: String(e.message ?? e) }));
  }, []);

  useEffect(() => {
    refresh();
    loadIfaces();
    const id = setInterval(refresh, 1000);
    return () => clearInterval(id);
  }, [refresh, loadIfaces]);

  const act = useCallback(
    async (fn: () => Promise<unknown>) => {
      setBusy(true);
      setActionError(null);
      try {
        await fn();
      } catch (e) {
        setActionError(String((e as Error).message ?? e));
        throw e;
      } finally {
        setBusy(false);
        refresh();
      }
    },
    [refresh],
  );
  const quiet = (p: Promise<unknown>) => p.catch(() => {});

  const phones = state?.phones ?? [];

  return (
    <div className="min-h-screen">
      <Header
        source={state?.source ?? null}
        ifaces={ifaces}
        dark={dark}
        busy={busy}
        onToggleTheme={toggleTheme}
        onStart={(iface) => quiet(act(() => api.live(iface)))}
        onStop={() => quiet(act(api.stop))}
        onRefreshIfaces={loadIfaces}
        onOpenReplay={() => setDialog("replay")}
        onOpenLimits={() => setDialog("limits")}
      />

      <main className="mx-auto max-w-[1600px] space-y-6 px-6 py-6">
        <Notices
          state={state}
          lost={lost}
          actionError={actionError}
          onClearActionError={() => setActionError(null)}
          onOpenLimits={() => setDialog("limits")}
        />

        {state && phones.length > 0 && <Stats state={state} />}

        {state && phones.length > 0 && (
          <section className="space-y-4">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <h2 className="text-xl font-bold tracking-tight">Phones</h2>
              <Legend apps={state.apps} />
            </div>
            <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 2xl:grid-cols-3">
              {phones.map((p) => (
                <PhoneCard
                  key={p.ip}
                  phone={p}
                  state={state}
                  onRename={(name) => quiet(act(() => api.rename(p.ip, name || p.ip)))}
                />
              ))}
            </div>
          </section>
        )}

        {state && phones.length === 0 && (
          <EmptyState
            source={state.source}
            ifaces={ifaces}
            onStart={() => quiet(act(() => api.live(null)))}
            onRefresh={loadIfaces}
            onOpenReplay={() => setDialog("replay")}
          />
        )}

        <footer className="pt-4 text-center text-xs text-zinc-400">
          Runs only on this computer (127.0.0.1). Packet contents are never read, only their size and timing.
        </footer>
      </main>

      {dialog === "replay" && (
        <ReplayDialog onClose={() => setDialog(null)} onStart={(path, speed) => act(() => api.replay(path, speed))} />
      )}
      {dialog === "limits" && state && (
        <LimitsDialog
          apps={state.apps}
          limits={state.limits}
          onClose={() => setDialog(null)}
          onSave={(l) => act(() => api.limits(l))}
          onResetClocks={() => act(api.resetClocks)}
        />
      )}
    </div>
  );
}
