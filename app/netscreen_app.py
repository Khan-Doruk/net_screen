#!/usr/bin/env python3
"""NetScreen app: which app is each phone on the hotspot using, from traffic shape only.

    python app/netscreen_app.py                      # opens the window, pick Live or Replay there
    python app/netscreen_app.py --browser            # the dashboard in the default browser instead
    python app/netscreen_app.py --no-browser         # only the local server, e.g. for npm run dev
    python app/netscreen_app.py --live               # start on the hotspot right away
    python app/netscreen_app.py --replay data/raw/tiktok__plain__doruk-samsung__20261110-052134.pcapng --speed 5
"""

import argparse
import ctypes
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from engine import REPO_ROOT, Engine, load_model  # noqa: E402
from server import App, serve  # noqa: E402

DEFAULT_MODEL = HERE / "model" / "model.joblib"
ICON = HERE.parent / "packaging" / "netscreen.ico"  # running from source; the built exe carries its own icon
TITLE = "NetScreen"


def data_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.join(Path.home(), ".local", "share")
    d = Path(base) / "NetScreen"
    d.mkdir(parents=True, exist_ok=True)
    return d


def log_to_file():
    """The installed app has no console: keep what it prints in netscreen.log in data_dir()."""
    if sys.stdout is None or sys.stderr is None:
        path = data_dir() / "netscreen.log"
        # append, so a second start does not wipe the log of the one that runs; start over past 1 MB
        mode = "a" if path.exists() and path.stat().st_size < 1_000_000 else "w"
        log = open(path, mode, buffering=1, encoding="utf-8")
        print(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')}", file=log)
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log


def show_running_window():
    """Bring the window of the NetScreen that is already running to the front. False if there is none."""
    if os.name != "nt":
        return False
    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(None, TITLE)
    if not hwnd:
        return False
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE, in case it is minimized
    user32.SetForegroundWindow(hwnd)
    return True


def dark_title_bar():
    """Black title bar to match the dashboard (Windows 11; older Windows ignores it)."""
    if os.name != "nt":
        return
    hwnd = ctypes.windll.user32.FindWindowW(None, TITLE)
    dwm = ctypes.windll.dwmapi
    for attribute, value in ((20, 1), (35, 0x000000), (36, 0x41FF00)):  # dark mode, caption black, caption text green (0x00BBGGRR)
        v = ctypes.c_int(value)
        dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(v), ctypes.sizeof(v))


def open_window(url):
    """The dashboard in its own window (WebView2 through pywebview). False if that is not available."""
    try:
        import webview
    except ImportError:
        return False
    window = webview.create_window(TITLE, url, width=1280, height=840, min_size=(800, 560), background_color="#000000", text_select=True)
    window.events.shown += dark_title_bar
    try:
        webview.start(private_mode=False, storage_path=str(data_dir() / "webview"), icon=str(ICON) if ICON.exists() else None)
    except Exception as e:  # no WebView2 runtime
        print(f"No app window ({e}); using the browser.")
        return False
    return True


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", type=Path, default=DEFAULT_MODEL, help="model.joblib from the training side")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--live", action="store_true", help="start capturing on the hotspot immediately")
    p.add_argument("--iface", help="capture interface (default: the one with 192.168.137.1)")
    p.add_argument("--replay", type=Path, help="play a saved .pcapng instead of live traffic")
    p.add_argument("--speed", type=float, default=1.0, help="replay speed, e.g. 5 = five times faster")
    p.add_argument("--recordings", type=Path, default=REPO_ROOT / "data" / "raw", help="folder offered in the Replay list")
    p.add_argument("--browser", action="store_true", help="open the dashboard in the default browser, not in its own window")
    p.add_argument("--no-browser", action="store_true", help="do not open any window, only run the server")
    args = p.parse_args()
    log_to_file()

    model = None
    if args.model.exists():
        model = load_model(args.model)
        print(f"Model: {args.model} ({', '.join(model['classes'])})")
    else:
        print(f"No model at {args.model}: traffic is shown, but not labeled.")

    url = f"http://127.0.0.1:{args.port}/"
    engine = Engine(model)
    app = App(engine, [args.recordings, HERE / "samples"])
    try:
        server = serve(app, args.port)
    except OSError:
        if not args.no_browser and show_running_window():
            print("NetScreen is already open: brought its window to the front.")
            return
        if args.no_browser or args.browser:
            print(f"Port {args.port} is taken, maybe by NetScreen that is already running: {url}")
            if args.browser:
                webbrowser.open(url)
            return
        # Taken by something with no NetScreen window (another program, or NetScreen started
        # with --no-browser): run on a free port, still in our own window, never in the browser.
        server = serve(app, 0)
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        print(f"Port {args.port} is taken; using {url}")

    try:
        if args.replay:
            app.start_replay(args.replay, args.speed)
        elif args.live or args.iface:
            app.start_live(args.iface)
    except Exception as e:  # e.g. no hotspot yet: open anyway, Start in the window tries again
        print(f"Could not start: {e}")

    print(f"NetScreen is running at {url}")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        if not args.no_browser and not args.browser and open_window(url):
            return  # the window was closed: quit
        if not args.no_browser:
            webbrowser.open(url)
        print("Press Ctrl+C to quit.")
        while True:
            time.sleep(1)  # Ctrl+C cannot break an Event.wait() on Windows
    except KeyboardInterrupt:
        pass
    finally:
        app.stop()
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
