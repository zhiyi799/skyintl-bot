"""凭据落盘加密。有 cryptography 就用 Fernet，没有就退到 HMAC-XOR + base64。

说明：这是「防止数据库被随手拷走就看到别人令牌」的级别，不是端到端加密。
真要上公网多租户，密钥得放 KMS，README 里写了。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from pathlib import Path

try:
    from cryptography.fernet import Fernet, InvalidToken  # type: ignore
    _HAS_FERNET = True
except Exception:  # pragma: no cover
    _HAS_FERNET = False
    InvalidToken = Exception  # type: ignore


def _derive(key: str) -> bytes:
    return hashlib.sha256(key.encode("utf-8")).digest()


class SecretBox:
    def __init__(self, key: str | Path):
        if isinstance(key, Path) or (isinstance(key, str) and os.path.sep in key):
            p = Path(key)
            p.parent.mkdir(parents=True, exist_ok=True)
            if not p.exists():
                p.write_text(base64.urlsafe_b64encode(os.urandom(32)).decode())
                try:
                    os.chmod(p, 0o600)
                except OSError:
                    pass
            self.key = p.read_text().strip()
        else:
            self.key = key
        self._fernet = None
        if _HAS_FERNET:
            raw = _derive(self.key)
            self._fernet = Fernet(base64.urlsafe_b64encode(raw))

    def encrypt(self, data: dict) -> str:
        raw = json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")
        if self._fernet is not None:
            return "f1:" + self._fernet.encrypt(raw).decode()
        return "x1:" + base64.urlsafe_b64encode(self._xor(raw)).decode()

    def decrypt(self, blob: str) -> dict:
        if not blob:
            return {}
        try:
            if blob.startswith("f1:") and self._fernet is not None:
                return json.loads(self._fernet.decrypt(blob[3:].encode()).decode("utf-8"))
            if blob.startswith("x1:"):
                return json.loads(self._xor(base64.urlsafe_b64decode(blob[3:])).decode("utf-8"))
        except (InvalidToken, ValueError, json.JSONDecodeError):
            return {}
        return {}

    def _xor(self, data: bytes) -> bytes:
        k = _derive(self.key)
        out = bytearray(len(data))
        for i, b in enumerate(data):
            out[i] = b ^ k[i % len(k)]
        return bytes(out)


def fingerprint(token: str) -> str:
    """令牌指纹，用于日志里标记是哪一个，不泄露原文。"""
    if not token:
        return "-"
    return hmac.new(b"sky", token.encode(), hashlib.sha256).hexdigest()[:10]
