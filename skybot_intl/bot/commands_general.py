"""通用功能指令（27 条）+ 辅助指令（菜单 / 登录方式 / 登录）。"""
from __future__ import annotations

from ..auth import PROVIDERS, AuthError, resolve_provider
from ..game import catalog
from ..proto import schema as S
from .router import Ctx, command, menu_text
from .text import cur_line, hhmm, kv, table


# ══════════════ 辅助 ══════════════
@command("菜单", tier=1, category="系统", help="看全部指令", needs_client=False,
         aliases=("help", "帮助", "指令", "菜单列表"), hidden=True)
async def cmd_menu(ctx: Ctx) -> str:
    return menu_text(ctx.tier)


@command("登录方式", tier=1, category="系统", help="六种登录渠道怎么走", needs_client=False,
         aliases=("登录渠道", "渠道"), hidden=True)
async def cmd_channels(ctx: Ctx) -> str:
    rows = []
    for key, meta in PROVIDERS.items():
        how = "令牌直换" if meta["kind"] == "token" else "授权页 + 授权码"
        rows.append((meta["cn"], f"{how} · {meta['note']}"))
    return ("🌐 国际服官方登录渠道（live / beta 双环境都已接）\n"
            + table(rows) +
            "\n\n用法：\n"
            "· 主机/渠道号：登录 索尼 <平台令牌>\n"
            "· 谷歌/苹果：登录 谷歌 <id_token> 或 登录 谷歌 授权码 <code>\n"
            "· 蒸汽：浏览器过 OpenID 后，把回跳地址里的 code 发我：登录 蒸汽 授权码 <code>\n"
            "· 手上已有令牌：游戏绑定 <player_id> <access_token>")


@command("登录", tier=1, category="系统", help="用渠道令牌/授权码登录", needs_client=False,
         aliases=("登陆", "oauth"), hidden=True)
async def cmd_login(ctx: Ctx) -> str:
    if len(ctx.args) < 2:
        return "用法：登录 <渠道> <令牌>\n例：登录 索尼 abcd... / 登录 谷歌 授权码 4/0AX...\n发「登录方式」看六个渠道"
    provider = resolve_provider(ctx.args[0])
    if not provider:
        return f"没有「{ctx.args[0]}」这个渠道。可选：索尼 / 谷歌 / 苹果 / 蒸汽 / 华为 / 任天堂"
    meta = PROVIDERS[provider]
    auth = ctx.accounts.auth

    is_code = ctx.args[1] in ("授权码", "code", "码")
    cred_arg = ctx.args[2] if is_code and len(ctx.args) > 2 else ctx.args[1]
    try:
        if is_code:
            cred = await auth.login_oauth_code(provider, cred_arg)
        elif meta["kind"] == "token":
            cred = await auth.login_oauth_signin(provider, cred_arg)
        else:
            cred = await auth.login_oauth(provider, cred_arg)
    except AuthError as e:
        return f"{meta['cn']}登录没成：{e.msg}"

    ctx.store.save_account(cred, ctx.qq, state="ready")
    ctx.store.bind(ctx.qq, cred.player_id)
    return (f"✅ {meta['cn']}登录成功\n"
            f"{kv('账号', cred.player_id)}\n"
            f"{kv('昵称', cred.nickname or '-')}\n"
            f"{kv('来源', meta['cn'])}\n"
            f"已设为默认号，直接发指令就能用")


# ══════════════ 账号类 ══════════════
@command("幸运小号", tier=1, category="通用功能", help="开一个号并检查能不能用",
         needs_client=False, aliases=("小号", "抽号", "幸运号"))
async def cmd_lucky(ctx: Ctx) -> str:
    cred, res = await ctx.accounts.open_lucky(ctx.qq)
    if not res.get("ok"):
        return f"🎲 号开出来了但没跑通\n{kv('账号', cred.player_id)}\n原因：{res.get('error')}"
    info, cur = res["info"], res["currency"]
    return (f"🎲 幸运小号到手\n"
            f"{kv('账号', cred.player_id)}\n"
            f"{kv('昵称', info.get('nickname') or cred.nickname or '-')}\n"
            f"{kv('光翼', info.get('winged_light', 0))}  {kv('身高', info.get('height', 0))}\n"
            f"{cur_line(cur)}\n"
            f"已设为你的默认号")


@command("账号信息", tier=1, category="通用功能", help="看等级 / 光翼 / 全部货币",
         aliases=("信息", "账号", "info"))
