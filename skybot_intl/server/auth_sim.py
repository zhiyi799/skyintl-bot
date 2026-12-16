"""本地账号站：把 TGC 账号站的四个关键接口等价实现。

   POST /v1/device/register   设备注册
   POST /v1/account/guest     游客开号
   POST /v1/account/login     账密登录
   POST /v1/account/oauth     三方 id_token 换号（谷歌/苹果/索尼…）
   POST /v1/account/token     已有令牌导入
   POST /v1/account/refresh   续期
   POST /v1/account/me        校验

认证客户端（auth/client.py）只是把 base 换成本机地址，业务代码一行不改。
"""
from __future__ import annotations

import uuid
from typing import Any

from aiohttp import web

from .state import PlayerStore, TokenBook


def _body(req: web.Request) -> dict[str, Any]:
    return dict(req.get("json") or {})


def make_auth_app(store: PlayerStore, book: TokenBook) -> web.Application:
    app = web.Application()

    async def register_device(req: web.Request) -> web.Response:
        b = _body(req)
        did = str(b.get("device_id") or "") or f"sky-{uuid.uuid4().hex[:16]}"
        return web.json_response({"device_id": did, "ok": True})

    async def guest(req: web.Request) -> web.Response:
        b = _body(req)
        p = store.create(nickname=str(b.get("nickname") or ""), source="guest")
        out = {"player_id": p["player_id"], "nickname": p["nickname"],
               "device_id": str(b.get("device_id") or "")}
        out.update(book.issue(p["player_id"]))
        return web.json_response(out)

    async def login(req: web.Request) -> web.Response:
        b = _body(req)
        acc = str(b.get("account") or "").strip()
        pwd = str(b.get("password") or "")
        if not acc:
            return web.json_response({"error": "缺少账号"}, status=400)
        hit = store.by_account(acc)
        if hit is None:
            p = store.create(nickname=acc, source="password", account=acc, password=pwd)
        else:
            if hit["password"] and pwd and hit["password"] != pwd:
                return web.json_response({"error": "账号或密码不对"}, status=403)
            p = hit["player"]
        out = {"player_id": p["player_id"], "nickname": p["nickname"],
               "device_id": str(b.get("device_id") or "")}
        out.update(book.issue(p["player_id"]))
        return web.json_response(out)

    async def oauth(req: web.Request) -> web.Response:
        b = _body(req)
        prov = str(b.get("provider") or "google")
        id_token = str(b.get("id_token") or "")
        if not id_token:
            return web.json_response({"error": "缺少 id_token"}, status=400)
        # 真环境里这里会验签；本地按 id_token 派生稳定账号，重复登录还是同一个号
        pid = "%016x" % (abs(hash(f"{prov}:{id_token}")) % (1 << 60))
        p = store.get(pid) or store.create(pid, nickname=f"{prov}_{pid[-4:]}", source=prov)
        out = {"player_id": p["player_id"], "nickname": p["nickname"],
               "device_id": str(b.get("device_id") or "")}
        out.update(book.issue(p["player_id"]))
        return web.json_response(out)

    async def token(req: web.Request) -> web.Response:
        b = _body(req)
        pid = str(b.get("player_id") or "")
        tok = str(b.get("access_token") or "")
        if not pid or not tok:
            return web.json_response({"error": "缺少账号或令牌"}, status=400)
        if not store.get(pid):
            return web.json_response({"error": "账号不存在"}, status=404)
        out = {"player_id": pid, "nickname": (store.get(pid) or {}).get("nickname", ""),
               "device_id": str(b.get("device_id") or ""), "access_token": tok,
               "refresh_token": "rfh_" + tok[-12:], "expires_in": 3600 * 24 * 30}
        return web.json_response(out)

    async def refresh(req: web.Request) -> web.Response:
        b = _body(req)
        out = book.rotate(str(b.get("refresh_token") or ""))
        if not out:
            return web.json_response({"error": "refresh_token 无效"}, status=401)
        pid = book.check(out["access_token"])
        out.update({"player_id": pid,
                    "nickname": (store.get(pid) or {}).get("nickname", ""),
                    "device_id": str(b.get("device_id") or "")})
        return web.json_response(out)

    async def me(req: web.Request) -> web.Response:
        b = _body(req)
        pid = str(b.get("player_id") or "")
        p = store.get(pid)
        if not p:
            return web.json_response({"error": "账号不存在"}, status=404)
        return web.json_response({"player_id": pid, "nickname": p["nickname"],
                                  "level": p["level"], "created_at": p["created_at"]})

    app.add_routes([
        web.post("/v1/device/register", register_device),
        web.post("/v1/account/guest", guest),
        web.post("/v1/account/login", login),
        web.post("/v1/account/oauth", oauth),
        web.post("/v1/account/token", token),
        web.post("/v1/account/refresh", refresh),
        web.post("/v1/account/me", me),
        web.get("/health", lambda r: web.json_response({"ok": True, "players": store.count()})),
    ])
    return app
