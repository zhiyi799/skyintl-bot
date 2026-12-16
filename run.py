#!/usr/bin/env python3
"""SkyBot 启动器:加载配置 → 起机器人 → 挂 OneBot 反向 WS。

  python run.py                     # 用 config.json
  python run.py --config my.json
  python run.py --check             # 只检查配置和依赖,不起服务
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys

from skybot_intl.bot import SkyBot, load_config


def _check(cfg: dict) -> int:
    ob = cfg.get("onebot") or {}
    game = cfg.get("game") or {}
    print("配置自检")
    print(f"  QQ 网关监听   ws://{ob.get('host', '0.0.0.0')}:{ob.get('port', 6700)}"
          f"{ob.get('path', '/onebot/v11/ws')}")
    print(f"  游戏口         {game.get('host', '127.0.0.1')}:{game.get('port', 44301)}")
    print(f"  账号站         {(cfg.get('auth') or {}).get('base', '(默认线上)')}")
    print(f"  管理员 QQ      {', '.join(str(x) for x in (cfg.get('permissions') or {}).get('admins', [])) or '(没配)'}")
    print(f"  玩家库         {(cfg.get('storage') or {}).get('db', 'sky.db')}")
    return 0


async def _run(cfg: dict) -> None:
    bot = SkyBot(cfg)
    print(f"[bot] 已登记指令 {len(bot.router_commands())} 条", flush=True)
    try:
        await bot.run()
    finally:
        await bot.close()


def main() -> int:
    p = argparse.ArgumentParser("skybot")
    p.add_argument("--config", default="config.json")
    p.add_argument("--check", action="store_true")
    args = p.parse_args()

    if not os.path.exists(args.config):
        print(f"找不到配置文件 {args.config}，先把 config.example.json 复制成 {args.config} 再改。")
        return 2
    cfg = load_config(args.config)
    if args.check:
        return _check(cfg)
    try:
        asyncio.run(_run(cfg))
    except KeyboardInterrupt:
        print("\n[bot] 收到中断，退出", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
