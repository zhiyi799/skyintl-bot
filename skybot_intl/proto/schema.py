"""光遇国际服（TGC）消息表。

号段独立于国服：0x30 起，字段名用 player_id / winged_light 这一套。
每条业务请求都有配对的 .resp，业务层只认逻辑名，不认数字。

覆盖的指令面（对应机器人 45 条指令）：
  账号类   login / logout / player.info / currency.* / wardrobe / appearance
  解锁类   map.* / emote.* / wing.* / eden.* / ancestor.*
  社交类   friend.* / altar.* / heart.*
  商店类   shop.* / magic.* / gift.*
  任务类   task.* / season.* / activity.*
  杂项     reddot.* / candle.* / dye.* / status.* / crash.* / proxy.* / batch.* / perm.*
"""
from __future__ import annotations

from .wire import Msg


class MessageTable:
    def __init__(self, platform: str = "tgc"):
        self.platform = platform
        self.logical: dict[str, Msg] = {}
        self.by_type: dict[int, Msg] = {}

    def def_(self, name: str, type_id: int) -> Msg:
        if type_id in self.by_type:
            raise ValueError(f"消息号 {type_id:#x} 已被 {self.by_type[type_id].name} 占用")
        m = Msg(name, type_id)
        self.logical[name] = m
        self.by_type[type_id] = m
        return m

    def get(self, name: str) -> Msg | None:
        return self.logical.get(name)

    def req(self, name: str) -> Msg:
        m = self.logical.get(name)
        if m is None:
            raise KeyError(f"未知消息 {name}")
        return m

    def resp_of(self, name: str) -> Msg | None:
        return self.logical.get(name + ".resp")

    def by_type_id(self, t: int) -> Msg | None:
        return self.by_type.get(t)