async def cmd_info(ctx: Ctx) -> str:
    info = await ctx.client.info()
    cur = await ctx.client.currency()
    lines = [
        "👤 账号信息",
        kv("账号", info.get("player_id") or ctx.player_id),
        kv("昵称", info.get("nickname") or "-"),
        kv("等级", info.get("level", 0)),
        kv("光翼", info.get("winged_light", 0)),
        kv("身高档位", f"{info.get('height', 0)} / {catalog.HEIGHT_LEVELS}"),
        kv("体型", info.get("body_type") or "-"),
        kv("发型", info.get("hair") or "-"),
        kv("斗篷", info.get("cape") or "-"),
        kv("在线", "是" if info.get("online") else "否"),
        kv("游戏时长", f"{int(info.get('playtime') or 0)} 分钟"),
        kv("建号时间", hhmm(float(info.get("created_at") or 0))),
        "",
        cur_line(cur),
    ]
    return "\n".join(lines)


@command("用户权限", tier=1, category="通用功能", help="看自己的权限等级和号数",
         needs_client=False, aliases=("权限", "我的权限", "等级", "自身权限"))
async def cmd_perm(ctx: Ctx) -> str:
    u = ctx.store.user(ctx.qq)
    accs = ctx.store.accounts_of(ctx.qq, limit=500)
    from ..store import TIER_NAMES
    rows = [
        ("权限等级", TIER_NAMES.get(int(u["tier"]), "-")),
        ("到期时间", hhmm(float(u["expires_at"])) if u["expires_at"] else "永久 / 未设置"),
        ("账号数量", f"{len(accs)} 个"),
        ("默认账号", ctx.store.bound(ctx.qq) or "未设置"),
    ]
    return "🔑 你的权限\n" + table(rows)


@command("一键开号", tier=1, category="通用功能", help="批量开新号：一键开号 [数量]",
         needs_client=False, aliases=("开号", "新号", "批量开号", "账号创建"))
async def cmd_create(ctx: Ctx) -> str:
    n = ctx.num(0, 1)
    cap = 3 if ctx.tier < 2 else 10
    n = max(1, min(n, cap))
    creds = await ctx.accounts.create_guest(ctx.qq, n)
    if not creds:
        return "开号没成功，稍后再试"
    ctx.store.bind(ctx.qq, creds[0].player_id)
    body = "\n".join(f"· {c.player_id}  {c.nickname or '(待命名)'}" for c in creds)
    return (f"✅ 开好 {len(creds)} 个号（单次上限 {cap}，权限越高越多）\n{body}\n"
            f"默认已切到第一个，发「新号开门」可以直接把这批号的地图和神龛全开")


@command("闪退修复", tier=1, category="通用功能", help="闪退/卡登录修复：闪退修复 [1-3]",
         aliases=("闪退", "修复闪退", "卡登录"))
async def cmd_crash(ctx: Ctx) -> str:
    level = max(1, min(ctx.num(0, 2), 3))
    r = await ctx.client.crash_fix(level)
    actions = r.get("actions") or []
    return (f"🔧 闪退修复（{'轻' if level == 1 else '标准' if level == 2 else '深度'}）\n"
            f"{kv('处理项', len(actions))}\n" +
            "\n".join(f"· {a}" for a in actions[:10]) +
            "\n修完重进游戏就行")


@command("游戏绑定", tier=1, category="通用功能", help="导入自己的号：游戏绑定 <player_id> <令牌>",
         needs_client=False, aliases=("绑定", "导入账号", "账号绑定"))
async def cmd_bind(ctx: Ctx) -> str:
    if len(ctx.args) < 2:
        return ("用法：游戏绑定 <player_id> <access_token>\n"
                "· 有自己的号：把 player_id 和令牌发进来，直接导入\n"
                "· 没有：发「一键开号」或者「登录 索尼 <令牌>」")
    pid, token = ctx.args[0], ctx.args[1]
    try:
        cred = await ctx.accounts.auth.login_token(pid, token)
    except AuthError as e:
        return f"导入失败：{e.msg}"
    ctx.store.save_account(cred, ctx.qq, state="ready")
    ctx.store.bind(ctx.qq, cred.player_id)
    return (f"✅ 已绑定\n{kv('账号', cred.player_id)}\n{kv('昵称', cred.nickname or '-')}\n"
            f"以后指令默认走这个号")


@command("新号开门", tier=1, category="通用功能", help="新号一键开全地图 + 神龛",
         aliases=("开门", "开图"))
