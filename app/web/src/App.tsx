import { useCallback, useEffect, useRef, useState } from "react";
import { api, type State } from "./api";
import { Header } from "./components/Header";
import { LimitsDialog } from "./components/LimitsDialog";
import { LimitAlarm } from "./components/Notices";
import { PauseScreen } from "./components/PauseScreen";
import { PhoneRow } from "./components/PhoneRow";
import { ReplayDialog } from "./components/ReplayDialog";
import { StartScreen } from "./components/StartScreen";

const HOTSPOT_CHECK_MS = 3000;

/**
 * "start": one Start monitoring button and nothing else.
 * "live": NetScreen watches the hotspot by itself, capturing as soon as the hotspot is on and
 *   showing the pause sign while it is off.
 * "demo": a recording plays, and its result stays on screen until "Back to live".
 */
export default function App() {
  const [state, setState] = useState<State | null>(null);
  const stateRef = useRef<State | null>(null);
  const [lost, setLost] = useState(false);
  const [mode, setMode] = useState<"start" | "live" | "demo" | null>(null);
  const [pause, setPause] = useState<{ title: string; detail: string }>({ title: "Starting", detail: "Looking for the hotspot…" });
  const [dialog, setDialog] = useState<"replay" | "limits" | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const failures = useRef(0);
  const starting = useRef(false);

  const refresh = useCallback(async () => {
    try {
      const s = await api.state();
      failures.current = 0;
      stateRef.current = s;
      setLost(false);
      setState(s);
    } catch {
      if (++failures.current >= 2) setLost(true);
    }
  }, []);

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 1000);
    return () => clearInterval(id);
  }, [refresh]);

  // the start screen comes first, unless something was already started (command line, or a reload)
  useEffect(() => {
    if (!state || mode !== null) return;
    const src = state.source;
    setMode(src?.kind === "replay" ? "demo" : src?.kind === "live" && src.running ? "live" : "start");
  }, [state, mode]);

  // follow what the app runs, also when another page (or the command line) changed it:
  // a demo that starts shows as a demo here too, and a demo that ends goes back to live
  const lastSource = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (!state || mode === null) return;
    const src = state.source;
    const key = src ? `${src.kind}:${src.file ?? src.iface ?? ""}` : "none";
    const before = lastSource.current;
    lastSource.current = key;
    if (before === undefined || before === key) return;
    if (src?.kind === "replay") setMode("demo");
    else if (before.startsWith("replay:") && mode === "demo") setMode("live");
  }, [state, mode]);

  // live mode: start on the hotspot whenever it is there and nothing is capturing yet;
  // a demo started from another page is left alone
  useEffect(() => {
    if (mode !== "live") return;
    let cancelled = false;
    const tick = async () => {
      const src = stateRef.current?.source;
      if ((src?.kind === "live" && src.running) || src?.kind === "replay" || starting.current) return;
      try {
        const r = await api.interfaces();
        if (cancelled) return;
        if (r.error) return setPause({ title: "Cannot capture", detail: r.error });
        if (!r.hotspot)
          return setPause({
            title: "Hotspot is off",
            detail: "Turn on Mobile hotspot in Windows Settings. NetScreen continues by itself as soon as it is on.",
          });
        starting.current = true;
        setPause({ title: "Starting", detail: "Hotspot found, starting capture…" });
        await api.live(null);
      } catch (e) {
        if (!cancelled) setPause({ title: "Cannot capture", detail: String((e as Error).message ?? e) });
      } finally {
        starting.current = false;
        refresh();
      }
    };
    tick();
    const id = setInterval(tick, HOTSPOT_CHECK_MS);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [mode, refresh]);

  // short messages disappear by themselves
  useEffect(() => {
    if (!notice) return;
    const id = setTimeout(() => setNotice(null), 6000);
    return () => clearTimeout(id);
  }, [notice]);

  const run = useCallback(
    async (fn: () => Promise<unknown>) => {
      try {
        await fn();
      } catch (e) {
        setNotice(String((e as Error).message ?? e));
        throw e;
      } finally {
        refresh();
      }
    },
    [refresh],
  );

  const backToLive = async () => {
    await api.stop().catch(() => {});
    setMode("live");
  };

  const src = state?.source;
  const liveRunning = src?.kind === "live" && src.running;
  const showPause = mode === "live" && !liveRunning;

  const dialogs = (
    <>
      {dialog === "replay" && (
        <ReplayDialog
          onClose={() => setDialog(null)}
          onStart={async (path, speed) => {
            await run(() => api.replay(path, speed));
            setMode("demo");
          }}
        />
      )}
      {dialog === "limits" && state && (
        <LimitsDialog
          apps={state.apps}
          limits={state.limits}
          onClose={() => setDialog(null)}
          onSave={(l) => run(() => api.limits(l))}
          onResetClocks={() => run(api.resetClocks)}
        />
      )}
    </>
  );

  if (lost) {
    return (
      <PauseScreen
        title="NetScreen is not running"
        detail="Start NetScreen again. This page reconnects by itself."
        onDemo={() => setDialog("replay")}
      />
    );
  }
  if (!state || mode === null) return null;
  if (mode === "start") {
    return (
      <>
        <StartScreen onStart={() => setMode("live")} onDemo={() => setDialog("replay")} />
        {dialogs}
      </>
    );
  }
  if (showPause) {
    return (
      <>
        <PauseScreen title={pause.title} detail={pause.detail} onDemo={() => setDialog("replay")} />
        {dialogs}
      </>
    );
  }

  const phones = state.phones;
  const modelNote = !state.model
    ? "No model loaded: traffic is shown without app names."
    : state.model.trained_on && /dummy/i.test(state.model.trained_on)
      ? "Test model: app names are random."
      : null;

  return (
    <div className="min-h-screen">
      <Header
        state={state}
        demo={mode === "demo"}
        onBackToLive={backToLive}
        onOpenReplay={() => setDialog("replay")}
        onOpenLimits={() => setDialog("limits")}
      />
      <LimitAlarm state={state} />

      <main className="mx-auto max-w-[1680px] space-y-6 px-8 pb-20 pt-8">
        {phones.map((p) => (
          <PhoneRow key={p.ip} phone={p} state={state} onRename={(name) => run(() => api.rename(p.ip, name || p.ip)).catch(() => {})} />
        ))}
        {phones.length === 0 && (
          <div className="flex min-h-[60vh] flex-col items-center justify-center text-center">
            <div className="glow-text text-3xl font-extrabold text-accent">Waiting for phones</div>
            <p className="mt-3 text-lg text-muted">
              {mode === "live" ? "Connect a phone to the hotspot and open any app." : "The recording is starting."}
            </p>
          </div>
        )}
      </main>

      {(notice || modelNote) && (
        <div className="fixed bottom-4 left-1/2 -translate-x-1/2 text-center text-sm">
          {notice && <div className="rounded-md bg-raised px-4 py-2 text-ink ring-1 ring-alarm">{notice}</div>}
          {!notice && modelNote && <div className="text-faint">{modelNote}</div>}
        </div>
      )}
      {dialogs}
    </div>
  );
}
