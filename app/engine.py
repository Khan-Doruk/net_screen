"""Per-phone 10-second windows, labeled the way models/netscreen_v2.py decides.

Every phone on the hotspot gets its own stream of windows. A window's
features come from models/netscreen.py (window_features), so the app
computes exactly what the model was trained on. Each window is then labeled
with rule B of the Auto experiment (ML if it is sure, else the app named by
plain DNS, else by TLS server name, else ML), and the connection mode
(normal, encrypted DNS, VPN) comes from the frozen detector in
netscreen_v2.py. Only sizes, timings, DNS answers and TLS server names are
used; encrypted contents are never looked at.
"""

import collections
import socket
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pandas as pd

try:
    import dpkt
except ImportError:  # pragma: no cover
    sys.exit("pip install dpkt")

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "models"))
from netscreen import WINDOW_S, window_features  # noqa: E402  (same features as training)
import netscreen_v2 as v2  # noqa: E402  (Auto rule B and the condition detector)

OFFLINE_AFTER_S = 300   # a phone with no packets for this long is shown as offline and its clock stops
HISTORY = 360           # windows kept per phone for the timeline (one hour)
SMOOTH = 3              # the headline label is the most common of the last few windows
WAVE_S = 120            # seconds of per-second traffic sent to the page (the "shape" chart)
MULTICAST = ("224.", "239.", "255.")
PACKET_COLUMNS = ["t", "len", "down", "proto", "remote", "rport", "lport"]
NAME_COLUMNS = ["t", "remote", "name"]
BIN_COLUMNS = ["bin", "remote", "len", "dot", "udp2408"]

# What the page shows: TikTok and Instagram together as "social" (the model keeps its 6 classes),
# and "video" when an unsure ML label is torn between two video apps.
MERGED = v2.SOCIAL
VIDEO_APPS = {a for a, c in v2.CATEGORY.items() if c == "video"}
CATEGORIES = ["youtube", "social", "video", "messaging", "gaming", "idle"]


def category(app):
    return MERGED.get(app, app) if app else None


def load_model(path):
    """The model bundle written by the training side: {"model", "classes", "columns"}."""
    import joblib
    bundle = joblib.load(path)
    if not isinstance(bundle, dict) or not {"model", "classes", "columns"} <= set(bundle):
        raise ValueError(
            f"{path} is not a NetScreen model. Save it with "
            "joblib.dump({'model': model, 'classes': classes, 'columns': cols}, 'model.joblib')"
        )
    bundle["classes"] = [str(c) for c in bundle["classes"]]
    bundle["columns"] = list(bundle["columns"])
    return bundle


def ip_payload(buf, linktype):
    """The IPv4 packet inside a captured frame, or None."""
    try:
        if linktype == 1:  # Ethernet (Npcap on the hotspot adapter)
            ip = dpkt.ethernet.Ethernet(buf).data
        elif linktype == 113:  # Linux cooked capture
            ip = dpkt.sll.SLL(buf).data
        elif linktype in (12, 101, 228):  # raw IPv4
            ip = dpkt.ip.IP(buf)
        else:
            return None
    except Exception:
        return None
    return ip if isinstance(ip, dpkt.ip.IP) else None


def dns_answers(payload):
    """(address, name) pairs from a plain DNS answer, kept the way netscreen_v2.timed_names keeps them."""
    try:
        msg = dpkt.dns.DNS(payload)
        q = msg.qd[0].name if msg.qd else ""
        if not msg.an or not q or q.lower().endswith(v2.LOCAL_NAMES):
            return []
        ips = [socket.inet_ntoa(a.rdata) for a in msg.an if a.type == dpkt.dns.DNS_A]
    except Exception:
        return []
    return [(r, q) for r in ips or [""]]


