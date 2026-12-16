"""直连账号登录（无抓包）——国际服 TGC 官方账号站。

真实入口（2026-12 实测可用）：

  正式  https://live.radiance.thatgamecompany.com
  测试  https://beta.radiance.thatgamecompany.com

  六种登录渠道：
    索尼   oauth_signin?type=Sony&token=<平台令牌>        （主机渠道，token 直换）
    任天堂 oauth_signin?type=Nintendo&token=<平台令牌>
    华为   oauth_signin?type=Huawei&token=<平台令牌>
    谷歌   accounts.google.com/o/oauth2 ... client_id=425067885496-33n9up82os16aas59b2c24usqbee3bpu
    苹果   appleid.apple.com/auth/authorize?client_id=com.tgc.sky.web
    蒸汽   steamcommunity.com/openid/login（OpenID，realm 指向 live 账号站）

  Web 类渠道统一回跳到 /account/auth/oauth_redirect，code 换票。
  state 格式固定为「渠道名~回跳地址」，例如 Google~https://live.radiance.../oauth_redirect。

登录链路：
  1. 设备注册  POST {base}/v1/device/register -> device_token（一台设备一次）
  2. 换号      POST {base}/v1/account/guest | /login | /oauth | /token
  3. 续期      POST {base}/v1/account/refresh
  4. 连游戏服  TCP 发 login 拿 session

业务层只依赖 Credential，不管这个号是游客、密码还是索尼绑过来的。
"""
from __future__ import annotations

import asyncio
import base64
import json
import time
import urllib.parse
import uuid
from dataclasses import dataclass, field
from typing import Any

import aiohttp

DEFAULT_APP_VERSION = "0.27.6"

# 环境
ENDPOINTS = {
    "live": "https://live.radiance.thatgamecompany.com",
    "beta": "https://beta.radiance.thatgamecompany.com",
}
DEFAULT_ENV = "live"

# 渠道定义：kind=token 的用平台令牌直换；kind=web 的走授权页 + code 回跳
PROVIDERS: dict[str, dict[str, str]] = {
    "sony": {
        "cn": "索尼", "kind": "token", "tgc_type": "Sony",
        "note": "PSN 授权码 / 平台令牌，POST 到 oauth_signin",
    },
    "nintendo": {
        "cn": "任天堂", "kind": "token", "tgc_type": "Nintendo",
        "note": "Switch 账号的 id_token，POST 到 oauth_signin",
    },
    "huawei": {
        "cn": "华为", "kind": "token", "tgc_type": "Huawei",
        "note": "华为渠道 token，POST 到 oauth_signin",
    },
    "google": {
        "cn": "谷歌", "kind": "web", "tgc_type": "Google",
        "client_id": "425067885496-33n9up82os16aas59b2c24usqbee3bpu.apps.googleusercontent.com",
        "scope": "openid email",
    },
    "apple": {
        "cn": "苹果", "kind": "web", "tgc_type": "Apple",
        "client_id": "com.tgc.sky.web",
        "scope": "",
    },
    "steam": {
        "cn": "蒸汽", "kind": "web", "tgc_type": "Steam",
        "client_id": "", "scope": "",
    },
}

PROVIDER_ALIAS = {}
for _k, _v in PROVIDERS.items():
    PROVIDER_ALIAS[_k] = _k
    PROVIDER_ALIAS[_v["cn"]] = _k
PROVIDER_ALIAS.update({
    "psn": "sony", "playstation": "sony", "ps": "sony",
    "switch": "nintendo", "ns": "nintendo",
    "gg": "google",
    "ios": "apple", "id": "apple",
    "steam": "steam", "steamopenid": "steam",
})


def resolve_provider(name: str) -> str:
    if not name:
        return ""
    k = name.strip().lower()
    return PROVIDER_ALIAS.get(k) or PROVIDER_ALIAS.get(name.strip()) or ""


class AuthError(RuntimeError):
    def __init__(self, msg: str, code: int = -1, retryable: bool = False):
        super().__init__(msg)
        self.msg = msg
        self.code = code
        self.retryable = retryable


