"""Where packets come from: the live hotspot, or a saved recording played back."""

import threading
import time

import dpkt

from pcap import LiveCapture, PcapError

LIVE_LAG_S = 0.5  # close a live window this long after it ends, so late packets still land in it


class Source(threading.Thread):
    def __init__(self, engine):
        super().__init__(daemon=True)
        self.engine = engine
        self._stop_event = threading.Event()
        self.error = None
        self.done = False
        self.packets = 0

    def stop(self):
        self._stop_event.set()

    @property
    def stopping(self):
        return self._stop_event.is_set()

    def info(self):
        return {"kind": self.kind, "running": self.is_alive(), "done": self.done, "error": self.error, "packets": self.packets}


class LiveSource(Source):
    kind = "live"

    def __init__(self, engine, iface, label=None, bpf=None):
        super().__init__(engine)
        self.iface = iface
        self.label = label or iface
        self.bpf = bpf if bpf is not None else f"ip and net {engine.subnet}0/24"

    def run(self):
        try:
            cap = LiveCapture(self.iface, bpf=self.bpf)
        except PcapError as e:
            self.error = str(e)
            self.done = True
            return
        try:
            last_tick = 0.0
            while not self.stopping:
                pkt = cap.next()
                if pkt is not None:
                    ts, frame_len, buf = pkt
                    self.engine.feed(ts, frame_len, buf, cap.linktype)
                    self.packets += 1
                now = time.time()
                if now - last_tick >= 0.25:
                    self.engine.advance(now - LIVE_LAG_S)
                    last_tick = now
        except Exception as e:  # pragma: no cover - surfaced in the UI
            self.error = str(e)
        finally:
            cap.close()
            self.done = True

    def info(self):
        return {**super().info(), "iface": self.iface, "label": self.label}


class ReplaySource(Source):
    """Plays a .pcap/.pcapng back at `speed` times real time (speed 0 = as fast as possible)."""

    kind = "replay"

    def __init__(self, engine, path, speed=1.0, loop=False):
        super().__init__(engine)
        self.path = str(path)
        self.speed = float(speed)
        self.loop = loop
        self.progress = 0.0

    def run(self):
        try:
            while True:
                self._play_once()
                if not self.loop or self.stopping:
                    break
                self.engine.reset()
        except Exception as e:  # pragma: no cover - surfaced in the UI
            self.error = str(e)
        finally:
            self.done = True

    def _play_once(self):
        with open(self.path, "rb") as fh:
            head = fh.read(4)
            fh.seek(0)
            reader = dpkt.pcapng.Reader(fh) if head == b"\x0a\x0d\x0d\x0a" else dpkt.pcap.Reader(fh)
            link = reader.datalink()
            first = None
            wall0 = time.time()
            last_ts = None
            for ts, buf in reader:
                if self.stopping:
                    return
                ts = float(ts)
                if first is None:
                    first = ts
                if self.speed > 0:
                    due = wall0 + (ts - first) / self.speed
                    # sleep in small steps so windows keep closing during quiet stretches
                    while not self.stopping:
                        gap = due - time.time()
                        if gap <= 0:
                            break
                        time.sleep(min(gap, 0.2))
                        self.engine.advance(first + (time.time() - wall0) * self.speed)
                self.engine.feed(ts, len(buf), buf, link)
                self.packets += 1
                self.progress = ts - first
                last_ts = ts
            if last_ts is not None:
                self.engine.advance(last_ts + self.engine.window_s)  # close the final window

    def info(self):
        return {**super().info(), "file": self.path, "speed": self.speed, "position_s": round(self.progress, 1)}
