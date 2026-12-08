<p align="center"><img src="../assets/logo.svg" width="200" alt="NetScreen logo"></p>

# NetScreen desktop app

Shows which app each phone on the laptop's Mobile Hotspot is using (YouTube, social media,
messaging, gaming, idle), from the size and timing of its encrypted traffic, plus the
unencrypted names a phone looks up (plain DNS answers and TLS server names). Encrypted
contents are never read. Everything runs on this computer: the dashboard is served on
`127.0.0.1` and is not reachable from the network.

## Requirements

- Windows 10/11 (64-bit). Linux and macOS work for replay, and for live capture with libpcap.
- Python 3.11 or 3.12, 64-bit.
- [Npcap](https://npcap.com) for live capture (tested with 1.90). Install it with the default
  options. Wireshark and tshark are **not** needed: the app loads Npcap's `wpcap.dll` directly.
  Replay works without Npcap.
- The trained model, `app/model/model.joblib` (see [Model and demo recordings](#model-and-demo-recordings)).
  Without it the app still runs and shows traffic, but unlabeled.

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

## Model and demo recordings

Neither is in git; both come from the team's Google Drive folder **NetScreen data**.

- **Model:** copy `NetScreen data/claudecode run/v2/model.joblib` to `app/model/model.joblib`.
- **Demo recordings:** copy a few `.pcapng` files from `NetScreen data/raw` into `data/raw`.
  They are listed in the **Demo** dialog.

## Run

```powershell
python app\netscreen_app.py
```

The dashboard opens in its own window (served at <http://127.0.0.1:8765/>). Press **Start monitoring** to
watch the hotspot, or **Play a demo recording instead** to play a saved recording.

| Option | What it does |
|---|---|
| `--live` | start capturing on the hotspot right away |
| `--iface <name>` | capture on this interface instead of the hotspot (`\Device\NPF_{...}`) |
| `--replay <file>` | play a saved `.pcap` / `.pcapng` instead of live traffic |
| `--speed <n>` | replay speed: `1` real time, `5`, `20`, `0` as fast as possible |
| `--recordings <folder>` | folder listed under Replay (default `data/raw`) |
| `--model <file>` | model to use (default `app/model/model.joblib`) |
| `--port <n>` | dashboard port (default `8765`) |
| `--browser` | open the dashboard in the default browser instead of its own window |
| `--no-browser` | open no window, only run the server (for `npm run dev`) |

Examples:

```powershell
python app\netscreen_app.py --live
python app\netscreen_app.py --replay data\raw\tiktok__plain__doruk-samsung__20261110-052134.pcapng --speed 20
```

### Live capture

1. Turn on **Settings > Network & internet > Mobile hotspot**.
2. Connect the phones to the hotspot.
3. Press **Start monitoring**. The hotspot adapter (the one with address `192.168.137.1`) is
   found automatically. To capture on another adapter, start the app with `--iface`.

While the hotspot is off the page shows a pause sign ("Hotspot is off") instead of the
dashboard. It checks again every 3 seconds and starts capturing by itself once the hotspot is
on. Windows turns Mobile hotspot off by itself when no device has been connected for a while.

Administrator rights are not needed, as long as Npcap was installed without the
"Restrict Npcap driver's access to Administrators only" option. If it was, run the app from
an administrator PowerShell.

A phone appears as soon as it sends traffic. A phone that sends nothing for 2 minutes is shown as
not connected and its clock stops. Only what the phone sends counts: packets the PC keeps sending
to an address after its phone left (pings, discovery) do not keep it connected. Windows' own
"Devices connected" number in the hotspot settings comes from Windows, not from NetScreen.

## The dashboard

One dark theme only: black background, Matrix green interface, one fixed color per app
(YouTube red, Social media pink, Messaging indigo, Gaming amber, Idle grey).

- **Start screen** (first launch): the NetScreen logo and **Start monitoring**.
- **Pause screen**: shown instead of the dashboard when the hotspot is off ("Hotspot is off"),
  when capture cannot start ("Cannot capture"), or when the page loses the app ("NetScreen is
  not running"). It goes away by itself once the cause is gone.
- **Top bar**: the logo, one phone icon per phone (green = online, red = over a limit, dim =
  offline; click to jump to it), the total time today, **Limits** and **Demo**. During a demo it
  names the recording and offers **Back to live**.
- **Phone rows**: the phone's name (click to rename), the logo of the app in use now, and the
  traffic of the last two minutes, one bar per second (download above the line, upload below, colored by the app its
  10-second window was labeled as). Below, the time per app for the apps this phone has used,
  each keyed by its logo, against its limit.
- **Demo** dialog: pick a recording (names like `youtube__plain__doruk-samsung__...` are shown as
  app, phone, condition and date) and a speed: 1×, 5×, 20× or instant. Leaving the demo clears
  its phones.
- **Limits** dialog: minutes per app for every phone, with presets. When a phone passes a limit,
  a red bar names the phone and the app. **Reset app times** sets every phone's times back to
  zero.
- A note at the bottom says when no model is loaded.

Limits and phone names are saved in `%APPDATA%\NetScreen\settings.json`
(`~/.config/NetScreen/settings.json` on Linux/macOS).

> Python from the Microsoft Store writes `%APPDATA%` into its own sandbox, so while you run the
> app from source with that Python the file is under
> `%LOCALAPPDATA%\Packages\PythonSoftwareFoundation.Python.3.12_...\LocalCache\Roaming\NetScreen`.

## How it works

| File | Role |
|---|---|
| `netscreen_app.py` | entry point, command-line options |
| `server.py` | local HTTP server: the page and the JSON API, settings |
| `sources.py` | `LiveSource` (hotspot through Npcap) and `ReplaySource` (saved capture) |
| `pcap.py` | small `ctypes` wrapper around Npcap's `wpcap.dll` / libpcap |
| `engine.py` | per-phone 10-second windows, labels, connection mode, time per app, limit alerts |
| `quic.py` | server names from QUIC Initial packets |
| `web/` | dashboard source: React + TypeScript + Tailwind, built with Vite |
| `ui/` | the built dashboard (output of `npm run build` in `web/`), served by `server.py` |

Every phone (`192.168.137.x`) gets its own stream of 10-second windows. A window's features come
from `window_features` in `models/netscreen.py`, the same function used in training, so the app
computes exactly what the model learned from.

Each window is labeled with **rule B** of the Auto experiment in `models/netscreen_v2.py`: the
model's label if its confidence is at least 0.8, else the app named by a plain DNS answer from
the last 60 s, else the app named by a TLS server name (SNI) from the last 60 s, else the model's
label. During the first 60 s of a phone the model's label is used. The app imports the rule from
`models/`; it only collects the inputs live. The connection mode (normal, encrypted DNS, VPN) from
the frozen final detector in the same file, and which method gave each label (ML, DNS, SNI), are
in `/api/state` (`mode`, `method`) but not shown on the page.

What the page shows:

- TikTok and Instagram are one category, **Social media** (the model keeps its 6 classes). When
  the model is at least 0.8 sure of one of them, a small "likely TikTok" / "likely Instagram"
  line names it.
- Time per app and limits use these categories (YouTube, Social media, Messaging, Gaming).
  The headline is the most common label of the last three windows. Idle time is not counted
  against any limit.

Server names are read the way NFStream reads them in training: from the TLS ClientHello over TCP,
and from QUIC Initial packets (`quic.py`), whose handshake is encrypted with keys derived from the
packet's own connection ID. Nothing after the handshake can be decrypted or is looked at.

### Changing the dashboard

The built page in `app/ui` is committed, so running the app needs only Python. To change the
dashboard you need [Node.js](https://nodejs.org) 20 or newer:

```powershell
cd app\web
npm install
npm run dev      # http://localhost:5173 with hot reload; /api goes to the app on :8765
npm run build    # writes app\ui; commit it together with the source change
```

Run `python app\netscreen_app.py --no-browser` at the same time so `npm run dev` has data.
The page loads nothing from the internet (the font is bundled).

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

## Installer

`packaging\build.ps1` builds `packaging\Output\NetScreen-Setup-<version>.exe`, a normal Windows
setup that needs no Python on the target PC:

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Version 1.0.0
```

It needs the `.venv` from Setup plus `pip install pyinstaller`, [Inno Setup 6](https://jrsoftware.org/isinfo.php)
and `app\model\model.joblib`. PyInstaller (`packaging\netscreen.spec`) puts the app, the built
page and the model into `packaging\dist\NetScreen`, then Inno Setup (`packaging\netscreen.iss`)
packs that folder. `-WithDemos` also packs the `.pcapng` files of `data\raw` for the Replay list.

- Setup installs for the current user (no admin rights) and adds a Start menu entry.
- Npcap is not inside the setup: its free licence does not allow redistribution. When Npcap is
  missing, setup offers to download the official installer from npcap.com and opens it; the user
  finishes Npcap's own wizard. Uninstalling NetScreen leaves Npcap installed.
- NetScreen opens as its own window (pywebview on Microsoft WebView2, which Windows 10/11 has);
  there is no console and no browser. Closing the window quits it. Starting it again while it
  runs brings the open window to the front. If port 8765 is taken by something else, it uses a
  free port. What it prints goes to
  `%LOCALAPPDATA%\NetScreen\netscreen.log`.
- `packaging\netscreen.ico` is drawn by `packaging\make_icon.py` from the logo.

## The model file

The app expects the training side to save:

```python
joblib.dump({"model": m, "classes": list(m.classes_), "columns": cols},
            "app/model/model.joblib", compress=3)
```

`m` must have `predict_proba`; `cols` are the feature columns in training order (from
`feature_columns` in `models/netscreen.py`). An optional `"trained_on"` string is shown in the
state. Model files are git-ignored.