async def cmd_open_door(ctx: Ctx) -> str:
    r = await ctx.client.unlock_maps(all_maps=True, shrine=True)
    await ctx.client.set_online(True, "isle_of_dawn")
    maps = r.get("unlocked") or []
    return (f"🚪 新号开门完成\n"
            f"{kv('解锁地图', len(maps))}  {kv('神龛', r.get('shrines', 0))}\n" +
            "  ".join(maps[:10]))


# ══════════════ 解锁类 ══════════════
@command("全部动作", tier=1, category="通用功能", help="解锁全部动作/表情",
         aliases=("动作解锁", "解锁动作", "动作", "动画添加"))
async def cmd_emotes(ctx: Ctx) -> str:
    r = await ctx.client.unlock_emotes(all_emotes=True)
    return (f"💃 动作全解锁\n{kv('已解锁', r.get('count', 0))} 个\n"
            + "  ".join(n for _, n in catalog.EMOTES[:16]) + " …")


@command("先祖白蜡", tier=1, category="通用功能", help="把先祖树上能领的白蜡节点全领",
         aliases=("常驻白蜡", "白蜡", "领白蜡"))
async def cmd_ancestor_candles(ctx: Ctx) -> str:
    a = await ctx.client.ancestors(season_only=False)
    names = a.get("names") or []
    r = await ctx.client.exchange(all_ancestors=True, node=-1)
    cur = await ctx.client.currency()
    return (f"🕯 先祖白蜡领取完成\n"
            f"{kv('涉及先祖', len(names))} 个\n"
            f"{kv('到手白蜡', r.get('candles', 0))}  {kv('到手爱心', r.get('hearts', 0))}\n"
            f"{cur_line(cur)}")


@command("伊甸献祭", tier=1, category="通用功能", help="自动走伊甸：伊甸献祭 [模式1-3]",
         aliases=("献祭", "伊甸", "跑伊甸"))
async def cmd_eden(ctx: Ctx) -> str:
    mode = max(1, min(ctx.num(0, 2), 3))
    r = await ctx.client.sacrifice(mode=mode, auto=True)
    return (f"🔥 伊甸献祭完成\n"
            f"{kv('模式', mode)}\n"
            f"{kv('升华蜡烛', r.get('ascended', 0))}\n"
            f"{kv('损失光翼', r.get('wings_lost', 0))}\n"
            f"{kv('全流程走完', '是' if r.get('completed') else '否')}")


@command("地图神龛", tier=1, category="通用功能", help="解锁神龛：地图神龛 [地图名]",
         aliases=("神龛", "开神龛", "地图解锁"))
async def cmd_shrine(ctx: Ctx) -> str:
    name = ctx.arg
    if name:
        mid = catalog.resolve_map(name)
        if not mid:
            opts = " / ".join(m.cn for m in catalog.MAPS)
            return f"没有「{name}」这张图。可选：{opts}"
        r = await ctx.client.unlock_maps(map_id=mid, shrine=True)
        m = catalog.MAP_BY_ID[mid]
        return f"⛩ {m.cn} 神龛解锁\n{kv('神龛', r.get('shrines', m.shrines))} 座"
    r = await ctx.client.unlock_maps(all_maps=True, shrine=True)
    return (f"⛩ 全图神龛解锁\n{kv('神龛', r.get('shrines', 0))} 座 / "
            f"{sum(m.shrines for m in catalog.MAPS)} 座")


@command("光翼收集", tier=1, category="通用功能", help="收光翼：光翼收集 [地图名|全部]",
         aliases=("收光翼", "光翼", "翼", "光翼获取"))
async def cmd_wings(ctx: Ctx) -> str:
    name = ctx.arg
    info = await ctx.client.info()
    if not name or name in ("全部", "全图", "all"):
        r = await ctx.client.collect_wings(all_maps=True)
        return (f"🪽 全图光翼收集\n"
                f"{kv('本次获得', r.get('gained', 0))}\n"
                f"{kv('当前光翼', r.get('total', info.get('winged_light', 0)))}"
                f" / {sum(m.wings for m in catalog.MAPS)}")
    mid = catalog.resolve_map(name)
    if not mid:
        return "没有这张图。可选：" + " / ".join(m.cn for m in catalog.MAPS)
    r = await ctx.client.collect_wings(map_id=mid)
    m = catalog.MAP_BY_ID[mid]
    return (f"🪽 {m.cn} 光翼收集\n{kv('本次获得', r.get('gained', 0))}\n"
            f"{kv('当前光翼', r.get('total', 0))} / {sum(x.wings for x in catalog.MAPS)}")


@command("收永久翼", tier=1, category="通用功能", help="领先祖永久翼（wing_buffs）：收永久翼",
         aliases=("永久翼", "光翼加成", "领永久翼", "wing_buffs"))
