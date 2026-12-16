"""国际服数据表：地图 / 动作 / 先祖 / 季节 / 商店 / 神坛 / 活动。

这里放的是「指令要引用的业务常量」——地图 id、动作名、先祖 id、商店货号。
名字用国际服英文原名 + 中文对照，格式化输出用中文，协议里传英文 id。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MapInfo:
    id: str
    cn: str
    en: str
    wings: int          # 该图光翼数量
    shrines: int        # 神坛数量


MAPS: list[MapInfo] = [
    MapInfo("isle_of_dawn", "晨岛", "Isle of Dawn", 9, 3),
    MapInfo("daylight_prairie", "云野", "Daylight Prairie", 13, 5),
    MapInfo("hidden_forest", "雨林", "Hidden Forest", 17, 5),
    MapInfo("valley_of_triumph", "霞谷", "Valley of Triumph", 15, 4),
    MapInfo("golden_wasteland", "暮土", "Golden Wasteland", 12, 4),
    MapInfo("vault_of_knowledge", "禁阁", "Vault of Knowledge", 10, 3),
    MapInfo("eye_of_eden", "伊甸", "Eye of Eden", 0, 1),
]

MAP_BY_ID = {m.id: m for m in MAPS}
MAP_ALIAS = {}
for _m in MAPS:
    MAP_ALIAS[_m.id] = _m.id
    MAP_ALIAS[_m.cn] = _m.id
    MAP_ALIAS[_m.en.lower()] = _m.id
    MAP_ALIAS[_m.cn.replace(" ", "")] = _m.id


def resolve_map(name: str) -> str:
    if not name:
        return ""
    key = name.strip()
    return MAP_ALIAS.get(key) or MAP_ALIAS.get(key.lower()) or ""


EMOTES: list[tuple[str, str]] = [
    ("wave", "挥手"), ("bow", "鞠躬"), ("laugh", "大笑"), ("cry", "哭泣"),
    ("dance", "跳舞"), ("sit", "坐下"), ("clap", "鼓掌"), ("point", "指"),
    ("shrug", "耸肩"), ("think", "思考"), ("cheer", "欢呼"), ("yawn", "打哈欠"),
    ("sneeze", "打喷嚏"), ("kiss", "飞吻"), ("hug", "拥抱"), ("highfive", "击掌"),
    ("facepalm", "捂脸"), ("salute", "敬礼"), ("nod", "点头"), ("shake", "摇头"),
    ("juggle", "杂耍"), ("playflute", "吹笛"), ("playharp", "弹竖琴"), ("playdrum", "敲鼓"),
]

EMOTE_NAMES = {i: n for i, n in EMOTES}


@dataclass(frozen=True)
class Ancestor:
    id: str
    cn: str
    en: str
    season: str
    hair: str        # 毕业发型 id（用于毕业/发型解锁）
    candle_cost: int
    heart_cost: int


ANCESTORS: list[Ancestor] = [
    Ancestor("butterfly_charmer", "蝶之眷顾者", "Butterfly Charmer", "gratitude", "hair_butterfly", 12, 3),
    Ancestor("crab_whisperer", "唤蟹人", "Crab Whisperer", "gratitude", "hair_crab", 14, 3),
    Ancestor("shy_ancestor", "害羞先祖", "Shy Ancestor", "gratitude", "hair_shy", 10, 2),
    Ancestor("noggin", "点脑先祖", "Noggin", "gratitude", "hair_noggin", 9, 2),
    Ancestor("slumbering_shipwright", "沉睡船匠", "Slumbering Shipwright", "gratitude", "hair_shipwright", 16, 4),
    Ancestor("handstanding_thrillseeker", "倒立冒险家", "Handstanding Thrillseeker", "gratitude", "hair_thrill", 11, 3),
    Ancestor("traveling_merchant", "旅行商人", "Traveling Merchant", "season_of_rhythm", "hair_merchant", 18, 4),
    Ancestor("troupe_greeter", "剧团迎宾", "Troupe Greeter", "season_of_rhythm", "hair_troupe", 15, 4),
    Ancestor("festival_spin_dancer", "旋舞者", "Festival Spin Dancer", "season_of_rhythm", "hair_spin", 13, 3),
    Ancestor("bearhug_hermit", "熊抱隐士", "Bearhug Hermit", "season_of_rhythm", "hair_bear", 17, 5),
    Ancestor("playfight_bro", "嬉斗伙伴", "Playfighting Herbalist", "season_of_belonging", "hair_herbalist", 12, 4),
    Ancestor("confident_sightseer", "自信观光客", "Confident Sightseer", "season_of_belonging", "hair_sightseer", 14, 4),
]

ANCESTOR_BY_ID = {a.id: a for a in ANCESTORS}
ANCESTOR_ALIAS: dict[str, str] = {}
for _a in ANCESTORS:
    ANCESTOR_ALIAS[_a.id] = _a.id
    ANCESTOR_ALIAS[_a.cn] = _a.id
    ANCESTOR_ALIAS[_a.en.lower()] = _a.id


def resolve_ancestor(name: str) -> str:
    if not name:
        return ""
    k = name.strip()
    return ANCESTOR_ALIAS.get(k) or ANCESTOR_ALIAS.get(k.lower()) or ""


@dataclass(frozen=True)
class ShopItem:
    id: str
    cn: str
    shop: str          # magic / cosmetic / hair / prop
    price_candle: int
    price_heart: int


MAGIC_SHOP: list[ShopItem] = [
    ShopItem("spell_wing_buff", "光翼加成卷轴", "magic", 5, 0),
    ShopItem("spell_glow", "发光卷轴", "magic", 3, 0),
    ShopItem("spell_shrink", "缩小卷轴", "magic", 4, 0),
    ShopItem("spell_grow", "变大卷轴", "magic", 4, 0),
    ShopItem("spell_firework", "烟花卷轴", "magic", 6, 0),
    ShopItem("spell_table", "桌子卷轴", "magic", 8, 0),
    ShopItem("spell_umbrella", "雨伞卷轴", "magic", 7, 0),
    ShopItem("spell_hug", "拥抱卷轴", "magic", 2, 1),
]

COSMETIC_SHOP: list[ShopItem] = [
    ShopItem("cape_white", "白色斗篷", "cosmetic", 30, 3),
    ShopItem("cape_black", "黑色斗篷", "cosmetic", 30, 3),
    ShopItem("cape_red", "红色斗篷", "cosmetic", 25, 2),
    ShopItem("hair_long", "长发", "hair", 20, 0),
    ShopItem("hair_short", "短发", "hair", 15, 0),
    ShopItem("mask_white", "白面具", "cosmetic", 18, 0),
]

ALL_ITEMS = {i.id: i for i in MAGIC_SHOP + COSMETIC_SHOP}


@dataclass(frozen=True)
class Altar:
    id: str
    cn: str
    map_id: str


ALTARS: list[Altar] = [
    Altar("altar_prairie", "云野坐坛", "daylight_prairie"),
    Altar("altar_forest", "雨林坐坛", "hidden_forest"),
    Altar("altar_valley", "霞谷坐坛", "valley_of_triumph"),
    Altar("altar_wasteland", "暮土坐坛", "golden_wasteland"),
    Altar("altar_vault", "禁阁坐坛", "vault_of_knowledge"),
]

ALTAR_BY_ID = {a.id: a for a in ALTARS}


@dataclass(frozen=True)
class Season:
    id: str
    cn: str
    en: str
    total_tasks: int
    starts_at: str = ""     # UTC 日期
    ends_at: str = ""

    def days_left(self, now: float | None = None) -> int:
        """距收季还有几天（不足一天按 0 算，收季后为 0）。"""
        if not self.ends_at:
            return 0
        import calendar
        import time as _t
        end = calendar.timegm(_t.strptime(self.ends_at, "%Y-%m-%d")) + 86400
        cur = now if now is not None else _t.time()
        return max(0, int((end - cur) // 86400))


# 当前赛季：珍珠季（2025-10-16 开启，2025-12-31 结束）
CURRENT_SEASON = Season("season_of_pearls", "珍珠季", "Season of Pearls", 12,
                        "2025-10-16", "2025-12-31")


@dataclass(frozen=True)
class Activity:
    id: str
    cn: str
    en: str
    guide: str
    rewards: tuple[str, ...]


CURRENT_ACTIVITY = Activity(
    "days_of_feast", "盛宴之日", "Days of Feast",
    "梦之村向导（Dream Village Guide）",
    ("礼物墙奖励", "雪球战徽章", "热可可", "姜饼人", "冬日斗篷"),
)

GIFT_TIERS = {
    1: [("gift_small_candle", "小蜡烛礼包", 5, 0), ("gift_heart_bundle", "爱心礼包", 0, 2)],
    2: [("gift_mid_candle", "中蜡烛礼包", 20, 0), ("gift_dye_pack", "染料礼包", 0, 1)],
    3: [("gift_big_candle", "大蜡烛礼包", 50, 0), ("gift_season_pack", "季蜡礼包", 0, 0)],
}

# 国服/国际服客户端下载入口（官方地址，2026-12 有效）
DOWNLOAD_URLS = {
    "ios": "https://apps.apple.com/app/sky-children-of-the-light/id1462117269",
    "android": "https://play.google.com/store/apps/details?id=com.tgc.sky.android",
    "switch": "https://www.nintendo.com/store/products/sky-children-of-the-light-switch/",
    "pc": "https://www.thatskygame.com/",
}

# 身高档（游戏里实际是 1~12 档的视觉高度）
HEIGHT_LEVELS = 12
BODY_TYPES = ["child", "teen", "adult", "tall"]
