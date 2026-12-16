"""bot 门面:把 OneBot 事件 → 路由 → 回消息这三段接起来。

在这之上还有一个「同一用户串行」的闸:同一个 QQ 连发 10 条也不会串号,
不同用户之间互不阻塞。
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any

from ..auth import AuthClient
from ..onebot import OneBot
from ..store import Store
from .accounts import AccountManager
from .router import Router, register_all

# 一条消息里可能是 [CQ:at,qq=123] / 纯文本 / 群消息前缀「@机器人 指令」
_CQ_AT = re.compile(r"\[CQ:at,qq=(\d+)\]")


def extract_command(evt: dict[str, Any], self_id: str) -> str:
    """从 OneBot message 事件里取出纯指令文本。"""
    segs = evt.get("message")
    text = ""
    if isinstance(segs, list):
        parts = []
        for s in segs:
            t = s.get("type")
            d = s.get("data") or {}
            if t == "text":
                parts.append(d.get("text", ""))
            elif t == "at" and str(d.get("qq")) == str(self_id):
                parts.append("")
        text = "".join(parts)
    else:
        text = str(segs or evt.get("raw_message") or "")
        text = _CQ_AT.sub("", text)

    text = text.replace("&#91;", "[").replace("&#93;", "]").replace("&amp;", "&")
    text = re.sub(r"\[CQ:[^\]]+\]", "", text)   # 图片/表情/回复引用一律剥掉
    return text.strip()


class SkyBot:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.store = Store(cfg.get("storage", {}).get("db", "sky.db"))
        a = cfg.get("auth") or {}
        self.auth = AuthClient(
            env=a.get("endpoints") or "live",
            base=a.get("base") or "",
            app_version=(cfg.get("game") or {}).get("app_version", "0.27.6"),
            timeout=float(a.get("timeout", 20)),
        )
        # 配置文件里的管理员直接给最高权限（重启也保留）
        for admin in (cfg.get("permissions") or {}).get("admins") or []:
            self.store.set_tier(str(admin), 4, note="配置文件管理员")
        self.accounts = AccountManager(cfg, self.store, self.auth)
        self.router = Router(self.store, self.accounts, cfg)
        register_all()
        self.ob = OneBot(cfg, self.on_message)
        self._user_locks: dict[str, asyncio.Lock] = {}

    # ── 消息入口 ────────────────────────────────────────────
    async def on_message(self, evt: dict[str, Any]) -> None:
        self_id = str(evt.get("self_id") or self.ob.self_id or "")
        text = extract_command(evt, self_id)
        if not text:
            return
        qq = str(evt.get("user_id") or "")
        if not qq:
            return
        # 群消息只认 @机器人 的
        if evt.get("message_type") == "group":
            at = evt.get("message") or []
            named = any(s.get("type") == "at" and str((s.get("data") or {}).get("qq")) == self_id
                        for s in at if isinstance(s, dict))
            if not named and not text.startswith(("/", "#")):
                return
            text = text.lstrip("/# ").strip()

        lock = self._user_locks.setdefault(qq, asyncio.Lock())
        if lock.locked():
            await self.ob.reply(evt, "上一条还在跑，等我一下")
            return
        async with lock:
            t0 = time.time()
            try:
                out = await self.router.handle(qq, text)
            except Exception as e:
                out = f"这条出错了：{type(e).__name__}: {e}"
                print(f"[bot] {qq} 「{text}」异常 {e!r}", flush=True)
            out = (out or "").strip() or "（空回复）"
            if len(out) > 3500:                     # QQ 单条上限 4500 左右，留余量
                out = out[:3400] + "\n…（太长截断）"
            await self.ob.reply(evt, out)
            print(f"[bot] {qq} 「{text}」 {time.time() - t0:.2f}s", flush=True)

    def router_commands(self) -> list[str]:
        """已登记的全部指令名(菜单里的 + 辅助的)。"""
        from .router import COMMANDS
        return sorted(COMMANDS)

    # ── 生命周期 ────────────────────────────────────────────
    async def run(self) -> None:
        await self.ob.serve()

    async def close(self) -> None:
        for pid in list(self.accounts._clients):
            try:
                await self.accounts._clients[pid].close()
            except Exception:
                pass
        self.store.close()


def load_config(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


__all__ = ["SkyBot", "extract_command", "load_config"]
