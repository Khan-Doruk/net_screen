/** 45s, 12m 05s, 1h 02m */
export function dur(seconds: number | undefined | null): string {
  const s = Math.max(0, Math.round(seconds ?? 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  if (h) return `${h}h ${String(m).padStart(2, "0")}m`;
  if (m) return `${m}m ${String(sec).padStart(2, "0")}s`;
  return `${sec}s`;
}

/** 0:45, 12:05, 1:02:10 for a position in a recording */
export function clockDur(seconds: number | undefined | null): string {
  const s = Math.max(0, Math.round(seconds ?? 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}

export function kb(v: number | undefined | null): string {
  if (v == null) return "–";
  if (v >= 1000) return `${(v / 1000).toFixed(v >= 10000 ? 0 : 1)} MB`;
  if (v >= 10) return `${Math.round(v)} kB`;
  return `${v.toFixed(1)} kB`;
}

export function timeOfDay(t: number): string {
  return new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

const CONDITIONS: Record<string, string> = { plain: "Plain Wi-Fi", doh: "Encrypted DNS", vpn: "VPN" };

/** youtube__plain__doruk-samsung__20261110-052134.pcapng -> its parts, or null for other names. */
export function parseRecording(name: string) {
  const m = /^([a-z]+)__([a-z]+)__([a-z0-9-]+)__(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})\d{2}\.pcap(ng)?$/.exec(name);
  if (!m) return null;
  return {
    app: m[1],
    condition: CONDITIONS[m[2]] ?? m[2],
    device: m[3],
    when: `${m[4]}-${m[5]}-${m[6]} ${m[7]}:${m[8]}`,
  };
}
