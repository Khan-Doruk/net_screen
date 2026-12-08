#!/usr/bin/env python3
"""NetScreen v2: the pipeline plus the experiments, in one run.

1. Builds the 10-second windows (same features as netscreen.py), reusing the
   per-capture cache in <out>/cache, and writes the usual results.csv,
   cross_phone.csv, windows_with_predictions.csv and confusion matrices.
2. Runs the experiments, every number as mean +- sd over the seeds:
   a  seeds      5-fold session-grouped CV, repeated with each seed
   b  tuning     nested CV for the Random Forest (inner 3-fold grouped CV, small grid)
   c  models     XGBoost next to the Random Forest on the same folds (--model both)
   d  smoothing  majority vote over the last 3 / 6 windows of a session, and time to detect
   e  category   accuracy on video / messaging / gaming / idle next to app accuracy
   f  crossphone leave-one-phone-out
   g  auto       detect the condition from the last 60 s of traffic (switching only after
                 2 equal windows) and pick DNS, SNI or ML per window; ML only during the
                 first 60 s; DNS/SNI use only names from the last 60 s (captures are read
                 once more for this, cached in <out>/cache_auto)
3. Writes results_v2.csv (mean, sd), runs_v2.csv (every seed), tuning_params.csv,
   auto.csv and summary.md (one table per experiment).
4. Trains the final model on every non-excluded session (all conditions) and
   saves it as model.joblib in the format the app loads: {"model", "classes",
   "columns", "trained_on"}. model.json has the same without the model. Copy
   model.joblib to app/model/model.joblib for the app.

Finished experiment parts are kept in <out>/parts, so an interrupted run can be
started again and continues where it stopped.

Usage:
    python models/netscreen_v2.py --raw data/raw --out results/v2
    python models/netscreen_v2.py --raw data/raw --out results/v2 --quick
"""
import argparse
import hashlib
import itertools
import pickle
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import netscreen as ns  # noqa: E402  (also switches matplotlib to the file-only backend)

GRID = {"n_estimators": [200, 400], "max_depth": [None, 20], "min_samples_leaf": [1, 3], "max_features": ["sqrt", 0.3]}
DEFAULT_RF = {"n_estimators": 400, "max_depth": None, "min_samples_leaf": 1, "max_features": "sqrt"}
CATEGORY = {"youtube": "video", "tiktok": "video", "instagram": "video", "messaging": "messaging", "gaming": "gaming", "idle": "idle"}
SOCIAL = {"tiktok": "social", "instagram": "social"}  # social level: tiktok and instagram as one class, the rest as apps
CONDS = ["plain", "doh", "vpn"]
NAME = {"rf": "RF", "xgb": "XGBoost"}
START = time.time()


def log(msg):
    print(f"[{time.time() - START:6.0f}s] {msg}", flush=True)


# --------------------------------------------------------------------------- models and folds

def make_model(kind, seed, **params):
    if kind == "xgb":
        from xgboost import XGBClassifier  # same settings as netscreen.py --model xgb
        return XGBClassifier(n_estimators=400, max_depth=6, learning_rate=0.08, subsample=0.9, colsample_bytree=0.8,
                             eval_metric="mlogloss", random_state=seed, n_jobs=-1)
    from sklearn.ensemble import RandomForestClassifier
    return RandomForestClassifier(class_weight="balanced", n_jobs=-1, random_state=seed, **{**DEFAULT_RF, **params})


def folds(df, seed, k=5):
    from sklearn.model_selection import StratifiedGroupKFold
    return list(StratifiedGroupKFold(n_splits=k, shuffle=True, random_state=seed).split(df, df["label"], groups=df["session"]))


def fit_predict(model, train, test, cols):
    classes = np.array(sorted(train["label"].unique()))
    y = train["label"].map({c: i for i, c in enumerate(classes)})
    model.fit(train[cols].fillna(0).to_numpy(), y.to_numpy())
    return classes[np.asarray(model.predict(test[cols].fillna(0).to_numpy())).astype(int)]


def oof(df, cols, kind, seed, plain_only=False):
    """Out-of-fold predictions; sessions never appear in both training and test."""
    pred = np.empty(len(df), dtype=object)
    for tr, te in folds(df, seed):
        train = df.iloc[tr]
        if plain_only:
            train = train[train["condition"] == "plain"]
        pred[te] = fit_predict(make_model(kind, seed), train, df.iloc[te], cols)
    return pred


def scores(y, p):
    from sklearn.metrics import accuracy_score, f1_score
    y, p = np.asarray(y), np.asarray(p)
    return accuracy_score(y, p), f1_score(y, p, labels=sorted(set(y)), average="macro", zero_division=0)


def cond_mask(df, cond):
    return np.ones(len(df), bool) if cond == "all" else (df["condition"] == cond).to_numpy()


def per_condition(df, pred, rows, **key):
    for cond in CONDS + ["all"]:
        m = cond_mask(df, cond)
        if m.any():
            acc, f1 = scores(df["label"].to_numpy()[m], np.asarray(pred)[m])
            rows += [{**key, "condition": cond, "metric": "accuracy", "value": acc},
                     {**key, "condition": cond, "metric": "macro_f1", "value": f1}]


