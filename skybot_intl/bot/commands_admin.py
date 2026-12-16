"""权限指令（9 条，需要管理权限 3 级）：批量、销毁、删货币、混沌包。

不可逆的一律带 confirm：必须带「确认」两个字才执行。
"""
from __future__ import annotations

import asyncio

from ..game import catalog
from ..proto import schema as S
from .router import Ctx, command
from .text import cur_line, kv, table


@command("特殊功能", tier=3, category="权限指令", help="一把梭：全图全动作全光翼 + 每样货币给一份",
         confirm=True, cooldown=30)
async def cmd_special(ctx: Ctx) -> str:
    c = ctx.client
    m = await c.unlock_maps(all_maps=True, shrine=True)
    e = await c.unlock_emotes(all_emotes=True)
    w = await c.collect_wings(all_maps=True)
    got = []
    for kind, amt in ((S.KIND_CANDLE, 500), (S.KIND_SEASON, 200), (S.KIND_HEART, 100),
                      (S.KIND_ASCENDED, 60), (S.KIND_DYE, 30)):
        await c.grant(kind, amt, "权限-特殊功能")
        got.append((S.KIND_NAMES[kind], str(amt)))
    cur = await c.currency()
    return (f"🔒 特殊功能已执行\n"
            f"{kv('地图', len(m.get('unlocked') or []))} 张  {kv('神龛', m.get('shrines', 0))}\n"
            f"{kv('动作', e.get('count', 0))} 个  {kv('光翼', w.get('total', 0))}\n"
            + table(got) + f"\n{cur_line(cur)}")


@command("账号销毁", tier=3, category="权限指令", help="把这个号从库里彻底删掉：账号销毁 [player_id]",
         confirm=True)
async def cmd_destroy(ctx: Ctx) -> str:
    pid = ctx.args[0] if ctx.args and not ctx.args[0] == "确认" else ctx.player_id
    if not pid:
        return "用法：账号销毁 <player_id> 确认"
    acc = ctx.store.account(pid)
    if not acc:
        return f"库里没有 {pid} 这个号"
    if ctx.store.bound(ctx.qq) == pid:
        ctx.store.unbind(ctx.qq)
    ctx.store.set_state(pid, "deleted")
    ctx.store.db.execute("DELETE FROM accounts WHERE player_id=?", (pid,))
    ctx.store.db.commit()
    try:
        await ctx.accounts.drop(pid)
    except Exception:
        pass
    return (f"🗑 账号已销毁\n{kv('player_id', pid)}\n"
            f"{kv('原昵称', acc.get('nickname') or '-')}\n"
            f"（凭据、绑定、连接都清掉了，游戏侧数据不跟着删）")


@command("货币删除", tier=3, category="权限指令", help="扣掉某样货币：货币删除 <种类> <数量>",
         confirm=True)
async def cmd_del_currency(ctx: Ctx) -> str:
    if len(ctx.args) < 1:
        return ("用法：货币删除 <种类> <数量> 确认\n"
                "种类：白蜡 / 季蜡 / 爱心 / 升华 / 染料 / 季烛光 / 红蜡")
    name = ctx.args[0]
    kind = next((k for k, v in S.KIND_NAMES.items() if v == name), 0)
    if not kind:
        alias = {"蜡烛": S.KIND_CANDLE, "季": S.KIND_SEASON, "心": S.KIND_HEART,
                 "升华蜡烛": S.KIND_ASCENDED, "红": S.KIND_RED}
        kind = alias.get(name, 0)
    if not kind:
        return f"没有「{name}」这种货币。可选：" + " / ".join(S.KIND_NAMES.values())
    n = max(1, ctx.num(1, 1))
    r = await ctx.client.remove(kind, n)
    cur = await ctx.client.currency()
    return (f"➖ 已删除 {S.KIND_NAMES[kind]} {n}\n"
            f"{kv('剩余', r.get('balance', 0))}\n{cur_line(cur)}")


@command("混沌爱心", tier=3, category="权限指令", help="爱心拉满：混沌爱心 [数量，默认999]",
         confirm=True)
async def cmd_chaos_heart(ctx: Ctx) -> str:
    n = max(1, ctx.num(0, 999))
    r = await ctx.client.grant(S.KIND_HEART, n, "权限-混沌爱心")
    cur = await ctx.client.currency()
    return (f"❤️ 混沌爱心\n{kv('本次', n)}\n{kv('爱心总额', r.get('balance', 0))}\n{cur_line(cur)}")


