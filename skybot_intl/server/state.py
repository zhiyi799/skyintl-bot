"""本地状态：玩家数据 + 令牌簿。

真实环境里这两样都在 TGC 的服务端；这套是为了「没有真机、没有真号也能把
45 条指令全跑通」而做的等价实现——数据结构、字段名、指令语义都跟协议一致，
换成真服只是把地址改掉。
"""
from __future__ import annotations

import json
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any

from ..game import catalog


def new_player(player_id: str, nickname: str = "", source: str = "guest") -> dict[str, Any]:
    now = int(time.time())
    return {
        "player_id": player_id,
        "nickname": nickname or f"Sky{player_id[-6:]}",
        "level": 1,
        "winged_light": 0,
        "height": 6,
        "body_type": "teen",
        "cape": "cape_default",
        "hair": "hair_default",
        "playtime": 0,
        "created_at": now,
        "online": False,
        "map_id": "isle_of_dawn",
        "online_since": 0,
        "source": source,
        "perm_tier": 4,
        "currencies": {
            "candle": 60, "season_candle": 0, "heart": 8, "ascended": 0,
            "dye": 6, "season_light": 0, "red": 0,
        },
        "cosmetics": ["cape_default"],
        "equipped": "cape_default",
        "dyes_items": {},
        "maps": {},
        "shrines": 0,
        "emotes": [],
        "hairs": ["hair_default"],
        "ancestors": {},
        "wing_maps": {},
        "wing_buffs": [],   # 已领取的先祖永久翼（ancestor id 列表）
        "daily_day": "",
        "season_tasks": [],
        "activity_claimed": [],
        "gifts_claimed": [],
        "spells": [],
    }


class TokenBook:
    """access_token -> player_id。真实环境是 TGC 的会话表。"""

    def __init__(self) -> None:
        self.tokens: dict[str, dict[str, Any]] = {}
        self.refresh_tokens: dict[str, str] = {}

    def issue(self, player_id: str, ttl: int = 3600 * 24 * 30) -> dict[str, Any]:
        tok = "atk_" + secrets.token_urlsafe(24)
        ref = "rfh_" + secrets.token_urlsafe(18)
        self.tokens[tok] = {"player_id": player_id, "expires_in": ttl,
                            "issued_at": time.time()}
        self.refresh_tokens[ref] = player_id
        return {"access_token": tok, "refresh_token": ref, "expires_in": ttl}

    def check(self, token: str) -> str:
        rec = self.tokens.get(token or "")
        return rec["player_id"] if rec else ""

    def rotate(self, refresh_token: str) -> dict[str, Any]:
        pid = self.refresh_tokens.pop(refresh_token or "", "")
        if not pid:
            return {}
        return self.issue(pid)


class PlayerStore:
    def __init__(self, path: str | Path = "sky_sim.db"):
        self.path = str(path)
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS players ("
            " player_id TEXT PRIMARY KEY, data TEXT NOT NULL,"
            " account TEXT, password TEXT, updated_at REAL NOT NULL)"
        )
        self.db.commit()

    # ── 基本 ──
    def get(self, player_id: str) -> dict[str, Any] | None:
        row = self.db.execute("SELECT data FROM players WHERE player_id=?",
                              (player_id,)).fetchone()
        return json.loads(row["data"]) if row else None

    def save(self, p: dict[str, Any]) -> None:
        self.db.execute(
            "INSERT INTO players(player_id, data, updated_at) VALUES(?,?,?)"
            " ON CONFLICT(player_id) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at",
            (p["player_id"], json.dumps(p, ensure_ascii=False), time.time()),
        )
        self.db.commit()

    def create(self, player_id: str = "", nickname: str = "", source: str = "guest",
               account: str = "", password: str = "") -> dict[str, Any]:
        pid = player_id or self._new_id()
        p = new_player(pid, nickname, source)
        self.save(p)
        if account:
            self.db.execute("UPDATE players SET account=?, password=? WHERE player_id=?",
                            (account, password, pid))
            self.db.commit()
        return p

    def by_account(self, account: str) -> dict[str, Any] | None:
        row = self.db.execute("SELECT data, password FROM players WHERE account=?",
                              (account,)).fetchone()
        if not row:
            return None
        return {"player": json.loads(row["data"]), "password": row["password"]}

    def all_ids(self, limit: int = 200) -> list[str]:
        rows = self.db.execute(
            "SELECT player_id FROM players ORDER BY updated_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [r["player_id"] for r in rows]

    def count(self) -> int:
        return int(self.db.execute("SELECT COUNT(*) c FROM players").fetchone()["c"])

    @staticmethod
    def _new_id() -> str:
        return "%016x" % secrets.randbits(64)

    # ── 货币 / 地图（给指令层复用）──
    @staticmethod
    def total_wings() -> int:
        return sum(m.wings for m in catalog.MAPS)
