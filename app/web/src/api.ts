// Shapes returned by app/server.py and app/engine.py, and small calls to the local API.

/** Connection mode from the condition detector in models/netscreen_v2.py. */
export type Mode = "detecting" | "plain" | "doh" | "vpn";
export type Method = "ML" | "DNS" | "SNI";

export interface Win {
  t: number;
  /** what the page shows: youtube, social, video, messaging, gaming or idle */
  app: string | null;
  /** the model's own class behind it (6 classes) */
  cls: string | null;
  method: Method | null;
  ml: string | null;
  conf: number | null;
  mode: Mode;
  kb_down: number;
  kb_up: number;
  probs: Record<string, number>;
}

export interface Phone {
  ip: string;
  name: string;
  online: boolean;
  current: string | null;
  /** which method gave the shown label */
  method: Method | null;
  /** inside "social": tiktok or instagram when the model is sure of it */
  likely: string | null;
  mode: Mode;
  last: Win | null;
  seconds: Record<string, number>;
  alerts: { app: string; at: number }[];
  timeline: Win[];
  windows: number;
  /** bytes per second for the last two minutes, oldest first; `end` is the last second */
  wave: { end: number; down: number[]; up: number[] };
}

export interface Source {
  kind: "live" | "replay";
  running: boolean;
  done: boolean;
  error: string | null;
  packets: number;
  iface?: string;
  label?: string;
  file?: string;
  speed?: number;
  position_s?: number;
}

export interface State {
  clock: number;
  window_s: number;
  apps: string[];
  limits: Record<string, number>;
  model: { classes: string[]; trained_on?: string | null } | null;
  phones: Phone[];
  source: Source | null;
}

export interface Iface {
  name: string;
  description: string;
  ipv4: string[];
}

export interface Ifaces {
  interfaces: Iface[];
  hotspot: string | null;
  error: string | null;
}

export interface Recording {
  path: string;
  name: string;
  mb: number;
}

async function call<T>(path: string, body?: unknown): Promise<T> {
  const init: RequestInit =
    body === undefined
      ? { cache: "no-store" }
      : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const r = await fetch(path, init);
  const j = await r.json().catch(() => ({}));
  if (!r.ok || (j && j.ok === false)) throw new Error((j && j.error) || `HTTP ${r.status}`);
  return j as T;
}

export const api = {
  state: () => call<State>("api/state"),
  interfaces: () => call<Ifaces>("api/interfaces"),
  replays: () => call<Recording[]>("api/replays"),
  live: (iface: string | null) => call("api/live", { iface }),
  replay: (path: string, speed: number) => call("api/replay", { path, speed }),
  stop: () => call("api/stop", {}),
  limits: (limits: Record<string, number>) => call("api/limits", { limits }),
  rename: (ip: string, name: string) => call("api/rename", { ip, name }),
  resetClocks: () => call("api/reset-clocks", {}),
};
