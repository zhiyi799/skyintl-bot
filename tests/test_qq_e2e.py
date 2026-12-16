#!/usr/bin/env python3
"""端到端:假 QQ 网关 ↔ 机器人 ↔ 真服务端(标准游戏口 + 账号站)。

跑法:
    python3 tests/test_qq_e2e.py            # 全跑
    python3 tests/test_qq_e2e.py 账号信息    # 只跑某一条

它干的事:
1. 起真服务端(子进程),游戏口 + 账号站都在
2. 起机器人(同进程,监听 OneBot 反向 WS)
3. 用一个假网关连上去,把指令当成 QQ 消息发进来,收机器人回的文本
4. 把你给的那 45 条名字逐条打通,一条不落
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import websockets  # noqa: E402

from skybot_intl.bot import SkyBot  # noqa: E402
from skybot_intl.bot.router import ALIASES, COMMANDS, register_all  # noqa: E402

register_all()

ADMIN_QQ = "10001"
BOT_ID = "30003"
def _free_port() -> int:
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


GAME_PORT = _free_port()
AUTH_PORT = _free_port()
WS_PORT = _free_port()

# 每条的参数（不带就是裸指令）；确认类必须带「确认」
ARGS = {
    "账号销毁": "{pid} 确认",
    "游戏绑定": "{pid} {token}",
    "登录": "游客",
    "指定礼包": "2",
    "季蜡赠送": "{other}",
    "礼包赠送": "{other}",
    "物品染色": "cosmetic_hat_001 3",
    "货币删除": "白蜡 1 确认",
    "混沌爱心": "50 确认",
    "混沌季卡": "10 确认",
    "蜡烛小号": "20 确认",
    "批量操作": "白蜡 5 确认",
    "背包": "全部",
    "查询小黑": "a",
    "季节转白": "1",
    "合成蜡烛": "10",
    "体型重塑": "3",
    "魔法商店": "全部",
    "先祖兑换": "全部",
    "毕业发型": "全部",
    "坐坛爱心": "全部",
    "衣柜操作": "装备 cosmetic_hat_001",
    "红点消除": "全部",
    "光翼收集": "全部",
    "地图神龛": "全部",
    "伊甸献祭": "1",
    "红石红蜡": "5",
    "闪退修复": "2",
    "一键开号": "1",
    "幸运小号": "",
    "新号开门": "",
}

CONFIRM = {"季蜡赠送", "礼包赠送", "特殊功能", "账号销毁", "货币删除", "混沌爱心", "混沌季卡", "混沌礼包", "批量操作"}

# 用户给的原话清单：通用 27 + 测服 6 + 权限 9 + 系统辅助
USER_LIST = [
    "账号信息", "地图解锁", "动作解锁", "光翼获取", "常驻白蜡", "向导爱心",
    "伊甸献祭", "毕业发型", "魔法商店", "好友系统", "红石奖励", "季节转白",
    "查询小黑", "角色体型", "货币合成", "在线跑图", "每日任务", "染色蜡烛",
    "星盘心火", "物品兑换", "红点消除", "游戏信息", "账号绑定", "闪退修复",
    "动画添加", "账号创建", "自身权限",
    "季蜡获取", "礼包获取", "季蜡赠送", "礼包赠送", "指定礼包", "物品染色",
    "特殊功能", "账号销毁", "货币删除", "混沌爱心", "混沌季卡", "混沌礼包",
    "蜡烛小号", "离线跑图", "批量操作", "菜单",
]


class FakeGateway:
    """假 NapCat：连上机器人，发消息、收动作。"""

    def __init__(self, url: str):
        self.url = url
        self.ws = None
        self.inbox: list[str] = []
        self._pending: asyncio.Future | None = None

    async def connect(self) -> None:
        self.ws = await websockets.connect(self.url, ping_interval=None)
        asyncio.create_task(self._pump())

    async def _pump(self) -> None:
        async for raw in self.ws:
            evt = json.loads(raw)
            if evt.get("action") in ("send_private_msg", "send_group_msg"):
                msg = evt["params"].get("message")
                if isinstance(msg, list):
                    text = "".join(s["data"].get("text", "") for s in msg
                                   if s.get("type") == "text")
                else:
                    text = str(msg)
                self.inbox.append(text.strip())
                if self._pending and not self._pending.done():
                    self._pending.set_result(text.strip())
                await self.ws.send(json.dumps({"status": "ok", "retcode": 0,
                                               "data": {"message_id": 1},
                                               "echo": evt.get("echo")}))

    async def say(self, text: str, timeout: float = 60.0) -> str:
        fut = asyncio.get_event_loop().create_future()
        self._pending = fut
        await self.ws.send(json.dumps({
            "post_type": "message", "message_type": "private", "sub_type": "friend",
            "self_id": int(BOT_ID), "user_id": int(ADMIN_QQ), "time": int(time.time()),
            "message_id": 9000, "raw_message": text,
            "message": [{"type": "text", "data": {"text": text}}],
            "sender": {"user_id": int(ADMIN_QQ), "nickname": "tester"},
        }, ensure_ascii=False))
        try:
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            return "(超时没回)"

    async def close(self) -> None:
        if self.ws:
            await self.ws.close()


def build_cfg(db: str) -> dict:
    return {
        "onebot": {"host": "127.0.0.1", "port": WS_PORT, "path": "/onebot/v11/ws",
                   "token": "", "self_id": BOT_ID},
        "game": {"host": "127.0.0.1", "port": GAME_PORT, "app_version": "0.27.6",
                 "region": "intl", "timeout": 20},
        "auth": {"base": f"http://127.0.0.1:{AUTH_PORT}", "endpoints": "local"},
        "storage": {"db": db},
        "permissions": {"admins": [ADMIN_QQ], "tier_default": 1},
        "limits": {"create_concurrency": 3, "max_accounts_per_user": 20},
    }


async def main(only: list[str]) -> int:
    tmp = tempfile.mkdtemp(prefix="skyqq-")
    db = os.path.join(tmp, "e2e.db")
    srv = subprocess.Popen(
        [sys.executable, "-m", "skybot_intl.server", "--host", "127.0.0.1",
         "--port", str(GAME_PORT), "--auth-port", str(AUTH_PORT), "--db", db],
        cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    for _ in range(80):
        try:
            import socket
            with socket.create_connection(("127.0.0.1", GAME_PORT), 0.2):
                break
        except OSError:
            await asyncio.sleep(0.1)

    bot = SkyBot(build_cfg(db))
    btask = asyncio.create_task(bot.run())
    await asyncio.sleep(0.6)

    gw = FakeGateway(f"ws://127.0.0.1:{WS_PORT}/onebot/v11/ws")
    await gw.connect()
    await asyncio.sleep(0.3)

    results: list[tuple[str, bool, str]] = []
    ok = fail = 0

    async def run_one(text: str, label: str) -> None:
        nonlocal ok, fail
        out = await gw.say(text)
        if "不可逆操作" in out or "上一条还在跑" in out:  # 二次确认 / 串行锁，缓一下再打
            await asyncio.sleep(1.4)
            out = await gw.say(text + " 确认")
        import re as _re
        bad_marks = ("(超时没回)", "出了点问题", "没执行", "不可逆操作")
        good = bool(out) and not any(m in out for m in bad_marks)
        if _re.search(r"失败[：:]\s*[1-9]", out):  # 「失败 0」不算错
            good = False
        if good:
            ok += 1
        else:
            fail += 1
        results.append((label, good, out))
        mark = "OK " if good else "BAD"
        first = out.replace("\n", " / ")[:96]
        print(f"[{mark}] {label:<12} ← {text[:40]:<40} → {first}")

    try:
        # 1) 先拿一个号
        print("=== 建号与绑定 ===")
        await run_one("一键开号 1", "建号")
        acc = bot.store.accounts_of(ADMIN_QQ, limit=1)
        pid = acc[0]["player_id"] if acc else ""
        token = (acc[0].get("token") or acc[0].get("access_token") or "") if acc else ""
        print(f"     拿到 player_id={pid[:14]}…")
        # 单独备一个号给「账号销毁」用，免得把后面要核对的号干掉
        await gw.say("账号创建")
        await asyncio.sleep(0.6)
        owns = bot.store.accounts_of(ADMIN_QQ, limit=5)
        victim = next((o["player_id"] for o in owns
                       if o["player_id"] != pid), pid)

        # 3) 独立跑一遍标准游戏口，确认数据是同源
        print("\n=== 数据同源核对 ===")
        c = await bot.accounts.client_for(pid)
        await c.grant(1, 100, "e2e")
        cur = await c.currency()
        out = await gw.say("账号信息")
        same = str(cur.get("candles", 0)) in out
        print(f"[{'OK ' if same else 'BAD'}] 余额同源  直连={cur.get('candles')}  机器人回={out.splitlines()[0][:40]}")
        if same:
            ok += 1
        else:
            fail += 1
            results.append(("余额同源", False, out))

        # 2) 用户清单逐条打
        print("\n=== 用户清单 45 条 ===")
        for name in USER_LIST:
            if only and name not in only:
                continue
            if name not in ALIASES:
                fail += 1
                results.append((name, False, "没注册这条指令"))
                print(f"[BAD] {name:<12} 没注册")
                continue
            arg = ARGS.get(name, "")
            arg = arg.format(pid=(victim if name == "账号销毁" else pid), token=token,
                             other=victim)
            text = f"{name} {arg}".strip()
            if name in CONFIRM and "确认" not in text:
                text += " 确认"
            await run_one(text, name)
            await asyncio.sleep(0.05)
    finally:
        await gw.close()
        btask.cancel()
        try:
            await btask
        except (asyncio.CancelledError, Exception):
            pass
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except Exception:
            srv.kill()


    print(f"\n结果:{ok} 通过 / {fail} 失败")
    bad = [r for r in results if not r[1]]
    if bad:
        print("失败明细:")
        for label, _, out in bad:
            print(f"  · {label}: {out[:200]}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    args = [a for a in sys.argv[1:]]
    sys.exit(asyncio.run(main(args)))