async def cmd_wing_buffs(ctx: Ctx) -> str:
    r = await ctx.client.collect_wing_buffs()
    gained = int(r.get("gained", 0) or 0)
    names = [catalog.ANCESTOR_BY_ID[i].cn for i in (r.get("buff_ids") or [])
             if i in catalog.ANCESTOR_BY_ID]
    head = "🪽 永久翼已收" if gained else "🪽 没有待领的永久翼"
    lines = [head,
             f"{kv('本次领取', gained)}",
             f"{kv('永久翼总数', r.get('buffs', 0))}  {kv('当前光翼', r.get('total', 0))}"]
    if names:
        lines.append("  ".join(names[:12]) + (" …" if len(names) > 12 else ""))
    elif not gained:
        lines.append("先去「先祖兑换」解锁先祖树，永久翼才会解锁")
    return "\n".join(lines)


@command("魔法商店", tier=1, category="通用功能", help="买魔法：魔法商店 [卷轴名|全部]",
         aliases=("魔法", "买魔法", "卷轴"))
async def cmd_magic(ctx: Ctx) -> str:
    name = ctx.arg
    spell_id = ""
    if name and name not in ("全部", "all", "全买"):
        for it in catalog.MAGIC_SHOP:
            if name in it.cn or name in it.id:
                spell_id = it.id
                break
        if not spell_id:
            return "没这个卷轴。可选：" + " / ".join(i.cn for i in catalog.MAGIC_SHOP)
    r = await ctx.client.magic(all_spells=not spell_id, spell_id=spell_id)
    got = r.get("spells") or []
    return (f"🧪 魔法商店\n"
            f"{kv('到手', len(got))} 个\n" +
            ("  ".join(got[:10]) if got else "· 库存里没有可买的了") +
            f"\n{kv('剩余白蜡', r.get('candles', 0))}")


@command("体型重塑", tier=1, category="通用功能", help="改身高/体型：体型重塑 [1-12|随机]",
         aliases=("重塑", "改身高", "身高"))
async def cmd_reshape(ctx: Ctx) -> str:
    a = ctx.arg
    if not a or a in ("随机", "random", "随便"):
        r = await ctx.client.reshape(random=True)
    else:
        h = max(1, min(ctx.num(0, 6), catalog.HEIGHT_LEVELS))
        r = await ctx.client.reshape(height=h)
    return (f"📏 体型重塑完成\n"
            f"{kv('身高档位', f'{r.get(chr(104)+chr(101)+chr(105)+chr(103)+chr(104)+chr(116), 0)} / {catalog.HEIGHT_LEVELS}')}\n"
            f"{kv('体型', r.get('body_type') or '-')}")


@command("身高查询", tier=1, category="通用功能", help="看当前身高档位和体型",
         aliases=("查身高", "我的身高"))
async def cmd_height(ctx: Ctx) -> str:
    info = await ctx.client.info()
    h = int(info.get("height") or 0)
    bar = "▮" * max(0, min(h, catalog.HEIGHT_LEVELS)) + "▯" * max(0, catalog.HEIGHT_LEVELS - h)
    return (f"📏 身高查询\n"
            f"{kv('档位', f'{h} / {catalog.HEIGHT_LEVELS}')}\n"
            f"{bar}\n"
            f"{kv('体型', info.get('body_type') or '-')}")


@command("红石红蜡", tier=1, category="通用功能", help="领红石的红蜡：红石红蜡 [数量]",
         aliases=("红石", "红蜡", "红石任务", "红石奖励"))
async def cmd_red(ctx: Ctx) -> str:
    n = max(1, min(ctx.num(0, 3), 20))
    r = await ctx.client.grant(S.KIND_RED, n, "red_shard")
    cur = await ctx.client.currency()
    return (f"🩸 红石奖励已领\n{kv('本次红蜡', n)}\n"
            f"{kv('余额', r.get('balance', 0))}\n{cur_line(cur)}")


@command("毕业发型", tier=1, category="通用功能", help="解锁毕业发型：毕业发型 [先祖名|全部]",
         aliases=("发型", "毕业头", "换发型"))
async def cmd_graduate(ctx: Ctx) -> str:
    name = ctx.arg
    if name and name not in ("全部", "all", "全要"):
        aid = catalog.resolve_ancestor(name)
        if not aid:
            return "没这个先祖。可选：" + " / ".join(a.cn for a in catalog.ANCESTORS)
        r = await ctx.client.graduate(ancestor_id=aid)
        return f"💇 毕业发型解锁\n{kv('到手', ', '.join(r.get('hairs') or []) or '-')}"
    r = await ctx.client.graduate(all_ancestors=True)
    hairs = r.get("hairs") or []
    return (f"💇 全部毕业发型解锁\n{kv('数量', len(hairs))}\n"
            + "  ".join(hairs[:10]))


