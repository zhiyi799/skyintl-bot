"""SQLite 存储：用户、账号、绑定、卡密、审计。

一张表一件事，别搞大宽表：
  users      QQ 用户 -> 权限等级 / 到期时间
  accounts   游戏账号 -> 凭据（加密） / 状态
  bindings   QQ 用户 <-> 默认游戏账号
  cards      卡密 -> 档位 / 天数 / 是否已用
  audit      谁在什么时候执行了什么指令，结果如何
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from .auth import Credential
from .secrets import SecretBox

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    qq          TEXT PRIMARY KEY,
    tier        INTEGER NOT NULL DEFAULT 1,
    expires_at  REAL NOT NULL DEFAULT 0,
    note        TEXT NOT NULL DEFAULT '',
    created_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS accounts (
    player_id   TEXT PRIMARY KEY,
    owner_qq    TEXT NOT NULL DEFAULT '',
    nickname    TEXT NOT NULL DEFAULT '',
    source      TEXT NOT NULL DEFAULT 'guest',
    cred_blob   TEXT NOT NULL DEFAULT '',
    state       TEXT NOT NULL DEFAULT 'new',
    created_at  REAL NOT NULL,
    last_login  REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_accounts_owner ON accounts(owner_qq);
CREATE TABLE IF NOT EXISTS bindings (
    qq          TEXT PRIMARY KEY,
    player_id   TEXT NOT NULL,
    bound_at    REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS cards (
    code        TEXT PRIMARY KEY,
    tier        INTEGER NOT NULL,
    days        INTEGER NOT NULL,
    used_by     TEXT NOT NULL DEFAULT '',
    used_at     REAL NOT NULL DEFAULT 0,
    created_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    qq          TEXT NOT NULL,
    player_id   TEXT NOT NULL DEFAULT '',
    cmd         TEXT NOT NULL,
    args        TEXT NOT NULL DEFAULT '',
    ok          INTEGER NOT NULL,
    detail      TEXT NOT NULL DEFAULT '',
    ts          REAL NOT NULL
);
"""

# 权限等级
TIER_USER, TIER_TESTER, TIER_ADMIN, TIER_OWNER = 1, 2, 3, 4
TIER_NAMES = {1: "普通用户", 2: "测试权限", 3: "管理权限", 4: "最高权限"}


