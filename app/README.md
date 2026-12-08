# NetScreen desktop app

Shows which app each phone on the laptop's Mobile Hotspot is using (YouTube, TikTok,
Instagram, messaging, gaming, idle), from the size and timing of its encrypted traffic
only. Packet contents are never read. Everything runs on this computer: the dashboard is
served on `127.0.0.1` and is not reachable from the network.

## Requirements

- Windows 10/11 (64-bit). Linux and macOS work for replay, and for live capture with libpcap.
- Python 3.11 or 3.12, 64-bit.
- [Npcap](https://npcap.com) for live capture (tested with 1.90). Install it with the default
  options. Wireshark and tshark are **not** needed: the app loads Npcap's `wpcap.dll` directly.
  Replay works without Npcap.
- The trained model, `app/model/model.joblib`, from the training side (see below). Without it
  the app still runs and shows traffic, but unlabeled.

## Setup

From the repository root, in PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r app\requirements.txt
```

If PowerShell refuses to run `Activate.ps1`, allow it for this window only:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
```

## Run

```powershell
python app\netscreen_app.py
```

The dashboard opens in the browser at <http://127.0.0.1:8765/>. Pick **Live** or **Replay**
there and press Start.

| Option | What it does |
|---|---|
| `--live` | start capturing on the hotspot right away |
| `--iface <name>` | capture on this interface instead of the hotspot (`\Device\NPF_{...}`) |
| `--replay <file>` | play a saved `.pcap` / `.pcapng` instead of live traffic |
| `--speed <n>` | replay speed: `1` real time, `5`, `20`, `0` as fast as possible |
| `--recordings <folder>` | folder listed under Replay (default `data/raw`) |
| `--model <file>` | model to use (default `app/model/model.joblib`) |
| `--port <n>` | dashboard port (default `8765`) |
| `--no-browser` | do not open the browser |

Examples:

```powershell
python app\netscreen_app.py --live
python app\netscreen_app.py --replay data\raw\tiktok__plain__doruk-samsung__20261110-052134.pcapng --speed 20
```

### Live capture

1. Turn on **Settings > Network & internet > Mobile hotspot**.
2. Connect the phones to the hotspot.
3. Press **Start live**. The hotspot adapter (the one with address `192.168.137.1`) is chosen
   automatically and marked with a star.

Administrator rights are not needed, as long as Npcap was installed without the
"Restrict Npcap driver's access to Administrators only" option. If it was, run the app from
an administrator PowerShell.

A phone appears as soon as it sends traffic. A phone that sends nothing for 5 minutes is shown
offline and its clock stops.

## The dashboard

- **Source**: Live (interface list, the hotspot preselected) or Replay (recording list and speed),
  Stop, and what is running now, with any error.
- **Daily limits**: minutes per app, for every phone. Empty or 0 means no limit. When a phone
  passes a limit, a red banner names the phone and the app. **Reset clocks** sets all app times
  back to zero.
- **Phone cards**: click the name to rename a phone (Enter saves, Escape cancels). Each card shows
  the current app with the model's confidence, the traffic of the last 10 seconds, time per app
  with the limit line, and a timeline of the last 60 windows (10 minutes) in fixed app colors.
- **Theme** button: dark or light. The choice is remembered.

Limits and phone names are saved in `%APPDATA%\NetScreen\settings.json`
(`~/.config/NetScreen/settings.json` on Linux/macOS).

> Python from the Microsoft Store writes `%APPDATA%` into its own sandbox, so while you run the
> app from source with that Python the file is under
> `%LOCALAPPDATA%\Packages\PythonSoftwareFoundation.Python.3.12_...\LocalCache\Roaming\NetScreen`.
> The installed app uses the normal location.

## How it works

| File | Role |
|---|---|
| `netscreen_app.py` | entry point, command-line options |
| `server.py` | local HTTP server: the page and the JSON API, settings |
| `sources.py` | `LiveSource` (hotspot through Npcap) and `ReplaySource` (saved capture) |
| `pcap.py` | small `ctypes` wrapper around Npcap's `wpcap.dll` / libpcap |
| `engine.py` | per-phone 10-second windows, labels, time per app, limit alerts |
| `ui/index.html` | the dashboard (one file, no external scripts) |

Every phone (`192.168.137.x`) gets its own stream of 10-second windows. A window's features come
from `window_features` in `models/netscreen.py`, the same function used in training, so the app
computes exactly what the model learned from. The label shown on a card is the most common label
of the last three windows. Idle time is not counted against any limit.

### API

All on `http://127.0.0.1:8765`:

| Method | Path | Body |
|---|---|---|
| GET | `/api/state` | |
| GET | `/api/interfaces` | |
| GET | `/api/replays` | |
| POST | `/api/live` | `{"iface": null}` (null = the hotspot) |
| POST | `/api/replay` | `{"path": "...", "speed": 20}` |
| POST | `/api/stop` | `{}` |
| POST | `/api/limits` | `{"limits": {"youtube": 60}}` (minutes) |
| POST | `/api/rename` | `{"ip": "192.168.137.23", "name": "Doruk"}` |
| POST | `/api/reset-clocks` | `{}` |

## The model file

The app expects the training side to save:

```python
joblib.dump({"model": m, "classes": list(m.classes_), "columns": cols},
            "app/model/model.joblib", compress=3)
```

`m` must have `predict_proba`; `cols` are the feature columns in training order (from
`feature_columns` in `models/netscreen.py`). An optional `"trained_on"` string is shown in the
state. Model files are git-ignored.