def tls_server_name(payload):
    """The server name (SNI) in a TLS ClientHello, or None. Only the unencrypted handshake is read."""
    b = bytes(payload)
    try:
        if len(b) < 48 or b[0] != 0x16 or b[5] != 0x01:  # handshake record, ClientHello
            return None
        i = 9 + 2 + 32  # record and handshake headers, version, random
        i += 1 + b[i]  # session id
        i += 2 + int.from_bytes(b[i:i + 2], "big")  # cipher suites
        i += 1 + b[i]  # compression methods
        end = min(len(b), i + 2 + int.from_bytes(b[i:i + 2], "big"))
        i += 2
        while i + 4 <= end:
            kind, size = int.from_bytes(b[i:i + 2], "big"), int.from_bytes(b[i + 2:i + 4], "big")
            i += 4
            if kind == 0:  # server_name: list length, name type, name length, name
                n = int.from_bytes(b[i + 3:i + 5], "big")
                return b[i + 5:i + 5 + n].decode("ascii", "replace") or None
            i += size
    except IndexError:
        return None
    return None


def keep_recent(events, before):
    """Events from `before` on, plus the first sighting of every older (address, name) pair:
    the 60-s counts need the recent ones, the busiest host's app name needs every name seen."""
    seen, out = set(), []
    for e in events:
        if e[0] >= before:
            out.append(e)
        elif (e[1], e[2]) not in seen:
            seen.add((e[1], e[2]))
            out.append(e)
    return out


class Phone:
    def __init__(self, ip, name):
        self.ip = ip
        self.name = name
        self.last_seen = 0.0
        self.history = collections.deque(maxlen=HISTORY)
        self.seconds = collections.Counter()
        self.alerts = {}
        self.persec = {}   # whole second -> [bytes down, bytes up], for the live traffic shape
        self.new_session(None)

    def new_session(self, ts):
        """First packet, or back after being offline: a fresh window grid and a fresh mode."""
        self.win_start = ts
        self.grid0 = ts    # times below are seconds from here, as in a recording
        self.rows = []
        self.bins = {}     # (10-s bin, remote) -> [bytes, DoT packets, UDP 2408 packets]
        self.dns = []      # (t, remote, name) from plain DNS answers
        self.sni = []      # (t, remote, name) from TLS server names
        self.raw_modes = []
        self.full = []
        self.mode = "detecting"

    def online(self, now):
        return now - self.last_seen < OFFLINE_AFTER_S


