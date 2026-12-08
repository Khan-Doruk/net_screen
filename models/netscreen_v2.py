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
3. Writes results_v2.csv (mean, sd), runs_v2.csv (every seed), tuning_params.csv
   and summary.md (one table per experiment).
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


def part_category(df, preds, seeds, kind):
    rows = []
    cat = lambda a: np.array([CATEGORY.get(x, "unknown") for x in a], dtype=object)
    y = df["label"].to_numpy()
    for seed in seeds:
        methods = [(f"{NAME[kind]}, trained on {t}", preds[(f"{NAME[kind]}, trained on {t}", seed)]) for t in ("all", "plain")]
        methods += [("DNS", df["pred_dns"].to_numpy()), ("SNI", df["pred_sni"].to_numpy())]
        for name, p in methods:
            for level, yy, pp in (("app", y, p), ("category", cat(y), cat(p))):
                for cond in CONDS + ["all"]:
                    m = cond_mask(df, cond)
                    rows.append({"experiment": "category", "method": f"{name} ({level})", "seed": seed, "condition": cond, "metric": "accuracy", "value": (yy[m] == pp[m]).mean()})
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
    md += ["## e. App vs category accuracy (video = youtube + tiktok + instagram)", "", table(E("category"), "method")]
    cp = agg[agg["experiment"] == "crossphone"]
    for method in dict.fromkeys(cp["method"]):
        md += [f"## f. Cross-phone ({method}): train on the other phones, test on one", "", table(cp[cp["method"] == method], "device")]
    md += ["\"mean over phones\" is the mean ± sd across phones of each phone's seed mean.", "",
           "Run time: " + ", ".join(f"{k} {v:.0f} s" for k, v in timings.items()) + "."]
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

    runs = pd.concat(runs, ignore_index=True)
    runs["device"] = runs["device"].fillna("") if "device" in runs else ""
    runs.to_csv(args.out / "runs_v2.csv", index=False)
    keys = ["experiment", "method", "device", "condition", "metric"]
    agg = runs.groupby(keys, sort=False)["value"].agg(mean="mean", sd="std", n_seeds="count").reset_index()
    per_dev = agg[agg["experiment"] == "crossphone"]
    across = per_dev.groupby(["experiment", "method", "condition", "metric"], sort=False)["mean"].agg(mean="mean", sd="std", n_seeds="count").reset_index()
    agg = pd.concat([agg, across.assign(device="mean over phones")], ignore_index=True)
    agg.to_csv(args.out / "results_v2.csv", index=False)
    if params is not None:
        params.to_csv(args.out / "tuning_params.csv", index=False)
    write_report(args.out, df, agg, params, args, timings)
    save_final_model(df, cols, args.out, main_kind)
    log(f"done: results_v2.csv, runs_v2.csv, summary.md and confusion matrices in {args.out}")


if __name__ == "__main__":
    main()
