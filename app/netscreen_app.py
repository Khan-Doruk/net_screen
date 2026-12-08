#!/usr/bin/env python3
"""NetScreen app: which app is each phone on the hotspot using, from traffic shape only.

    python app/netscreen_app.py                      # opens the window, pick Live or Replay there
    python app/netscreen_app.py --live               # start on the hotspot right away
    python app/netscreen_app.py --replay data/raw/tiktok__plain__doruk-samsung__20261110-052134.pcapng --speed 5
"""

import argparse
import sys
import threading
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from engine import REPO_ROOT, Engine, load_model  # noqa: E402
from server import App, serve  # noqa: E402

DEFAULT_MODEL = HERE / "model" / "model.joblib"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", type=Path, default=DEFAULT_MODEL, help="model.joblib from the training side")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--live", action="store_true", help="start capturing on the hotspot immediately")
    p.add_argument("--iface", help="capture interface (default: the one with 192.168.137.1)")
    p.add_argument("--replay", type=Path, help="play a saved .pcapng instead of live traffic")
    p.add_argument("--speed", type=float, default=1.0, help="replay speed, e.g. 5 = five times faster")
    p.add_argument("--recordings", type=Path, default=REPO_ROOT / "data" / "raw", help="folder offered in the Replay list")
    p.add_argument("--no-browser", action="store_true", help="do not open the window")
    args = p.parse_args()

    model = None
    if args.model.exists():
        model = load_model(args.model)
        print(f"Model: {args.model} ({', '.join(model['classes'])})")
    else:
        print(f"No model at {args.model}: traffic is shown, but not labeled.")

    engine = Engine(model)
    app = App(engine, [args.recordings, HERE / "samples"])
    server = serve(app, args.port)
    url = f"http://127.0.0.1:{args.port}/"

    if args.replay:
        app.start_replay(args.replay, args.speed)
    elif args.live or args.iface:
        app.start_live(args.iface)

    print(f"NetScreen is running at {url}  (Ctrl+C to quit)")
    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.stop()
        server.server_close()


if __name__ == "__main__":
    main()
