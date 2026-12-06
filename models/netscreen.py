#!/usr/bin/env python3
"""NetScreen: from labeled captures to the results table.

For every capture in a folder this script
  1. reads the packets of the phone (its address is found automatically),
  2. cuts the session into 10-second windows and computes size and timing
     features for each window,
  3. labels each window with three methods:
       DNS  - names from plain DNS answers, matched to apps by domain
       SNI  - server names from TLS / QUIC handshakes (via NFStream / nDPI)
       ML   - a Random Forest on the size and timing features only,
and reports accuracy and macro F1 per method and per condition
(plain, doh, vpn), with confusion matrices and feature importances.

The label, condition and phone come from the file name:
    <label>__<condition>__<device>__<YYYYmmdd-HHMMSS>.pcapng

Usage (Colab or laptop):
    python models/netscreen.py --raw "/content/drive/MyDrive/NetScreen data/raw" --out results
"""

import argparse
import collections
import json
import re
import socket
import sys
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")  # write pictures to files only; the default Tk backend crashes on Windows when worker threads free its objects

try:
    import dpkt
except ImportError:  # pragma: no cover
    sys.exit("pip install dpkt")

REPO_ROOT = Path(__file__).resolve().parent.parent
APPS = ["youtube", "tiktok", "instagram", "messaging", "gaming", "idle"]
CONDITIONS = ["plain", "doh", "vpn"]
WINDOW_S = 10.0
SKIP_START_S = 30.0  # the app is still opening during the first seconds
IDLE_BYTES = 20_000  # a window with less traffic than this counts as idle for DNS/SNI
NAME_RE = re.compile(r"^(?P<label>[a-z]+)__(?P<condition>[a-z]+)__(?P<device>[a-z0-9-]+)__(?P<stamp>\d{8}-\d{6})\.pcapng?$")

# Domain fragments that identify each app (used by the DNS and SNI baselines).
APP_DOMAINS = {
    "youtube": ["googlevideo.com", "youtube.com", "ytimg.com", "youtubei.googleapis.com", "ggpht.com", "youtube-nocookie.com"],
    "tiktok": ["tiktok", "byteoversea", "ibytedtos", "ibyteimg", "bytedance", "musical.ly", "ttwstatic", "byteintl", "tiktokv", "tiktokcdn"],
    "instagram": ["instagram", "cdninstagram", "fbcdn.net"],
    "messaging": ["whatsapp.net", "whatsapp.com", "wa.me"],
    "gaming": ["supercell", "clashroyale"],
}


def app_for_name(name):
    if not isinstance(name, str) or not name:
        return None
    name = name.lower().rstrip(".")
    for app, frags in APP_DOMAINS.items():
        if any(f in name for f in frags):
            return app
    return None


# --------------------------------------------------------------------------- reading

def read_packets(path):
    """Packets as arrays, plus the phone's address and the DNS answers seen."""
    rows = []  # time, src, dst, length, proto, sport, dport
    dns_ip_name = {}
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
            l4 = ip.data
            proto = ip.p
            sport = getattr(l4, "sport", 0)
            dport = getattr(l4, "dport", 0)
            rows.append((ts, ip.src, ip.dst, len(buf), proto, sport, dport))
            if proto == 17 and sport == 53:
                try:
                    msg = dpkt.dns.DNS(l4.data)
                    qname = msg.qd[0].name if msg.qd else ""
                    for an in msg.an:
                        if an.type == dpkt.dns.DNS_A:
                            dns_ip_name[an.rdata] = qname
                except Exception:
                    pass
    if not rows:
        return None
    counts = collections.Counter()
    for _, s, d, *_ in rows:
        for a in (s, d):
            if a[:3] == b"\xc0\xa8\x89" and a != b"\xc0\xa8\x89\x01":  # 192.168.137.x, not the laptop
                counts[a] += 1
    if not counts:
        return None
    phone = counts.most_common(1)[0][0]
    t = np.array([r[0] for r in rows], dtype=float)
    src = [r[1] for r in rows]
    dst = [r[2] for r in rows]
    down = np.array([d == phone for d in dst])
    up = np.array([s == phone for s in src])
    keep = down | up
    remote = [d if u else s for s, d, u in zip(src, dst, up)]
    pk = pd.DataFrame({
        "t": t - t[0],
        "len": np.array([r[3] for r in rows]),
        "down": down,
        "proto": np.array([r[4] for r in rows]),
        "remote": [socket.inet_ntoa(r) for r in remote],
        "rport": np.array([r[6] if u else r[5] for r, u in zip(rows, up)]),
        "lport": np.array([r[5] if u else r[6] for r, u in zip(rows, up)]),
    })[keep].reset_index(drop=True)
    pk = pk[~pk["remote"].str.startswith(("224.", "239.", "255."))]
    dns_map = {socket.inet_ntoa(ip): name for ip, name in dns_ip_name.items()}
    return pk, socket.inet_ntoa(phone), dns_map