class Engine:
    def __init__(self, model=None, subnet="192.168.137.", gateway="192.168.137.1", window_s=WINDOW_S):
        self.model = model
        self.subnet = subnet
        self.gateway = gateway
        self.window_s = float(window_s)
        self.lock = threading.Lock()
        self.limits = {}   # app -> minutes
        self.names = {}    # ip -> display name
        self.phones = {}
        self.clock = 0.0   # stream time (wall clock when live, recording time when replaying)
        self.started_wall = time.time()

    # ------------------------------------------------------------------ input

    def _is_phone(self, addr):
        return addr.startswith(self.subnet) and addr != self.gateway and not addr.endswith(".255")

    def feed(self, ts, frame_len, buf, linktype):
        ip = ip_payload(buf, linktype)
        if ip is None:
            return
        src, dst = socket.inet_ntoa(ip.src), socket.inet_ntoa(ip.dst)
        l4 = ip.data
        sport, dport = getattr(l4, "sport", 0), getattr(l4, "dport", 0)
        names = []  # (phone, kind, remote, name)
        if ip.p == 17 and sport == 53 and self._is_phone(dst):
            names = [(dst, "dns", r, q) for r, q in dns_answers(l4.data)]
        elif ip.p == 6 and dport == 443 and self._is_phone(src) and len(l4.data):
            sni = tls_server_name(l4.data)
            if sni and dst != self.gateway:
                names = [(src, "sni", dst, sni)]
        with self.lock:
            self.clock = max(self.clock, ts)
            if self._is_phone(src) and not dst.startswith(MULTICAST):
                self._add(src, (ts, frame_len, False, ip.p, dst, dport, sport))
            if self._is_phone(dst) and not src.startswith(MULTICAST):
                self._add(dst, (ts, frame_len, True, ip.p, src, sport, dport))
            for phone, kind, remote, name in names:
                p = self.phones.get(phone)
                if p is not None and p.grid0 is not None:
                    getattr(p, kind).append((ts - p.grid0, remote, name))

    def _add(self, phone_ip, row):
        p = self.phones.get(phone_ip)
        if p is None:
            p = self.phones[phone_ip] = Phone(phone_ip, self.names.get(phone_ip, phone_ip))
        ts = row[0]
        if p.win_start is None or ts - p.last_seen >= OFFLINE_AFTER_S:
            p.new_session(ts)
        p.last_seen = ts
        p.rows.append(row)
        # per 10-s bin and remote host, what the condition detector looks at
        cell = p.bins.setdefault((int((ts - p.grid0) // self.window_s), row[4]), [0, 0, 0])
        cell[0] += row[1]
        cell[1] += row[5] == 853
        cell[2] += row[3] == 17 and row[5] == 2408
        sec = int(ts)
        bucket = p.persec.get(sec)
        if bucket is None:
            bucket = p.persec[sec] = [0, 0]
            if len(p.persec) > WAVE_S + 30:  # keep only the last couple of minutes
                for old in [s for s in p.persec if s < sec - WAVE_S]:
                    del p.persec[old]
        bucket[0 if row[2] else 1] += row[1]

    # ------------------------------------------------------------- windowing

    def advance(self, now):
        """Close every window that ended before `now` (stream time)."""
        with self.lock:
            self.clock = max(self.clock, now)
            for p in self.phones.values():
                while p.win_start is not None and now >= p.win_start + self.window_s:
                    end = p.win_start + self.window_s
                    if end - p.last_seen >= OFFLINE_AFTER_S:
                        break  # offline: the clock stops until the phone sends again
                    inside = [r for r in p.rows if r[0] < end]
                    p.rows = [r for r in p.rows if r[0] >= end]
                    self._close_window(p, p.win_start, inside)
                    p.win_start = end

    def _signals(self, p, s):
        """netscreen_v2.window_signals for the window starting at s (seconds from the session start)."""
        end = s + self.window_s
        p.bins = {k: v for k, v in p.bins.items() if k[0] >= (end - v2.SPAN_S) // self.window_s - 1}
        p.dns = keep_recent(p.dns, end - v2.SPAN_S - self.window_s)
        p.sni = keep_recent(p.sni, end - v2.SPAN_S - self.window_s)
        ev = {
            "bins": pd.DataFrame([(b, r, *v) for (b, r), v in p.bins.items()], columns=BIN_COLUMNS),
            "dns": pd.DataFrame(p.dns, columns=NAME_COLUMNS).sort_values("t"),
            "sni": pd.DataFrame(p.sni, columns=NAME_COLUMNS).sort_values("t"),
        }
        return v2.window_signals(ev, [s])

    def _close_window(self, p, start, rows):
        w = pd.DataFrame(rows, columns=PACKET_COLUMNS)
        kb_down = float(w.loc[w["down"], "len"].sum()) / 1000 if len(w) else 0.0
        kb_up = float(w.loc[~w["down"], "len"].sum()) / 1000 if len(w) else 0.0
        ml, conf, probs, second = self._predict(w)

        # connection mode: the frozen final detector, switching after 2 equal windows
        sigs = self._signals(p, start - p.grid0)
        sig = sigs.iloc[0]
        full = bool(sig["full_span"])
        p.raw_modes.append(str(v2.detect_condition(sigs)[0]))
        p.full.append(full)
        p.mode = v2.stable_condition(p.raw_modes, p.full)[-1]

        # app label: rule B of the Auto experiment (ML only during the first 60 s)
        by_name = {"DNS": sig["pred_dns_60s"], "SNI": sig["pred_sni_60s"]}
        method = "ML"
        if full and (conf is None or conf < v2.SURE):
            method = next((m for m, a in by_name.items() if a in v2.NAMED_APPS), "ML")
        app = by_name.get(method, ml)

        cat = category(app)
        if method == "ML" and conf is not None and conf < v2.SURE and {ml, second} <= VIDEO_APPS:
            cat = "video"  # unsure between two video apps: say only that it is video
        p.history.append({
            "t": start, "app": cat, "cls": app, "method": method if app else None, "ml": ml, "conf": conf,
            "mode": p.mode, "kb_down": round(kb_down, 1), "kb_up": round(kb_up, 1), "probs": probs,
        })
        if cat and cat != "idle":
            p.seconds[cat] += self.window_s
            limit = self.limits.get(cat)
            if limit and p.seconds[cat] >= limit * 60 and cat not in p.alerts:
                p.alerts[cat] = start + self.window_s

    def _predict(self, w):
        if self.model is None:
            return None, None, {}, None
        cols = self.model["columns"]
        if len(w):
            f = window_features(w, self.window_s)
            x = pd.DataFrame([f]).reindex(columns=cols)
        else:
            x = pd.DataFrame([np.zeros(len(cols))], columns=cols)  # an empty window, as in training
        proba = self.model["model"].predict_proba(x.fillna(0))[0]
        classes = self.model["classes"]
        best, second = np.argsort(proba)[::-1][:2]
        probs = {classes[i]: round(float(v), 3) for i, v in enumerate(proba) if v >= 0.01}
        return classes[best], round(float(proba[best]), 3), probs, classes[second]

    # ------------------------------------------------------------- controls

    def reset(self):
        with self.lock:
            self.phones = {}
            self.clock = 0.0
            self.started_wall = time.time()

    def reset_clocks(self):
        with self.lock:
            for p in self.phones.values():
                p.seconds.clear()
                p.alerts.clear()

    def set_limits(self, limits):
        with self.lock:
            self.limits = {a: float(m) for a, m in limits.items() if a in CATEGORIES and m not in (None, "", 0, "0")}
            for p in self.phones.values():  # re-check alerts against the new limits
                p.alerts = {a: t for a, t in p.alerts.items() if a in self.limits and p.seconds[a] >= self.limits[a] * 60}

    def rename(self, ip, name):
        with self.lock:
            self.names[ip] = name
            if ip in self.phones:
                self.phones[ip].name = name

    # ---------------------------------------------------------------- output

    def state(self, timeline=60):
        with self.lock:
            now = self.clock
            phones = []
            for p in sorted(self.phones.values(), key=lambda p: p.ip):
                hist = list(p.history)
                recent = [h["app"] for h in hist[-SMOOTH:] if h["app"]]
                current = collections.Counter(recent).most_common(1)[0][0] if recent else None
                last = hist[-1] if hist else None
                # which method gave the shown label: that of the latest window with this label
                method = next((h["method"] for h in reversed(hist) if h["app"] == current), None) if current else None
                # inside "social", name the app when the model is sure of it
                likely = None
                if current == "social" and last and last["ml"] in MERGED and (last["conf"] or 0) >= v2.SURE:
                    likely = last["ml"]
                end = int(now)
                wave = [p.persec.get(s, (0, 0)) for s in range(end - WAVE_S + 1, end + 1)]
                phones.append({
                    "ip": p.ip,
                    "name": p.name,
                    "online": p.online(now),
                    "current": current,
                    "method": method,
                    "likely": likely,
                    "mode": p.mode,
                    "last": last,
                    "seconds": dict(p.seconds),
                    "alerts": [{"app": a, "at": t} for a, t in p.alerts.items()],
                    "timeline": hist[-timeline:],
                    "windows": len(hist),
                    # bytes per second, oldest first, ending at the stream clock
                    "wave": {"end": end, "down": [w[0] for w in wave], "up": [w[1] for w in wave]},
                })
            return {
                "clock": now,
                "window_s": self.window_s,
                "apps": CATEGORIES,
                "limits": self.limits,
                "model": None if self.model is None else {
                    "classes": self.model["classes"],
                    "trained_on": self.model.get("trained_on"),
                },
                "phones": phones,
            }