def _build() -> MessageTable:
    t = MessageTable("tgc")

    # ── 连接 / 会话 ──────────────────────────────────────────────
    t.def_("ping", 0x30).f(1, "ts", "int64")
    t.def_("pong", 0x31).f(1, "ts", "int64").f(2, "server_ts", "int64")

    t.def_("login", 0x32).f(1, "player_id", "string").f(2, "access_token", "string").f(
        3, "device_id", "string").f(4, "app_version", "string").f(5, "platform", "string").f(
        6, "region", "string").f(7, "build_tag", "string")
    t.def_("login.resp", 0x33).f(1, "code", "int32").f(2, "msg", "string").f(
        3, "session", "string").f(4, "player_id", "string").f(5, "nickname", "string").f(
        6, "server_time", "int64").f(7, "season_id", "string")

    t.def_("logout", 0x34).f(1, "player_id", "string").f(2, "session", "string")
    t.def_("logout.resp", 0x35).f(1, "code", "int32")

    # ── 角色 ────────────────────────────────────────────────────
    t.def_("player.info", 0x36).f(1, "player_id", "string")
    t.def_("player.info.resp", 0x37).f(1, "code", "int32").f(2, "nickname", "string").f(
        3, "player_id", "string").f(4, "level", "int32").f(5, "winged_light", "int32").f(
        6, "height", "int32").f(7, "cape", "string").f(8, "playtime", "int64").f(
        9, "created_at", "int64").f(10, "body_type", "string").f(11, "hair", "string").f(
        12, "online", "bool")

    t.def_("appearance.reshape", 0x38).f(1, "player_id", "string").f(2, "height", "int32").f(
        3, "body_type", "string").f(4, "random", "bool")
    t.def_("appearance.reshape.resp", 0x39).f(1, "code", "int32").f(2, "height", "int32").f(
        3, "body_type", "string")

    t.def_("wardrobe.list", 0x3A).f(1, "player_id", "string")
    t.def_("wardrobe.list.resp", 0x3B).f(1, "code", "int32").f(2, "cosmetic_ids", "string", True).f(
        3, "equipped", "string")

    t.def_("wardrobe.equip", 0x3C).f(1, "player_id", "string").f(2, "cosmetic_id", "string")
    t.def_("wardrobe.equip.resp", 0x3D).f(1, "code", "int32").f(2, "equipped", "string")

    # ── 货币 ────────────────────────────────────────────────────
    t.def_("currency.get", 0x40).f(1, "player_id", "string")
    t.def_("currency.get.resp", 0x41).f(1, "code", "int32").f(2, "candles", "int64").f(
        3, "season_candles", "int64").f(4, "hearts", "int64").f(5, "ascended", "int64").f(
        6, "dyes", "int64").f(7, "season_light", "int64").f(8, "red_candles", "int64")

    t.def_("currency.grant", 0x42).f(1, "player_id", "string").f(2, "kind", "int32").f(
        3, "amount", "int64").f(4, "reason", "string")
    t.def_("currency.grant.resp", 0x43).f(1, "code", "int32").f(2, "balance", "int64")

    t.def_("currency.delete", 0x44).f(1, "player_id", "string").f(2, "kind", "int32").f(
        3, "amount", "int64")
    t.def_("currency.delete.resp", 0x45).f(1, "code", "int32").f(2, "balance", "int64")

    t.def_("candle.merge", 0x46).f(1, "player_id", "string").f(2, "light", "int64").f(
        3, "target", "int32")
    t.def_("candle.merge.resp", 0x47).f(1, "code", "int32").f(2, "candles", "int64").f(
        3, "remaining_light", "int64")

    t.def_("dye.candle", 0x48).f(1, "player_id", "string").f(2, "color", "string").f(
        3, "count", "int32")
    t.def_("dye.candle.resp", 0x49).f(1, "code", "int32").f(2, "dyes", "int64")

    t.def_("item.dye", 0x4A).f(1, "player_id", "string").f(2, "item_id", "string").f(
        3, "color", "int32")
    t.def_("item.dye.resp", 0x4B).f(1, "code", "int32").f(2, "item_id", "string").f(
        3, "color", "int32")

    # ── 地图 / 动作 / 光翼 ──────────────────────────────────────
    t.def_("map.unlock", 0x50).f(1, "player_id", "string").f(2, "map_id", "string").f(
        3, "all", "bool").f(4, "shrine", "bool")
    t.def_("map.unlock.resp", 0x51).f(1, "code", "int32").f(2, "unlocked", "string", True).f(
        3, "shrines", "int32")

    t.def_("emote.unlock", 0x52).f(1, "player_id", "string").f(2, "emote_id", "string").f(
        3, "all", "bool")
    t.def_("emote.unlock.resp", 0x53).f(1, "code", "int32").f(2, "count", "int32")

    t.def_("wing.collect", 0x54).f(1, "player_id", "string").f(2, "map_id", "string").f(
        3, "all", "bool")
    t.def_("wing.collect.resp", 0x55).f(1, "code", "int32").f(2, "total", "int32").f(
        3, "gained", "int32")

    t.def_("wing.burst", 0x56).f(1, "player_id", "string").f(2, "keep", "int32")
    t.def_("wing.burst.resp", 0x57).f(1, "code", "int32").f(2, "left", "int32").f(
        3, "lost", "int32").f(4, "ascended_gained", "int32")

    t.def_("eden.sacrifice", 0x58).f(1, "player_id", "string").f(2, "mode", "int32").f(
        3, "auto", "bool")
    t.def_("eden.sacrifice.resp", 0x59).f(1, "code", "int32").f(2, "ascended", "int32").f(
        3, "wings_lost", "int32").f(4, "completed", "bool")

    t.def_("teleport", 0x5A).f(1, "player_id", "string").f(2, "map_id", "string").f(
        3, "x", "fixed32").f(4, "y", "fixed32")
    t.def_("teleport.resp", 0x5B).f(1, "code", "int32").f(2, "map_id", "string")

    # 先祖永久翼（对应官方 /account/wing_buffs/collect）：领已解锁未领取的 wing buff
    t.def_("wing_buff.collect", 0x5C).f(1, "player_id", "string")
    t.def_("wing_buff.collect.resp", 0x5D).f(1, "code", "int32").f(2, "gained", "int32").f(
        3, "total", "int32").f(4, "buffs", "int32").f(5, "pending", "int32").f(
        6, "buff_ids", "string", True)

    # ── 先祖 / 毕业 / 季节 ──────────────────────────────────────
    t.def_("ancestor.list", 0x60).f(1, "player_id", "string").f(2, "season_only", "bool")
    t.def_("ancestor.list.resp", 0x61).f(1, "code", "int32").f(2, "ids", "string", True).f(
        3, "names", "string", True).f(4, "levels", "int32", True).f(5, "costs", "int64", True)

    t.def_("ancestor.exchange", 0x62).f(1, "player_id", "string").f(2, "ancestor_id", "string").f(
        3, "all", "bool").f(4, "node", "int32")
    t.def_("ancestor.exchange.resp", 0x63).f(1, "code", "int32").f(2, "items", "string", True).f(
        3, "candles", "int64").f(4, "hearts", "int64")

    t.def_("hair.graduate", 0x64).f(1, "player_id", "string").f(2, "ancestor_id", "string").f(
        3, "all", "bool")
    t.def_("hair.graduate.resp", 0x65).f(1, "code", "int32").f(2, "hairs", "string", True)

    t.def_("season.info", 0x66).f(1, "player_id", "string")
    t.def_("season.info.resp", 0x67).f(1, "code", "int32").f(2, "season_id", "string").f(
        3, "season_name", "string").f(4, "days_left", "int32").f(5, "progress", "int32").f(
        6, "season_candles", "int64").f(7, "tasks_done", "int32").f(8, "tasks_total", "int32")

    t.def_("season.task", 0x68).f(1, "player_id", "string").f(2, "task_id", "string").f(
        3, "all", "bool")
    t.def_("season.task.resp", 0x69).f(1, "code", "int32").f(2, "done", "int32").f(
        3, "season_candles", "int64")

    t.def_("season.convert", 0x6A).f(1, "player_id", "string").f(2, "amount", "int64").f(
        3, "all", "bool")
    t.def_("season.convert.resp", 0x6B).f(1, "code", "int32").f(2, "candles", "int64").f(
        3, "season_candles", "int64")

    t.def_("activity.info", 0x6C).f(1, "player_id", "string")
    t.def_("activity.info.resp", 0x6D).f(1, "code", "int32").f(2, "event_id", "string").f(
        3, "event_name", "string").f(4, "days_left", "int32").f(5, "guide", "string").f(
        6, "rewards", "string", True)

    t.def_("activity.claim", 0x6E).f(1, "player_id", "string").f(2, "event_id", "string").f(
        3, "all", "bool")
    t.def_("activity.claim.resp", 0x6F).f(1, "code", "int32").f(2, "claimed", "string", True)

    # ── 社交 / 爱心 / 神坛 ──────────────────────────────────────
    t.def_("friend.list", 0x70).f(1, "player_id", "string")
    t.def_("friend.list.resp", 0x71).f(1, "code", "int32").f(2, "ids", "string", True).f(
        3, "names", "string", True).f(4, "online", "bool")

    t.def_("heart.send", 0x72).f(1, "player_id", "string").f(2, "targets", "string", True)
    t.def_("heart.send.resp", 0x73).f(1, "code", "int32").f(2, "sent", "int32").f(
        3, "targets", "string", True)

    t.def_("heart.receive", 0x74).f(1, "player_id", "string")
    t.def_("heart.receive.resp", 0x75).f(1, "code", "int32").f(2, "gained", "int32").f(
        3, "hearts", "int64")

    t.def_("altar.heart", 0x76).f(1, "player_id", "string").f(2, "altar_id", "string").f(
        3, "all", "bool")
    t.def_("altar.heart.resp", 0x77).f(1, "code", "int32").f(2, "gained", "int32").f(
        3, "hearts", "int64")

    t.def_("reddot.clear", 0x78).f(1, "player_id", "string").f(2, "scope", "string")
    t.def_("reddot.clear.resp", 0x79).f(1, "code", "int32").f(2, "cleared", "int32")

    # ── 商店 / 魔法 / 礼包 ──────────────────────────────────────
    t.def_("shop.buy", 0x80).f(1, "player_id", "string").f(2, "item_id", "string").f(
        3, "count", "int32").f(4, "shop", "string")
    t.def_("shop.buy.resp", 0x81).f(1, "code", "int32").f(2, "balance", "int64").f(
        3, "item_id", "string")

    t.def_("magic.shop", 0x82).f(1, "player_id", "string").f(2, "all", "bool").f(
        3, "spell_id", "string")
    t.def_("magic.shop.resp", 0x83).f(1, "code", "int32").f(2, "spells", "string", True).f(
        3, "candles", "int64")

    t.def_("gift.claim", 0x84).f(1, "player_id", "string").f(2, "gift_id", "string").f(
        3, "all", "bool").f(4, "tier", "int32")
    t.def_("gift.claim.resp", 0x85).f(1, "code", "int32").f(2, "gifts", "string", True).f(
        3, "candles", "int64").f(4, "hearts", "int64")

    # ── 任务 / 在线 / 状态 ──────────────────────────────────────
    t.def_("task.daily", 0x86).f(1, "player_id", "string").f(2, "all", "bool")
    t.def_("task.daily.resp", 0x87).f(1, "code", "int32").f(2, "done", "int32").f(
        3, "total", "int32").f(4, "candles", "int64")

    t.def_("status.online", 0x88).f(1, "player_id", "string").f(2, "online", "bool").f(
        3, "map_id", "string")
    t.def_("status.online.resp", 0x89).f(1, "code", "int32").f(2, "online", "bool").f(
        3, "map_id", "string").f(4, "session_age", "int32")

    t.def_("crash.fix", 0x8A).f(1, "player_id", "string").f(2, "level", "int32")
    t.def_("crash.fix.resp", 0x8B).f(1, "code", "int32").f(2, "actions", "string", True)

    # ── 管理 / 代理 / 批量 ──────────────────────────────────────
    t.def_("proxy.relay", 0x90).f(1, "player_id", "string").f(2, "op", "string").f(
        3, "target", "string").f(4, "payload", "string")
    t.def_("proxy.relay.resp", 0x91).f(1, "code", "int32").f(2, "result", "string")

    t.def_("batch.run", 0x92).f(1, "operator", "string").f(2, "cmd", "string").f(
        3, "accounts", "string", True)
    t.def_("batch.run.resp", 0x93).f(1, "code", "int32").f(2, "ok", "int32").f(
        3, "failed", "int32").f(4, "detail", "string", True)

    t.def_("perm.query", 0x94).f(1, "player_id", "string")
    t.def_("perm.query.resp", 0x95).f(1, "code", "int32").f(2, "tier", "int32").f(
        3, "flags", "string", True)

    t.def_("error", 0x9F).f(1, "code", "int32").f(2, "msg", "string")

    # 每个请求都带 session（登录后服务端按它认人）；登录前也没有影响，字段留空就不写
    for _name, _m in t.logical.items():
        if _name.endswith(".resp") or _name in ("login", "ping", "error"):
            continue
        if _m.by_name.get("session") is None:
            _m.f(90, "session", "string")
    return t


TABLE = _build()


def msg(name: str) -> Msg:
    return TABLE.req(name)


# 货币种类
KIND_CANDLE, KIND_SEASON, KIND_HEART, KIND_ASCENDED, KIND_DYE, KIND_SEASON_LIGHT, KIND_RED = range(1, 8)

KIND_NAMES = {
    KIND_CANDLE: "白蜡",
    KIND_SEASON: "季蜡",
    KIND_HEART: "爱心",
    KIND_ASCENDED: "升华蜡烛",
    KIND_DYE: "染料",
    KIND_SEASON_LIGHT: "季烛光",
    KIND_RED: "红蜡",
}
