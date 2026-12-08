"""Server names (SNI) from QUIC Initial packets, the way NFStream / nDPI reads them in training.

A QUIC client's first packets carry the TLS ClientHello, encrypted with keys that anyone can
derive from the packet's own connection ID (RFC 9001, section 5.2). Only that handshake is
decrypted; nothing after it can be, and nothing after it is looked at.

The ClientHello is often split over two Initial packets, and its parts (CRYPTO frames) can come
in any order, so each flow keeps its parts until the server name is found.
"""

import time

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDFExpand
from cryptography.hazmat.primitives import hmac

# version -> (initial salt, label prefix of the key schedule, packet type bits of an Initial)
VERSIONS = {
    0x00000001: (bytes.fromhex("38762cf7f55934b34d179ae6a4c80cadccbb7f0a"), b"quic ", 0),   # QUIC v1
    0x6B3343CF: (bytes.fromhex("0dede3def700a6db819381be6e269dcbf9bd2ed9"), b"quicv2 ", 1),  # QUIC v2
}
MAX_PACKETS = 4      # Initial packets looked at per flow before giving up
MAX_FLOWS = 2048     # flows waiting for the rest of their ClientHello
FLOW_TTL_S = 10.0


def _varint(b, i):
    n = 1 << (b[i] >> 6)
    v = b[i] & 0x3F
    for k in range(1, n):
        v = (v << 8) | b[i + k]
    return v, i + n


def _expand_label(secret, label, length):
    full = b"tls13 " + label
    info = length.to_bytes(2, "big") + bytes([len(full)]) + full + b"\x00"
    return HKDFExpand(hashes.SHA256(), length, info).derive(secret)


def _client_keys(version, dcid):
    salt, prefix, _ = VERSIONS[version]
    h = hmac.HMAC(salt, hashes.SHA256())
    h.update(dcid)
    secret = _expand_label(h.finalize(), b"client in", 32)
    return (_expand_label(secret, prefix + b"key", 16), _expand_label(secret, prefix + b"iv", 12),
            _expand_label(secret, prefix + b"hp", 16))


def client_hello_server_name(hs):
    """The server name in a TLS ClientHello handshake message (no record header), or None.
    Raises IndexError if the message is cut off before the name."""
    if hs[0] != 0x01:
        return None
    i = 4 + 2 + 32  # handshake header, version, random
    i += 1 + hs[i]  # session id
    i += 2 + int.from_bytes(hs[i:i + 2], "big")  # cipher suites
    i += 1 + hs[i]  # compression methods
    end = i + 2 + int.from_bytes(hs[i:i + 2], "big")
    i += 2
    while i < end:
        kind, size = int.from_bytes(hs[i:i + 2], "big"), int.from_bytes(hs[i + 2:i + 4], "big")
        i += 4
        if kind == 0:  # server_name: list length, name type, name length, name
            n = int.from_bytes(hs[i + 3:i + 5], "big")
            if i + 5 + n > len(hs):
                raise IndexError
            return hs[i + 5:i + 5 + n].decode("ascii", "replace") or None
        i += size
    if end > len(hs):
        raise IndexError
    return None


class QuicNames:
    """Feed it the client's UDP payloads to port 443 with the packet time; it returns the server
    name once, when it is known. Finished flows are remembered for FLOW_TTL_S after their last packet."""

    def __init__(self):
        self.flows = {}  # flow key -> {"keys", "parts", "packets", "seen"}

    def feed(self, flow, payload, now=None):
        b = bytes(payload)
        if len(b) < 64 or b[0] & 0xC0 != 0xC0:  # long header, fixed bit
            return None
        version = int.from_bytes(b[1:5], "big")
        if version not in VERSIONS or (b[0] >> 4) & 0x03 != VERSIONS[version][2]:
            return None  # not an Initial packet
        now = time.monotonic() if now is None else now
        st = self.flows.get(flow)
        if st is None:
            if len(self.flows) >= MAX_FLOWS:
                self._prune(now)
            st = self.flows[flow] = {"keys": None, "parts": {}, "packets": 0, "seen": now, "done": False}
        if st["done"]:
            return None  # one name per flow, as NFStream gives one per flow
        st["packets"] += 1
        st["seen"] = now
        try:
            i = 5
            dcid = b[i + 1:i + 1 + b[i]]
            i += 1 + b[i]
            i += 1 + b[i]  # source connection id
            token_len, i = _varint(b, i)
            i += token_len
            length, i = _varint(b, i)
            if st["keys"] is None:
                st["keys"] = (version, _client_keys(version, dcid))
            key, iv, hp = st["keys"][1]
            # header protection
            sample = b[i + 4:i + 20]
            enc = Cipher(algorithms.AES(hp), modes.ECB()).encryptor()
            mask = enc.update(sample) + enc.finalize()
            first = b[0] ^ (mask[0] & 0x0F)
            pn_len = (first & 0x03) + 1
            pn = bytes(x ^ m for x, m in zip(b[i:i + pn_len], mask[1:1 + pn_len]))
            header = bytes([first]) + b[1:i] + pn
            nonce = bytes(x ^ y for x, y in zip(iv, int.from_bytes(pn, "big").to_bytes(12, "big")))
            plain = AESGCM(key).decrypt(nonce, b[i + pn_len:i + length], header)
            # CRYPTO frames hold the ClientHello; padding, ping and ack frames are skipped
            j = 0
            while j < len(plain):
                kind = plain[j]
                if kind in (0x00, 0x01):
                    j += 1
                elif kind in (0x02, 0x03):
                    break  # an ack frame: the rest of this packet is not needed
                elif kind == 0x06:
                    off, j = _varint(plain, j + 1)
                    n, j = _varint(plain, j)
                    st["parts"][off] = plain[j:j + n]
                    j += n
                else:
                    break
        except Exception:
            return self._give_up(flow, st)
        # the ClientHello from offset 0, as far as it is contiguous
        data, off = b"", 0
        while off in st["parts"]:
            part = st["parts"][off]
            data += part
            off += len(part)
            if not part:
                break
        if not data:
            return self._give_up(flow, st)
        try:
            name = client_hello_server_name(data)
        except IndexError:
            return self._give_up(flow, st)  # cut off: wait for the next Initial packet
        self._finish(st)
        return name

    def _give_up(self, flow, st):
        if st["packets"] >= MAX_PACKETS:
            self._finish(st)
        return None

    @staticmethod
    def _finish(st):
        st.update(done=True, parts={}, keys=None)

    def _prune(self, now):
        for k in [k for k, v in self.flows.items() if now - v["seen"] > FLOW_TTL_S]:
            del self.flows[k]
        while len(self.flows) >= MAX_FLOWS:
            self.flows.pop(next(iter(self.flows)))