def smooth(df, pred, k):
    """Majority vote over the last k windows of the same session (ties: the most recent)."""
    out = np.empty(len(df), dtype=object)
    pos = {i: n for n, i in enumerate(df.index)}
    for _, g in df.sort_values(["session", "window_start"]).groupby("session", sort=False):
        idx = list(g.index)
        p = [pred[pos[i]] for i in idx]
        for j, i in enumerate(idx):
            last = p[max(0, j - k + 1): j + 1]
            c = Counter(last)
            best = max(c.values())
            out[pos[i]] = next(x for x in reversed(last) if c[x] == best)
    return out


def detection(df, pred):
    """Per session: seconds from the first window until the first right prediction (None if never)."""
    res = []
    pos = {i: n for n, i in enumerate(df.index)}
    for s, g in df.sort_values(["session", "window_start"]).groupby("session"):
        hit = [n for n, i in enumerate(g.index) if pred[pos[i]] == g["label"].iloc[0]]
        res.append({"session": s, "condition": g["condition"].iloc[0], "seconds": (hit[0] + 1) * ns.WINDOW_S if hit else None})
    return pd.DataFrame(res)


# --------------------------------------------------------------------------- experiments

def part_seeds(df, cols, seeds, kind, with_baselines):
    rows, preds = [], {}
    for seed in seeds:
        for plain in (False, True):
            name = f"{NAME[kind]}, trained on {'plain' if plain else 'all'}"
            preds[(name, seed)] = p = oof(df, cols, kind, seed, plain)
            per_condition(df, p, rows, experiment="seeds", method=name, seed=seed)
        if with_baselines:
            for name, col in (("DNS", "pred_dns"), ("SNI", "pred_sni")):
                per_condition(df, df[col].to_numpy(), rows, experiment="seeds", method=name, seed=seed)
        log(f"seeds ({NAME[kind]}): seed {seed} done")
    return pd.DataFrame(rows), preds


def part_tuning(df, cols, seed):
    rows, params = [], []
    pred = np.empty(len(df), dtype=object)
    combos = [dict(zip(GRID, v)) for v in itertools.product(*GRID.values())]
    for f, (tr, te) in enumerate(folds(df, seed)):
        train = df.iloc[tr].reset_index(drop=True)
        inner = folds(train, seed, k=3)
        best, best_acc = None, -1.0
        for c in combos:
            p = np.empty(len(train), dtype=object)
            for itr, ite in inner:
                p[ite] = fit_predict(make_model("rf", seed, **c), train.iloc[itr], train.iloc[ite], cols)
            acc = (p == train["label"].to_numpy()).mean()
            if acc > best_acc:
                best, best_acc = c, acc
        pred[te] = fit_predict(make_model("rf", seed, **best), train, df.iloc[te], cols)
        params.append({"seed": seed, "fold": f, **{k: str(v) for k, v in best.items()}, "inner_accuracy": round(best_acc, 4)})
        log(f"tuning: seed {seed} fold {f} picked {best} (inner accuracy {best_acc:.3f})")
    per_condition(df, pred, rows, experiment="tuning", method="RF, tuned (nested CV)", seed=seed)
    return pd.DataFrame(rows), pd.DataFrame(params)


def part_smoothing(df, preds, seeds, name):
    rows = []
    for seed in seeds:
        base = preds[(name, seed)]
        for k in (1, 3, 6):
            p = base if k == 1 else smooth(df, base, k)
            label = "no smoothing" if k == 1 else f"vote over last {k} windows ({k * 10} s)"
            per_condition(df, p, rows, experiment="smoothing", method=label, seed=seed)
            det = detection(df, p)
            for cond in CONDS + ["all"]:
                d = det if cond == "all" else det[det["condition"] == cond]
                found = d["seconds"].dropna()
                rows += [{"experiment": "smoothing", "method": label, "seed": seed, "condition": cond, "metric": "median_seconds_to_detect", "value": found.median()},
                         {"experiment": "smoothing", "method": label, "seed": seed, "condition": cond, "metric": "mean_seconds_to_detect", "value": found.mean()},
                         {"experiment": "smoothing", "method": label, "seed": seed, "condition": cond, "metric": "sessions_detected", "value": len(found) / len(d)}]
    return pd.DataFrame(rows)


def level_rows(df, name, p, seed, rows):
    """Accuracy of one prediction at app, category and social level, per condition (experiment e)."""
    cat = lambda a: np.array([CATEGORY.get(x, "unknown") for x in a], dtype=object)
    soc = lambda a: np.array([SOCIAL.get(x, x) for x in a], dtype=object)
    y, p = df["label"].to_numpy(), np.asarray(p, dtype=object)
    for level, yy, pp in (("app", y, p), ("category", cat(y), cat(p)), ("social", soc(y), soc(p))):
        for cond in CONDS + ["all"]:
            m = cond_mask(df, cond)
            rows.append({"experiment": "category", "method": f"{name} ({level})", "seed": seed, "condition": cond, "metric": "accuracy", "value": (yy[m] == pp[m]).mean()})


def part_category(df, preds, seeds, kind):
    rows = []
    for seed in seeds:
        methods = [(f"{NAME[kind]}, trained on {t}", preds[(f"{NAME[kind]}, trained on {t}", seed)]) for t in ("all", "plain")]
        methods += [("DNS", df["pred_dns"].to_numpy()), ("SNI", df["pred_sni"].to_numpy())]
        for name, p in methods:
            level_rows(df, name, p, seed, rows)
    return pd.DataFrame(rows)


