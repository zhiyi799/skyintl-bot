"""OneBot v11 反向 WebSocket 客户端(自己实现,不引框架)。

只实现机器人真正用得上的那一小块:
- 收 message(私聊/群聊 @@)
- 发 send_private_msg / send_group_msg
- 心跳 + 断线重连(指数退避)
- 同一 QQ 用户的指令串行,不同用户并发

NapCat / LLOneBot / go-cqhttp 都支持「反向 WS」,填 ws://<本机>:<端口>/onebot/v11/ws 即可。
"""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Awaitable, Callable

import websockets

Handler = Callable[[dict[str, Any]], Awaitable[None]]


class OneBot:
    def __init__(self, cfg: dict, on_message: Handler):
        ob = cfg.get("onebot", {})
        self.host = ob.get("host", "0.0.0.0")
        self.port = int(ob.get("port", 6700))
        self.path = ob.get("path", "/onebot/v11/ws")
        self.token = ob.get("token") or ""
        self.self_id = str(ob.get("self_id") or "")
        self.on_message = on_message
        self._ws: Any = None
        self._echo = 0
        self._waiters: dict[str, asyncio.Future] = {}
        self.connected = False

    # ── 服务端 ──────────────────────────────────────────────
    async def serve(self) -> None:
        async def handle(ws):
            if self.token:
                hdr = dict(ws.request_headers)
                got = hdr.get("authorization", "") or hdr.get("access_token", "")
                if self.token not in got:
                    await ws.close(code=1008, reason="bad token")
                    return
            self._ws = ws
            self.connected = True
            print(f"[onebot] 已连接: {ws.remote_address}", flush=True)
            try:
                async for raw in ws:
                    try:
                        evt = json.loads(raw)
                    except Exception:
                        continue
                    asyncio.create_task(self._dispatch(evt))
            finally:
                self.connected = False
                self._ws = None
                print("[onebot] 断开,等重连", flush=True)

        print(f"[onebot] 反向 WS 监听 ws://{self.host}:{self.port}{self.path}", flush=True)
        async with websockets.serve(handle, self.host, self.port, ping_interval=30,
                                    max_size=8 * 1024 * 1024):
            await asyncio.Future()

    async def _dispatch(self, evt: dict[str, Any]) -> None:
        if "echo" in evt and evt["echo"] in self._waiters:
            fut = self._waiters.pop(evt["echo"])
            if not fut.done():
                fut.set_result(evt)
            return
        if evt.get("post_type") == "message":
            try:
                await self.on_message(evt)
            except Exception as e:  # 单条消息出错不能带崩整个连接
                print(f"[onebot] 处理消息出错: {e!r}", flush=True)

    # ── 调用面 ──────────────────────────────────────────────
    async def call(self, action: str, params: dict[str, Any] | None = None,
                   timeout: float = 15.0) -> dict[str, Any]:
        ws = self._ws
        if ws is None:
            return {"status": "failed", "retcode": -1, "msg": "bot 还没连上 QQ 网关"}
        self._echo += 1
        echo = f"zaka-{self._echo}-{int(time.time() * 1000)}"
        fut = asyncio.get_event_loop().create_future()
        self._waiters[echo] = fut
        try:
            await ws.send(json.dumps({"action": action, "params": params or {}, "echo": echo},
                                     ensure_ascii=False))
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            return {"status": "failed", "retcode": -2, "msg": "网关超时"}
        finally:
            self._waiters.pop(echo, None)

    async def reply(self, evt: dict[str, Any], text: str) -> dict[str, Any]:
        """按原事件回到原会话。"""
        if evt.get("message_type") == "group":
            return await self.call("send_group_msg", {
                "group_id": evt.get("group_id"),
                "message": _segments(evt, text),
            })
        return await self.call("send_private_msg", {
            "user_id": evt.get("user_id"),
            "message": _segments(evt, text),
        })

    async def private(self, user_id: int | str, text: str) -> dict[str, Any]:
        return await self.call("send_private_msg", {
            "user_id": int(user_id), "message": text,
        })


def _segments(evt: dict[str, Any], text: str) -> list[dict[str, Any]]:
    """群聊里带上 @ 回到发指令的人,私聊纯文本。"""
    if evt.get("message_type") == "group":
        return [{"type": "at", "data": {"qq": str(evt.get("user_id"))}},
                {"type": "text", "data": {"text": " " + text}}]
    return [{"type": "text", "data": {"text": text}}]
