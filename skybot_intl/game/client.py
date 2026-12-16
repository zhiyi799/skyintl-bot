"""国际服游戏客户端：一个 SkyClient 对应一个已登录账号。

职责边界：
  下面  → 协议层（帧 / protobuf wire / 传输）
  上面  → 指令层（bot），只调这里的方法，不碰帧

登录态自己管：令牌过期自动续期重连一次，连续失败抛 GameError 让指令层回人话。
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

from ..auth import AuthClient, AuthError, Credential
from ..proto import TABLE, SkyTransport, TransportError
from ..proto import schema as S
from ..proto.wire import decode, encode


class GameError(RuntimeError):
    def __init__(self, msg: str, code: int = -1):
        super().__init__(msg)
        self.msg = msg
        self.code = code


class SkyClient:
    def __init__(
        self,
        host: str,
        port: int,
        app_version: str = "0.27.6",
        auth: AuthClient | None = None,
        region: str = "intl",
        timeout: float = 15.0,
    ):
        self.host = host
        self.port = port
        self.app_version = app_version
        self.auth = auth
        self.region = region
        self.timeout = timeout
        self.transport = SkyTransport(host, port, name="tgc")
        self.cred: Credential | None = None
        self.session = ""
        self.player_id = ""
        self.nickname = ""
        self.season_id = ""
        self.logged_in_at = 0.0
        self._lock = asyncio.Lock()

    # ── 连接 / 登录 ──────────────────────────────────────────────
    async def connect(self) -> None:
        if not self.transport.connected():
            try:
                await self.transport.connect()
            except (OSError, asyncio.TimeoutError) as e:
                raise GameError(f"连不上游戏服务器 {self.host}:{self.port}（{type(e).__name__}）")

    async def login(self, cred: Credential) -> dict[str, Any]:
        self.cred = cred
        self.player_id = cred.player_id
        await self.connect()
        r = await self.call("login", {
            "player_id": cred.player_id,
            "access_token": cred.access_token,
            "device_id": cred.device_id,
            "app_version": self.app_version,
            "platform": "android",
            "region": self.region,
            "build_tag": "release",
        }, timeout=20)
        code = int(r.get("code", -1) or 0)
        if code != 0:
            raise GameError(str(r.get("msg") or "登录被拒绝"), code)
        self.session = str(r.get("session") or "")
        self.nickname = str(r.get("nickname") or cred.nickname)
        self.season_id = str(r.get("season_id") or "")
        self.logged_in_at = time.time()
        return r

    async def ensure_login(self) -> None:
        """掉线就重连；令牌过期就续期。"""
        if self.transport.connected() and self.session:
            return
        async with self._lock:
            if self.transport.connected() and self.session:
                return
            if self.cred is None:
                raise GameError("账号未登录")
            if self.cred.expired() and self.auth and self.cred.refresh_token:
                try:
                    self.cred = await self.auth.refresh(self.cred)
                except AuthError as e:
                    raise GameError(f"登录已过期，重新登录失败：{e.msg}")
            await self.transport.close()
            await self.login(self.cred)

    async def close(self) -> None:
        try:
            if self.transport.connected() and self.session:
                await self.call("logout", {}, timeout=4)
        except Exception:
            pass
        await self.transport.close()
        self.session = ""

    def online(self) -> bool:
        return self.transport.connected() and bool(self.session)

    # ── 通用调用 ────────────────────────────────────────────────
    async def call(self, logical: str, params: dict | None = None, timeout: float | None = None) -> dict:
        req = TABLE.get(logical)
        if req is None:
            raise GameError(f"未知接口 {logical}")
        p = dict(params or {})
        if self.player_id and "player_id" not in p:
            p["player_id"] = self.player_id
        if self.session and "session" not in p and req.by_name.get("session") is not None:
            p["session"] = self.session
        body = encode(req, p)
        try:
            frame = await self.transport.request(req.type, body, timeout or self.timeout)
        except TransportError as e:
            raise GameError(e.args[0] if e.args else "网络异常")
        resp = TABLE.resp_of(logical)
        if resp is None:
            return {}
        out = decode(resp, frame.decoded_payload())
        code = int(out.get("code", 0) or 0)
        if code != 0:
            raise GameError(str(out.get("msg") or f"服务端返回 code={code}"), code)
        return out

    # ── 角色 / 货币 ─────────────────────────────────────────────
    async def info(self) -> dict:
        return await self.call("player.info")

    async def currency(self) -> dict:
        return await self.call("currency.get")

    async def grant(self, kind: int, amount: int, reason: str = "") -> dict:
        return await self.call("currency.grant", {"kind": kind, "amount": amount, "reason": reason})

    async def remove(self, kind: int, amount: int) -> dict:
        return await self.call("currency.delete", {"kind": kind, "amount": amount})

    async def merge_candles(self, light: int = 0, target: int = 0) -> dict:
        return await self.call("candle.merge", {"light": light, "target": target}, timeout=30)

    async def dye_candle(self, color: str, count: int = 1) -> dict:
        return await self.call("dye.candle", {"color": color, "count": count}, timeout=30)

    # ── 解锁 ────────────────────────────────────────────────────
    async def unlock_maps(self, map_id: str = "", all_maps: bool = False, shrine: bool = False) -> dict:
        return await self.call("map.unlock", {"map_id": map_id, "all": all_maps, "shrine": shrine})

    async def unlock_emotes(self, all_emotes: bool = True, emote_id: str = "") -> dict:
        return await self.call("emote.unlock", {"all": all_emotes, "emote_id": emote_id})

    async def collect_wings(self, map_id: str = "", all_maps: bool = False) -> dict:
        return await self.call("wing.collect", {"map_id": map_id, "all": all_maps}, timeout=40)

    async def collect_wing_buffs(self) -> dict:
        """领先祖永久翼（/account/wing_buffs/collect）：已解锁未领取的 wing buff 一次收齐。"""
        return await self.call("wing_buff.collect", timeout=40)

    async def burst_wings(self, keep: int = 0) -> dict:
        return await self.call("wing.burst", {"keep": keep}, timeout=30)

    async def sacrifice(self, mode: int = 1, auto: bool = True) -> dict:
        return await self.call("eden.sacrifice", {"mode": mode, "auto": auto}, timeout=90)

    async def teleport(self, map_id: str, x: int = 0, y: int = 0) -> dict:
        return await self.call("teleport", {"map_id": map_id, "x": x, "y": y})

    # ── 先祖 / 季节 ─────────────────────────────────────────────
    async def ancestors(self, season_only: bool = False) -> dict:
        return await self.call("ancestor.list", {"season_only": season_only}, timeout=30)

    async def exchange(self, ancestor_id: str = "", all_ancestors: bool = False, node: int = 0) -> dict:
        return await self.call("ancestor.exchange",
                               {"ancestor_id": ancestor_id, "all": all_ancestors, "node": node},
                               timeout=60)

    async def graduate(self, ancestor_id: str = "", all_ancestors: bool = False) -> dict:
        return await self.call("hair.graduate",
                               {"ancestor_id": ancestor_id, "all": all_ancestors}, timeout=60)

    async def season(self) -> dict:
        return await self.call("season.info")

    async def season_tasks(self, task_id: str = "", all_tasks: bool = True) -> dict:
        return await self.call("season.task", {"task_id": task_id, "all": all_tasks}, timeout=60)

    async def season_convert(self, amount: int = 0, convert_all: bool = True) -> dict:
        return await self.call("season.convert", {"amount": amount, "all": convert_all}, timeout=40)

    # ── 社交 ────────────────────────────────────────────────────
    async def friends(self) -> dict:
        return await self.call("friend.list", timeout=30)

    async def send_hearts(self, targets: list[str] | None = None) -> dict:
        return await self.call("heart.send", {"targets": targets or []}, timeout=60)

    async def receive_hearts(self) -> dict:
        return await self.call("heart.receive", timeout=40)

    async def altar_heart(self, altar_id: str = "", all_altars: bool = False) -> dict:
        return await self.call("altar.heart", {"altar_id": altar_id, "all": all_altars}, timeout=40)

    async def clear_reddots(self, scope: str = "all") -> dict:
        return await self.call("reddot.clear", {"scope": scope})

    # ── 商店 ────────────────────────────────────────────────────
    async def buy(self, item_id: str, count: int = 1, shop: str = "cosmetic") -> dict:
        return await self.call("shop.buy", {"item_id": item_id, "count": count, "shop": shop})

    async def magic(self, all_spells: bool = False, spell_id: str = "") -> dict:
        return await self.call("magic.shop", {"all": all_spells, "spell_id": spell_id}, timeout=40)

    async def claim_gift(self, gift_id: str = "", all_gifts: bool = True, tier: int = 1) -> dict:
        return await self.call("gift.claim", {"gift_id": gift_id, "all": all_gifts, "tier": tier},
                               timeout=40)

    # ── 任务 / 状态 ─────────────────────────────────────────────
    async def daily_tasks(self, all_tasks: bool = True) -> dict:
        return await self.call("task.daily", {"all": all_tasks}, timeout=60)

    async def set_online(self, online: bool = True, map_id: str = "") -> dict:
        return await self.call("status.online", {"online": online, "map_id": map_id})

    async def crash_fix(self, level: int = 2) -> dict:
        return await self.call("crash.fix", {"level": level})

    # ── 外观 ────────────────────────────────────────────────────
    async def reshape(self, height: int = 0, body_type: str = "", random: bool = False) -> dict:
        return await self.call("appearance.reshape",
                               {"height": height, "body_type": body_type, "random": random})

    async def wardrobe(self) -> dict:
        return await self.call("wardrobe.list", timeout=30)

    async def equip(self, cosmetic_id: str) -> dict:
        return await self.call("wardrobe.equip", {"cosmetic_id": cosmetic_id})

    async def dye_item(self, item_id: str, color: int) -> dict:
        return await self.call("item.dye", {"item_id": item_id, "color": color})

    # ── 活动 ────────────────────────────────────────────────────
    async def activity(self) -> dict:
        return await self.call("activity.info")

    async def claim_activity(self, event_id: str = "", all_rewards: bool = True) -> dict:
        return await self.call("activity.claim",
                               {"event_id": event_id, "all": all_rewards}, timeout=40)

    # ── 管理面 ──────────────────────────────────────────────────
    async def proxy(self, op: str, target: str = "", payload: str = "") -> dict:
        return await self.call("proxy.relay", {"op": op, "target": target, "payload": payload},
                               timeout=60)

    async def batch(self, operator: str, cmd: str, accounts: list[str]) -> dict:
        return await self.call("batch.run", {"operator": operator, "cmd": cmd, "accounts": accounts},
                               timeout=120)

    def stats(self) -> dict:
        return self.transport.stats()


def make_client(cfg: dict, auth: AuthClient | None = None) -> SkyClient:
    game = cfg.get("game", {})
    return SkyClient(
        host=game.get("host", "127.0.0.1"),
        port=int(game.get("port", 44301)),
        app_version=game.get("app_version", "0.27.6"),
        auth=auth,
        region=game.get("region", "intl"),
        timeout=float(game.get("timeout", 15)),
    )