def part_crossphone(df, cols, seeds, kind):
    rows = []
    for seed in seeds:
        for dev in sorted(df["device"].unique()):
            for setting, only in (("plain -> plain", "plain"), ("all -> all", None)):
                tr, te = df[df["device"] != dev], df[df["device"] == dev]
                if only:
                    tr, te = tr[tr["condition"] == only], te[te["condition"] == only]
                if te.empty:
                    continue
                p = fit_predict(make_model(kind, seed), tr, te, cols)
                for cond in (["plain"] if only else CONDS + ["all"]):
                    m = cond_mask(te, cond)
                    if m.any():
                        acc, f1 = scores(te["label"].to_numpy()[m], p[m])
                        key = {"experiment": "crossphone", "method": f"{NAME[kind]}, {setting}", "device": dev, "seed": seed, "condition": cond}
                        rows += [{**key, "metric": "accuracy", "value": acc}, {**key, "metric": "macro_f1", "value": f1}]
        log(f"crossphone: seed {seed} done")
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- g. auto: pick the method per window

SPAN_S = 60.0  # the condition and the DNS/SNI names come from the last 60 s, ending at the end of the window
CONFIRM = 2  # switch the detected condition only after it is the same for this many windows in a row
LOCAL_NAMES = ("in-addr.arpa", "mshome.net", ".local")
NAMED_APPS = list(ns.APP_DOMAINS)  # apps a name can point to (not idle)
SURE = 0.8  # rule B: trust ML at or above this confidence (the recommended rule for app labels)
ONE_HOST = 0.9  # vpn if this share of the bytes in the last 60 s goes to one host without an app name
LITTLE_BYTES = 6 * ns.IDLE_BYTES  # "little traffic" in 60 s: the 10-s idle threshold of netscreen.py, times 6
# Lookups a phone makes outside a VPN or encrypted DNS (connectivity checks, resolver and VPN/relay
# clients): they do not count as plain DNS. Matched as the name itself or any name under it.
CONNECTIVITY_NAMES = ("www.google.com", "gstatic.com", "clients3.google.com", "connectivitycheck.android.com",
                      "captive.apple.com", "captive.g.aaplimg.com", "ipv4only.arpa", "cloudflareclient.com",
                      "cloudflareportal.com", "dns.google", "one.one.one.one", "cloudflare-dns.com",
                      "mask.icloud.com", "mask-api.icloud.com", "mask-h2.icloud.com", "surfshark.com")


def is_connectivity(name):
    n = str(name).lower().rstrip(".")
    return any(n == c or n.endswith("." + c) for c in CONNECTIVITY_NAMES)


def timed_names(path, phone):
    """Plain DNS answers and TLS/QUIC server names, with the time each was seen (s from the first packet)."""
    import socket
    import dpkt
    dns, t0 = [], None
    with open(path, "rb") as fh:
        reader = dpkt.pcapng.Reader(fh) if str(path).endswith("ng") else dpkt.pcap.Reader(fh)
        link = reader.datalink()
        for ts, buf in reader:
            try:
                ip = dpkt.ethernet.Ethernet(buf).data if link == 1 else dpkt.ip.IP(buf)
            except Exception:
                continue
            if not isinstance(ip, dpkt.ip.IP):
                continue
            t0 = ts if t0 is None else t0  # same origin as netscreen.read_packets
            l4 = ip.data
            if ip.p != 17 or getattr(l4, "sport", 0) != 53:
                continue
            try:
                msg = dpkt.dns.DNS(l4.data)
                q = msg.qd[0].name if msg.qd else ""
                if not msg.an or not q or q.lower().endswith(LOCAL_NAMES):
                    continue
                ips = [socket.inet_ntoa(a.rdata) for a in msg.an if a.type == dpkt.dns.DNS_A]
            except Exception:
                continue
            dns += [(ts - t0, r, q) for r in ips or [""]]
    sni = []
    try:
        from nfstream import NFStreamer
        flows = NFStreamer(source=str(path), statistical_analysis=False, n_dissections=20).to_pandas()
    except ImportError:
        flows = None
    if flows is not None and not flows.empty and t0 is not None:
        for r in flows[["src_ip", "dst_ip", "requested_server_name", "bidirectional_first_seen_ms"]].itertuples(index=False):
            name = r.requested_server_name
            if isinstance(name, str) and name and r.dst_ip != "192.168.137.1":
                sni.append((r.bidirectional_first_seen_ms / 1000 - t0, r.dst_ip if r.src_ip == phone else r.src_ip, name))
    cols = ["t", "remote", "name"]
    return pd.DataFrame(dns, columns=cols).sort_values("t"), pd.DataFrame(sni, columns=cols).sort_values("t")


