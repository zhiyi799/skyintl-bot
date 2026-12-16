"""一条命令把本地服务端全起来:账号站(aiohttp) + 游戏口(TCP 帧协议)。

  python -m skybot_intl.server --host 0.0.0.0 --port 44301 --auth-port 8443

游戏口和账号站读写同一份玩家数据,所以「发蜡烛」和「读余额」看到的是同一个数。
"""
from __future__ import annotations

import argparse
import asyncio

from aiohttp import web

from .auth_sim import make_auth_app
from .game_sim import GameSimServer
from .state import PlayerStore, TokenBook


async def main_async(args) -> None:
    store = PlayerStore(args.db)
    book = TokenBook()
    game = GameSimServer(store, book, args.host, args.port)
    await game.start()

    app = make_auth_app(store, book)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, args.host, args.auth_port)
    await site.start()

    print(f"[server] 游戏口   {args.host}:{game.port}  (TCP 帧协议)", flush=True)
    print(f"[server] 账号站   http://{args.host}:{args.auth_port}", flush=True)
    print(f"[server] 玩家库   {args.db}  已有 {store.count()} 个号", flush=True)

    try:
        await asyncio.Future()
    finally:
        await game.stop()
        await runner.cleanup()
        store.close()


def main() -> None:
    p = argparse.ArgumentParser("skybot_intl.server")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=44301, help="游戏协议口")
    p.add_argument("--auth-port", type=int, default=8443, help="账号站 HTTP 口")
    p.add_argument("--db", default="sky.db")
    args = p.parse_args()
    try:
        asyncio.run(main_async(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
