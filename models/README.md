# Models and results

`netscreen.py` turns every capture in a folder into 10-second windows, labels each window with three methods, and writes the results table.

| Method | What it looks at |
|---|---|
| DNS | Names in plain DNS answers, matched to apps by domain |
| SNI | Server names in TLS and QUIC handshakes (NFStream / nDPI) |
| ML | A Random Forest (or XGBoost) on size and timing features only |

The label, condition and phone are read from each file name (`<label>__<condition>__<device>__<time>.pcapng`), so no label file is needed. Captures listed in `data/exclude.txt` are left out.

ML is scored two ways: trained on `plain` sessions only (what a deployed system would have seen), and trained on all conditions. Training and test data are always split by session, so windows of the same recording never appear on both sides. A cross-phone check trains on the other phones and tests on one.

## Run in Colab

Easiest: open [netscreen_colab.ipynb](https://colab.research.google.com/github/Khan-Doruk/net_screen/blob/main/models/netscreen_colab.ipynb) in Colab and choose Runtime > Run all. It runs the same steps as below and shows the tables and pictures.

By hand:

```python
from google.colab import drive
drive.mount('/content/drive')
```

```python
!git clone https://github.com/Khan-Doruk/net_screen
%cd net_screen
!pip install -q nfstream dpkt
```

```python
!python models/netscreen.py --raw "/content/drive/MyDrive/NetScreen data/raw" --out "/content/drive/MyDrive/NetScreen data/results"
```

The first run reads every capture and takes a while; per-capture results are cached in `results/cache`, so later runs (and new captures) are fast. Add `--model xgb` to use XGBoost.

## Output

| File | Content |
|---|---|
| `results.csv` | Accuracy and macro F1 per method and condition |
| `cross_phone.csv` | ML trained on the other phones, tested on one |
| `cm_ml_<condition>.png`, `cm_sni_<condition>.png` | Confusion matrices |
| `feature_importance.png` | The features the model relies on most |
| `windows.csv`, `windows_with_predictions.csv` | One row per window, for further analysis |

## v2: experiments and the final model

`netscreen_v2.py` runs the same pipeline, then adds the experiments and saves the final model:

| Experiment | What it does |
|---|---|
| a. seeds | 5-fold session-grouped CV, repeated with each seed |
| b. tuning | nested CV for the Random Forest (inner 3-fold grouped CV, small grid) |
| c. models | XGBoost next to the Random Forest |
| d. smoothing | majority vote over the last 3 or 6 windows, and the time until the right app is shown |
| e. category | video / messaging / gaming / idle accuracy, and "social" accuracy (tiktok + instagram as one class), for the models, DNS, SNI and Auto rule B |
| f. crossphone | leave-one-phone-out |
| g. auto | detects plain / doh / vpn from the traffic and picks DNS, SNI or ML per window |

**g. Auto.** The condition is detected from the traffic only, over the last 60 s up to the end of each window: plain if there are plain DNS answers (port 53) other than connectivity checks and VPN/resolver lookups (`www.google.com`, `gstatic.com`, `captive.apple.com`, `ipv4only.arpa`, `cloudflareclient.com`, `dns.google`, iCloud Private Relay and others; see `CONNECTIVITY_NAMES`), else vpn if at least 90% of the bytes go to one host with no app name among the DNS/SNI names seen so far, else doh/dot if SNI names or port 853 traffic are seen, else vpn. A window with no signal (no such DNS answers, no SNI names, no port 853 and under 120 KB in the last 60 s) keeps the mode shown before; "detecting" is shown only before the first decision. It is re-checked every window and only switches after the same result in 2 windows in a row. The detector is for showing the mode; for the app label rule B below is recommended. The detector and rule B are frozen. The detector rules were designed on this same data, so its accuracy is optimistic. During the first 60 s of a recording there is not enough traffic to tell, so every rule uses ML only. DNS and SNI use only names seen in the last 60 s, as a live system would (the main table collects names over the whole session, which is optimistic). Three rules are compared with DNS, SNI and ML:
- A: the DNS app if a recent name points to one, else the SNI app, else ML.
- B: ML if its confidence is at least 0.8, else A.
- C: by the detected condition: plain uses DNS, doh uses SNI (falling back to ML when no app name is seen), vpn and "not detected yet" use ML.

The summary also reports how many seconds after the start of a recording the condition is first detected correctly.

For this the captures are read once more (timed DNS answers and SNI names, bytes per host every 10 s), cached per capture in `<out>/cache_auto`.

```
python models/netscreen_v2.py --raw data/raw --out results/v2
python models/netscreen_v2.py --raw data/raw --out results/v2 --quick
```

Options:
- `--seeds N`: how many seeds (default 5).
- `--model rf|xgb|both`: main model; the default `both` adds XGBoost for comparison.
- `--quick`: 1 seed and no nested CV.
- `--exclude FILE`: list of captures to leave out (default `data/exclude.txt`).

Captures are read through the cache in `<out>/cache`; copy an existing `results/cache` there to skip reading them again. Finished experiments are kept in `<out>/parts`, so an interrupted run continues where it stopped.

Output:
- `summary.md`: one table per experiment; every number is mean ± sd over the seeds.
- `results_v2.csv` (mean, sd) and `runs_v2.csv` (every seed).
- `tuning_params.csv`: the parameters picked in each outer fold.
- `auto.csv`: the Auto rules next to DNS, SNI and ML, how often the condition detector is right, and which method each rule used.
- The usual `results.csv` and confusion matrices.

**Final model.** The run ends by training the main model on every non-excluded session (all conditions) and saving `<out>/model.joblib` in the format the app loads: `{"model", "classes", "columns", "trained_on"}`. `classes[i]` is the app for column `i` of `predict_proba`, and `columns` are the feature names in training order. `model.json` has the same without the model. Copy the file to `app/model/model.joblib` for the app. To use it directly:

```python
import joblib, pandas as pd
b = joblib.load("results/v2/model.joblib")
x = pd.DataFrame([window_features(w, 10)]).reindex(columns=b["columns"]).fillna(0)  # from models/netscreen.py
proba = b["model"].predict_proba(x)[0]
app, confidence = b["classes"][proba.argmax()], proba.max()
```

**Run time** with 79 sessions and the feature cache present:
- On a 16-core laptop: `--quick` about 2.5 minutes; the full run about 25 minutes, about 18 of them nested CV.
- Colab's standard CPU runtime has 2 cores, so expect the full run to take several times longer (roughly 2–3 hours, mostly nested CV; an estimate, not measured). `--quick` should take about 10–15 minutes.
- Without the cache, add the time to read the captures (about 5 minutes locally for 86 captures, longer from Drive). The first run of experiment g reads them once more, which takes about as long.

## Data quality check

Run this before training to catch bad captures. It only reads the captures, and never changes, moves or deletes them or `data/exclude.txt`.

```
python models/dq_session.py --raw data/raw --out results
python models/dq_report.py --out results
```

`dq_session.py` stores per-capture facts in `results/dq_cache`, so a second run only reads new captures. `dq_report.py` writes:
- `data_quality.csv`: one row per capture, with duration, MB per 10 minutes, windows, share of quiet windows, phone address, DNS/DoT/SNI counts, top domains and flags
- `data_quality.md`: the flagged captures and the sessions per app, condition and phone

A capture is flagged if:
- it is shorter than 8 minutes;
- its MB per 10 minutes is far outside its app's range (below half the minimum or above twice the maximum);
- its domains point to another app;
- a plain session has no plain DNS;
- a vpn session still shows the app in plain DNS or SNI;
- it duplicates another file.

In Colab, use the same Drive paths as for `netscreen.py` above.

Two simplifications to mention in the report: DNS and SNI call a quiet window (under 20 KB in 10 s) `idle`, since names alone cannot detect an idle phone; and each session's DNS and SNI names are collected over the whole session before labeling its windows.
