"""Data quality check, step 2: apply the flag rules and write the report.

Reads the facts that dq_session.py wrote to <out>/dq_cache and writes
<out>/data_quality.csv (one row per capture) and <out>/data_quality.md
(flagged captures and sessions per app, condition and phone).

A capture is flagged if it is shorter than 8 minutes; its MB per 10 minutes is
far outside the range for its app; its domains point to another app; a plain
session has no plain DNS; a vpn session still shows the app in plain DNS or SNI
(or more than 3 names); or it duplicates another file (same size and start).

Usage:
    python models/dq_report.py --out results
"""
import argparse, json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--out", default=Path("results"), type=Path, help="results folder with dq_cache/ from dq_session.py")
ap.add_argument("--exclude", default=Path(__file__).resolve().parent.parent / "data" / "exclude.txt", type=Path,
                help="captures already left out of the results (only noted, never changed)")
args = ap.parse_args()
FACTS = args.out / "dq_cache"
OUT = args.out
RANGE = {"youtube": (120, 360), "tiktok": (80, 400), "instagram": (100, 240), "messaging": (20, 80), "gaming": (2, 6), "idle": (0.4, 1.2)}
APPS = ["youtube", "tiktok", "instagram", "messaging", "gaming", "idle"]
excluded = {l.split("#")[0].strip() for l in args.exclude.read_text().splitlines()} - {""} if args.exclude.exists() else set()

rows = []
facts = [json.loads(p.read_text()) for p in sorted(FACTS.glob("*.json"))]
starts = Counter(f.get("first_ts") for f in facts)
size_start = Counter((f.get("file_mb"), f.get("first_ts")) for f in facts)
for f in facts:
    flags, notes = [], []
    if "error" in f and "label" not in f:
        rows.append({"file": f["file"], "flags": "read error: " + f["error"]})
        continue
    lab, cond = f["label"], f["condition"]
    dur = f.get("duration_s") or 0
    rate = f["file_mb"] / dur * 600 if dur else None
    lo, hi = RANGE[lab]
    if "error" in f:
        flags.append(f["error"])
    if dur < 480:
        flags.append(f"short ({dur / 60:.1f} min)")
    if rate is not None:
        if rate < lo / 2 or rate > hi * 2:
            flags.append(f"rate far {'below' if rate < lo else 'above'} {lab} range ({rate:.1f} MB/10min, expected {lo}-{hi})")
        elif not lo <= rate <= hi:
            notes.append(f"rate a bit {'low' if rate < lo else 'high'} ({rate:.1f} vs {lo}-{hi})")
    # label vs domains: bytes per app, from SNI or DNS names
    app_b = Counter()
    for src in ("app_bytes_dns", "app_bytes_sni"):
        for a, b in f.get(src, {}).items():
            app_b[a] = max(app_b[a], b)
    others = {a: b for a, b in app_b.items() if a != lab}
    top_other = max(others.items(), key=lambda x: x[1]) if others else (None, 0)
    if lab == "idle":
        if top_other[1] >= 2e6:
            flags.append(f"idle session has {top_other[1] / 1e6:.1f} MB of {top_other[0]} traffic")
    elif top_other[1] > app_b.get(lab, 0) and top_other[1] >= 0.5e6:
        flags.append(f"domains look like {top_other[0]} ({top_other[1] / 1e6:.1f} MB) more than {lab} ({app_b.get(lab, 0) / 1e6:.1f} MB)")
    if cond == "plain" and f.get("dns_answer_names", 0) == 0:
        flags.append("plain but no plain DNS answers (WARP/VPN or Private DNS on?)")
    if cond == "vpn":
        leak = [s for s, k in (("DNS", "dns_app_names"), ("SNI", "sni_app_names")) if lab in f.get(k, [])]
        if leak:
            flags.append(f"vpn but {lab} visible in plain {' and '.join(leak)} (VPN not on for the whole session?)")
        elif f.get("dns_answer_names", 0) > 3 or f.get("sni_names", 0) > 3:
            flags.append(f"vpn but {f['dns_answer_names']} plain DNS names / {f['sni_names']} SNI names seen")
    if cond == "doh" and lab in f.get("dns_app_names", []):
        notes.append(f"doh but {lab} names in plain DNS")
    if size_start[(f["file_mb"], f["first_ts"])] > 1:
        flags.append("duplicate (same size and start time as another file)")
    elif starts[f["first_ts"]] > 1:
        flags.append("same start time as another file")
    if f["file"] in excluded:
        notes.append("listed in data/exclude.txt")
    rows.append({
        "file": f["file"], "label": lab, "condition": cond, "device": f["device"],
        "start_utc": datetime.fromtimestamp(f["first_ts"], timezone.utc).strftime("%Y-%m-%d %H:%M") if f.get("first_ts") else "",
        "duration_min": round(dur / 60, 1), "total_mb": f["file_mb"],
        "mb_per_10min": round(rate, 2) if rate is not None else None, "expected_mb_per_10min": f"{lo}-{hi}",
        "windows": f.get("windows"), "frac_windows_under_20kb": round(f["quiet_windows"] / f["windows"], 2) if f.get("windows") else None,
        "phone_ip": f.get("phone_ip"), "plain_dns_names": f.get("dns_answer_names"), "dns_pkts": f.get("dns_pkts"),
        "dot_pkts": f.get("dot_pkts"), "sni_names": f.get("sni_names"),
        "top_domains": "; ".join(f"{d} ({b:.1f} MB)" for d, b in f.get("top_domains", [])),
        "label_app_mb": round(app_b.get(lab, 0) / 1e6, 2), "top_other_app": top_other[0] or "",
        "top_other_app_mb": round(top_other[1] / 1e6, 2),
        "flagged": bool(flags), "flags": " | ".join(flags), "notes": " | ".join(notes),
    })