@command("季节任务", tier=1, category="通用功能", help="一键做季节任务",
         aliases=("季任务", "做季节任务", "季节"))
async def cmd_season_task(ctx: Ctx) -> str:
    r = await ctx.client.season_tasks(all_tasks=True)
    s = await ctx.client.season()
    return (f"✨ 季节任务\n"
            f"{kv('赛季', s.get('season_name') or catalog.CURRENT_SEASON.cn)}\n"
            f"{kv('本次完成', r.get('done', 0))} 个\n"
            f"{kv('进度', f'{s.get(chr(116)+chr(97)+chr(115)+chr(107)+chr(115)+chr(95)+chr(100)+chr(111)+chr(110)+chr(101), 0)} / {s.get(chr(116)+chr(97)+chr(115)+chr(107)+chr(115)+chr(95)+chr(116)+chr(111)+chr(116)+chr(97)+chr(108), 0)}')}\n"
            f"{kv('季蜡', r.get('season_candles', s.get('season_candles', 0)))}")


@command("先祖兑换", tier=1, category="通用功能", help="兑换先祖物品：先祖兑换 [先祖名|全部]",
         aliases=("兑换", "复刻", "换物品", "物品兑换"))
async def cmd_exchange(ctx: Ctx) -> str:
    name = ctx.arg
    if name and name not in ("全部", "all", "全换"):
        aid = catalog.resolve_ancestor(name)
        if not aid:
            return "没这个先祖。可选：" + " / ".join(a.cn for a in catalog.ANCESTORS)
        r = await ctx.client.exchange(ancestor_id=aid, all_ancestors=False)
    else:
        r = await ctx.client.exchange(all_ancestors=True)
    items = r.get("items") or []
    return (f"🎁 先祖兑换完成\n"
            f"{kv('到手物品', len(items))}\n" +
            (("  ".join(items[:12]) + "\n") if items else "") +
            f"{kv('花费白蜡', r.get('candles', 0))}  {kv('花费爱心', r.get('hearts', 0))}")


@command("坐坛爱心", tier=1, category="通用功能", help="坐坛领爱心：坐坛爱心 [坛名|全部]",
         aliases=("坐坛", "领爱心", "爱心", "向导爱心"))
async def cmd_altar(ctx: Ctx) -> str:
    name = ctx.arg
    if name and name not in ("全部", "all"):
        hit = next((a for a in catalog.ALTARS if name in a.cn or name in a.id), None)
        if hit is None:
            return "没这个坛。可选：" + " / ".join(a.cn for a in catalog.ALTARS)
        r = await ctx.client.altar_heart(altar_id=hit.id)
    else:
        r = await ctx.client.altar_heart(all_altars=True)
    return (f"❤️ 坐坛爱心\n"
            f"{kv('本次', r.get('gained', 0))} 颗\n"
            f"{kv('爱心总额', r.get('hearts', 0))}")


@command("红点消除", tier=1, category="通用功能", help="清红点：红点消除 [范围]",
         aliases=("红点", "清红点", "去红点"))
async def cmd_reddot(ctx: Ctx) -> str:
    scope = ctx.arg or "all"
    r = await ctx.client.clear_reddots(scope)
    return f"🔴 红点消除\n{kv('范围', scope)}\n{kv('清理项', r.get('cleared', 0))}"


@command("收取心火", tier=1, category="通用功能", help="收星盘心火",
         aliases=("心火", "收心火", "星盘心火"))
async def cmd_hearts_in(ctx: Ctx) -> str:
    r = await ctx.client.receive_hearts()
    return (f"💗 心火已收\n{kv('本次', r.get('gained', 0))} 颗\n"
            f"{kv('爱心总额', r.get('hearts', 0))}")


@command("衣柜操作", tier=1, category="通用功能", help="看衣柜/换装：衣柜操作 [装备 物品id]",
         aliases=("衣柜", "换装", "装备"))
async def cmd_wardrobe(ctx: Ctx) -> str:
    if ctx.args and ctx.args[0] in ("装备", "穿", "equip") and len(ctx.args) > 1:
        r = await ctx.client.equip(ctx.args[1])
        return f"👕 已换上\n{kv('当前装备', r.get('equipped') or ctx.args[1])}"
    r = await ctx.client.wardrobe()
    ids = r.get("cosmetic_ids") or []
    return (f"👕 衣柜\n"
            f"{kv('已拥有', len(ids))} 件\n"
            f"{kv('当前穿', r.get('equipped') or '-')}\n" +
            (("  ".join(ids[:14]) + (" …" if len(ids) > 14 else "")) if ids else "· 衣柜空的，先去「先祖兑换」或商店买"))