def sni_map(path, phone):
    """Remote address -> server name from TLS / QUIC handshakes (NFStream / nDPI)."""
    try:
        from nfstream import NFStreamer
    except ImportError:
        print("  NFStream missing: SNI baseline will see no names")
        return {}
    flows = NFStreamer(source=str(path), statistical_analysis=False, n_dissections=20).to_pandas()
    if flows is None or flows.empty:
        return {}
    out = {}
    for row in flows[["src_ip", "dst_ip", "requested_server_name"]].itertuples(index=False):
        name = row.requested_server_name
        if not isinstance(name, str) or not name or row.dst_ip == "192.168.137.1":
            continue
        remote = row.dst_ip if row.src_ip == phone else row.src_ip
        out[remote] = name
    return out


# --------------------------------------------------------------------------- features

def window_features(w, dur):
    """Size and timing features of one 10-second window of the phone's traffic."""
    f = {}
    d, u = w[w["down"]], w[~w["down"]]
    f["pkts_down"], f["pkts_up"] = len(d), len(u)
    f["bytes_down"], f["bytes_up"] = int(d["len"].sum()), int(u["len"].sum())
    f["log_bytes_down"] = np.log1p(f["bytes_down"])
    f["log_bytes_up"] = np.log1p(f["bytes_up"])
    f["up_down_ratio"] = (f["bytes_up"] + 1) / (f["bytes_down"] + 1)
    for name, part in (("down", d), ("up", u)):
        s = part["len"].to_numpy()
        f[f"size_mean_{name}"] = s.mean() if len(s) else 0
        f[f"size_std_{name}"] = s.std() if len(s) else 0
        f[f"size_med_{name}"] = np.median(s) if len(s) else 0
        f[f"size_p90_{name}"] = np.percentile(s, 90) if len(s) else 0
    f["frac_full_down"] = (d["len"] >= 1400).mean() if len(d) else 0
    f["frac_small_down"] = (d["len"] < 200).mean() if len(d) else 0
    t = w["t"].to_numpy()
    iat = np.diff(t) * 1000 if len(t) > 1 else np.array([0.0])
    f["iat_mean_ms"], f["iat_std_ms"] = iat.mean(), iat.std()
    f["iat_med_ms"], f["iat_p90_ms"], f["iat_max_ms"] = np.median(iat), np.percentile(iat, 90), iat.max()
    sec = np.floor(t - t.min()) if len(t) else np.array([])
    per_sec = np.bincount(sec.astype(int), weights=w["len"].to_numpy(), minlength=int(dur)) if len(t) else np.zeros(int(dur))
    per_sec = per_sec[: int(dur)]
    f["active_seconds"] = int((per_sec > 0).sum())
    f["bytes_per_sec_cv"] = per_sec.std() / (per_sec.mean() + 1e-9)
    # bursts: runs of download packets less than 50 ms apart
    td = d["t"].to_numpy()
    if len(td):
        breaks = np.where(np.diff(td) > 0.05)[0]
        starts = np.r_[0, breaks + 1]
        ends = np.r_[breaks, len(td) - 1]
        sizes = np.add.reduceat(d["len"].to_numpy(), starts)
        f["bursts"] = len(starts)
        f["burst_bytes_mean"] = sizes.mean()
        f["burst_bytes_max"] = sizes.max()
        f["burst_dur_mean_ms"] = ((td[ends] - td[starts]) * 1000).mean()
    else:
        f["bursts"] = f["burst_bytes_mean"] = f["burst_bytes_max"] = f["burst_dur_mean_ms"] = 0
    f["remote_hosts"] = w["remote"].nunique()
    f["connections"] = w.groupby(["remote", "rport", "lport", "proto"]).ngroups
    f["frac_udp"] = (w["proto"] == 17).mean()
    return f


def label_by_names(w, name_map):
    """DNS/SNI baseline for one window: the app with the most bytes among named hosts."""
    by_app = collections.Counter()
    for remote, b in w.groupby("remote")["len"].sum().items():
        app = app_for_name(name_map.get(remote))
        if app:
            by_app[app] += b
    if by_app:
        return by_app.most_common(1)[0][0]
    return "idle" if w["len"].sum() < IDLE_BYTES else "unknown"


