"""API keys for third-party clients of the /v1 API.

Key format: hco_<8 hex prefix>_<43 chars base64url secret> (256 bits).
Only SHA-256(key) is stored; the prefix is stored in clear to find the row.
The key is shown once, at creation.
"""

import hashlib
import hmac
import json
import re
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlsplit

import aiosqlite

import db

KEY_RE = re.compile(r"^hco_([0-9a-f]{8})_([A-Za-z0-9_-]{43})$")
# Site keys are public (they sit in the embedding page's HTML); they only
# select the client and its allowed origins for the embed widget.
SITE_KEY_RE = re.compile(r"^site_[0-9a-f]{24}$")


def normalize_origin(origin: str) -> str:
    """scheme://host[:port], lower-case; ValueError if not a bare http(s) origin."""
    parts = urlsplit(origin.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"not an http(s) origin: {origin!r}")
    if parts.path not in ("", "/") or parts.query or parts.fragment or parts.username or parts.password:
        raise ValueError(f"origin must not have a path, query or credentials: {origin!r}")
    default_port = 80 if parts.scheme == "http" else 443
    port = f":{parts.port}" if parts.port and parts.port != default_port else ""
    return f"{parts.scheme}://{parts.hostname.lower()}{port}"


def normalize_origins(origins: Iterable[str]) -> List[str]:
    return sorted({normalize_origin(o) for o in origins})


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode("ascii")).hexdigest()


def new_key() -> str:
    return f"hco_{secrets.token_hex(4)}_{secrets.token_urlsafe(32)}"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def create_client(name: str, allowed_origins: Iterable[str] = ()) -> Dict[str, Any]:
    """Create a client. The returned dict holds the clear key: show it once."""
    origins = normalize_origins(allowed_origins)
    async with aiosqlite.connect(db.DB_PATH) as conn:
        for _ in range(5):
            key = new_key()
            prefix = KEY_RE.match(key).group(1)
            client_id = uuid.uuid4().hex
            site_key = f"site_{secrets.token_hex(12)}"
            try:
                await conn.execute(
                    """INSERT INTO api_clients (id, name, key_prefix, key_hash, created_at, site_key, allowed_origins)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (client_id, name, prefix, hash_key(key), _now(), site_key, json.dumps(origins)),
                )
                await conn.commit()
                return {"client_id": client_id, "name": name, "api_key": key, "key_prefix": prefix,
                        "site_key": site_key, "allowed_origins": origins}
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
            """SELECT id AS client_id, name, key_prefix, site_key, allowed_origins, created_at, revoked_at, last_used_at
               FROM api_clients ORDER BY created_at"""
        ) as cur:
            rows = [dict(r) for r in await cur.fetchall()]
    for r in rows:
        r["allowed_origins"] = json.loads(r["allowed_origins"] or "[]")
    return rows


async def set_origins(client_id: str, origins: Iterable[str]) -> Optional[List[str]]:
    normalized = normalize_origins(origins)
    async with aiosqlite.connect(db.DB_PATH) as conn:
        cur = await conn.execute("UPDATE api_clients SET allowed_origins = ? WHERE id = ?", (json.dumps(normalized), client_id))
        await conn.commit()
        return normalized if cur.rowcount == 1 else None


async def by_site_key(site_key: Optional[str]) -> Optional[Dict[str, Any]]:
    """The active client of a public site key, with its allowed origins."""
    if not SITE_KEY_RE.match(site_key or ""):
        return None
    async with aiosqlite.connect(db.DB_PATH) as conn:
        conn.row_factory = aiosqlite.Row
        async with conn.execute("SELECT id, name, revoked_at, allowed_origins FROM api_clients WHERE site_key = ?",
                                (site_key,)) as cur:
            row = await cur.fetchone()
    if row is None or row["revoked_at"]:
        return None
    return {"client_id": row["id"], "name": row["name"], "allowed_origins": json.loads(row["allowed_origins"] or "[]")}


async def revoke_client(client_id: str) -> bool:
    async with aiosqlite.connect(db.DB_PATH) as conn:
        cur = await conn.execute(
            "UPDATE api_clients SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL", (_now(), client_id)
        )
        await conn.commit()
        return cur.rowcount == 1
