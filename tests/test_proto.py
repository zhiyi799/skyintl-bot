#!/usr/bin/env python3
"""协议层单测:帧编解码 / 流式拆帧 / 线格式 / 消息表编解码。不联网。"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from skybot_intl.proto import schema, wire  # noqa: E402
from skybot_intl.proto.frame import (  # noqa: E402
    F_COMPRESSED, Frame, FrameDecoder, ProtocolError,
)

ok = fail = 0


def check(name: str, cond: bool, extra: str = "") -> None:
    global ok, fail
    if cond:
        ok += 1
        print(f"[OK ] {name}")
    else:
        fail += 1
        print(f"[BAD] {name} {extra}")


def t_frame() -> None:
    f = Frame(0x31, 7, b"hello")
    raw = f.encode()
    g = Frame.decode(raw)
    check("帧往返:类型", g.type == 0x31)
    check("帧往返:序号", g.seq == 7)
    check("帧往返:载荷", g.decoded_payload() == b"hello")

    big = Frame(0x40, 1, b"a" * 4096).compact()
    check("大包自动压缩", bool(big.flags & F_COMPRESSED) and len(big.payload) < 4096)
    check("压缩包解回来一致", Frame.decode(big.encode()).decoded_payload() == b"a" * 4096)

    bad = bytearray(raw)
    bad[-1] ^= 0xFF
    try:
        Frame.decode(bytes(bad))
        check("CRC 校验拒绝坏包", False)
    except ProtocolError:
        check("CRC 校验拒绝坏包", True)

    d = FrameDecoder()
    blob = Frame(0x31, 1, b"one").encode() + Frame(0x32, 2, b"two").encode()
    d.feed(blob[:20])  # 半包
    check("半包不吐帧", d.next() is None)
    d.feed(blob[20:])
    a, b = d.next(), d.next()
    check("拆包:第一帧", a is not None and a.decoded_payload() == b"one")
    check("拆包:第二帧", b is not None and b.payload == b"two")
    check("拆包:粘包拆净", d.next() is None)


def t_wire() -> None:
    cases = [0, 1, 127, 128, 300, 2 ** 21 - 1]
    good = True
    for v in cases:
        b = wire._varint(v)
        got, p = wire._read_varint(b, 0)
        good = good and got == v and p == len(b)
    check("varint 往返", good)

    m = wire.Msg("t", 1)
    m.f(1, "id", "string").f(2, "n", "int32").f(3, "on", "bool") \
     .f(4, "tags", "string", repeated=True).f(5, "u", "uint32")
    data = {"id": "p1", "n": 42, "on": True, "tags": ["a", "b"], "u": 4294967295}
    check("消息编码往返", wire.decode(m, wire.encode(m, data)) == data)
    check("空字段不落盘", wire.decode(m, wire.encode(m, {"id": "", "n": 0})) == {"id": "", "n": 0})


def t_schema() -> None:
    req = schema.TABLE.req("login")
    check("消息表有 login", req is not None)
    resp = schema.TABLE.resp_of("login")
    check("login 有配对回包", resp is not None)

    payload = {"device_id": "dev-1", "platform": "ios", "app_version": "0.27.6"}
    got = wire.decode(req, wire.encode(req, payload))
    check("login 请求编解码", got.get("device_id") == "dev-1" and got.get("app_version") == "0.27.6")

    mism = [n for n, m in schema.TABLE.logical.items() if m.type > 0xFFFF]
    check("消息号都在 16 位内", not mism, str(mism[:3]))
    dups = len(schema.TABLE.by_type) != len(schema.TABLE.logical)
    check("消息号不冲突", not dups)
    bad_resp = [n for n in schema.TABLE.logical
                if n.endswith(".resp") and n[:-5] not in schema.TABLE.logical]
    check("回包都有对应请求", not bad_resp, str(bad_resp[:3]))
    print(f"     消息定义 {len(schema.TABLE.logical)} 条")


def main() -> int:
    t_frame()
    t_wire()
    t_schema()
    print(f"\n结果:{ok} 通过 / {fail} 失败")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