def session_windows(path, meta):
    read = read_packets(path)
    if read is None:
        return pd.DataFrame()
    pk, phone, dns_map = read
    sni = sni_map(path, phone)
    pk = pk.sort_values("t", kind="stable").reset_index(drop=True)
    times = pk["t"].to_numpy()
    end = times[-1]
    rows = []
    start = SKIP_START_S
    while start + WINDOW_S <= end:
        lo, hi = np.searchsorted(times, [start, start + WINDOW_S])
        w = pk.iloc[lo:hi]
        if len(w):
            f = window_features(w, WINDOW_S)
            f["pred_dns"] = label_by_names(w, dns_map)
            f["pred_sni"] = label_by_names(w, sni)
        else:
            f = {"pred_dns": "idle", "pred_sni": "idle"}
        f.update(meta, window_start=start, phone_ip=phone)
        rows.append(f)
        start += WINDOW_S
    return pd.DataFrame(rows)


def build_windows(raw_dir, cache_dir, exclude):
    cache_dir.mkdir(parents=True, exist_ok=True)
    tables = []
    files = sorted(p for p in Path(raw_dir).iterdir() if NAME_RE.match(p.name))
    for i, path in enumerate(files, 1):
        m = NAME_RE.match(path.name).groupdict()
        if path.name in exclude or m["label"] not in APPS or m["condition"] not in CONDITIONS:
            print(f"[{i}/{len(files)}] skip {path.name}")
            continue
        cached = cache_dir / (path.name + ".csv")
        if cached.exists():
            df = pd.read_csv(cached)
        else:
            print(f"[{i}/{len(files)}] {path.name}", flush=True)
            meta = {"session": path.name, "label": m["label"], "condition": m["condition"], "device": m["device"]}
            df = session_windows(path, meta)
            df.to_csv(cached, index=False)
        tables.append(df)
    return pd.concat(tables, ignore_index=True)


# --------------------------------------------------------------------------- evaluation

def feature_columns(df):
    skip = {"session", "label", "condition", "device", "window_start", "phone_ip", "pred_dns", "pred_sni", "pred_ml", "bytes_down", "bytes_up"}
    skip |= {c for c in df.columns if c.startswith(("pred_ml", "conf_ml"))}
    return [c for c in df.columns if c not in skip and pd.api.types.is_numeric_dtype(df[c])]


def make_model(kind):
    if kind == "xgb":
        from xgboost import XGBClassifier
        return XGBClassifier(n_estimators=400, max_depth=6, learning_rate=0.08, subsample=0.9, colsample_bytree=0.8, eval_metric="mlogloss")
    from sklearn.ensemble import RandomForestClassifier
    return RandomForestClassifier(n_estimators=400, class_weight="balanced", n_jobs=-1, random_state=0)


def fit_predict(train, test, cols, kind):
    model = make_model(kind)
    classes = sorted(train["label"].unique())
    y = train["label"].map({c: i for i, c in enumerate(classes)})
    model.fit(train[cols].fillna(0), y)
    proba = model.predict_proba(test[cols].fillna(0))
    return np.array(classes)[proba.argmax(axis=1)], model, proba.max(axis=1)


def grouped_predictions(df, cols, kind, train_filter=None, folds=5):
    """Out-of-fold predictions and their confidence; sessions never appear in both training and test.

    The folds are stratified by app, so each app's sessions are spread across folds
    instead of all landing in one test fold (which would leave that app out of training).
    """
    from sklearn.model_selection import StratifiedGroupKFold
    pred = pd.Series(index=df.index, dtype=object)
    conf = pd.Series(index=df.index, dtype=float)
    sessions = df["session"].unique()
    cv = StratifiedGroupKFold(n_splits=min(folds, len(sessions)), shuffle=True, random_state=0)
    for tr, te in cv.split(df, df["label"], groups=df["session"]):
        train = df.iloc[tr]
        if train_filter is not None:
            train = train[train_filter(train)]
        pred.iloc[te], _, conf.iloc[te] = fit_predict(train, df.iloc[te], cols, kind)
    return pred, conf.round(3)


def scores(y, p):
    from sklearn.metrics import accuracy_score, f1_score
    return accuracy_score(y, p), f1_score(y, p, labels=sorted(set(y)), average="macro", zero_division=0)


def plot_confusion(y, p, title, path):
    import matplotlib.pyplot as plt
    from sklearn.metrics import confusion_matrix
    labels = [a for a in APPS if a in set(y)] + (["unknown"] if "unknown" in set(p) else [])
    cm = confusion_matrix(y, p, labels=labels, normalize="true")
    fig, ax = plt.subplots(figsize=(6.2, 5.2))
    ax.imshow(cm, cmap="Oranges", vmin=0, vmax=1)
    ax.set_xticks(range(len(labels)), labels, rotation=40, ha="right")
    ax.set_yticks(range(len(labels)), labels)
    for i in range(len(labels)):
        for j in range(len(labels)):
            if cm[i, j] >= 0.005:
                ax.text(j, i, f"{cm[i, j]:.0%}", ha="center", va="center", fontsize=9, color="white" if cm[i, j] > 0.6 else "#1C1714")
    ax.set_xlabel("predicted")
    ax.set_ylabel("true")
    ax.set_title(title)
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)


