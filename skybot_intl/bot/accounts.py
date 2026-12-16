"""账号管理：登录态缓存、开号、按 QQ 用户取当前账号。

一条原则：同一个 player_id 只保持一条连接，多个指令复用，别每条指令重连一次。
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

from ..auth import AuthClient, AuthError, Credential
from ..game import GameError, SkyClient, make_client
from ..store import TIER_USER, Store


class AccountError(RuntimeError):
    pass


class AccountManager:
    def __init__(self, cfg: dict, store: Store, auth: AuthClient):
        self.cfg = cfg
        self.store = store
        self.auth = auth
        self._clients: dict[str, SkyClient] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._creating = asyncio.Semaphore(int(cfg.get("limits", {}).get("create_concurrency", 3)))

    # ── 客户端 ──
    async def client_for(self, player_id: str, auto_login: bool = True) -> SkyClient:
        lock = self._locks.setdefault(player_id, asyncio.Lock())
        async with lock:
            c = self._clients.get(player_id)
            if c and c.online():
                return c
            cred = self.store.load_account(player_id)
            if cred is None:
                raise AccountError("账号不存在或凭据已失效，先发「游戏绑定」")
            if c is None:
                c = make_client(self.cfg, self.auth)
                self._clients[player_id] = c
            try:
                await c.login(cref_or(cred))
            except GameError as e:
                self._clients.pop(player_id, None)
                raise AccountError(e.msg)
            self.store.touch_login(player_id)
            self.store.set_state(player_id, "online")
            return c

    async def drop(self, player_id: str) -> None:
        c = self._clients.pop(player_id, None)
        if c:
            await c.close()
        self.store.set_state(player_id, "offline")

    async def drop_all(self) -> None:
        for pid in list(self._clients):
            await self.drop(pid)

    def cached(self, player_id: str) -> SkyClient | None:
        c = self._clients.get(player_id)
        return c if c and c.online() else None

    # ── 开号 ──
    async def create_guest(self, owner_qq: str, count: int = 1) -> list[Credential]:
        limit = int(self.cfg.get("limits", {}).get("max_accounts_per_user", 20))
        have = len(self.store.accounts_of(owner_qq, limit=500))
        if have + count > limit:
            raise AccountError(f"每人最多 {limit} 个号，你现在有 {have} 个")
        out: list[Credential] = []
        async with self._creating:
            for _ in range(count):
                try:
                    cred = await self.auth.login_guest()
                except AuthError as e:
                    raise AccountError(f"开号失败：{e.msg}")
                self.store.save_account(cred, owner_qq, state="new")
                out.append(cred)
                await asyncio.sleep(0.2)
        return out

    async def open_lucky(self, owner_qq: str) -> tuple[Credential, dict]:
        """幸运小号：开一个号并立刻登进去看它能不能用，把信息一起带回来。"""
        creds = await self.create_guest(owner_qq, 1)
        cred = creds[0]
        try:
            c = await self.client_for(cred.player_id)
            info = await c.info()
            cur = await c.currency()
            return cred, {"ok": True, "info": info, "currency": cur}
        except (AccountError, GameError) as e:
            self.store.set_state(cred.player_id, "bad")
            return cred, {"ok": False, "error": str(e)}

    # ── 绑定 / 选号 ──
    def resolve(self, qq: str, arg: str = "") -> str:
        """决定这次指令操作哪个号：显式指定 > 绑定号 > 最近一个号。"""
        if arg:
            pid = arg.strip()
            if self.store.account(pid):
                return pid
            matches = [a for a in self.store.accounts_of(qq, limit=200)
                       if a["player_id"].endswith(pid) or a["nickname"] == pid]
            if matches:
                return matches[0]["player_id"]
        bound = self.store.bound(qq)
        if bound and self.store.account(bound):
            return bound
        accs = self.store.accounts_of(qq, limit=1)
        if accs:
            return accs[0]["player_id"]
        raise AccountError("还没有游戏账号。发「一键开号」开一个，或「游戏绑定 <player_id> <令牌>」导入你自己已有的号")

    def bind(self, qq: str, player_id: str) -> None:
        if not self.store.account(player_id):
            raise AccountError("这个 player_id 不在库里。先用「游戏绑定」导入，或直接「一键开号」")
        self.store.bind(qq, player_id)


def cref_or(cred: Credential) -> Credential:
    return cred


def human_time(ts: float) -> str:
    if not ts:
        return "-"
    return time.strftime("%m-%d %H:%M", time.localtime(ts))


def is_user_tier(tier: int) -> bool:
    return tier == TIER_USER
