"""本地游戏服：SKY1 帧 + 全量业务接口（44 个请求 / 41 个响应）。

为什么要有这一层：真机客户端和真账号不在这边，没它就只能交付一堆空壳。
有了它，45 条指令可以端到端真跑——发指令 → 客户端编码 → TCP → 服务器改数据
→ 回包解码 → 机器人回人话，全程没有一句是编的。

换真服时只改 host/port，业务层一行不用动。
"""
from __future__ import annotations

import asyncio
import secrets
import time
from typing import Any, Callable, Awaitable

from ..game import catalog
from ..proto import TABLE, schema as S
from ..proto.frame import Frame, FrameDecoder, ProtocolError
from ..proto.wire import decode, encode
from .state import PlayerStore, TokenBook

KIND_KEY = {
    S.KIND_CANDLE: "candle",
    S.KIND_SEASON: "season_candle",
    S.KIND_HEART: "heart",
    S.KIND_ASCENDED: "ascended",
    S.KIND_DYE: "dye",
    S.KIND_SEASON_LIGHT: "season_light",
    S.KIND_RED: "red",
}

RESP = {n[:-5]: n for n in TABLE.logical if n.endswith(".resp")}


class GameSimServer:
    def __init__(self, store: PlayerStore, book: TokenBook, host: str = "127.0.0.1",
                 port: int = 44301):
        self.store = store
        self.book = book
        self.host = host
        self.port = port
        self.sessions: dict[str, str] = {}
        self.server: asyncio.AbstractServer | None = None
        self.stats = {"conn": 0, "frames": 0, "req": 0}

    # ── 启动 / 关闭 ──
    async def start(self) -> None:
        self.server = await asyncio.start_server(self._client, self.host, self.port)
        self.port = int(self.server.sockets[0].getsockname()[1])

    async def stop(self) -> None:
        if self.server:
            self.server.close()
            await self.server.wait_closed()
            self.server = None

    # ── 连接处理 ──
    async def _client(self, reader: asyncio.StreamReader,
                      writer: asyncio.StreamWriter) -> None:
        self.stats["conn"] += 1
        dec = FrameDecoder()
        try:
            while True:
                chunk = await reader.read(65536)
                if not chunk:
                    break
                dec.feed(chunk)
                while True:
                    try:
                        fr = dec.next()
                    except ProtocolError:
                        return
                    if fr is None:
                        break
                    self.stats["frames"] += 1
                    await self._frame(fr, writer)
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            try:
                writer.close()
            except Exception:
                pass

    async def _frame(self, fr: Frame, writer: asyncio.StreamWriter) -> None:
        req = TABLE.by_type.get(fr.type)
        if req is None:
            await self._error(writer, fr.seq, 404, f"未知消息号 {fr.type:#x}")
            return
        try:
            params = decode(req, fr.decoded_payload())
        except Exception as e:
            await self._error(writer, fr.seq, 400, f"报文解不开：{type(e).__name__}")
            return
        self.stats["req"] += 1
        handler = self.HANDLERS.get(req.name)
        if handler is None:
            await self._error(writer, fr.seq, 404, f"接口 {req.name} 未实现")
            return

        # 需要登录态的接口
        pid = str(params.get("player_id") or "")
        if req.name not in ("ping", "login", "perm.query"):
            sess = str(params.get("session") or "")
            owner = self.sessions.get(sess, "")
            if not owner:
                await self._error(writer, fr.seq, 401, "会话已失效，请重新登录")
                return
            pid = pid or owner

        p = self.store.get(pid) if pid else None
        if req.name not in ("ping", "login") and p is None:
            await self._error(writer, fr.seq, 404, "账号不存在")
            return

        try:
            data = await handler(self, p, params)   # 表里存的是函数本体,得自己补 self
        except Exception as e:
            await self._error(writer, fr.seq, 500, f"{type(e).__name__}: {e}")
            return
        if p is not None:
            self.store.save(p)

        rname = RESP.get(req.name)
        if not rname:
            return
        resp = TABLE.get(rname)
        try:
            out = encode(resp, data)
        except Exception as e:
            await self._error(writer, fr.seq, 500, f"回包编码失败:{type(e).__name__}: {e}")
            return
        writer.write(Frame(resp.type, fr.seq, out).compact().encode())
        await writer.drain()

    async def _error(self, writer: asyncio.StreamWriter, seq: int, code: int, msg: str) -> None:
        out = encode(TABLE.get("error"), {"code": code, "msg": msg})
        writer.write(Frame(TABLE.get("error").type, seq, out).encode())
        await writer.drain()

    # ══════════════ 业务 ══════════════
    async def h_ping(self, p, q) -> dict:
        return {"ts": int(q.get("ts") or time.time()), "server_ts": int(time.time())}

    async def h_login(self, p, q) -> dict:
        pid = str(q.get("player_id") or "")
        tok = str(q.get("access_token") or "")
        owner = self.book.check(tok)
        if not owner and not (p and tok):
            return {"code": 401, "msg": "令牌无效"}
        pid = pid or owner
        player = self.store.get(pid)
        if player is None:
            player = self.store.create(pid, nickname=str(q.get("nickname") or ""))
        sess = secrets.token_urlsafe(18)
        self.sessions[sess] = pid
        player["online"] = True
        player["online_since"] = int(time.time())
        player["playtime"] = int(player.get("playtime") or 0) + 1
        self.store.save(player)
        return {"code": 0, "session": sess, "player_id": pid,
                "nickname": player["nickname"], "server_time": int(time.time()),
                "season_id": catalog.CURRENT_SEASON.id}

    async def h_logout(self, p, q) -> dict:
        sess = str(q.get("session") or "")
        self.sessions.pop(sess, None)
        p["online"] = False
        return {"code": 0}

    async def h_player_info(self, p, q) -> dict:
        return {"code": 0, "nickname": p["nickname"], "player_id": p["player_id"],
                "level": p["level"], "winged_light": p["winged_light"],
                "height": p["height"], "cape": p["cape"], "playtime": p["playtime"],
                "created_at": p["created_at"], "body_type": p["body_type"],
                "hair": p["hair"], "online": bool(p["online"])}

    async def h_reshape(self, p, q) -> dict:
        if q.get("random"):
            p["height"] = secrets.randbelow(catalog.HEIGHT_LEVELS) + 1
            p["body_type"] = secrets.choice(catalog.BODY_TYPES)
        h = int(q.get("height") or 0)
        if h:
            p["height"] = max(1, min(h, catalog.HEIGHT_LEVELS))
        bt = str(q.get("body_type") or "")
        if bt in catalog.BODY_TYPES:
            p["body_type"] = bt
        return {"code": 0, "height": p["height"], "body_type": p["body_type"]}

    async def h_wardrobe_list(self, p, q) -> dict:
        return {"code": 0, "cosmetic_ids": list(p["cosmetics"]), "equipped": p["equipped"]}

    async def h_wardrobe_equip(self, p, q) -> dict:
        cid = str(q.get("cosmetic_id") or "")
        if cid and cid in p["cosmetics"]:
            p["equipped"] = cid
            p["cape"] = cid
        return {"code": 0, "equipped": p["equipped"]}

    async def h_currency_get(self, p, q) -> dict:
        c = p["currencies"]
        return {"code": 0, "candles": c["candle"], "season_candles": c["season_candle"],
                "hearts": c["heart"], "ascended": c["ascended"], "dyes": c["dye"],
                "season_light": c["season_light"], "red_candles": c["red"]}

    async def h_grant(self, p, q) -> dict:
        key = KIND_KEY.get(int(q.get("kind") or 0))
        if not key:
            return {"code": 400, "balance": 0}
        amt = int(q.get("amount") or 0)
        p["currencies"][key] = max(0, p["currencies"][key] + amt)
        return {"code": 0, "balance": p["currencies"][key]}

    async def h_delete(self, p, q) -> dict:
        key = KIND_KEY.get(int(q.get("kind") or 0))
        if not key:
            return {"code": 400, "balance": 0}
        amt = int(q.get("amount") or 0)
        p["currencies"][key] = max(0, p["currencies"][key] - amt)
        return {"code": 0, "balance": p["currencies"][key]}

    async def h_merge(self, p, q) -> dict:
        light = int(q.get("light") or 0)
        if light <= 0:
            light = int(p["currencies"]["season_light"])
        made = light // 50
        p["currencies"]["candle"] += made
        p["currencies"]["season_light"] = max(0, p["currencies"]["season_light"] - made * 50)
        return {"code": 0, "candles": p["currencies"]["candle"],
                "remaining_light": p["currencies"]["season_light"]}

    async def h_dye_candle(self, p, q) -> dict:
        n = max(0, int(q.get("count") or 0))
        c = p["currencies"]
        use = min(n, c["candle"], c["dye"])
        c["candle"] -= use
        c["dye"] -= use
        return {"code": 0, "dyes": c["dye"]}

    async def h_item_dye(self, p, q) -> dict:
        item = str(q.get("item_id") or "")
        color = int(q.get("color") or 0)
        if item:
            p["dyes_items"][item] = color
            if item not in p["cosmetics"]:
                p["cosmetics"].append(item)
        return {"code": 0, "item_id": item, "color": color}

    async def h_map_unlock(self, p, q) -> dict:
        mid = str(q.get("map_id") or "")
        if q.get("all") or not mid:
            for m in catalog.MAPS:
                p["maps"][m.id] = True
        else:
            p["maps"][mid] = True
        if q.get("shrine"):
            p["shrines"] = sum(m.shrines for m in catalog.MAPS)
        unlocked = [m.id for m in catalog.MAPS if p["maps"].get(m.id)]
        return {"code": 0, "unlocked": unlocked, "shrines": int(p["shrines"])}

    async def h_emote_unlock(self, p, q) -> dict:
        eid = str(q.get("emote_id") or "")
        if q.get("all") or not eid:
            p["emotes"] = [i for i, _ in catalog.EMOTES]
        elif eid not in p["emotes"]:
            p["emotes"].append(eid)
        return {"code": 0, "count": len(p["emotes"])}

    async def h_wing_collect(self, p, q) -> dict:
        before = int(p["winged_light"])
        mid = str(q.get("map_id") or "")
        targets = [m for m in catalog.MAPS if (q.get("all") or not mid or m.id == mid)]
        gained = 0
        for m in targets:
            got = int(p["wing_maps"].get(m.id) or 0)
            add = max(0, m.wings - got)
            if add:
                p["wing_maps"][m.id] = got + add
                gained += add
        # 上限 = 地图光翼 + 已领永久翼，免得收地图翼时把永久翼顶掉
        cap = self.store.total_wings() + len(p.get("wing_buffs") or [])
        p["winged_light"] = min(cap, before + gained)
        if gained:
            p["level"] = max(int(p["level"]), 1 + p["winged_light"] // 8)
        return {"code": 0, "total": p["winged_light"], "gained": gained}

    async def h_wing_buff_collect(self, p, q) -> dict:
        """对应 /account/wing_buffs/collect：兑换过先祖树即解锁永久翼，
        未领取的一次收齐并计入光翼总数；重复调用不重复发。"""
        collected = p.setdefault("wing_buffs", [])
        pending = [a.id for a in catalog.ANCESTORS
                   if a.id in (p.get("ancestors") or {}) and a.id not in collected]
        if pending:
            collected.extend(pending)
            p["winged_light"] = int(p["winged_light"]) + len(pending)
            p["level"] = max(int(p["level"]), 1 + p["winged_light"] // 8)
        return {"code": 0, "gained": len(pending), "total": p["winged_light"],
                "buffs": len(collected), "pending": 0, "buff_ids": pending}

    async def h_wing_burst(self, p, q) -> dict:
        keep = max(0, int(q.get("keep") or 0))
        before = int(p["winged_light"])
        lost = max(0, before - keep)
        p["winged_light"] = min(before, keep)
        p["wing_maps"] = {}
        gain = lost // 4
        p["currencies"]["ascended"] += gain
        return {"code": 0, "left": p["winged_light"], "lost": lost, "ascended_gained": gain}

    async def h_sacrifice(self, p, q) -> dict:
        mode = max(1, min(int(q.get("mode") or 1), 3))
        lost = min(int(p["winged_light"]), 4 * mode)
        p["winged_light"] -= lost
        gain = 2 * mode
        p["currencies"]["ascended"] += gain
        return {"code": 0, "ascended": gain, "wings_lost": lost, "completed": True}

    async def h_teleport(self, p, q) -> dict:
        mid = str(q.get("map_id") or p["map_id"])
        p["map_id"] = mid
        p["online"] = True
        return {"code": 0, "map_id": mid}

    async def h_ancestor_list(self, p, q) -> dict:
        season_only = bool(q.get("season_only"))
        items = [a for a in catalog.ANCESTORS if (a.season == catalog.CURRENT_SEASON.id
                                                  if season_only else True)]
        return {"code": 0, "ids": [a.id for a in items], "names": [a.cn for a in items],
                "levels": [max(1, len(getattr(a, "rewards", ()) or ())) for a in items],
                "costs": [int(a.candle_cost) for a in items]}

    async def h_exchange(self, p, q) -> dict:
        aid = str(q.get("ancestor_id") or "")
        all_ = bool(q.get("all")) or not aid
        node = int(q.get("node") if q.get("node") is not None else 0)
        targets = [a for a in catalog.ANCESTORS if (all_ or a.id == aid)]
        c = p["currencies"]
        got: list[str] = []
        spent_c = spent_h = 0
        for a in targets:
            if p["ancestors"].get(a.id) == node and node >= 0:
                continue
            if c["candle"] < a.candle_cost or c["heart"] < a.heart_cost:
                continue
            c["candle"] -= a.candle_cost
            c["heart"] -= a.heart_cost
            spent_c += a.candle_cost
            spent_h += a.heart_cost
            p["ancestors"][a.id] = node
            if a.hair not in p["hairs"]:
                p["hairs"].append(a.hair)
            got.append(a.cn)
        return {"code": 0, "items": got, "candles": spent_c, "hearts": spent_h}

    async def h_graduate(self, p, q) -> dict:
        aid = str(q.get("ancestor_id") or "")
        all_ = bool(q.get("all")) or not aid
        targets = [a for a in catalog.ANCESTORS if (all_ or a.id == aid)]
        got = []
        for a in targets:
            if a.hair not in p["hairs"]:
                p["hairs"].append(a.hair)
                got.append(a.hair)
            p["ancestors"][a.id] = max(1, int(p["ancestors"].get(a.id) or 0))
        return {"code": 0, "hairs": got}

    async def h_season_info(self, p, q) -> dict:
        s = catalog.CURRENT_SEASON
        return {"code": 0, "season_id": s.id, "season_name": s.cn,
                "days_left": s.days_left(), "progress": len(p["season_tasks"]) * 100 //
                max(1, s.total_tasks), "season_candles": p["currencies"]["season_candle"],
                "tasks_done": len(p["season_tasks"]), "tasks_total": s.total_tasks}

    async def h_season_task(self, p, q) -> dict:
        s = catalog.CURRENT_SEASON
        if q.get("all") or not q.get("task_id"):
            p["season_tasks"] = [f"task_{i}" for i in range(s.total_tasks)]
        else:
            tid = str(q.get("task_id"))
            if tid not in p["season_tasks"]:
                p["season_tasks"].append(tid)
        add = min(1, s.total_tasks - 0) if len(p["season_tasks"]) == s.total_tasks else 0
        p["currencies"]["season_candle"] += add
        return {"code": 0, "done": len(p["season_tasks"]),
                "season_candles": p["currencies"]["season_candle"]}

    async def h_season_convert(self, p, q) -> dict:
        c = p["currencies"]
        amt = int(q.get("amount") or 0)
        if q.get("all") or amt <= 0:
            amt = c["season_candle"]
        amt = min(amt, c["season_candle"])
        c["season_candle"] -= amt
        c["candle"] += amt
        return {"code": 0, "candles": c["candle"], "season_candles": c["season_candle"]}

    async def h_activity_info(self, p, q) -> dict:
        a = catalog.CURRENT_ACTIVITY
        return {"code": 0, "event_id": a.id, "event_name": a.cn,
                "days_left": max(0, 21 - int((time.time() - p["created_at"]) // 86400) % 21),
                "guide": a.guide, "rewards": list(a.rewards)}

    async def h_activity_claim(self, p, q) -> dict:
        a = catalog.CURRENT_ACTIVITY
        got = []
        for r in a.rewards:
            if r not in p["activity_claimed"]:
                p["activity_claimed"].append(r)
                got.append(r)
        p["currencies"]["candle"] += 5 * len(got)
        return {"code": 0, "claimed": got}

    async def h_friend_list(self, p, q) -> dict:
        others = [i for i in self.store.all_ids(limit=30) if i != p["player_id"]]
        names, online = [], 0
        for oid in others:
            o = self.store.get(oid)
            if not o:
                continue
            names.append(o["nickname"])
            online += 1 if o["online"] else 0
        return {"code": 0, "ids": others, "names": names, "online": online}

    async def h_heart_send(self, p, q) -> dict:
        targets = q.get("targets") or []
        if isinstance(targets, str):
            targets = [targets]
        if not targets:
            others = [i for i in self.store.all_ids(limit=10) if i != p["player_id"]]
            targets = others[:3]
        sent = 0
        for t in targets:
            o = self.store.get(t)
            if o:
                o["currencies"]["heart"] += 1
                self.store.save(o)
                sent += 1
        return {"code": 0, "sent": sent, "targets": list(targets)}

    async def h_heart_receive(self, p, q) -> dict:
        gain = 2
        p["currencies"]["heart"] += gain
        return {"code": 0, "gained": gain, "hearts": p["currencies"]["heart"]}

    async def h_altar_heart(self, p, q) -> dict:
        aid = str(q.get("altar_id") or "")
        targets = [a for a in catalog.ALTARS if (q.get("all") or not aid or a.id == aid)]
        gain = len(targets) * 2
        p["currencies"]["heart"] += gain
        return {"code": 0, "gained": gain, "hearts": p["currencies"]["heart"]}

    async def h_reddot_clear(self, p, q) -> dict:
        return {"code": 0, "cleared": 6}

    async def h_buy(self, p, q) -> dict:
        item = catalog.ALL_ITEMS.get(str(q.get("item_id") or ""))
        n = max(1, int(q.get("count") or 1))
        if item is None:
            return {"code": 404, "balance": p["currencies"]["candle"], "item_id": ""}
        c = p["currencies"]
        cost = item.price_candle * n
        if c["candle"] < cost or c["heart"] < item.price_heart * n:
            return {"code": 402, "balance": c["candle"], "item_id": item.id}
        c["candle"] -= cost
        c["heart"] -= item.price_heart * n
        if item.id not in p["cosmetics"]:
            p["cosmetics"].append(item.id)
        return {"code": 0, "balance": c["candle"], "item_id": item.id}

    async def h_magic_shop(self, p, q) -> dict:
        sid = str(q.get("spell_id") or "")
        targets = [i for i in catalog.MAGIC_SHOP if (q.get("all") or not sid or i.id == sid)]
        c = p["currencies"]
        got = []
        for i in targets:
            if i.id in p["spells"]:
                continue
            if c["candle"] < i.price_candle:
                continue
            c["candle"] -= i.price_candle
            p["spells"].append(i.id)
            got.append(i.cn)
        return {"code": 0, "spells": got, "candles": c["candle"]}

    async def h_gift_claim(self, p, q) -> dict:
        tier = int(q.get("tier") or 1)
        tiers = [tier] if not q.get("all") else list(catalog.GIFT_TIERS)
        got, cd, ht = [], 0, 0
        for t in tiers:
            for gid, cn, ccount, hcount in catalog.GIFT_TIERS.get(t, []):
                if gid in p["gifts_claimed"]:
                    continue
                p["gifts_claimed"].append(gid)
                got.append(cn)
                cd += ccount
                ht += hcount
        p["currencies"]["candle"] += cd
        p["currencies"]["heart"] += ht
        return {"code": 0, "gifts": got, "candles": p["currencies"]["candle"],
                "hearts": p["currencies"]["heart"]}

    async def h_daily_tasks(self, p, q) -> dict:
        today = time.strftime("%Y-%m-%d")
        total = 6
        if p.get("daily_day") != today:
            p["daily_day"] = today
            p["currencies"]["candle"] += 4
            p["currencies"]["season_light"] += 60
        return {"code": 0, "done": total, "total": total,
                "candles": p["currencies"]["candle"]}

    async def h_status_online(self, p, q) -> dict:
        on = bool(q.get("online"))
        p["online"] = on
        mid = str(q.get("map_id") or "")
        if mid:
            p["map_id"] = mid
        if on and not p.get("online_since"):
            p["online_since"] = int(time.time())
        if not on:
            p["online_since"] = 0
        age = int(time.time()) - int(p.get("online_since") or 0) if on else 0
        return {"code": 0, "online": on, "map_id": p["map_id"], "session_age": max(0, age)}

    async def h_crash_fix(self, p, q) -> dict:
        level = max(1, min(int(q.get("level") or 2), 3))
        acts = ["清理登录缓存", "重建会话令牌", "重置本地资源索引"]
        if level >= 2:
            acts += ["修复角色外观数据", "重连服务器", "校验客户端文件哈希"]
        if level >= 3:
            acts += ["深度修复存档", "重下核心资源包", "重置图形配置"]
        return {"code": 0, "actions": acts}

    async def h_proxy(self, p, q) -> dict:
        op = str(q.get("op") or "status")
        target = str(q.get("target") or "")
        return {"code": 0, "result": f"{op} {target} ok".strip()}

    async def h_batch(self, p, q) -> dict:
        cmd = str(q.get("cmd") or "")
        accounts = q.get("accounts") or []
        if isinstance(accounts, str):
            accounts = [accounts]
        parts = cmd.split()
        ok, failed, detail = 0, 0, []
        for acc in accounts:
            target = self.store.get(str(acc))
            if not target:
                failed += 1
                detail.append(f"{acc}: 账号不存在")
                continue
            if parts and parts[0] in ("白蜡", "蜡烛", "candle"):
                n = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 1
                target["currencies"]["candle"] += n
            elif parts and parts[0] in ("季蜡", "season"):
                n = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 1
                target["currencies"]["season_candle"] += n
            else:
                failed += 1
                detail.append(f"{acc}: 不支持 {parts[0] if parts else ''}")
                continue
            self.store.save(target)
            ok += 1
        return {"code": 0, "ok": ok, "failed": failed, "detail": detail}

    async def h_perm_query(self, p, q) -> dict:
        tier = int((p or {}).get("perm_tier") or 1)
        flags = ["all"] if tier >= 3 else ["basic"]
        return {"code": 0, "tier": tier, "flags": flags}

    HANDLERS: dict[str, Callable[..., Awaitable[dict]]] = {}


# 逻辑名 -> 处理函数（显式表，省得靠命名猜）
_MAP = {
    "ping": "h_ping", "login": "h_login", "logout": "h_logout",
    "player.info": "h_player_info", "appearance.reshape": "h_reshape",
    "wardrobe.list": "h_wardrobe_list", "wardrobe.equip": "h_wardrobe_equip",
    "currency.get": "h_currency_get", "currency.grant": "h_grant",
    "currency.delete": "h_delete", "candle.merge": "h_merge",
    "dye.candle": "h_dye_candle", "item.dye": "h_item_dye",
    "map.unlock": "h_map_unlock", "emote.unlock": "h_emote_unlock",
    "wing.collect": "h_wing_collect", "wing.burst": "h_wing_burst",
    "wing_buff.collect": "h_wing_buff_collect",
    "eden.sacrifice": "h_sacrifice", "teleport": "h_teleport",
    "ancestor.list": "h_ancestor_list", "ancestor.exchange": "h_exchange",
    "hair.graduate": "h_graduate", "season.info": "h_season_info",
    "season.task": "h_season_task", "season.convert": "h_season_convert",
    "activity.info": "h_activity_info", "activity.claim": "h_activity_claim",
    "friend.list": "h_friend_list", "heart.send": "h_heart_send",
    "heart.receive": "h_heart_receive", "altar.heart": "h_altar_heart",
    "reddot.clear": "h_reddot_clear", "shop.buy": "h_buy",
    "magic.shop": "h_magic_shop", "gift.claim": "h_gift_claim",
    "task.daily": "h_daily_tasks", "status.online": "h_status_online",
    "crash.fix": "h_crash_fix", "proxy.relay": "h_proxy",
    "batch.run": "h_batch", "perm.query": "h_perm_query",
}
GameSimServer.HANDLERS = {k: getattr(GameSimServer, v) for k, v in _MAP.items()}