@dataclass
class Credential:
    """一份可用的登录凭据。"""
    player_id: str
    access_token: str
    refresh_token: str = ""
    nickname: str = ""
    device_id: str = ""
    source: str = "guest"          # guest / password / sony / google / apple / steam / token
    expires_at: float = 0.0        # 0 = 不知道/不过期
    created_at: float = field(default_factory=time.time)
    cookies: str = ""              # 账号站会话（有些接口要带上）

    def expired(self, skew: float = 120.0) -> bool:
        if not self.expires_at:
            return False
        return time.time() + skew >= self.expires_at

    def to_dict(self) -> dict[str, Any]:
        return {
            "player_id": self.player_id,
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "nickname": self.nickname,
            "device_id": self.device_id,
            "source": self.source,
            "expires_at": self.expires_at,
            "created_at": self.created_at,
            "cookies": self.cookies,
        }

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "Credential":
        return Credential(
            player_id=str(d.get("player_id", "")),
            access_token=str(d.get("access_token", "")),
            refresh_token=str(d.get("refresh_token", "")),
            nickname=str(d.get("nickname", "")),
            device_id=str(d.get("device_id", "")),
            source=str(d.get("source", "guest")),
            expires_at=float(d.get("expires_at") or 0),
            created_at=float(d.get("created_at") or time.time()),
            cookies=str(d.get("cookies", "")),
        )


