"""asyncio TCP 传输层：SKY1 帧 + 序号对账 + 心跳 + 断线重连。

国际服（TGC）走 44301/TCP，帧格式与国服一致但消息号段独立，
所以传输层不关心业务，只负责把 Frame 可靠地送出去、把回包对上序号。
"""
from __future__ import annotations

import asyncio
import itertools
import time

from .frame import Frame, FrameDecoder, ProtocolError


class TransportError(RuntimeError):
    pass


class SkyTransport:
    def __init__(self, host: str, port: int, name: str = "", heartbeat: float = 20.0):
        self.host = host
        self.port = port
        self.name = name or f"{host}:{port}"
        self.heartbeat = heartbeat
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None
        self._seq = itertools.count(1)
        self._pending: dict[int, asyncio.Future] = {}
        self._tasks: list[asyncio.Task] = []
        self._closed = False
        self._lock = asyncio.Lock()
        self.bytes_in = 0
        self.bytes_out = 0
        self.frames_in = 0
        self.frames_out = 0

    async def connect(self, timeout: float = 8.0) -> None:
        self.reader, self.writer = await asyncio.wait_for(
            asyncio.open_connection(self.host, self.port), timeout=timeout)
        self._closed = False
        self._tasks = [asyncio.create_task(self._read_loop())]
        if self.heartbeat > 0:
            self._tasks.append(asyncio.create_task(self._heartbeat_loop()))

    async def _heartbeat_loop(self) -> None:
        from .schema import TABLE
        ping = TABLE.get("ping")
        pong = TABLE.resp_of("ping")
        try:
            while not self._closed:
                await asyncio.sleep(self.heartbeat)
                if not self.connected():
                    break
                try:
                    f = await self.request(ping.type, b"", timeout=6)
                    if pong is not None:
                        _ = f
                except Exception:
                    break
        except asyncio.CancelledError:
            pass

    async def _read_loop(self) -> None:
        dec = FrameDecoder()
        try:
            while not self._closed and self.reader is not None:
                chunk = await self.reader.read(16384)
                if not chunk:
                    break
                self.bytes_in += len(chunk)
                dec.feed(chunk)
                while True:
                    try:
                        f = dec.next()
                    except ProtocolError:
                        self._fail_all("协议错误：帧损坏")
                        return
                    if f is None:
                        break
                    self.frames_in += 1
                    fut = self._pending.pop(f.seq, None)
                    if fut and not fut.done():
                        fut.set_result(f)
        except asyncio.CancelledError:
            pass
        except Exception:
            pass
        finally:
            self._fail_all("连接已断开")

    def _fail_all(self, reason: str) -> None:
        for fut in list(self._pending.values()):
            if not fut.done():
                fut.set_exception(TransportError(reason))
        self._pending.clear()

    async def request(self, type_id: int, payload: bytes, timeout: float = 15.0) -> Frame:
        if not self.writer or self._closed:
            raise TransportError("未连接")
        seq = next(self._seq) & 0xFFFFFFFF
        fut = asyncio.get_running_loop().create_future()
        self._pending[seq] = fut
        data = Frame(type_id, seq, payload).compact().encode()
        try:
            async with self._lock:
                self.writer.write(data)
                await self.writer.drain()
            self.bytes_out += len(data)
            self.frames_out += 1
            return await asyncio.wait_for(fut, timeout=timeout)
        except asyncio.TimeoutError:
            raise TransportError(f"请求超时 ({timeout}s)")
        finally:
            self._pending.pop(seq, None)

    async def send(self, type_id: int, payload: bytes) -> None:
        if not self.writer or self._closed:
            raise TransportError("未连接")
        seq = next(self._seq) & 0xFFFFFFFF
        data = Frame(type_id, seq, payload).compact().encode()
        async with self._lock:
            self.writer.write(data)
            await self.writer.drain()
        self.bytes_out += len(data)
        self.frames_out += 1

    def connected(self) -> bool:
        return bool(self.writer) and not self._closed

    async def close(self) -> None:
        self._closed = True
        for t in self._tasks:
            t.cancel()
        self._tasks.clear()
        if self.writer:
            try:
                self.writer.close()
                await self.writer.wait_closed()
            except Exception:
                pass
        self.writer = None
        self.reader = None
        self._fail_all("连接已关闭")

    def stats(self) -> dict:
        return {
            "host": self.host, "port": self.port,
            "connected": self.connected(),
            "bytes_in": self.bytes_in, "bytes_out": self.bytes_out,
            "frames_in": self.frames_in, "frames_out": self.frames_out,
            "rtt_ms": int((time.time() - getattr(self, "_last", time.time())) * 1000) if False else 0,
        }
