"""API keys for third-party clients of the /v1 API.

Key format: hco_<8 hex prefix>_<43 chars base64url secret> (256 bits).
Only SHA-256(key) is stored; the prefix is stored in clear to find the row.
The key is shown once, at creation.
"""

import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import aiosqlite

import db

KEY_RE = re.compile(r"^hco_([0-9a-f]{8})_([A-Za-z0-9_-]{43})$")


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode("ascii")).hexdigest()


def new_key() -> str:
    return f"hco_{secrets.token_hex(4)}_{secrets.token_urlsafe(32)}"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def create_client(name: str) -> Dict[str, Any]:
    """Create a client. The returned dict holds the clear key: show it once."""
    async with aiosqlite.connect(db.DB_PATH) as conn:
        for _ in range(5):
            key = new_key()
            prefix = KEY_RE.match(key).group(1)
            client_id = uuid.uuid4().hex
            try:
                await conn.execute(
                    "INSERT INTO api_clients (id, name, key_prefix, key_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                    (client_id, name, prefix, hash_key(key), _now()),
                )
                await conn.commit()
                return {"client_id": client_id, "name": name, "api_key": key, "key_prefix": prefix}
            except aiosqlite.IntegrityError:  # prefix collision: draw again
                continue
    raise RuntimeError("could not allocate a key prefix")


async def authenticate(key: Optional[str]) -> Optional[Dict[str, Any]]:
    """The active client owning this key, else None. Constant-time compare."""
    m = KEY_RE.match(key or "")
    if not m:
        return None
    async with aiosqlite.connect(db.DB_PATH) as conn:
        conn.row_factory = aiosqlite.Row
        async with conn.execute("SELECT * FROM api_clients WHERE key_prefix = ?", (m.group(1),)) as cur:
            row = await cur.fetchone()
        if row is None or row["revoked_at"] or not hmac.compare_digest(row["key_hash"], hash_key(key)):
            return None
        await conn.execute("UPDATE api_clients SET last_used_at = ? WHERE id = ?", (_now(), row["id"]))
        await conn.commit()
        return {"client_id": row["id"], "name": row["name"]}


async def list_clients() -> List[Dict[str, Any]]:
    async with aiosqlite.connect(db.DB_PATH) as conn:
        conn.row_factory = aiosqlite.Row
        async with conn.execute(
            "SELECT id AS client_id, name, key_prefix, created_at, revoked_at, last_used_at FROM api_clients ORDER BY created_at"
        ) as cur:
            return [dict(r) for r in await cur.fetchall()]


async def revoke_client(client_id: str) -> bool:
    async with aiosqlite.connect(db.DB_PATH) as conn:
        cur = await conn.execute(
            "UPDATE api_clients SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL", (_now(), client_id)
        )
        await conn.commit()
        return cur.rowcount == 1
