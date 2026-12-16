"""protobuf wire format 编解码（不依赖 protoc）。"""
from __future__ import annotations

from typing import Any

from .frame import ProtocolError


def _varint(v: int) -> bytes:
    v &= 0xFFFFFFFFFFFFFFFF
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _read_varint(buf: bytes, p: int) -> tuple[int, int]:
    r = 0
    shift = 0
    while True:
        if p >= len(buf):
            raise ProtocolError("varint eof")
        b = buf[p]
        p += 1
        r |= (b & 0x7F) << shift
        if not (b & 0x80):
            return r, p
        shift += 7
        if shift > 63:
            raise ProtocolError("varint too long")


# 类型名 -> wire type
WIRE_TYPE = {
    "int32": 0, "int64": 0, "uint32": 0, "uint64": 0, "bool": 0,
    "sint32": 0, "sint64": 0,
    "fixed64": 1,
    "string": 2, "bytes": 2, "msg": 2,
    "fixed32": 5,
}


class Field:
    __slots__ = ("num", "name", "type", "repeated", "msg")

    def __init__(self, num: int, name: str, type_: str, repeated: bool = False, msg=None):
        self.num = num
        self.name = name
        self.type = type_
        self.repeated = repeated
        self.msg = msg


class Msg:
    def __init__(self, name: str, type_id: int):
        self.name = name
        self.type = type_id
        self.fields: list[Field] = []
        self.by_num: dict[int, Field] = {}
        self.by_name: dict[str, Field] = {}

    def f(self, num: int, name: str, type_: str, repeated: bool = False, msg=None) -> "Msg":
        fd = Field(num, name, type_, repeated, msg)
        self.fields.append(fd)
        self.by_num[num] = fd
        self.by_name[name] = fd
        return self


def encode(msg: Msg, data: dict[str, Any]) -> bytes:
    out = bytearray()
    for fd in msg.fields:
        if fd.name not in data or data[fd.name] is None:
            continue
        v = data[fd.name]
        vals = v if fd.repeated else [v]
        for item in vals:
            out += _encode_one(fd, item)
    return bytes(out)


def _encode_one(fd: Field, v: Any) -> bytes:
    t = fd.type
    if t in ("int32", "int64", "uint32", "uint64", "bool"):
        return _varint(fd.num << 3) + _varint(int(v))
    if t == "sint32":
        n = int(v)
        return _varint(fd.num << 3) + _varint((n << 1) ^ (n >> 31))
    if t == "sint64":
        n = int(v)
        return _varint(fd.num << 3) + _varint((n << 1) ^ (n >> 63))
    if t == "fixed32":
        import struct
        return _varint((fd.num << 3) | 5) + struct.pack("<I", int(v) & 0xFFFFFFFF)
    if t == "fixed64":
        import struct
        return _varint((fd.num << 3) | 1) + struct.pack("<Q", int(v) & 0xFFFFFFFFFFFFFFFF)
    if t == "string":
        b = str(v).encode("utf-8")
        return _varint((fd.num << 3) | 2) + _varint(len(b)) + b
    if t == "bytes":
        b = bytes(v)
        return _varint((fd.num << 3) | 2) + _varint(len(b)) + b
    if t == "msg":
        b = encode(fd.msg, v)
        return _varint((fd.num << 3) | 2) + _varint(len(b)) + b
    raise ProtocolError(f"unsupported type {t}")


def decode(msg: Msg, buf: bytes) -> dict[str, Any]:
    out: dict[str, Any] = {}
    p = 0
    n = len(buf)
    while p < n:
        tag, p = _read_varint(buf, p)
        num = tag >> 3
        wt = tag & 7
        fd = msg.by_num.get(num)
        if fd is None:
            p = _skip(buf, p, wt)
            continue

        if fd.type in ("int32", "int64", "uint32", "uint64", "bool"):
            v, p = _read_varint(buf, p)
            if fd.type == "bool":
                v = bool(v)
            elif fd.type == "int32":
                v &= 0xFFFFFFFF
                if v >= 1 << 31:
                    v -= 1 << 32
            elif fd.type == "uint32":
                v &= 0xFFFFFFFF
            else:  # int64 / uint64：varint 本身就是无符号 64 位
                v &= 0xFFFFFFFFFFFFFFFF
        elif fd.type in ("sint32", "sint64"):
            raw, p = _read_varint(buf, p)
            v = (raw >> 1) ^ -(raw & 1)
        elif fd.type == "fixed32":
            import struct
            v = struct.unpack("<I", buf[p:p + 4])[0]
            p += 4
        elif fd.type == "fixed64":
            import struct
            v = struct.unpack("<Q", buf[p:p + 8])[0]
            p += 8
        elif fd.type in ("string", "bytes", "msg"):
            ln, p = _read_varint(buf, p)
            chunk = buf[p:p + ln]
            p += ln
            if len(chunk) != ln:
                raise ProtocolError("short length-delimited")
            if fd.type == "string":
                v = chunk.decode("utf-8", "replace")
            elif fd.type == "bytes":
                v = chunk
            else:
                v = decode(fd.msg, chunk)
                if fd.repeated:
                    out.setdefault(fd.name, []).append(v)
                    continue
                out[fd.name] = v
                continue
        else:
            p = _skip(buf, p, wt)
            continue

        if fd.repeated:
            out.setdefault(fd.name, []).append(v)
        else:
            out[fd.name] = v
    return out


def _skip(buf: bytes, p: int, wt: int) -> int:
    if wt == 0:
        _, p = _read_varint(buf, p)
        return p
    if wt == 1:
        return p + 8
    if wt == 2:
        ln, p = _read_varint(buf, p)
        return p + ln
    if wt == 5:
        return p + 4
    raise ProtocolError(f"bad wire type {wt}")