class Store:
    def __init__(self, path: str | Path = "skybot.db", secret_key: str | Path = "secret.key"):
        self.path = str(path)
        self.box = SecretBox(secret_key)
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    # ── 用户 / 权限 ──
    def user(self, qq: str) -> dict[str, Any]:
        row = self.db.execute("SELECT * FROM users WHERE qq=?", (qq,)).fetchone()
        if row is None:
            return {"qq": qq, "tier": TIER_USER, "expires_at": 0, "note": "", "created_at": 0}
        d = dict(row)
        if d["expires_at"] and d["expires_at"] < time.time():
            d["tier"] = TIER_USER
        return d

    def set_tier(self, qq: str, tier: int, days: int = 0, note: str = "") -> None:
        now = time.time()
        exp = (now + days * 86400) if days else 0
        self.db.execute(
            "INSERT INTO users(qq, tier, expires_at, note, created_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(qq) DO UPDATE SET tier=excluded.tier, expires_at=excluded.expires_at, note=excluded.note",
            (qq, tier, exp, note, now),
        )
        self.db.commit()

    def all_users(self, limit: int = 200) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "SELECT * FROM users ORDER BY tier DESC, created_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    # ── 账号 ──
    def save_account(self, cred: Credential, owner_qq: str = "", state: str = "ready") -> None:
        blob = self.box.encrypt(cred.to_dict())
        now = time.time()
        self.db.execute(
            "INSERT INTO accounts(player_id, owner_qq, nickname, source, cred_blob, state, created_at, last_login) "
            "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(player_id) DO UPDATE SET "
            "owner_qq=excluded.owner_qq, nickname=excluded.nickname, source=excluded.source, "
            "cred_blob=excluded.cred_blob, state=excluded.state, last_login=excluded.last_login",
            (cred.player_id, owner_qq, cred.nickname, cred.source, blob, state, now, now),
        )
        self.db.commit()

    def load_account(self, player_id: str) -> Credential | None:
        row = self.db.execute("SELECT * FROM accounts WHERE player_id=?", (player_id,)).fetchone()
        if row is None:
            return None
        d = self.box.decrypt(row["cred_blob"])
        if not d:
            return None
        return Credential.from_dict(d)

    def account(self, player_id: str) -> dict[str, Any] | None:
        row = self.db.execute("SELECT * FROM accounts WHERE player_id=?", (player_id,)).fetchone()
        return dict(row) if row else None

    def accounts_of(self, qq: str, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "SELECT player_id, owner_qq, nickname, source, state, created_at, last_login "
            "FROM accounts WHERE owner_qq=? ORDER BY created_at DESC LIMIT ?", (qq, limit)).fetchall()
        return [dict(r) for r in rows]

    def all_accounts(self, limit: int = 200) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "SELECT player_id, owner_qq, nickname, source, state, created_at, last_login "
            "FROM accounts ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def touch_login(self, player_id: str) -> None:
        self.db.execute("UPDATE accounts SET last_login=? WHERE player_id=?", (time.time(), player_id))
        self.db.commit()

    def set_state(self, player_id: str, state: str) -> None:
        self.db.execute("UPDATE accounts SET state=? WHERE player_id=?", (state, player_id))
        self.db.commit()

    # ── 绑定 ──
    def bind(self, qq: str, player_id: str) -> None:
        self.db.execute(
            "INSERT INTO bindings(qq, player_id, bound_at) VALUES(?,?,?) "
            "ON CONFLICT(qq) DO UPDATE SET player_id=excluded.player_id, bound_at=excluded.bound_at",
            (qq, player_id, time.time()))
        self.db.commit()

    def bound(self, qq: str) -> str:
        row = self.db.execute("SELECT player_id FROM bindings WHERE qq=?", (qq,)).fetchone()
        return row["player_id"] if row else ""

    def unbind(self, qq: str) -> None:
        self.db.execute("DELETE FROM bindings WHERE qq=?", (qq,))
        self.db.commit()

    # ── 卡密 ──
    def create_cards(self, tier: int, days: int, count: int) -> list[str]:
        codes = []
        now = time.time()
        for _ in range(count):
            code = _card_code()
            self.db.execute(
                "INSERT INTO cards(code, tier, days, created_at) VALUES(?,?,?,?)",
                (code, tier, days, now))
            codes.append(code)
        self.db.commit()
        return codes

    def redeem_card(self, code: str, qq: str) -> dict[str, Any]:
        row = self.db.execute("SELECT * FROM cards WHERE code=?", (code.strip().upper(),)).fetchone()
        if row is None:
            return {"ok": False, "msg": "卡密不存在"}
        if row["used_by"]:
            return {"ok": False, "msg": "这张卡已经被用过了"}
        now = time.time()
        self.db.execute("UPDATE cards SET used_by=?, used_at=? WHERE code=?", (qq, now, row["code"]))
        self.db.commit()
        self.set_tier(qq, int(row["tier"]), int(row["days"]), note=f"card:{row['code']}")
        return {"ok": True, "tier": int(row["tier"]), "days": int(row["days"])}

    def revoke_cards(self, codes: list[str]) -> int:
        n = 0
        for c in codes:
            cur = self.db.execute("DELETE FROM cards WHERE code=? AND used_by=''", (c.strip().upper(),))
            n += cur.rowcount
        self.db.commit()
        return n

    def card_stats(self) -> dict[str, int]:
        total = self.db.execute("SELECT COUNT(*) c FROM cards").fetchone()["c"]
        used = self.db.execute("SELECT COUNT(*) c FROM cards WHERE used_by!=''").fetchone()["c"]
        return {"total": total, "used": used, "free": total - used}

    # ── 审计 ──
    def audit(self, qq: str, player_id: str, cmd: str, args: str, ok: bool, detail: str = "") -> None:
        self.db.execute(
            "INSERT INTO audit(qq, player_id, cmd, args, ok, detail, ts) VALUES(?,?,?,?,?,?,?)",
            (qq, player_id, cmd, args, 1 if ok else 0, detail[:500], time.time()))
        self.db.commit()

    def recent_audit(self, limit: int = 20, qq: str = "") -> list[dict[str, Any]]:
        if qq:
            rows = self.db.execute(
                "SELECT * FROM audit WHERE qq=? ORDER BY id DESC LIMIT ?", (qq, limit)).fetchall()
        else:
            rows = self.db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def stats(self) -> dict[str, Any]:
        acc = self.db.execute("SELECT COUNT(*) c FROM accounts").fetchone()["c"]
        usr = self.db.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]
        cmd = self.db.execute("SELECT COUNT(*) c FROM audit").fetchone()["c"]
        return {"accounts": acc, "users": usr, "commands": cmd, **self.card_stats()}


def _card_code() -> str:
    import secrets as _s
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "SKY-" + "".join(_s.choice(alphabet) for _ in range(4)) + "-" + \
        "".join(_s.choice(alphabet) for _ in range(4)) + "-" + \
        "".join(_s.choice(alphabet) for _ in range(4))


def dump(row: dict[str, Any]) -> str:
    return json.dumps(row, ensure_ascii=False)