df = pd.DataFrame(rows).sort_values(["device", "condition", "label", "file"])
df.to_csv(OUT / "data_quality.csv", index=False)

# summary
gaps = df.pivot_table(index=["device", "condition"], columns="label", values="file", aggfunc="count", fill_value=0)
gaps = gaps.reindex(columns=[a for a in APPS if a in gaps.columns])
per_app = df.pivot_table(index="label", columns="condition", values="file", aggfunc="count", fill_value=0).reindex(APPS)
fl = df[df.flagged]
def md_table(t):
    t = t.reset_index()
    head = "| " + " | ".join(map(str, t.columns)) + " |\n|" + "---|" * len(t.columns) + "\n"
    return head + "".join("| " + " | ".join(map(str, r)) + " |\n" for r in t.itertuples(index=False))

lines = [
    "# NetScreen data quality check",
    "",
    f"Read-only check of {len(df)} captures ({df.device.nunique()} phones). No capture was changed.",
    f"{len(fl)} captures are flagged. Full table: data_quality.csv (one row per capture).",
    "",
    "Rate = file size per 10 minutes of recording. Expected MB/10 min: " + ", ".join(f"{a} {lo}-{hi}" for a, (lo, hi) in RANGE.items()) + ". "
    "\"Far outside\" means below half the minimum or above twice the maximum.",
    "",
    "## Flagged captures",
    "",
]
for r in fl.itertuples():
    lines.append(f"- `{r.file}`: {r.flags}" + (f" (note: {r.notes})" if r.notes else ""))
noted = df[~df.flagged & (df.notes != "")]
if len(noted):
    lines += ["", "## Notes (not flagged)", ""] + [f"- `{r.file}`: {r.notes}" for r in noted.itertuples()]
lines += ["", "## Sessions per app and condition", "", md_table(per_app), "## Sessions per phone, condition and app", "", md_table(gaps)]
(OUT / "data_quality.md").write_text("\n".join(lines), encoding="utf-8")
print(f"{len(df)} captures, {len(fl)} flagged")
print("\n".join(lines[7:]))
