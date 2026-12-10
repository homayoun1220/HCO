"""Bounded participation per window (hco.tex (H4) and Thm. "identity-window
budget"; pocmt.tex (C1)-(C3)) for /v1 identities.

- Window d = floor(t / HCO_WINDOW_SECONDS).
- Quota k (HCO_WINDOW_QUOTA): an identity is *active* in window d once it has
  passed k challenges in d. Activity never carries over to d+1 (C2).
- Attempts (HCO_WINDOW_MAX_ATTEMPTS): at most this many challenges per
  identity per window, so failing identities cannot retry without bound.
- Channel cap tau (HCO_CHANNEL_CAP): one channel (solver, session or IP) may
  credit passed challenges to at most tau distinct identities per window (C3).
  A passed answer that would credit a (tau+1)-th identity is refused with
  reason "channel_cap". The channel is fixed when the challenge is issued.
- Channel values are stored only as HMAC(server_secret, kind | value), so raw
  IPs and device ids are never stored.

The study (sessions/trials) is not subject to these limits: its protocol is
unchanged. Study participants are not identities of the /v1 API.
"""

from __future__ import annotations

import hashlib
import hmac
import os
from typing import Any, Dict, List, Optional

import aiosqlite

import crypto
import db
import windows

CHANNEL_KINDS = ("solver", "session", "ip")

# Table: v1_channel_credits (db.V1_SCHEMA).


def _int_env(name: str, default: int, *aliases: str) -> int:
    for key in (name, *aliases):
        if os.environ.get(key):
            return int(os.environ[key])
    return default


class Config:
    """Read at call time so tests and operators can change env vars."""

    @property
    def quota(self) -> int:
        return max(1, _int_env("HCO_WINDOW_QUOTA", 1, "HCO_V1_MIN_PASSED"))

    @property
    def max_attempts(self) -> int:
        return max(self.quota, _int_env("HCO_WINDOW_MAX_ATTEMPTS", 10))

    @property
    def channel_cap(self) -> int:
        return max(1, _int_env("HCO_CHANNEL_CAP", 3))

    def as_dict(self) -> Dict[str, Any]:
        return {
            "window_seconds": windows.WINDOW_SECONDS,
            "quota": self.quota,
            "max_attempts": self.max_attempts,
            "channel_cap": self.channel_cap,
        }


config = Config()


def channel_hash(kind: str, value: str) -> str:
    msg = b"hco.channel.v1|" + kind.encode() + b"|" + value.encode("utf-8")
    return hmac.new(crypto.keyring().secret, msg, hashlib.sha256).hexdigest()[:32]


def hash_channels(channel: Optional[Dict[str, Optional[str]]]) -> Dict[str, str]:
    out = {}
    for kind in CHANNEL_KINDS:
        value = (channel or {}).get(kind)
        if value:
            out[kind] = channel_hash(kind, str(value))
    return out


# ---------------------------------------------------------------- queries

async def attempts(conn: aiosqlite.Connection, client_id: str, identity: str, window: int) -> int:
    async with conn.execute(
        "SELECT COUNT(*) FROM v1_challenges WHERE client_id = ? AND identity = ? AND window_index = ?",
        (client_id, identity, window),
    ) as cur:
        return (await cur.fetchone())[0]


async def passed(conn: aiosqlite.Connection, client_id: str, identity: str, window: int) -> int:
    async with conn.execute(
        "SELECT COUNT(*) FROM v1_challenges WHERE client_id = ? AND identity = ? AND window_index = ? AND accepted = 1",
        (client_id, identity, window),
    ) as cur:
        return (await cur.fetchone())[0]


async def status(client_id: str, identity: str, window: Optional[int] = None) -> Dict[str, Any]:
    window = windows.current_window() if window is None else window
    start, end = windows.window_bounds(window)
    async with aiosqlite.connect(db.DB_PATH) as conn:
        n_passed = await passed(conn, client_id, identity, window)
        n_attempts = await attempts(conn, client_id, identity, window)
    cfg = config
    return {
        "identity": identity,
        "window": window,
        "window_start": int(start),
        "window_end": int(end),
        "quota": cfg.quota,
        "passed": n_passed,
        "attempts": n_attempts,
        "remaining_attempts": max(0, cfg.max_attempts - n_attempts),
        "active": n_passed >= cfg.quota,
    }