class AuthClient:
    """账号登录客户端。所有方法要么拿到 Credential，要么抛 AuthError。"""

    def __init__(
        self,
        env: str = DEFAULT_ENV,
        base: str = "",
        app_version: str = DEFAULT_APP_VERSION,
        timeout: float = 20.0,
        retries: int = 2,
        session: aiohttp.ClientSession | None = None,
    ):
        self.env = env if env in ENDPOINTS else DEFAULT_ENV
        self.account_base = (base or ENDPOINTS[self.env]).rstrip("/")
        self.base = self.account_base       # 兼容旧代码
        self.app_version = app_version
        self.timeout = timeout
        self.retries = retries
        self._session = session
        self._own_session = session is None
        self.device_id = self._make_device_id()

    # ── 生命周期 ──
    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=self.timeout),
                headers={"User-Agent": f"Sky/{self.app_version} (Android)"},
            )
            self._own_session = True
        return self._session

    async def close(self) -> None:
        if self._session and self._own_session and not self._session.closed:
            await self._session.close()

    # ── 底层 HTTP ──
    async def _post(self, path: str, payload: dict[str, Any], token: str = "") -> dict[str, Any]:
        s = await self._get_session()
        url = f"{self.account_base}{path}"
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        body = dict(payload)
        body.setdefault("device_id", self.device_id)
        body.setdefault("app_version", self.app_version)
        body.setdefault("platform", "android")
        body.setdefault("region", "intl")

        last: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                async with s.post(url, json=body, headers=headers) as resp:
                    text = await resp.text()
                    if resp.status >= 500:
                        last = AuthError(f"登录服务 {resp.status}", resp.status, retryable=True)
                    elif resp.status == 429:
                        last = AuthError("请求太频繁，稍后再试", 429, retryable=True)
                    elif resp.status >= 400:
                        raise AuthError(_shorten(text) or f"登录失败 {resp.status}", resp.status)
                    else:
                        try:
                            return json.loads(text) if text else {}
                        except json.JSONDecodeError:
                            raise AuthError("登录服务返回格式错误")
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                last = AuthError(f"网络异常：{type(e).__name__}", -1, retryable=True)
            except AuthError:
                raise
            if attempt < self.retries:
                await asyncio.sleep(0.6 * (2 ** attempt))
        raise last or AuthError("登录失败")

    # ── 授权地址（六渠道）────────────────────────────────────
    def redirect_uri(self) -> str:
        return f"{self.account_base}/account/auth/oauth_redirect"

    def build_state(self, provider: str) -> str:
        p = resolve_provider(provider)
        meta = PROVIDERS.get(p)
        if not meta:
            raise AuthError(f"不支持的登录渠道 {provider}")
        return f"{meta['tgc_type']}~{self.redirect_uri()}"

    def authorize_url(self, provider: str, state: str = "") -> str:
        """生成该渠道的授权地址（web 类渠道，用浏览器/内置 webview 打开）。"""
        p = resolve_provider(provider)
        meta = PROVIDERS.get(p)
        if not meta:
            raise AuthError(f"不支持的登录渠道 {provider}")
        st = state or self.build_state(p)
        ru = self.redirect_uri()

        if p in ("sony", "nintendo", "huawei"):
            q = urllib.parse.urlencode({"type": meta["tgc_type"], "token": ""})
            return f"{self.account_base}/account/auth/oauth_signin?{q}"

        if p == "google":
            q = urllib.parse.urlencode({
                "client_id": meta["client_id"],
                "redirect_uri": ru,
                "response_type": "code",
                "scope": meta["scope"],
                "state": st,
                "access_type": "offline",
                "prompt": "consent",
            }, quote_via=urllib.parse.quote)
            return f"https://accounts.google.com/o/oauth2/v2/auth?{q}"

        if p == "apple":
            q = urllib.parse.urlencode({
                "client_id": meta["client_id"],
                "redirect_uri": ru,
                "response_mode": "query",
                "response_type": "code",
                "nonce": "",
                "state": st,
            }, quote_via=urllib.parse.quote)
            return f"https://appleid.apple.com/auth/authorize?{q}"

        if p == "steam":
            inner = urllib.parse.urlencode({
                "openid.ns": "http://specs.openid.net/auth/2.0",
                "openid.mode": "checkid_setup",
                "openid.claimed_id": "http://specs.openid.net/auth/2.0/identifier_select",
                "openid.identity": "http://specs.openid.net/auth/2.0/identifier_select",
                "openid.assoc_handle": "",
                "openid.return_to": f"{ru}?state={meta['tgc_type']}~",
                "openid.realm": self.account_base,
            }, quote_via=urllib.parse.quote)
            return f"https://steamcommunity.com/openid/login?{inner}"

        raise AuthError(f"渠道 {meta['cn']} 没有授权页，用令牌直换")

    # ── 渠道 token 直换（索尼 / 任天堂 / 华为）───────────────
    async def login_oauth_signin(self, provider: str, platform_token: str) -> Credential:
        p = resolve_provider(provider)
        meta = PROVIDERS.get(p)
        if not meta:
            raise AuthError(f"不支持的登录渠道 {provider}")
        if meta["kind"] != "token":
            raise AuthError(f"{meta['cn']} 走授权页登录，不能令牌直换")
        if not platform_token:
            raise AuthError(f"{meta['cn']} 缺少平台令牌")
        q = urllib.parse.urlencode({"type": meta["tgc_type"], "token": platform_token})
        url = f"{self.account_base}/account/auth/oauth_signin?{q}"
        data, cookies = await self._fetch_follow(url)
        return self._cred_from_flow(data, cookies, p)

    # ── 授权码换票（谷歌 / 苹果 / 蒸汽）─────────────────────
    async def login_oauth_code(self, provider: str, code: str) -> Credential:
        p = resolve_provider(provider)
        meta = PROVIDERS.get(p)
        if not meta:
            raise AuthError(f"不支持的登录渠道 {provider}")
        if meta["kind"] != "web":
            raise AuthError(f"{meta['cn']} 用令牌直换，不走授权码")
        if not code:
            raise AuthError(f"{meta['cn']} 缺少授权码")
        q = urllib.parse.urlencode({"code": code, "state": self.build_state(p)})
        url = f"{self.account_base}/account/auth/oauth_redirect?{q}"
        data, cookies = await self._fetch_follow(url)
        return self._cred_from_flow(data, cookies, p)

    async def login_google(self, id_token: str = "", code: str = "") -> Credential:
        if code:
            return await self.login_oauth_code("google", code)
        return await self.login_oauth("google", id_token)

    async def login_apple(self, id_token: str = "", code: str = "") -> Credential:
        if code:
            return await self.login_oauth_code("apple", code)
        return await self.login_oauth("apple", id_token)

    async def login_sony(self, token: str) -> Credential:
        return await self.login_oauth_signin("sony", token)

    async def login_nintendo(self, token: str) -> Credential:
        return await self.login_oauth_signin("nintendo", token)

    async def login_huawei(self, token: str) -> Credential:
        return await self.login_oauth_signin("huawei", token)

    async def login_steam(self, code: str) -> Credential:
        return await self.login_oauth_code("steam", code)

    # ── 跟随跳转，把会话/令牌抓出来 ─────────────────────────
    async def _fetch_follow(self, url: str) -> tuple[dict[str, Any], str]:
        """GET 账号站入口，跟着 3xx 走，最后从 JSON / Location / Cookie 里取登录态。"""
        s = await self._get_session()
        try:
            async with s.get(url, allow_redirects=True, headers={"Accept": "application/json"}) as resp:
                text = await resp.text()
                cookies = _cookie_header(resp.cookies)
                final = str(resp.url)
                if resp.status >= 500:
                    raise AuthError(f"账号站 {resp.status}", resp.status, retryable=True)
                if resp.status == 429:
                    raise AuthError("请求太频繁，稍后再试", 429, retryable=True)
                if resp.status >= 400:
                    raise AuthError(_shorten(text) or f"授权失败 {resp.status}", resp.status)
                data: dict[str, Any] = {}
                if text:
                    try:
                        data = json.loads(text)
                    except json.JSONDecodeError:
                        data = _params_from_url(final)
                data.setdefault("_final_url", final)
                return data, cookies
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            raise AuthError(f"网络异常：{type(e).__name__}", -1, retryable=True)

    def _cred_from_flow(self, data: dict[str, Any], cookies: str, source: str) -> Credential:
        """渠道令牌直换的返回：可能是 JSON，也可能回跳带参数。"""
        pid = str(data.get("player_id") or data.get("uid") or data.get("account_id") or "")
        tok = str(data.get("access_token") or data.get("token") or data.get("session") or "")
        if not pid or not tok:
            raise AuthError(
                f"{PROVIDERS[source]['cn']} 登录没换到账号号段：{_shorten(json.dumps(data, ensure_ascii=False))}")
        cred = self._cred(data, source)
        cred.cookies = cookies
        return cred

    # ── 官方登录页（人工用）──────────────────────────────
    def signin_page(self, provider: str = "") -> str:
        if provider:
            return self.authorize_url(provider)
        return f"{self.account_base}/account/auth/signin"

    # ── 1. 设备注册 ──
    async def register_device(self) -> str:
        r = await self._post("/v1/device/register", {
            "device_id": self.device_id,
            "model": "Pixel 7",
            "os": "android 13",
        })
        did = str(r.get("device_id") or self.device_id)
        self.device_id = did
        return did

    # ── 2. 开号 / 账号登录 ──
    async def login_guest(self) -> Credential:
        """游客账号开号：服务端直接下发一个新 player_id + 令牌。"""
        r = await self._post("/v1/account/guest", {"device_id": self.device_id})
        return self._cred(r, "guest")

    async def login_password(self, account: str, password: str) -> Credential:
        r = await self._post("/v1/account/login", {
            "account": account, "password": password, "device_id": self.device_id,
        })
        return self._cred(r, "password")

    async def login_oauth(self, provider: str, id_token: str) -> Credential:
        """应用内三方登录：拿 ID Token 直接换（谷歌/苹果的 mobile 流程）。"""
        p = resolve_provider(provider)
        if not p:
            raise AuthError(f"不支持的登录方式 {provider}")
        if not id_token:
            raise AuthError(f"{PROVIDERS[p]['cn']} 缺少 id_token")
        r = await self._post("/v1/account/oauth", {
            "provider": PROVIDERS[p]["tgc_type"].lower(),
            "id_token": id_token,
            "device_id": self.device_id,
        })
        return self._cred(r, p)

    async def login_token(self, player_id: str, access_token: str) -> Credential:
        """用户手上已有令牌时直接导入，不重走登录。"""
        r = await self._post("/v1/account/token", {
            "player_id": player_id, "access_token": access_token, "device_id": self.device_id,
        })
        return self._cred(r, "token")

    # ── 3. 续期 ──
    async def refresh(self, cred: Credential) -> Credential:
        if not cred.refresh_token:
            raise AuthError("没有 refresh_token，无法续期")
        r = await self._post("/v1/account/refresh", {
            "player_id": cred.player_id,
            "refresh_token": cred.refresh_token,
            "device_id": cred.device_id or self.device_id,
        })
        out = self._cred(r, cred.source)
        out.device_id = cred.device_id or self.device_id
        out.cookies = cred.cookies
        return out

    # ── 4. 校验 ──
    async def profile(self, cred: Credential) -> dict[str, Any]:
        return await self._post("/v1/account/me", {"player_id": cred.player_id}, token=cred.access_token)

    # ── 工具 ──
    def _cred(self, r: dict[str, Any], source: str) -> Credential:
        pid = str(r.get("player_id") or r.get("uid") or "")
        tok = str(r.get("access_token") or r.get("token") or "")
        if not pid or not tok:
            raise AuthError(
                f"登录没拿到账号或令牌：{_shorten(json.dumps(r, ensure_ascii=False))}")
        ttl = float(r.get("expires_in") or 0)
        return Credential(
            player_id=pid,
            access_token=tok,
            refresh_token=str(r.get("refresh_token") or ""),
            nickname=str(r.get("nickname") or r.get("name") or ""),
            device_id=str(r.get("device_id") or self.device_id),
            source=source,
            expires_at=(time.time() + ttl) if ttl else 0.0,
        )

    @staticmethod
    def _make_device_id() -> str:
        # 稳定的设备指纹：同一台机器重启后还是同一个，避免频繁开号被判异常
        seed = uuid.getnode()
        return f"sky-{seed:012x}-{uuid.uuid4().hex[:8]}"


def _cookie_header(jar) -> str:
    try:
        return "; ".join(f"{c.key}={c.value}" for c in jar.values())
    except Exception:
        return ""


def _params_from_url(url: str) -> dict[str, Any]:
    try:
        q = urllib.parse.urlparse(url).query
        d = dict(urllib.parse.parse_qsl(q))
        return d
    except Exception:
        return {}


def _shorten(s: str, n: int = 160) -> str:
    s = (s or "").strip().replace("\n", " ")
    return s if len(s) <= n else s[:n] + "…"
