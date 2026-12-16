"""测服专用指令（6 条，需要测试权限）：季蜡 / 礼包 / 赠送 / 物品染色。

这些在正式服里是「活动/礼包」相关，默认只给测试权限用，普通用户发会被权限挡回去。
"""
from __future__ import annotations

from ..game import catalog
from ..proto import schema as S
from .router import Ctx, command
from .text import cur_line, kv, table


@command("季蜡获取", tier=2, category="测服专用", help="发季节蜡烛：季蜡获取 [数量]",
         aliases=("领季蜡", "刷季蜡"))
async def cmd_season_candles(ctx: Ctx) -> str:
    n = max(1, ctx.num(0, 10))
    r = await ctx.client.grant(S.KIND_SEASON, n, "测服-季蜡获取")
    cur = await ctx.client.currency()
    return (f"✨ 季蜡已到账\n{kv('本次', n)}\n{kv('当前季蜡', r.get('balance', 0))}\n{cur_line(cur)}")


@command("礼包获取", tier=2, category="测服专用", help="领当前礼包：礼包获取 [档位1-3]",
         aliases=("领礼包", "刷礼包"))
async def cmd_gift_get(ctx: Ctx) -> str:
    tier = max(1, min(ctx.num(0, 1), 3))
    r = await ctx.client.claim_gift(all_gifts=True, tier=tier)
    gifts = r.get("gifts") or []
    return (f"🎁 礼包已领取（{tier} 档）\n"
            f"{kv('到手', len(gifts))} 个\n"
            + (table([(g, "已入库") for g in gifts]) if gifts else "  （这档已经领完了）")
            + f"\n{kv('白蜡', r.get('candles', 0))}  {kv('爱心', r.get('hearts', 0))}")


@command("季蜡赠送", tier=2, category="测服专用", help="给指定号送季蜡：季蜡赠送 <player_id> [数量]",
         confirm=True)
async def cmd_season_gift(ctx: Ctx) -> str:
    if not ctx.args:
        return "用法：季蜡赠送 <player_id> [数量] 确认"
    target = ctx.args[0]
    n = ctx.num(1, 10)
    r = await ctx.client.batch(ctx.qq, f"季蜡 {n}", [target])
    return (f"✨ 季蜡赠送完成\n{kv('目标', target)}\n{kv('数量', n)}\n"
            f"{kv('成功', r.get('ok', 0))}  {kv('失败', r.get('failed', 0))}")


@command("礼包赠送", tier=2, category="测服专用", help="领礼包并转给指定号：礼包赠送 <player_id> [档位]",
         confirm=True)
async def cmd_gift_send(ctx: Ctx) -> str:
    if not ctx.args:
        return "用法：礼包赠送 <player_id> [档位1-3] 确认"
    target = ctx.args[0]
    tier = max(1, min(ctx.num(1, 1), 3))
    r = await ctx.client.claim_gift(all_gifts=True, tier=tier)
    candles = int(r.get("candles", 0) or 0)
    out = ""
    if candles:
        b = await ctx.client.batch(ctx.qq, f"白蜡 {candles}", [target])
        out = f"\n{kv('蜡烛已转给', target)}（成功 {b.get('ok', 0)} / 失败 {b.get('failed', 0)}）"
    return (f"🎁 礼包赠送完成（{tier} 档）\n"
            f"{kv('礼包', len(r.get('gifts') or []))} 个\n"
            f"{kv('蜡烛', candles)}  {kv('爱心留在本号', r.get('hearts', 0))}" + out)


@command("指定礼包", tier=2, category="测服专用", help="精确领某一档：指定礼包 <档位1-3>", confirm=True)
async def cmd_gift_tier(ctx: Ctx) -> str:
    tier = max(1, min(ctx.num(0, 1), 3))
    rows = [("id", "内容", "白蜡", "爱心")]
    for gid, cn, c, h in catalog.GIFT_TIERS.get(tier, []):
        rows.append((gid, cn, str(c), str(h)))
    body = "\n".join(f"  {a:<20} {b:<10} {c:<6} {d}" for a, b, c, d in rows)
    r = await ctx.client.claim_gift(all_gifts=True, tier=tier)
    return (f"🎁 指定礼包（{tier} 档）\n{body}\n\n"
            f"{kv('已领', len(r.get('gifts') or []))} 个\n"
            f"{kv('白蜡', r.get('candles', 0))}  {kv('爱心', r.get('hearts', 0))}")


@command("物品染色", tier=2, category="测服专用", help="给物品染色：物品染色 <物品id> <色号>",
         aliases=("染色物品", "改色"))
async def cmd_dye_item(ctx: Ctx) -> str:
    if len(ctx.args) < 2:
        return "用法：物品染色 <物品id> <色号>  （色号是整数，1 白 / 2 红 / 3 黄 / 4 绿 …）"
    item = ctx.args[0]
    color = ctx.num(1, 1)
    r = await ctx.client.dye_item(item, color)
    return (f"🎨 染色完成\n{kv('物品', r.get('item_id') or item)}\n"
            f"{kv('色号', r.get('color') or color)}")