@command("一键炸翼", tier=2, category="通用功能", help="炸翼换升华：一键炸翼 [保留数] 确认",
         confirm=True, aliases=("炸翼", "爆翼"))
async def cmd_burst(ctx: Ctx) -> str:
    keep = max(0, min(ctx.num(0, 0), 200))
    r = await ctx.client.burst_wings(keep=keep)
    return (f"💥 炸翼完成\n"
            f"{kv('损失光翼', r.get('lost', 0))}\n"
            f"{kv('剩余', r.get('left', 0))}\n"
            f"{kv('换到升华蜡烛', r.get('ascended_gained', 0))}")


@command("合成蜡烛", tier=1, category="通用功能", help="烛光合成：合成蜡烛 [烛光数]",
         aliases=("合成", "蜡烛合成", "合蜡烛", "货币合成"))
async def cmd_merge(ctx: Ctx) -> str:
    light = ctx.num(0, 0)
    r = await ctx.client.merge_candles(light=max(0, light))
    return (f"🕯 蜡烛合成\n"
            f"{kv('白蜡余额', r.get('candles', 0))}\n"
            f"{kv('剩余烛光', r.get('remaining_light', 0))}")


@command("玩家系统", tier=1, category="通用功能", help="看/改角色体型：玩家系统 [体型]",
         aliases=("角色体型", "体型", "身体"))
async def cmd_body(ctx: Ctx) -> str:
    a = ctx.arg
    if a:
        bt = a if a in catalog.BODY_TYPES else ""
        if not bt:
            return "体型可选：" + " / ".join(catalog.BODY_TYPES)
        r = await ctx.client.reshape(body_type=bt)
        return f"🧍 体型已改\n{kv('当前', r.get('body_type') or bt)}\n{kv('身高', r.get('height', 0))}"
    info = await ctx.client.info()
    return (f"🧍 角色体型\n{kv('当前', info.get('body_type') or '-')}\n"
            f"{kv('可选', ' / '.join(catalog.BODY_TYPES))}\n"
            f"{kv('身高档位', info.get('height', 0))}")


@command("游戏信息", tier=1, category="通用功能", help="赛季/活动/地图总览", needs_client=False,
         aliases=("游戏版本", "季节信息", "总览"))
async def cmd_game_info(ctx: Ctx) -> str:
    s = catalog.CURRENT_SEASON
    a = catalog.CURRENT_ACTIVITY
    maps = "  ".join(f"{m.cn}({m.wings}翼)" for m in catalog.MAPS)
    return (f"🌍 光遇国际服 · 当前信息\n"
            f"{kv('赛季', f'{s.cn} / {s.en}')}\n"
            f"{kv('活动', f'{a.cn} / {a.en}')}\n"
            f"{kv('活动向导', a.guide)}\n"
            f"{kv('地图', '')}\n  {maps}\n"
            f"{kv('总光翼', sum(m.wings for m in catalog.MAPS))}  "
            f"{kv('总神龛', sum(m.shrines for m in catalog.MAPS))}")


@command("在线功能", tier=1, category="通用功能", help="上线/下线：在线功能 [上线|下线] [地图]",
         aliases=("在线跑图", "上线", "挂机"))
async def cmd_online(ctx: Ctx) -> str:
    on = ctx.args[0] not in ("下线", "off", "关") if ctx.args else True
    mid = ""
    if len(ctx.args) > 1:
        mid = catalog.resolve_map(ctx.args[1])
    r = await ctx.client.set_online(on, mid)
    return (f"{'🟢' if r.get('online') else '⚫️'} 在线状态\n"
            f"{kv('状态', '在线' if r.get('online') else '离线')}\n"
            f"{kv('所在图', catalog.MAP_BY_ID.get(r.get('map_id', ''), catalog.MAPS[0]).cn if r.get('map_id') else '-')}\n"
            f"{kv('已在线时长', f'{int(r.get(chr(115)+chr(101)+chr(115)+chr(115)+chr(105)+chr(111)+chr(110)+chr(95)+chr(97)+chr(103)+chr(101), 0))} 秒')}")


@command("霞谷蜡烛", tier=1, category="通用功能", help="跑霞谷收蜡烛 + 领日常",
         aliases=("霞谷", "跑霞谷", "蜡烛"))