@command("混沌季卡", tier=3, category="权限指令", help="季蜡 + 季烛光一起给：混沌季卡 [季蜡数]",
         confirm=True)
async def cmd_chaos_season(ctx: Ctx) -> str:
    n = max(1, ctx.num(0, 300))
    a = await ctx.client.grant(S.KIND_SEASON, n, "权限-混沌季卡")
    b = await ctx.client.grant(S.KIND_SEASON_LIGHT, n * 5, "权限-混沌季卡")
    cur = await ctx.client.currency()
    return (f"🌙 混沌季卡\n{kv('季蜡', a.get('balance', 0))}\n"
            f"{kv('季烛光', b.get('balance', 0))}\n{cur_line(cur)}")


@command("混沌礼包", tier=3, category="权限指令", help="三档礼包一次全领：混沌礼包",
         confirm=True, cooldown=20)
async def cmd_chaos_gift(ctx: Ctx) -> str:
    rows = []
    all_gifts: list[str] = []
    for tier in (1, 2, 3):
        r = await ctx.client.claim_gift(all_gifts=True, tier=tier)
        rows.append((f"{tier} 档", f"{len(r.get('gifts') or [])} 个"))
        all_gifts += list(r.get("gifts") or [])
    cur = await ctx.client.currency()
    return (f"🎁 混沌礼包（全档）\n" + table(rows)
            + f"\n{kv('合计', len(all_gifts))} 个\n{cur_line(cur)}")


@command("蜡烛小号", tier=3, category="权限指令", help="开个小号直接灌蜡烛：蜡烛小号 [蜡烛数]",
         cooldown=15)
async def cmd_candle_alt(ctx: Ctx) -> str:
    n = max(1, ctx.num(0, 1000))
    creds = await ctx.accounts.create_guest(ctx.qq, 1)
    cred = creds[0]
    c = await ctx.accounts.client_for(cred.player_id)
    await c.grant(S.KIND_CANDLE, n, "权限-蜡烛小号")
    cur = await c.currency()
    return (f"🕯 蜡烛小号已就绪\n{kv('player_id', cred.player_id)}\n"
            f"{kv('昵称', cred.nickname or '-')}\n{kv('蜡烛', cur.get('candles', 0))}\n"
            f"要用它发：游戏绑定 {cred.player_id} {cred.access_token}")


@command("离线跑图", tier=3, category="权限指令", help="丢到后台把图和任务走完，人不用在线",
         cooldown=20)
async def cmd_offline_run(ctx: Ctx) -> str:
    c = ctx.client
    await c.set_online(True)
    m = await c.unlock_maps(all_maps=True, shrine=True)
    w = await c.collect_wings(all_maps=True)
    t = await c.daily_tasks(all_tasks=True)
    await c.set_online(False)
    cur = await c.currency()
    daily = "%s/%s" % (t.get("done", 0), t.get("total", 0))
    return (f"👣 离线跑图完成（跑完已下线）\n"
            f"{kv('地图', len(m.get('unlocked') or []))} 张\n"
            f"{kv('光翼到手', w.get('gained', 0))}  {kv('光翼总数', w.get('total', 0))}\n"
            f"{kv('每日任务', daily)}\n"
            f"{cur_line(cur)}")


@command("批量操作", tier=3, category="权限指令", help="给多个号发同一条：批量操作 <指令> <数量> [账号...]",
         confirm=True)
async def cmd_batch(ctx: Ctx) -> str:
    if not ctx.args:
        return ("用法：批量操作 <白蜡|季蜡> <数量> [账号1 账号2 …] 确认\n"
                "不带账号就对你名下所有号执行。")
    what = ctx.args[0]
    n = ctx.num(1, 1)
    cmdname = "白蜡" if what in ("白蜡", "蜡烛", "candle") else "季蜡"
    targets = [a for a in ctx.args[2:] if a != "确认"]
    if not targets:
        targets = [a["player_id"] for a in ctx.store.accounts_of(ctx.qq, limit=50)]
    if not targets:
        return "你名下没有号，先「一键开号」或指定账号。"
    r = await ctx.client.batch(ctx.qq, f"{cmdname} {n}", targets)
    detail = r.get("detail") or []
    return (f"📦 批量操作：{cmdname} {n}\n"
            f"{kv('目标', len(targets))} 个号\n"
            f"{kv('成功', r.get('ok', 0))}  {kv('失败', r.get('failed', 0))}"
            + ("\n" + "\n".join(f"  · {d}" for d in detail[:10]) if detail else ""))