def evaluate(df, out, kind):
    cols = feature_columns(df)
    df = df.copy()
    # A: model trained on plain sessions only (what a deployed system would have)
    plain_only = lambda t: t["condition"] == "plain"
    df["pred_ml_plain"], df["conf_ml_plain"] = grouped_predictions(df, cols, kind, train_filter=plain_only)
    # B: model trained on every condition
    df["pred_ml_all"], df["conf_ml_all"] = grouped_predictions(df, cols, kind)
    rows = []
    for cond in CONDITIONS:
        part = df[df["condition"] == cond]
        if part.empty:
            continue
        for method, col in (("DNS", "pred_dns"), ("SNI", "pred_sni"), ("ML, trained on plain", "pred_ml_plain"), ("ML, trained on all", "pred_ml_all")):
            acc, f1 = scores(part["label"], part[col])
            rows.append({"condition": cond, "method": method, "sessions": part["session"].nunique(), "windows": len(part), "accuracy": round(acc, 3), "macro_f1": round(f1, 3)})
    res = pd.DataFrame(rows)
    res.to_csv(out / "results.csv", index=False)
    table = res.pivot(index="method", columns="condition", values="accuracy").reindex(["DNS", "SNI", "ML, trained on plain", "ML, trained on all"])[[c for c in CONDITIONS if c in res["condition"].unique()]]
    # cross-phone check on plain: train on the other phones, test on one
    cross = []
    plain = df[df["condition"] == "plain"]
    for dev in sorted(plain["device"].unique()):
        tr, te = plain[plain["device"] != dev], plain[plain["device"] == dev]
        if tr["label"].nunique() < 2 or te.empty:
            continue
        p, _, _ = fit_predict(tr, te, cols, kind)
        acc, f1 = scores(te["label"], p)
        cross.append({"test_phone": dev, "windows": len(te), "accuracy": round(acc, 3), "macro_f1": round(f1, 3)})
    cross = pd.DataFrame(cross)
    cross.to_csv(out / "cross_phone.csv", index=False)
    # pictures
    for cond in CONDITIONS:
        part = df[df["condition"] == cond]
        if part.empty:
            continue
        plot_confusion(part["label"], part["pred_ml_all"], f"ML ({kind.upper()}), {cond}", out / f"cm_ml_{cond}.png")
        plot_confusion(part["label"], part["pred_sni"], f"SNI, {cond}", out / f"cm_sni_{cond}.png")
    _, model, _ = fit_predict(df, df.head(1), cols, kind)
    imp = pd.Series(getattr(model, "feature_importances_", np.zeros(len(cols))), index=cols).sort_values(ascending=False)
    imp.to_csv(out / "feature_importance.csv")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(6.5, 4.2))
    top = imp.head(12)[::-1]
    ax.barh(top.index, top.values, color="#D97B2A")
    ax.set_title("Most useful features")
    fig.tight_layout()
    fig.savefig(out / "feature_importance.png", dpi=200)
    plt.close(fig)
    df.to_csv(out / "windows_with_predictions.csv", index=False)
    return res, table, cross


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--raw", required=True, type=Path, help="folder with the .pcapng captures")
    p.add_argument("--out", default=Path("results"), type=Path, help="where tables and pictures go")
    p.add_argument("--exclude", default=REPO_ROOT / "data" / "exclude.txt", type=Path, help="captures to leave out, one file name per line")
    p.add_argument("--model", choices=["rf", "xgb"], default="rf")
    args = p.parse_args()

    exclude = set()
    if args.exclude.exists():
        exclude = {l.split("#")[0].strip() for l in args.exclude.read_text().splitlines()} - {""}
    args.out.mkdir(parents=True, exist_ok=True)
    df = build_windows(args.raw, args.out / "cache", exclude)
    df.to_csv(args.out / "windows.csv", index=False)
    counts = df.groupby(["condition", "label"])["session"].nunique().unstack(fill_value=0)
    print("\nSessions per condition and app:\n")
    print(counts.to_string())
    res, table, cross = evaluate(df, args.out, args.model)
    print(f"\nAccuracy per method and condition ({len(df)} windows of {WINDOW_S:.0f} s):\n")
    print(table.to_string())
    print("\nFull results (accuracy and macro F1):\n")
    print(res.to_string(index=False))
    if not cross.empty:
        print("\nML on plain, trained on the other phones and tested on one:\n")
        print(cross.to_string(index=False))
    summary = {"windows": len(df), "sessions": int(df["session"].nunique()), "devices": sorted(df["device"].unique())}
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(f"\nTables and pictures written to {args.out}")


if __name__ == "__main__":
    main()