async def channel_capacity(conn: aiosqlite.Connection, window: int, channels: Dict[str, str],
                           client_id: str, identity: str) -> Optional[str]:
    """The first channel kind that may not credit this identity, else None."""
    cap = config.channel_cap
    for kind, channel in channels.items():
        async with conn.execute(
            """SELECT COUNT(*), SUM(client_id = ? AND identity = ?) FROM v1_channel_credits
               WHERE window_index = ? AND kind = ? AND channel = ?""",
            (client_id, identity, window, kind, channel),
        ) as cur:
            count, mine = await cur.fetchone()
        if not mine and count >= cap:
            return kind
    return None


async def credit(conn: aiosqlite.Connection, window: int, channels: Dict[str, str],
                 client_id: str, identity: str, now: float) -> None:
    for kind, channel in channels.items():
        await conn.execute(
            "INSERT OR IGNORE INTO v1_channel_credits VALUES (?, ?, ?, ?, ?, ?)",
            (window, kind, channel, client_id, identity, now),
        )


# ---------------------------------------------------------------- metrics

async def metrics(last_windows: int = 24, client_id: Optional[str] = None) -> Dict[str, Any]:
    """Identity-windows held per window (B_T = sum_d s_d), attempts, passes,
    cap refusals and channel load, newest window first."""
    quota, cap = config.quota, config.channel_cap
    current = windows.current_window()
    first = current - max(1, last_windows) + 1
    where_client = " AND client_id = ?" if client_id else ""
    args = (first, client_id) if client_id else (first,)
    async with aiosqlite.connect(db.DB_PATH) as conn:
        async with conn.execute(
            f"""SELECT window_index, COUNT(*) AS attempts, COALESCE(SUM(accepted = 1), 0) AS passed,
                       COALESCE(SUM(reason = 'channel_cap'), 0) AS cap_refusals,
                       COALESCE(SUM(reason = 'late'), 0) AS late,
                       COUNT(DISTINCT client_id || ':' || identity) AS identities
                FROM v1_challenges WHERE window_index >= ?{where_client} GROUP BY window_index""",
            args,
        ) as cur:
            per_window = {r[0]: dict(zip(("window", "attempts", "passed", "cap_refusals", "late", "identities"), r))
                          for r in await cur.fetchall()}
        async with conn.execute(
            f"""SELECT window_index, COUNT(*) FROM (
                    SELECT window_index FROM v1_challenges WHERE window_index >= ?{where_client}
                    GROUP BY window_index, client_id, identity HAVING SUM(accepted = 1) >= ?)
                GROUP BY window_index""",
            (*args, quota),
        ) as cur:
            active = dict(await cur.fetchall())
        async with conn.execute(
            f"""SELECT window_index, kind, COUNT(*) AS channels, MAX(n) AS max_load, AVG(n) AS mean_load,
                       SUM(n >= ?) AS saturated
                FROM (SELECT window_index, kind, channel, COUNT(*) AS n FROM v1_channel_credits
                      WHERE window_index >= ?{where_client} GROUP BY window_index, kind, channel)
                GROUP BY window_index, kind""",
            (cap, *args),
        ) as cur:
            loads: Dict[int, Dict[str, Any]] = {}
            for w, kind, n, mx, mean, sat in await cur.fetchall():
                loads.setdefault(w, {})[kind] = {"channels": n, "max_identities": mx,
                                                 "mean_identities": round(mean, 2), "saturated": sat}

    rows: List[Dict[str, Any]] = []
    for w in range(current, first - 1, -1):
        base = per_window.get(w, {"window": w, "attempts": 0, "passed": 0, "cap_refusals": 0, "late": 0, "identities": 0})
        start, end = windows.window_bounds(w)
        rows.append({**base, "window_start": int(start), "window_end": int(end),
                     "active_identities": active.get(w, 0), "channel_load": loads.get(w, {})})
    held = sum(r["active_identities"] for r in rows)
    return {
        "config": config.as_dict(),
        "current_window": current,
        "windows": rows,
        "identity_windows_held": held,
        "mean_active_per_window": round(held / len(rows), 3) if rows else 0.0,
        "cap_refusals": sum(r["cap_refusals"] for r in rows),
    }