async def cmd_valley(ctx: Ctx) -> str:
    await ctx.client.teleport("valley_of_triumph")
    r = await ctx.client.daily_tasks(all_tasks=True)
    cur = await ctx.client.currency()
    return (f"🏔 霞谷蜡烛跑完\n"
            f"{kv('日常完成', f'{r.get(chr(100)+chr(111)+chr(110)+chr(101), 0)} / {r.get(chr(116)+chr(111)+chr(116)+chr(97)+chr(108), 0)}')}\n"
            f"{kv('到手白蜡', r.get('candles', 0))}\n"
            f"{cur_line(cur)}")


@command("卡密使用", tier=1, category="通用功能", help="用卡密开权限：卡密使用 SKY-XXXX-XXXX-XXXX",
         needs_client=False, aliases=("卡密", "激活卡", "用卡"))
async def cmd_card(ctx: Ctx) -> str:
    if not ctx.args:
        return "用法：卡密使用 SKY-XXXX-XXXX-XXXX"
    r = ctx.store.redeem_card(ctx.args[0], ctx.qq)
    if not r.get("ok"):
        return f"卡密没用上：{r.get('msg')}"
    from ..store import TIER_NAMES
    return (f"🎫 卡密生效\n"
            f"{kv('权限', TIER_NAMES.get(r['tier'], '-'))}\n"
            f"{kv('有效期', f'{r[chr(100)+chr(97)+chr(121)+chr(115)]} 天')}\n"
            f"现在可以发测服指令了")


@command("兑换复刻", tier=1, category="通用功能", help="复刻先祖全换：兑换复刻",
         aliases=("复刻兑换", "换复刻"))
async def cmd_reprint(ctx: Ctx) -> str:
    r = await ctx.client.exchange(all_ancestors=True, node=-1)
    items = r.get("items") or []
    cur = await ctx.client.currency()
    return (f"📦 复刻兑换完成\n"
            f"{kv('到手', len(items))} 件\n" +
            (("  ".join(items[:12]) + "\n") if items else "") +
            f"{cur_line(cur)}")


@command("下载地址", tier=1, category="通用功能", help="国际服客户端下载入口", needs_client=False,
         aliases=("下载", "客户端", "安卓下载", "苹果下载"))
async def cmd_download(ctx: Ctx) -> str:
    rows = [
        ("iOS", catalog.DOWNLOAD_URLS["ios"]),
        ("安卓", catalog.DOWNLOAD_URLS["android"]),
        ("Switch", catalog.DOWNLOAD_URLS["switch"]),
        ("PC", catalog.DOWNLOAD_URLS["pc"]),
    ]
    return "📥 光遇国际服客户端\n" + "\n".join(f"· {k}\n  {v}" for k, v in rows) + \
        "\n\n注意：国际服和国服不通用，登号前留意版本。"


@command("一键毕业", tier=2, category="通用功能", help="全部先祖毕业：一键毕业 确认", confirm=True,
         aliases=("毕业", "全毕业"))
async def cmd_graduate_all(ctx: Ctx) -> str:
    r = await ctx.client.graduate(all_ancestors=True)
    hairs = r.get("hairs") or []
    cur = await ctx.client.currency()
    return (f"🎓 一键毕业完成\n"
            f"{kv('毕业发型', len(hairs))} 个\n" +
            (("  ".join(hairs[:12]) + "\n") if hairs else "") +
            f"{cur_line(cur)}")


@command("活动向导", tier=1, category="通用功能", help="看当前活动 + 领奖励",
         aliases=("活动", "向导", "节日活动"))
async def cmd_activity(ctx: Ctx) -> str:
    info = await ctx.client.activity()
    if ctx.args and ctx.args[0] in ("领取", "领", "claim"):
        r = await ctx.client.claim_activity(all_rewards=True)
        got = r.get("claimed") or []
        return (f"🎉 {info.get('event_name') or catalog.CURRENT_ACTIVITY.cn} 奖励已领\n"
                f"{kv('到手', len(got))}\n" + "\n".join(f"· {i}" for i in got[:12]))
    rewards = info.get("rewards") or list(catalog.CURRENT_ACTIVITY.rewards)
    return (f"🎉 {info.get('event_name') or catalog.CURRENT_ACTIVITY.cn}\n"
            f"{kv('剩余天数', info.get('days_left', 0))}\n"
            f"{kv('向导', info.get('guide') or catalog.CURRENT_ACTIVITY.guide)}\n"
            f"{kv('奖励', '')}\n" + "\n".join(f"· {r}" for r in rewards) +
            "\n领奖励：活动向导 领取")


