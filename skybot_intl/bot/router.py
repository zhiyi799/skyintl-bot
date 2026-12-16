"""指令路由：解析 → 权限 → 二次确认 → 取账号 → 执行 → 审计。

指令名跟群里那张图一字不差，别名里兼容简写（比如「信息」→「账号信息」）。
每一档权限对应一个最小等级，等级不够直接回权限不足，不执行任何协议调用。
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Awaitable, Callable

from ..game import GameError, SkyClient
from ..store import TIER_NAMES, Store
from .accounts import AccountError, AccountManager

PREFIXES = ("#", "/", "＃", "!", "！", "光遇", "sky", "Sky")


@dataclass
class Ctx:
    qq: str
    tier: int
    args: list[str]
    raw: str
    store: Store
    accounts: AccountManager
    client: SkyClient | None = None
    player_id: str = ""

    @property
    def arg(self) -> str:
        return " ".join(self.args).strip()

    def num(self, idx: int = 0, default: int = 0) -> int:
        try:
            return int(self.args[idx])
        except (IndexError, ValueError):
            return default

    def flag(self, word: str) -> bool:
        return word in self.args or word in self.raw


@dataclass
class Command:
    name: str
    handler: Callable[[Ctx], Awaitable[str]]
    tier: int = 1
    category: str = "通用功能"
    help: str = ""
    aliases: tuple[str, ...] = ()
    needs_client: bool = True
    confirm: bool = False          # 不可逆操作，要求带「确认」
    cooldown: float = 0.0          # 秒，重指令才有
    hidden: bool = False           # 辅助指令，不进菜单


COMMANDS: dict[str, Command] = {}
ALIASES: dict[str, str] = {}


def command(name: str, *, tier: int = 1, category: str = "通用功能", help: str = "",
            aliases: tuple[str, ...] = (), needs_client: bool = True,
            confirm: bool = False, cooldown: float = 0.0, hidden: bool = False):
    def deco(fn: Callable[[Ctx], Awaitable[str]]):
        cmd = Command(name, fn, tier, category, help, aliases, needs_client, confirm,
                      cooldown, hidden)
        COMMANDS[name] = cmd
        ALIASES[name] = name
        for a in aliases:
            ALIASES[a] = name
        return fn
    return deco


class Router:
    def __init__(self, store: Store, accounts: AccountManager, cfg: dict):
        self.store = store
        self.accounts = accounts
        self.cfg = cfg
        self._last: dict[tuple[str, str], float] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    # ── 入口 ──
    async def handle(self, qq: str, text: str) -> str:
        text = (text or "").strip()
        if not text:
            return ""
        name, args = self.parse(text)
        if not name:
            return self.help_text(self.store.user(qq)["tier"])

        canon = ALIASES.get(name) or ALIASES.get(name.lower()) or ALIASES.get(name.replace(" ", ""))
        if canon is None:
            return f"没有「{name}」这条指令。发「菜单」看全部 {len(COMMANDS)} 条"

        cmd = COMMANDS[canon]
        user = self.store.user(qq)
        tier = int(user["tier"])
        if tier < cmd.tier:
            need = TIER_NAMES.get(cmd.tier, "更高")
            return (f"「{canon}」需要{need}，你当前是{TIER_NAMES.get(tier, '普通用户')}。\n"
                    f"要开通发「卡密使用 <卡密>」。")

        if cmd.cooldown:
            key = (qq, canon)
            now = time.time()
            last = self._last.get(key, 0)
            if now - last < cmd.cooldown:
                left = int(cmd.cooldown - (now - last)) + 1
                return f"「{canon}」还在冷却，{left} 秒后再试"
            self._last[key] = now

        if cmd.confirm and "确认" not in args and "确认" not in text:
            return (f"「{canon}」是不可逆操作，确认一下。\n"
                    f"要执行就发：{canon}{(' ' + ' '.join(args)) if args else ''} 确认")

        ctx = Ctx(qq=qq, tier=tier, args=args, raw=text, store=self.store, accounts=self.accounts)

        lock = self._locks.setdefault(qq, asyncio.Lock())
        if lock.locked():
            return "上一条指令还在跑，等它完"
        async with lock:
            if cmd.needs_client:
                try:
                    ctx.player_id = self.accounts.resolve(
                        qq, args[0] if args and _looks_like_account(args[0]) else "")
                    ctx.client = await self.accounts.client_for(ctx.player_id)
                except (AccountError, GameError) as e:
                    self.store.audit(qq, "", canon, ctx.arg, False, str(e))
                    return f"「{canon}」没执行：{e}"
            try:
                out = await cmd.handler(ctx)
                self.store.audit(qq, ctx.player_id, canon, ctx.arg, True, out[:120])
                return out
            except (AccountError, GameError) as e:
                self.store.audit(qq, ctx.player_id, canon, ctx.arg, False, str(e))
                return f"「{canon}」失败：{e}"
            except Exception as e:  # 兜底，别让一条指令把进程带崩
                self.store.audit(qq, ctx.player_id, canon, ctx.arg, False, f"{type(e).__name__}: {e}")
                return f"「{canon}」出了点问题，稍后再试（{type(e).__name__}）"

    # ── 解析 ──
    def parse(self, text: str) -> tuple[str, list[str]]:
        t = text.strip()
        changed = True
        while changed:
            changed = False
            for p in PREFIXES:
                if t.startswith(p):
                    t = t[len(p):].strip()
                    changed = True
        if not t:
            return "", []
        parts = t.replace("｜", "|").split()
        return parts[0], parts[1:]

    def help_text(self, tier: int = 1) -> str:
        return menu_text(tier)


def _looks_like_account(s: str) -> bool:
    s = s.strip()
    if not s:
        return False
    if s.isdigit() and len(s) < 4:
        return False
    return len(s) >= 6 or "-" in s


def menu_text(tier: int = 1) -> str:
    groups: dict[str, list[str]] = {}
    for cmd in COMMANDS.values():
        if cmd.hidden:
            continue
        groups.setdefault(cmd.category, []).append(cmd.name)
    order = ["通用功能", "测服专用", "权限指令"]
    lines = ["🌍 光遇国际服机器人 · 指令菜单", "（发指令名即可，支持 # / ！ 前缀）"]
    icons = {"通用功能": "🔹", "测服专用": "🧪", "权限指令": "🔒"}
    need_map = {"通用功能": 1, "测服专用": 2, "权限指令": 3}
    for cat in order:
        if cat not in groups:
            continue
        need = need_map[cat]
        tag = "" if tier >= need else f"（需{TIER_NAMES.get(need, '')}）"
        lines.append("")
        lines.append(f"{icons[cat]} {cat}{tag}")
        names = groups[cat]
        for i in range(0, len(names), 3):
            lines.append("  ".join(f"{n:<6}" for n in names[i:i + 3]).rstrip())
    lines.append("")
    lines.append("先发「一键开号」拿一个号，或「游戏绑定 <player_id> <令牌>」导入你自己的号。")
    lines.append("登录渠道：索尼 / 谷歌 / 苹果 / 蒸汽 / 华为 / 任天堂 —— 发「登录方式」看怎么走。")
    return "\n".join(lines)


def register_all() -> None:
    """导入即注册，commands 模块 import 时把指令全挂上。"""
    from . import commands_general, commands_test, commands_admin  # noqa: F401
