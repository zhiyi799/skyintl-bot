"""输出格式化：把协议字段翻成人话。"""
from __future__ import annotations

import time
from typing import Any

from ..proto.schema import KIND_NAMES

CUR_KEYS = [
    ("candles", "🕯 白蜡"),
    ("season_candles", "✨ 季蜡"),
    ("hearts", "❤️ 爱心"),
    ("ascended", "🔥 升华"),
    ("dyes", "🎨 染料"),
    ("season_light", "💫 季烛光"),
    ("red_candles", "🩸 红蜡"),
]


def cur_line(c: dict[str, Any] | None) -> str:
    if not c:
        return "（余额读取失败）"
    parts = []
    for k, label in CUR_KEYS:
        if k in c:
            parts.append(f"{label} {int(c.get(k) or 0)}")
    return "  ".join(parts)


def cur_block(c: dict[str, Any] | None) -> str:
    if not c:
        return "（余额读取失败）"
    return cur_line(c)


def hhmm(ts: float) -> str:
    if not ts:
        return "-"
    return time.strftime("%m-%d %H:%M", time.localtime(ts))


def kv(k: str, v: Any) -> str:
    return f"{k}：{v}"


def kind_name(kind: int) -> str:
    return KIND_NAMES.get(int(kind), str(kind))


def cap(s: str, n: int = 40) -> str:
    s = (s or "").strip()
    return s if len(s) <= n else s[:n] + "…"


def table(rows: list[tuple[str, str]], prefix: str = "  ") -> str:
    if not rows:
        return f"{prefix}（空）"
    w = max(len(a) for a, _ in rows)
    return "\n".join(f"{prefix}{a.ljust(w)}  {b}" for a, b in rows)


def bullets(items: list[str], bullet: str = "·") -> str:
    return "\n".join(f"{bullet} {i}" for i in items) if items else "· （空）"


def money(n: int) -> str:
    return f"{int(n):,}"