def capture_events(path):
    """What the Auto experiment needs from one capture: timed DNS answers and SNI names, and per
    10-s bin (aligned with the windows) the bytes per remote host and the DoT / UDP 2408 packets."""
    read = ns.read_packets(path)
    if read is None:
        return None
    pk, phone, _ = read
    dns, sni = timed_names(path, phone)
    pk = pk.assign(bin=(pk["t"] // ns.WINDOW_S).astype(int), dot=pk["rport"] == 853,
                   udp2408=(pk["proto"] == 17) & (pk["rport"] == 2408))
    bins = pk.groupby(["bin", "remote"]).agg(len=("len", "sum"), dot=("dot", "sum"), udp2408=("udp2408", "sum")).reset_index()
    return {"dns": dns, "sni": sni, "bins": bins}


def window_signals(ev, starts):
    """Per window: what a live detector sees in the last SPAN_S seconds (ending at the end of the window)."""
    bins, dns, sni = ev["bins"], ev["dns"], ev["sni"]
    rows = []
    for s in starts:
        end = s + ns.WINDOW_S
        lo = max(0.0, end - SPAN_S)
        span = bins[(bins["bin"] >= round(lo / ns.WINDOW_S)) & (bins["bin"] <= round(s / ns.WINDOW_S))]
        w = span[span["bin"] == round(s / ns.WINDOW_S)]
        d = dns[(dns["t"] >= lo) & (dns["t"] < end)]
        n = sni[(sni["t"] >= lo) & (sni["t"] < end)]
        host = span.groupby("remote")["len"].sum()
        top = host.idxmax() if host.sum() else None
        # names of the busiest host among every DNS/SNI name seen so far in the session
        known = [n for e in (dns, sni) for n in e.loc[(e["t"] < end) & (e["remote"] == top), "name"]] if top else []
        top_app = next((a for a in map(ns.app_for_name, known) if a), "")
        rows.append({
            "window_start": s,
            "full_span": end >= SPAN_S,  # at least 60 s of the phone's traffic seen
            "dns_answers": len(d),
            "dns_answers_real": int((~d["name"].map(is_connectivity)).sum()) if len(d) else 0,
            "sni_names": len(n),
            "dot_pkts": int(span["dot"].sum()),
            "udp2408_pkts": int(span["udp2408"].sum()),
            "span_bytes": int(host.sum()),
            "top_host_share": float(host.max() / host.sum()) if host.sum() else 0.0,
            "top_host_app": top_app,  # app name of the busiest host, from DNS/SNI names seen so far
            "pred_dns_60s": ns.label_by_names(w, dict(zip(d["remote"], d["name"]))),
            "pred_sni_60s": ns.label_by_names(w, dict(zip(n["remote"], n["name"]))),
        })
    return pd.DataFrame(rows)


def detect_condition(sig, version=3):
    """The condition of one window, from traffic only (never the file name).

    1. first version: plain if any port-53 answer, else doh/dot if SNI names or port 853, else vpn.
    2. connectivity checks ignored: plain if port-53 answers other than CONNECTIVITY_NAMES; else vpn if
       >= 90% of the bytes go to one host that has no app name; else doh/dot if SNI or port 853; else vpn.
    3. final: as 2, but a window with no signal (no such DNS answers, no SNI names, no port 853 and little
       traffic) gives 'hold', which keeps the mode shown before.
    """
    tls = (sig["sni_names"] > 0) | (sig["dot_pkts"] > 0)
    if version == 1:
        return np.where(sig["dns_answers"] > 0, "plain", np.where(tls, "doh", "vpn"))
    dns = sig["dns_answers_real"] > 0
    one_host = (sig["top_host_share"] >= ONE_HOST) & (sig["top_host_app"].fillna("") == "")
    quiet = ~dns & ~tls & (sig["span_bytes"] < LITTLE_BYTES)
    if version == 2:
        quiet = quiet & False
    return np.select([dns, quiet, one_host, tls], ["plain", "hold", "vpn", "doh"], "vpn")


def stable_condition(raw, full):
    """Re-checked every window; the shown condition switches only after CONFIRM equal detections in a row.
    'hold' windows (no signal) change nothing. 'detecting' before the first decision (and during the first 60 s)."""
    state, cand, run, out = "detecting", None, 0, []
    for r, ok in zip(raw, full):
        if ok and r != "hold":
            run = run + 1 if r == cand else 1
            cand = r
            if run >= CONFIRM:
                state = r
        out.append(state)
    return out


def build_auto_signals(raw, cache_dir, df):
    """Signals for every window of df (captures read once, events cached per capture in cache_dir)."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    tables = []
    sessions = list(dict.fromkeys(df["session"]))
    for i, s in enumerate(sessions, 1):
        f = cache_dir / (s + ".pkl")
        if f.exists():
            ev = pickle.loads(f.read_bytes())
        else:
            t0 = time.time()
            ev = capture_events(Path(raw) / s)
            f.write_bytes(pickle.dumps(ev))
            log(f"auto events [{i}/{len(sessions)}] {s} ({time.time() - t0:.0f} s)")
        g = df[df["session"] == s].sort_values("window_start")
        t = window_signals(ev, g["window_start"].tolist())
        t["detected_raw"] = detect_condition(t)
        t["detected"] = stable_condition(t["detected_raw"], t["full_span"])
        for v in (1, 2):  # earlier versions, for comparison
            t[f"detected_raw_v{v}"] = detect_condition(t, v)
            t[f"detected_v{v}"] = stable_condition(t[f"detected_raw_v{v}"], t["full_span"])
        t.index = g.index
        tables.append(t)
    sig = pd.concat(tables).loc[df.index]
    assert (sig["window_start"].to_numpy() == df["window_start"].to_numpy()).all()
    return sig


def part_auto_ml(df, cols, seeds, kind):
    """Out-of-fold ML (trained on all) with its confidence, on the same folds as experiment a."""
    out = {}
    for seed in seeds:
        pred, conf = np.empty(len(df), dtype=object), np.zeros(len(df))
        for tr, te in folds(df, seed):
            train = df.iloc[tr]
            classes = np.array(sorted(train["label"].unique()))
            model = make_model(kind, seed)
            model.fit(train[cols].fillna(0).to_numpy(), train["label"].map({c: i for i, c in enumerate(classes)}).to_numpy())
            proba = model.predict_proba(df.iloc[te][cols].fillna(0).to_numpy())
            pred[te], conf[te] = classes[proba.argmax(1)], proba.max(1)
        out[seed] = (pred, conf)
        log(f"auto: ML confidence for seed {seed} done")
    return out


def condition_detection_time(df, sig, col="detected"):
    """Per session: seconds from the start of the recording until the stable condition is first right."""
    res = []
    for s, g in df.sort_values(["session", "window_start"]).groupby("session"):
        hit = g.index[sig.loc[g.index, col].to_numpy() == g["condition"].iloc[0]]
        res.append({"condition": g["condition"].iloc[0], "seconds": g.loc[hit[0], "window_start"] + ns.WINDOW_S if len(hit) else None})
    return pd.DataFrame(res)


def part_auto(df, sig, ml, seeds, kind):
    rows = []
    once = dict(experiment="auto", seed=seeds[0])  # rows that do not depend on the seed
    dns, sni = sig["pred_dns_60s"].to_numpy(), sig["pred_sni_60s"].to_numpy()
    raw, det, full = sig["detected_raw"].to_numpy(), sig["detected"].to_numpy(), sig["full_span"].to_numpy()
    has_dns, has_sni = np.isin(dns, NAMED_APPS), np.isin(sni, NAMED_APPS)
    true = df["condition"].to_numpy()
    for name, p in (("DNS, whole-session names", df["pred_dns"]), ("SNI, whole-session names", df["pred_sni"]),
                    ("DNS, names from the last 60 s", dns), ("SNI, names from the last 60 s", sni)):
        per_condition(df, p, rows, method=name, **once)
    mean = lambda x: x.mean() if len(x) else np.nan
    label = df["label"].to_numpy()
    one_host = (sig["top_host_share"] >= ONE_HOST).to_numpy()
    unnamed = (sig["top_host_app"].fillna("") == "").to_numpy()
    for cond in CONDS + ["all"]:
        m = cond_mask(df, cond)
        mf = m & full
        add = lambda method, metric, value: rows.append({**once, "method": method, "condition": cond, "metric": metric, "value": value})
        for version, sfx in (("1 first version", "_v1"), ("2 connectivity checks ignored, one-host vpn", "_v2")):
            add(f"condition detector {version}: each window on its own", "accuracy", mean(sig["detected_raw" + sfx].to_numpy()[mf] == true[mf]))
            add(f"condition detector {version}: switches after {CONFIRM} equal windows", "accuracy", mean(sig["detected" + sfx].to_numpy()[mf] == true[mf]))
        add(f"condition detector 3 final (2 + keeps the last mode when there is no signal): switches after {CONFIRM} equal windows", "accuracy", mean(det[mf] == true[mf]))
        for d in CONDS + ["detecting"]:
            add(f"shown as {d}", "share", mean(det[mf] == d))
        add("window with no signal (final detector keeps the last mode)", "share", mean(raw[mf] == "hold"))
        add("within the first 60 s (ML only)", "share", mean(~full[m]))
        for name, hit in (("plain DNS answers (port 53)", sig["dns_answers"] > 0),
                          ("plain DNS answers, connectivity checks ignored", sig["dns_answers_real"] > 0),
                          ("SNI names", sig["sni_names"] > 0), ("DoT (port 853)", sig["dot_pkts"] > 0),
                          ("UDP 2408 (WARP)", sig["udp2408_pkts"] > 0)):
            add(f"signal: {name}", "share", mean(hit.to_numpy()[mf]))
        for app in ("youtube", "tiktok", "all apps"):
            ma = mf & ((label == app) if app != "all apps" else True)
            add(f"one host has >= 90% of bytes: {app}", "share", mean(one_host[ma]))
            add(f"one-host vpn rule fires (that host has no app name): {app}", "share", mean((one_host & unnamed)[ma]))
    for version, col in ((", final", "detected"), (", version 2", "detected_v2"), (", first version", "detected_v1")):
        det_t = condition_detection_time(df, sig, col)
        for cond in CONDS + ["all"]:
            d = det_t if cond == "all" else det_t[det_t["condition"] == cond]
            found = d["seconds"].dropna()
            for method, metric, value in ((f"time to detect the condition{version}: median", "seconds", found.median()),
                                          (f"time to detect the condition{version}: mean", "seconds", found.mean()),
                                          (f"time to detect the condition{version}: max", "seconds", found.max()),
                                          (f"sessions where the condition is detected{version}", "share", len(found) / len(d))):
                rows.append({**once, "method": method, "condition": cond, "metric": metric, "value": value})
    for seed in seeds:
        p_ml, conf = ml[seed]
        a = np.where(has_dns, "DNS", np.where(has_sni, "SNI", "ML"))
        src = {"A": np.where(full, a, "ML"),
               "B": np.where(full & (conf < SURE), a, "ML"),
               "C": np.where((det == "plain") & has_dns, "DNS", np.where((det == "doh") & has_sni, "SNI", "ML"))}
        pick = lambda s: np.where(s == "DNS", dns, np.where(s == "SNI", sni, p_ml))
        methods = [(f"{NAME[kind]}, trained on all", p_ml, None),
                   ("Auto A: DNS, else SNI, else ML", pick(src["A"]), src["A"]),
                   (f"Auto B: ML if confidence >= {SURE}, else A", pick(src["B"]), src["B"]),
                   ("Auto C: by detected condition (plain DNS, doh SNI, vpn ML)", pick(src["C"]), src["C"])]
        level_rows(df, "Auto B", methods[2][1], seed, rows)  # rule B in experiment e, next to RF
        for name, p, s in methods:
            per_condition(df, p, rows, experiment="auto", method=name, seed=seed)
            if s is None:
                continue
            for cond in CONDS + ["all"]:
                m = cond_mask(df, cond)
                for k in ("DNS", "SNI", "ML"):
                    rows.append({"experiment": "auto", "method": f"{name.split(':')[0]} decided by {k}", "seed": seed, "condition": cond, "metric": "share", "value": (s[m] == k).mean()})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- report

def fmt(m, s):
    if pd.isna(m):
        return "-"
    if pd.isna(s):  # a single seed: no spread to show
        return f"{m:.3f}" if m <= 1.5 else f"{m:.0f}"
    return f"{m:.3f} ± {s:.3f}" if m <= 1.5 else f"{m:.0f} ± {s:.0f}"


def table(sub, index, metric="accuracy"):
    sub = sub[sub["metric"] == metric]
    if sub.empty:
        return "(no data)\n"
    t = sub.pivot_table(index=index, columns="condition", values=["mean", "sd"], aggfunc="first", dropna=False)
    cols = [c for c in CONDS + ["all"] if ("mean", c) in t.columns]
    order = list(dict.fromkeys(sub[index]))
    lines = ["| " + " | ".join([index] + cols) + " |", "|" + "---|" * (len(cols) + 1)]
    for i in order:
        lines.append("| " + " | ".join([str(i)] + [fmt(t.loc[i, ("mean", c)], t.loc[i, ("sd", c)]) for c in cols]) + " |")
    return "\n".join(lines) + "\n"


def write_report(out, df, agg, params, args, timings):
    E = lambda e: agg[(agg["experiment"] == e) & (agg["device"] == "")]
    n_seeds = len(args.seed_list)
    md = ["# NetScreen v2 results", "",
          f"{df['session'].nunique()} sessions, {len(df)} windows of 10 s, {df['device'].nunique()} phones, after leaving out the captures in the exclude list.",
          f"Every number is mean ± sd over {n_seeds} seed(s) (a seed sets both the fold split and the model). Accuracy unless noted; \"all\" pools the three conditions.", ""]
    md += ["## a. Seeds: 5-fold session-grouped CV", "", table(E("seeds"), "method"), "Macro F1:", "", table(E("seeds"), "method", "macro_f1")]
    if params is not None and len(params):
        md += ["## b. Tuning: nested CV for the Random Forest", "",
               "Inner 3-fold grouped CV picks n_estimators 200/400, max_depth None/20, min_samples_leaf 1/3 and max_features sqrt/0.3 by accuracy; trained on all conditions.", "",
               table(E("tuning"), "method"), f"Chosen parameters (count over {len(params)} outer folds):", ""]
        md += [f"- {k}: " + ", ".join(f"{v} ×{n}" for v, n in params[k].value_counts().items()) for k in GRID] + [""]
    else:
        md += ["## b. Tuning", "", "Skipped (--quick, or no Random Forest in --model).", ""]
    if E("models").empty:
        md += ["## c. XGBoost vs Random Forest", "", "Skipped (use --model both).", ""]
    else:
        md += ["## c. XGBoost vs Random Forest (same folds and seeds)", "", table(E("models"), "method")]
    sm = E("smoothing")
    md += ["## d. Smoothing: majority vote over the last windows of a session", "", "Accuracy:", "", table(sm, "method"),
           "Seconds from the first window (30 s into the recording) until the right app is first shown, median and mean over sessions:", "",
           table(sm, "method", "median_seconds_to_detect"), table(sm, "method", "mean_seconds_to_detect"),
           "Share of sessions where the right app is shown at least once:", "", table(sm, "method", "sessions_detected")]
    md += ["## e. App, category and social accuracy", "",
           "Category: video = youtube + tiktok + instagram, plus messaging, gaming, idle. "
           "Social: tiktok + instagram as one class (social); youtube, messaging, gaming and idle stay apps. "
           f"Auto B is rule B of section g (ML if its confidence is at least {SURE}, else DNS, else SNI, else ML).", "",
           table(pd.concat([E("category")[lambda c: c["method"].str.contains("trained on all") | c["method"].str.startswith("Auto B")],
                            E("category")[lambda c: ~(c["method"].str.contains("trained on all") | c["method"].str.startswith("Auto B"))]]), "method")]
    cp = agg[agg["experiment"] == "crossphone"]
    for method in dict.fromkeys(cp["method"]):
        md += [f"## f. Cross-phone ({method}): train on the other phones, test on one", "", table(cp[cp["method"] == method], "device")]
    md += ["\"mean over phones\" is the mean ± sd across phones of each phone's seed mean.", ""]
    au = E("auto")
    if not au.empty:
        starts = lambda s: au[au["method"].str.startswith(s)]
        md += ["## g. Auto: pick the method per window", "",
               "Rules for the app label (DNS and SNI here use only names seen in the last 60 s, as a live system would; "
               "\"whole-session names\" is the baseline of section a, which collects each session's names over the whole recording):", "",
               "- A: the DNS app if a recent name points to one, else the SNI app, else ML.",
               f"- B: ML if its confidence is at least {SURE}, else A. **Recommended for app labels.**",
               "- C: by the detected condition: plain uses DNS, doh uses SNI (each falls back to ML when no app name is seen), vpn and no condition yet use ML.", "",
               f"During the first {SPAN_S:.0f} s of a recording there is not enough traffic to tell the condition, so every rule uses ML only.", "",
               "Accuracy:", "", table(au[~au["method"].str.startswith("condition detector")], "method"),
               "Macro F1:", "", table(au, "method", "macro_f1"),
               "### Condition detector (only for showing the mode)", "",
               f"Detected from the traffic only (never the file name), over the last {SPAN_S:.0f} s up to the end of each window, "
               f"re-checked every window; the shown condition only switches after the same result in {CONFIRM} windows in a row.", "",
               "1. First version: plain if any plain DNS answer on port 53, else doh/dot if SNI names or port 853 traffic, else vpn.",
               "2. Plain only if a port-53 answer other than a connectivity check ("
               + ", ".join(CONNECTIVITY_NAMES) + f", and names under them); else vpn if at least {ONE_HOST:.0%} of the bytes go to one host "
               "that has no app name in the DNS/SNI names seen so far; else doh/dot if SNI names or port 853 traffic; else vpn.",
               f"3. Final (frozen): as 2, but a window with no signal (none of those DNS answers, no SNI names, no port 853, and under "
               f"{LITTLE_BYTES // 1000} KB in the last 60 s) keeps the mode shown before. \"detecting\" is shown only before the first decision.", "",
               "**The detector rules were designed on this same data, so its accuracy is optimistic.**", "",
               f"Accuracy over the windows after the first {SPAN_S:.0f} s, per true condition (column):", "",
               table(starts("condition detector"), "method"),
               "Confusion of the final detector: share of each true condition's windows (column) shown as each mode, "
               "and the share of windows with no signal:", "",
               table(starts(("shown as", "window with no signal")), "method", "share"),
               "Seconds from the start of the recording until the shown condition is first right, over sessions, "
               "and the share of sessions where it is right at least once:", "",
               table(starts("time to detect"), "method", "seconds"), table(starts("sessions where"), "method", "share"),
               "One-host rule: how often one host gets at least 90% of the bytes, and how often the rule fires (that host also has no app name). "
               "The plain and doh columns of youtube and tiktok are its false positives (counted on their own; in the detector the plain check runs first):", "",
               table(au[au["method"].str.startswith(("one host", "one-host"))], "method", "share"),
               "Share of windows with each signal (last 60 s, after the first 60 s), and of windows within the first 60 s:", "",
               table(au[au["method"].str.startswith("signal:") | (au["method"] == "within the first 60 s (ML only)")], "method", "share"),
               "Share of windows each rule decided with DNS, SNI or ML:", "", table(au[au["method"].str.contains(" decided by ")], "method", "share")]
    md += ["Run time: " + ", ".join(f"{k} {v:.0f} s" for k, v in timings.items()) + "."]
    (out / "summary.md").write_text("\n".join(md), encoding="utf-8")


# --------------------------------------------------------------------------- final model

def save_final_model(df, cols, out, kind):
    """Train on every window (all conditions) and save it in the format the app loads.

    model.joblib is {"model", "classes", "columns", "trained_on"} (see app/README.md,
    "The model file"): classes[i] is the app for column i of model.predict_proba, and
    columns are the feature names in training order. model.json has the same
    information without the model, plus the parameters and versions.
    """
    import json
    from datetime import datetime, timezone
    import joblib
    import sklearn
    classes = sorted(df["label"].unique())
    model = make_model(kind, 0)
    model.fit(df[cols].fillna(0), df["label"].map({c: i for i, c in enumerate(classes)}).to_numpy())
    created = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    trained_on = (f"{NAME[kind]} on {df['session'].nunique()} sessions, {len(df)} windows, "
                  f"{df['device'].nunique()} phones, {'/'.join(c for c in CONDS if c in set(df['condition']))} ({created})")
    joblib.dump({"model": model, "classes": classes, "columns": list(cols), "trained_on": trained_on}, out / "model.joblib", compress=3)
    info = {
        "classes": classes,
        "columns": list(cols),
        "trained_on": trained_on,
        "window_s": ns.WINDOW_S,
        "model_kind": kind,
        "params": {k: (v if isinstance(v, (int, float, str, bool, type(None))) else str(v)) for k, v in model.get_params().items()},
        "sessions": int(df["session"].nunique()), "windows": int(len(df)),
        "devices": sorted(df["device"].unique()), "conditions": sorted(df["condition"].unique()),
        "versions": {"sklearn": sklearn.__version__, "python": sys.version.split()[0]},
    }
    (out / "model.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    log(f"final model saved to {out / 'model.joblib'} ({trained_on})")


# --------------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", required=True, type=Path, help="folder with the .pcapng captures")
    ap.add_argument("--out", default=Path("results/v2"), type=Path, help="where tables, pictures and the cache go")
    ap.add_argument("--exclude", default=ns.REPO_ROOT / "data" / "exclude.txt", type=Path, help="captures to leave out, one file name per line")
    ap.add_argument("--seeds", type=int, default=5, help="how many seeds to repeat the CV with (default 5)")
    ap.add_argument("--model", choices=["rf", "xgb", "both"], default="both", help="main model; both = RF plus XGBoost for comparison")
    ap.add_argument("--quick", action="store_true", help="fast check: 1 seed and no nested CV")
    args = ap.parse_args()
    args.seed_list = [0] if args.quick else list(range(args.seeds))
    kinds = ["rf", "xgb"] if args.model == "both" else [args.model]
    main_kind = kinds[0]

    exclude = set()
    if args.exclude.exists():
        exclude = {l.split("#")[0].strip() for l in args.exclude.read_text().splitlines()} - {""}
    args.out.mkdir(parents=True, exist_ok=True)
    timings = {}

    # 1. windows and the usual results (cached per capture in <out>/cache)
    t = time.time()
    log(f"reading captures from {args.raw} (cache: {args.out / 'cache'})")
    df = ns.build_windows(args.raw, args.out / "cache", exclude)
    df.to_csv(args.out / "windows.csv", index=False)
    res, table1, cross = ns.evaluate(df, args.out, main_kind)
    timings["windows and results.csv"] = time.time() - t
    print(f"\nAccuracy per method and condition ({len(df)} windows, {df['session'].nunique()} sessions):\n\n{table1.to_string()}\n", flush=True)
    df = df.reset_index(drop=True)
    cols = ns.feature_columns(df)

    # 2. experiments; finished parts are reused when the data and settings are the same
    digest = hashlib.sha1(("|".join(sorted(df["session"].unique())) + f"|{len(df)}|{','.join(cols)}").encode()).hexdigest()[:10]
    parts = args.out / "parts"
    parts.mkdir(exist_ok=True)

    def cached(name, fn):
        f = parts / f"{name}_{digest}.pkl"
        if f.exists():
            log(f"{name}: reused from {f.name}")
            return pickle.loads(f.read_bytes())
        t0 = time.time()
        r = fn()
        f.write_bytes(pickle.dumps(r))
        timings[name.split("_")[0]] = timings.get(name.split("_")[0], 0) + time.time() - t0
        return r

    runs, preds = [], {}
    for kind in kinds:
        rows, p = cached(f"seeds_{kind}_{len(args.seed_list)}", lambda: part_seeds(df, cols, args.seed_list, kind, kind == main_kind))
        preds.update(p)
        if kind == main_kind:
            runs.append(rows)
        if len(kinds) > 1:
            runs.append(rows[rows["method"].str.startswith(NAME[kind])].assign(experiment="models"))
    params = None
    if "rf" in kinds and not args.quick:
        tuned = [cached(f"tuning_seed{s}", lambda s=s: part_tuning(df, cols, s)) for s in args.seed_list]
        params = pd.concat([p for _, p in tuned], ignore_index=True)
        runs += [r for r, _ in tuned]
        runs.append(runs[0][runs[0]["method"] == "RF, trained on all"].assign(experiment="tuning", method="RF, default parameters"))
    runs.append(part_smoothing(df, preds, args.seed_list, f"{NAME[main_kind]}, trained on all"))
    runs.append(part_category(df, preds, args.seed_list, main_kind))
    runs.append(cached(f"crossphone_{main_kind}_{len(args.seed_list)}", lambda: part_crossphone(df, cols, args.seed_list, main_kind)))

    # g. auto: what a live detector sees per window (captures read once more, cached in <out>/cache_auto)
    t = time.time()
    sig = build_auto_signals(args.raw, args.out / "cache_auto", df)
    timings["auto signals"] = time.time() - t
    ml = cached(f"automl_{main_kind}_{len(args.seed_list)}", lambda: part_auto_ml(df, cols, args.seed_list, main_kind))
    same = all((ml[s][0] == preds[(f"{NAME[main_kind]}, trained on all", s)]).all() for s in args.seed_list)
    log(f"auto: ML predictions {'match' if same else 'DO NOT match'} experiment a")
    runs.append(part_auto(df, sig, ml, args.seed_list, main_kind))

    runs = pd.concat(runs, ignore_index=True)
    runs["device"] = runs["device"].fillna("") if "device" in runs else ""
    runs.to_csv(args.out / "runs_v2.csv", index=False)
    keys = ["experiment", "method", "device", "condition", "metric"]
    agg = runs.groupby(keys, sort=False)["value"].agg(mean="mean", sd="std", n_seeds="count").reset_index()
    per_dev = agg[agg["experiment"] == "crossphone"]
    across = per_dev.groupby(["experiment", "method", "condition", "metric"], sort=False)["mean"].agg(mean="mean", sd="std", n_seeds="count").reset_index()
    agg = pd.concat([agg, across.assign(device="mean over phones")], ignore_index=True)
    agg.to_csv(args.out / "results_v2.csv", index=False)
    agg[agg["experiment"] == "auto"].drop(columns=["experiment", "device"]).to_csv(args.out / "auto.csv", index=False)
    if params is not None:
        params.to_csv(args.out / "tuning_params.csv", index=False)
    write_report(args.out, df, agg, params, args, timings)
    save_final_model(df, cols, args.out, main_kind)
    log(f"done: results_v2.csv, runs_v2.csv, summary.md and confusion matrices in {args.out}")


if __name__ == "__main__":
    main()