@command("染色蜡烛", tier=2, category="通用功能", help="把蜡烛染色：染色蜡烛 <颜色> [数量]",
         aliases=("蜡烛染色", "染蜡烛"))
async def cmd_dye_candle(ctx: Ctx) -> str:
    if not ctx.args:
        return "用法：染色蜡烛 <颜色> [数量]\n颜色可填 red / blue / green / gold / white"
    color = ctx.args[0]
    n = max(1, min(ctx.num(1, 1), 50))
    r = await ctx.client.dye_candle(color, n)
    return f"🎨 蜡烛染色完成\n{kv('颜色', color)}\n{kv('数量', n)}\n{kv('染料余额', r.get('dyes', 0))}"


@command("物品染色", tier=2, category="通用功能", help="给物品染色：物品染色 <物品id> <色号0-9>",
         aliases=("染色", "染衣服"))
async def cmd_dye_item(ctx: Ctx) -> str:
    if len(ctx.args) < 2:
        return "用法：物品染色 <物品id> <色号 0-9>\n例：物品染色 cape_white 3"
    item = ctx.args[0]
    color = max(0, min(ctx.num(1, 0), 9))
    r = await ctx.client.dye_item(item, color)
    return (f"🎨 物品染色完成\n{kv('物品', r.get('item_id') or item)}\n"
            f"{kv('色号', r.get('color', color))}")


# ══════════════ 社交 / 任务 / 换季 ══════════════
@command("好友系统", tier=1, category="通用功能", help="看好友 / 互火：好友系统 [送火]",
         aliases=("好友", "星盘", "互火"))
async def cmd_friends(ctx: Ctx) -> str:
    f = await ctx.client.friends()
    names = f.get("names") or []
    rows = [(n, "在线" if i < int(f.get("online", 0)) else "离线")
            for i, n in enumerate(names)]
    if ctx.args and ctx.args[0] in ("送火", "送心", "发心", "互火"):
        s = await ctx.client.send_hearts(None)
        return (f"🔥 互火完成\n{kv('送出', s.get('sent', 0))} 位\n"
                f"{kv('对象', ', '.join(s.get('targets') or []) or '-')}\n\n"
                + table(rows[:20]))
    return (f"👥 好友星盘\n{kv('好友', len(names))} 位  {kv('在线', f.get('online', 0))}\n"
            + table(rows[:20]))


@command("查询小黑", tier=1, category="通用功能", help="按昵称查人：查询小黑 <昵称>",
         aliases=("查小黑", "找小黑", "查玩家"))
async def cmd_find_unknown(ctx: Ctx) -> str:
    if not ctx.arg:
        return "用法：查询小黑 <昵称或 player_id 片段>"
    key = ctx.arg.strip()
    f = await ctx.client.friends()
    ids = f.get("ids") or []
    names = f.get("names") or []
    hits = [(i, n) for i, n in zip(ids, names)
            if key in n or key in i or i.endswith(key)]
    if not hits:
        return (f"🔍 没查到「{key}」\n"
                f"现在星盘上有 {len(ids)} 位好友，换个昵称片段或 player_id 尾号试试")
    return (f"🔍 查到 {len(hits)} 位\n"
            + table([(n, i) for i, n in hits[:15]]))


@command("每日任务", tier=1, category="通用功能", help="一键做完每日任务（白蜡+季烛光）",
         aliases=("日常", "做任务", "日任务"))
async def cmd_daily(ctx: Ctx) -> str:
    r = await ctx.client.daily_tasks(all_tasks=True)
    cur = await ctx.client.currency()
    done = "%s/%s" % (r.get("done", 0), r.get("total", 0))
    return (f"📋 每日任务\n{kv('完成', done)}\n"
            f"{kv('白蜡', r.get('candles', 0))}\n{cur_line(cur)}")


@command("季节转白", tier=1, category="通用功能", help="季蜡转白蜡：季节转白 [数量|全部]",
         aliases=("季转白", "转白蜡", "换白蜡"))
async def cmd_season_to_white(ctx: Ctx) -> str:
    n = ctx.num(0, 0)
    all_ = (not ctx.args) or ctx.args[0] in ("全部", "all")
    before = await ctx.client.currency()
    r = await ctx.client.season_convert(amount=n, convert_all=all_)
    return (f"✨ 季蜡 → 白蜡\n"
            f"{kv('原季蜡', before.get('season_candles', 0))}\n"
            f"{kv('现在白蜡', r.get('candles', 0))}  {kv('剩季蜡', r.get('season_candles', 0))}")
