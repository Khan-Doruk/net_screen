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
