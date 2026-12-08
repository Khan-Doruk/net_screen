"""Per-phone 10-second windows, labeled with the trained model.

Every phone on the hotspot gets its own stream of windows. A window's
features come from models/netscreen.py (window_features), so the app
computes exactly what the model was trained on. Only labels and byte
counts are kept; packet contents are never looked at.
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
from netscreen import APPS, WINDOW_S, window_features  # noqa: E402  (same features as training)

OFFLINE_AFTER_S = 300   # a phone with no packets for this long is shown as offline and its clock stops
HISTORY = 360           # windows kept per phone for the timeline (one hour)
SMOOTH = 3              # the headline label is the most common of the last few windows
WAVE_S = 120            # seconds of per-second traffic sent to the page (the "shape" chart)
MULTICAST = ("224.", "239.", "255.")
PACKET_COLUMNS = ["t", "len", "down", "proto", "remote", "rport", "lport"]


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


class Phone:
    def __init__(self, ip, name):
        self.ip = ip
        self.name = name
        self.rows = []
        self.win_start = None
        self.last_seen = 0.0
        self.history = collections.deque(maxlen=HISTORY)
        self.seconds = collections.Counter()
        self.alerts = {}
        self.persec = {}   # whole second -> [bytes down, bytes up], for the live traffic shape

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
        with self.lock:
            self.clock = max(self.clock, ts)
            if self._is_phone(src) and not dst.startswith(MULTICAST):
                self._add(src, (ts, frame_len, False, ip.p, dst, dport, sport))
            if self._is_phone(dst) and not src.startswith(MULTICAST):
                self._add(dst, (ts, frame_len, True, ip.p, src, sport, dport))

    def _add(self, phone_ip, row):
        p = self.phones.get(phone_ip)
        if p is None:
            p = self.phones[phone_ip] = Phone(phone_ip, self.names.get(phone_ip, phone_ip))
        ts = row[0]
        if p.win_start is None or ts - p.last_seen >= OFFLINE_AFTER_S:
            p.win_start = ts  # first packet, or back after being offline: start a fresh window grid
            p.rows = []
        p.last_seen = ts
        p.rows.append(row)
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

    def _close_window(self, p, start, rows):
        w = pd.DataFrame(rows, columns=PACKET_COLUMNS)
        kb_down = float(w.loc[w["down"], "len"].sum()) / 1000 if len(w) else 0.0
        kb_up = float(w.loc[~w["down"], "len"].sum()) / 1000 if len(w) else 0.0
        app, conf, probs = self._predict(w)
        p.history.append({"t": start, "app": app, "conf": conf, "kb_down": round(kb_down, 1), "kb_up": round(kb_up, 1), "probs": probs})
        if app and app != "idle":
            p.seconds[app] += self.window_s
            limit = self.limits.get(app)
            if limit and p.seconds[app] >= limit * 60 and app not in p.alerts:
                p.alerts[app] = start + self.window_s

    def _predict(self, w):
        if self.model is None:
            return None, None, {}
        cols = self.model["columns"]
        if len(w):
            f = window_features(w, self.window_s)
            x = pd.DataFrame([f]).reindex(columns=cols)
        else:
            x = pd.DataFrame([np.zeros(len(cols))], columns=cols)  # an empty window, as in training
        proba = self.model["model"].predict_proba(x.fillna(0))[0]
        classes = self.model["classes"]
        best = int(np.argmax(proba))
        probs = {classes[i]: round(float(v), 3) for i, v in enumerate(proba) if v >= 0.01}
        return classes[best], round(float(proba[best]), 3), probs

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
            self.limits = {a: float(m) for a, m in limits.items() if m not in (None, "", 0, "0")}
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
                end = int(now)
                wave = [p.persec.get(s, (0, 0)) for s in range(end - WAVE_S + 1, end + 1)]
                phones.append({
                    "ip": p.ip,
                    "name": p.name,
                    "online": p.online(now),
                    "current": current,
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
                "apps": APPS,
                "limits": self.limits,
                "model": None if self.model is None else {
                    "classes": self.model["classes"],
                    "trained_on": self.model.get("trained_on"),
                },
                "phones": phones,
            }
