"""Data quality check, step 1: read-only facts for every capture.

For each capture in --raw this writes one JSON file to <out>/dq_cache: duration,
size, phone address, 10-second windows and how many are quiet, plain DNS / DoT /
SNI counts, and the top domains by bytes. Captures already in the cache are
skipped, so an interrupted run can simply be started again. Nothing in --raw is
changed. Then run dq_report.py to apply the flag rules.

Usage:
    python models/dq_session.py --raw data/raw --out results
"""
import argparse, collections, json, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dpkt
import numpy as np
import netscreen as ns

def base_domain(name):
    parts = name.lower().rstrip(".").split(".")
    return ".".join(parts[-3:]) if len(parts) > 2 and parts[-2] in {"co", "com", "net", "org"} and len(parts[-1]) == 2 else ".".join(parts[-2:])


def first_ts(path):
    with open(path, "rb") as fh:
        reader = dpkt.pcapng.Reader(fh) if str(path).endswith("ng") else dpkt.pcap.Reader(fh)
        for ts, _ in reader:
            return ts
    return None


def facts(path):
    m = ns.NAME_RE.match(path.name).groupdict()
    r = {"file": path.name, "label": m["label"], "condition": m["condition"], "device": m["device"],
         "file_mb": round(path.stat().st_size / 1e6, 3), "first_ts": first_ts(path)}
    read = ns.read_packets(path)
    if read is None:
        r["error"] = "no phone packets"
        return r
    pk, phone, dns_map = read
    sni = ns.sni_map(path, phone)
    end = float(pk["t"].max()) if len(pk) else 0.0
    r["phone_ip"] = phone
    r["duration_s"] = round(end - float(pk["t"].min()), 1) if len(pk) else 0
    r["phone_mb"] = round(pk["len"].sum() / 1e6, 3)
    times, lens = pk["t"].to_numpy(), pk["len"].to_numpy()
    wins, quiet, start = 0, 0, ns.SKIP_START_S
    while start + ns.WINDOW_S <= end:
        lo, hi = np.searchsorted(times, [start, start + ns.WINDOW_S])
        wins += 1
        quiet += int(lens[lo:hi].sum() < ns.IDLE_BYTES)
        start += ns.WINDOW_S
    r["windows"], r["quiet_windows"] = wins, quiet
    # plain DNS: answers with real names, and DNS packets to anything but the laptop's own lookups
    real = {ip: n for ip, n in dns_map.items() if n and not n.endswith(("in-addr.arpa", "mshome.net", ".local"))}
    r["dns_answer_names"] = len(set(real.values()))
    r["dns_pkts"] = int(((pk["proto"] == 17) & (pk["rport"] == 53)).sum())
    r["dot_pkts"] = int(((pk["proto"] == 6) & (pk["rport"] == 853)).sum())
    r["sni_names"] = len(set(sni.values()))
    # bytes per domain (SNI name first, else the DNS name for that address)
    by_remote = pk.groupby("remote")["len"].sum()
    dom = collections.Counter()
    app_bytes_dns, app_bytes_sni = collections.Counter(), collections.Counter()
    for remote, b in by_remote.items():
        name = sni.get(remote) or real.get(remote)
        if name:
            dom[base_domain(name)] += int(b)
        for src, mp in (("dns", real), ("sni", sni)):
            app = ns.app_for_name(mp.get(remote))
            if app:
                (app_bytes_dns if src == "dns" else app_bytes_sni)[app] += int(b)
    r["named_mb"] = round(sum(dom.values()) / 1e6, 3)
    r["top_domains"] = [[d, round(b / 1e6, 3)] for d, b in dom.most_common(5)]
    r["app_bytes_dns"] = dict(app_bytes_dns)
    r["app_bytes_sni"] = dict(app_bytes_sni)
    r["dns_app_names"] = sorted({ns.app_for_name(n) for n in real.values()} - {None})
    r["sni_app_names"] = sorted({ns.app_for_name(n) for n in sni.values()} - {None})
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", required=True, type=Path, help="folder with the .pcapng captures")
    ap.add_argument("--out", default=Path("results"), type=Path, help="results folder; the facts go to <out>/dq_cache")
    args = ap.parse_args()
    OUT = args.out / "dq_cache"
    OUT.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in args.raw.glob("*.pcap*") if ns.NAME_RE.match(p.name))
    for i, p in enumerate(files, 1):
        out = OUT / (p.name + ".json")
        if out.exists():
            continue
        t = time.time()
        try:
            r = facts(p)
        except Exception as e:
            r = {"file": p.name, "error": repr(e)}
        out.write_text(json.dumps(r))
        print(f"[{i}/{len(files)}] {p.name} {time.time() - t:.1f}s", flush=True)
    print("ALL DONE", flush=True)


if __name__ == "__main__":
    main()
