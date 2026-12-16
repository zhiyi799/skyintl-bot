"""SKY1 帧格式：magic + type + flags + seq + len + crc32 + payload"""
from __future__ import annotations

import struct
import zlib

MAGIC = b"SKY1"
HEADER = 18
MAX_PAYLOAD = 8 * 1024 * 1024
F_COMPRESSED = 0x01


class ProtocolError(RuntimeError):
    pass


class Frame:
    __slots__ = ("type", "flags", "seq", "payload")

    def __init__(self, type_: int, seq: int, payload: bytes = b"", flags: int = 0):
        self.type = type_ & 0xFF
        self.flags = flags & 0xFF
        self.seq = seq & 0xFFFFFFFF
        self.payload = payload or b""

    def compact(self) -> "Frame":
        if len(self.payload) < 256:
            return self
        z = zlib.compress(self.payload, 1)
        if len(z) >= len(self.payload):
            return self
        return Frame(self.type, self.seq, z, self.flags | F_COMPRESSED)

    def encode(self) -> bytes:
        crc = zlib.crc32(self.payload) & 0xFFFFFFFF
        return MAGIC + struct.pack(">BBIII", self.type, self.flags, self.seq, len(self.payload), crc) + self.payload

    def decoded_payload(self) -> bytes:
        if self.flags & F_COMPRESSED:
            return zlib.decompress(self.payload)
        return self.payload

    @staticmethod
    def decode(buf: bytes) -> "Frame":
        if len(buf) < HEADER:
            raise ProtocolError("short frame")
        if buf[:4] != MAGIC:
            raise ProtocolError("bad magic")
        t, flags, seq, ln, crc = struct.unpack(">BBIII", buf[4:HEADER])
        body = buf[HEADER:HEADER + ln]
        if len(body) != ln:
            raise ProtocolError("short payload")
        if (zlib.crc32(body) & 0xFFFFFFFF) != crc:
            raise ProtocolError("crc mismatch")
        return Frame(t, seq, body, flags)


class FrameDecoder:
    """流式拆帧，处理粘包 / 半包。"""

    def __init__(self) -> None:
        self.buf = bytearray()

    def feed(self, data: bytes) -> None:
        self.buf += data

    def next(self) -> Frame | None:
        if len(self.buf) < HEADER:
            return None
        if self.buf[:4] != MAGIC:
            raise ProtocolError("bad magic in stream")
        ln = struct.unpack(">I", self.buf[10:14])[0]
        if ln > MAX_PAYLOAD:
            raise ProtocolError(f"payload too large: {ln}")
        if len(self.buf) < HEADER + ln:
            return None
        raw = bytes(self.buf[:HEADER + ln])
        del self.buf[:HEADER + ln]
        return Frame.decode(raw)
