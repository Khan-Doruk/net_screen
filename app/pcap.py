"""Minimal live capture through libpcap (Npcap on Windows) with ctypes.

No tshark and no Wireshark: only the Npcap driver (Windows) or libpcap
(Linux/macOS) has to be installed. Packets come back as raw bytes and are
parsed with dpkt, the same way models/netscreen.py reads saved captures.
"""

import ctypes
import ctypes.util
import os
import socket
import sys
from ctypes import POINTER, Structure, c_char, c_char_p, c_int, c_long, c_ubyte, c_uint, c_ushort, c_void_p

PCAP_ERRBUF_SIZE = 256
AF_INET = 2
DLT_EN10MB = 1


class PcapError(RuntimeError):
    pass


class timeval(Structure):
    _fields_ = [("tv_sec", c_long), ("tv_usec", c_long)]


class pcap_pkthdr(Structure):
    _fields_ = [("ts", timeval), ("caplen", c_uint), ("len", c_uint)]


class sockaddr(Structure):
    _fields_ = [("sa_family", c_ushort), ("sa_data", c_ubyte * 14)]


class pcap_addr(Structure):
    pass


pcap_addr._fields_ = [
    ("next", POINTER(pcap_addr)),
    ("addr", POINTER(sockaddr)),
    ("netmask", POINTER(sockaddr)),
    ("broadaddr", POINTER(sockaddr)),
    ("dstaddr", POINTER(sockaddr)),
]


class pcap_if(Structure):
    pass


pcap_if._fields_ = [
    ("next", POINTER(pcap_if)),
    ("name", c_char_p),
    ("description", c_char_p),
    ("addresses", POINTER(pcap_addr)),
    ("flags", c_uint),
]


class bpf_program(Structure):
    _fields_ = [("bf_len", c_uint), ("bf_insns", c_void_p)]


_lib = None


def _load():
    """Load wpcap.dll from the Npcap folder (never an old WinPcap copy) or libpcap."""
    global _lib
    if _lib is not None:
        return _lib
    candidates = []
    if os.name == "nt":
        npcap_dir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "Npcap")
        if os.path.isdir(npcap_dir):
            os.add_dll_directory(npcap_dir)  # Packet.dll sits next to wpcap.dll
            candidates.append(os.path.join(npcap_dir, "wpcap.dll"))
    else:
        found = ctypes.util.find_library("pcap")
        if found:
            candidates.append(found)
        candidates += ["libpcap.so.1", "libpcap.so.0.8", "libpcap.dylib"]
    for name in candidates:
        try:
            lib = ctypes.CDLL(name)
            break
        except OSError:
            continue
    else:
        if os.name == "nt":
            raise PcapError("Npcap is not installed. Install it from https://npcap.com and start NetScreen again.")
        raise PcapError("libpcap was not found. Install it (for example: sudo apt install libpcap0.8).")

    lib.pcap_findalldevs.argtypes = [POINTER(POINTER(pcap_if)), c_char_p]
    lib.pcap_findalldevs.restype = c_int
    lib.pcap_freealldevs.argtypes = [POINTER(pcap_if)]
    lib.pcap_open_live.argtypes = [c_char_p, c_int, c_int, c_int, c_char_p]
    lib.pcap_open_live.restype = c_void_p
    lib.pcap_datalink.argtypes = [c_void_p]
    lib.pcap_datalink.restype = c_int
    lib.pcap_compile.argtypes = [c_void_p, POINTER(bpf_program), c_char_p, c_int, c_uint]
    lib.pcap_compile.restype = c_int
    lib.pcap_setfilter.argtypes = [c_void_p, POINTER(bpf_program)]
    lib.pcap_setfilter.restype = c_int
    lib.pcap_freecode.argtypes = [POINTER(bpf_program)]
    lib.pcap_next_ex.argtypes = [c_void_p, POINTER(POINTER(pcap_pkthdr)), POINTER(POINTER(c_ubyte))]
    lib.pcap_next_ex.restype = c_int
    lib.pcap_geterr.argtypes = [c_void_p]
    lib.pcap_geterr.restype = c_char_p
    lib.pcap_close.argtypes = [c_void_p]
    _lib = lib
    return lib


def _ipv4(sa_ptr):
    if not sa_ptr:
        return None
    sa = sa_ptr.contents
    family = sa.sa_family
    if sys.platform == "darwin":  # BSD sockaddr starts with a length byte
        family >>= 8
    if family != AF_INET:
        return None
    raw = bytes(sa.sa_data)
    return socket.inet_ntoa(raw[2:6])


def list_interfaces():
    """[{name, description, ipv4: [...]}, ...] for every capture interface."""
    lib = _load()
    devs = POINTER(pcap_if)()
    err = ctypes.create_string_buffer(PCAP_ERRBUF_SIZE)
    if lib.pcap_findalldevs(ctypes.byref(devs), err) != 0:
        raise PcapError(err.value.decode(errors="replace"))
    out = []
    node = devs
    while node:
        d = node.contents
        addrs = []
        a = d.addresses
        while a:
            ip = _ipv4(a.contents.addr)
            if ip:
                addrs.append(ip)
            a = a.contents.next
        out.append({
            "name": d.name.decode(errors="replace"),
            "description": (d.description or b"").decode(errors="replace"),
            "ipv4": addrs,
        })
        node = d.next
    if devs:
        lib.pcap_freealldevs(devs)
    return out


def find_hotspot_interface(gateway="192.168.137.1"):
    """The interface that owns the Windows Mobile Hotspot address, or None."""
    for dev in list_interfaces():
        if gateway in dev["ipv4"]:
            return dev
    return None


class LiveCapture:
    """pcap_open_live wrapper: iterate with next() -> (timestamp, frame_len, bytes) or None on timeout."""

    def __init__(self, iface, bpf="", snaplen=65535, timeout_ms=200):
        self.lib = _load()
        err = ctypes.create_string_buffer(PCAP_ERRBUF_SIZE)
        self.handle = self.lib.pcap_open_live(iface.encode(), snaplen, 0, timeout_ms, err)
        if not self.handle:
            raise PcapError(err.value.decode(errors="replace") or f"cannot open {iface}")
        self.linktype = self.lib.pcap_datalink(self.handle)
        if bpf:
            prog = bpf_program()
            if self.lib.pcap_compile(self.handle, ctypes.byref(prog), bpf.encode(), 1, 0xFFFFFFFF) != 0:
                raise PcapError(self._error())
            ok = self.lib.pcap_setfilter(self.handle, ctypes.byref(prog))
            self.lib.pcap_freecode(ctypes.byref(prog))
            if ok != 0:
                raise PcapError(self._error())
        self._hdr = POINTER(pcap_pkthdr)()
        self._data = POINTER(c_ubyte)()

    def _error(self):
        return self.lib.pcap_geterr(self.handle).decode(errors="replace")

    def next(self):
        rc = self.lib.pcap_next_ex(self.handle, ctypes.byref(self._hdr), ctypes.byref(self._data))
        if rc == 1:
            h = self._hdr.contents
            ts = h.ts.tv_sec + h.ts.tv_usec / 1e6
            return ts, h.len, ctypes.string_at(self._data, h.caplen)
        if rc == 0:
            return None
        if rc == -2:
            raise EOFError
        raise PcapError(self._error())

    def close(self):
        if self.handle:
            self.lib.pcap_close(self.handle)
            self.handle = None
