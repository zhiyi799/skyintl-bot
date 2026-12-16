#!/usr/bin/env python3
"""wing_buffs 接口单测（/account/wing_buffs/collect）：全 mock，不连真服务器。

覆盖：消息表定义、客户端请求构造/响应解析（假传输层）、
本地服务端领取语义（解锁才发、重复不重发、地图翼不顶掉永久翼）、指令注册。
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from skybot_intl.bot.router import ALIASES, COMMANDS, register_all  # noqa: E402
from skybot_intl.game import catalog  # noqa: E402
from skybot_intl.game.client import SkyClient  # noqa: E402
from skybot_intl.proto import TABLE  # noqa: E402
from skybot_intl.proto.frame import Frame  # noqa: E402
from skybot_intl.proto.wire import decode, encode  # noqa: E402
from skybot_intl.server.game_sim import GameSimServer  # noqa: E402
from skybot_intl.server.state import PlayerStore, TokenBook, new_player  # noqa: E402

ok = fail = 0


def check(name: str, cond: bool, extra: str = "") -> None:
    global ok, fail
    if cond:
        ok += 1
        print(f"[OK ] {name}")
    else:
        fail += 1
        print(f"[BAD] {name} {extra}")


def t_schema() -> None:
    req = TABLE.get("wing_buff.collect")
    resp = TABLE.resp_of("wing_buff.collect")
    check("消息表有 wing_buff.collect", req is not None)
    check("wing_buff.collect 有配对回包", resp is not None)
    check("请求带 session 字段", req is not None and req.by_name.get("session") is not None)
    got = decode(resp, encode(resp, {"code": 0, "gained": 2, "total": 80, "buffs": 2,
                                     "pending": 0, "buff_ids": ["a", "b"]}))
    check("回包编解码", got.get("gained") == 2 and got.get("buff_ids") == ["a", "b"])


def t_client_mock() -> None:
    client = SkyClient("127.0.0.1", 44301)
    client.player_id = "player-1"
    client.session = "sess-1"
    seen: dict = {}

    async def fake_request(type_id: int, payload: bytes, timeout: float = 15.0) -> Frame:
        seen["type"] = type_id
        seen["timeout"] = timeout
        seen["body"] = decode(TABLE.req("wing_buff.collect"), payload)
        resp = TABLE.resp_of("wing_buff.collect")
        return Frame(resp.type, 1, encode(resp, {
            "code": 0, "gained": 3, "total": 79, "buffs": 3, "pending": 0,
            "buff_ids": ["butterfly_charmer", "crab_whisperer", "shy_ancestor"]}))

    client.transport.request = fake_request  # type: ignore[method-assign]
    r = asyncio.run(client.collect_wing_buffs())
    check("客户端发 wing_buff.collect 消息号", seen["type"] == TABLE.req("wing_buff.collect").type)
    check("请求带 player_id/session",
          seen["body"].get("player_id") == "player-1" and seen["body"].get("session") == "sess-1",
          str(seen["body"]))
    check("响应解析", r.get("gained") == 3 and r.get("total") == 79
          and len(r.get("buff_ids") or []) == 3, str(r))


def t_sim() -> None:
    with tempfile.TemporaryDirectory() as td:
        store = PlayerStore(os.path.join(td, "t.db"))
        sim = GameSimServer(store, TokenBook())
        p = new_player("player-1")
        p["winged_light"] = 10

        # 没解锁先祖：不发
        r = asyncio.run(sim.h_wing_buff_collect(p, {}))
        check("未解锁不发永久翼", r["gained"] == 0 and p["winged_light"] == 10, str(r))

        # 解锁两位先祖：领 2 个，计入光翼
        ids = [a.id for a in catalog.ANCESTORS[:2]]
        for i in ids:
            p["ancestors"][i] = 0
        r = asyncio.run(sim.h_wing_buff_collect(p, {}))
        check("领取已解锁永久翼", r["gained"] == 2 and r["buffs"] == 2 and r["pending"] == 0,
              str(r))
        check("光翼总数增加", p["winged_light"] == 12 and r["total"] == 12)
        check("buff_ids 回报", r["buff_ids"] == ids, str(r["buff_ids"]))

        # 重复领取：不重发
        r = asyncio.run(sim.h_wing_buff_collect(p, {}))
        check("重复领取不重发", r["gained"] == 0 and p["winged_light"] == 12, str(r))

        # 地图翼收满不顶掉永久翼：上限 = 地图总翼 + 永久翼
        r = asyncio.run(sim.h_wing_collect(p, {"all": True}))
        check("收地图翼保留永久翼",
              p["winged_light"] == store.total_wings() + 2, str(p["winged_light"]))

        # 老存档没有 wing_buffs 字段也能领
        old = new_player("player-2")
        del old["wing_buffs"]
        old["ancestors"][ids[0]] = 0
        r = asyncio.run(sim.h_wing_buff_collect(old, {}))
        check("老存档兼容", r["gained"] == 1, str(r))

        check("处理函数已挂表", GameSimServer.HANDLERS.get("wing_buff.collect") is not None)


def t_command() -> None:
    register_all()
    check("指令「收永久翼」已注册", "收永久翼" in COMMANDS)
    check("别名指向收永久翼",
          all(ALIASES.get(a) == "收永久翼" for a in ("永久翼", "光翼加成", "领永久翼")))
    check("不抢「收光翼」别名", ALIASES.get("收光翼") == "光翼收集")


def main() -> int:
    t_schema()
    t_client_mock()
    t_sim()
    t_command()
    print(f"\n结果:{ok} 通过 / {fail} 失败")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
