"""In-memory rate limiting for public endpoints, per client IP and per session.

Token buckets: each rule allows `count` requests per `seconds`, refilling
continuously, so short bursts are fine and sustained floods get HTTP 429
with a Retry-After header.

Configuration (environment):
  HCO_RATE_LIMIT_ENABLED=0          disable all limits
  HCO_RATE_LIMIT_<RULE>=count/seconds  override a rule, e.g.
                                    HCO_RATE_LIMIT_SESSION_START_IP=60/600
  HCO_TRUSTED_PROXIES=cidr,...      peers whose forwarded-IP headers are
                                    believed (default: loopback + private
                                    ranges, i.e. the nginx container, Render)
  HCO_CLIENT_IP_HEADER=x-real-ip    header carrying the client IP from the
                                    trusted proxy (x-forwarded-for uses the
                                    rightmost entry, the one the proxy added)

State is per process: the backend runs a single uvicorn worker. With several
workers or instances, each would enforce the limits separately.
"""

import ipaddress
import math
import os
import threading
import time
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from fastapi import HTTPException, Request


@dataclass(frozen=True)
class Rule:
    count: int
    seconds: float

    @property
    def rate(self) -> float:
        return self.count / self.seconds


# Defaults sized for real use: a Prolific session issues 20 trials, a
# self-test ~20-40 in 3 minutes; several people may share one IP (labs,
# campus NAT), so per-IP limits are a few times the per-session ones.
DEFAULT_RULES: Dict[str, Rule] = {
    "session_start_ip": Rule(30, 600),
    "v1_ip": Rule(1200, 60),              # every /v1 call, by IP
    "v1_client": Rule(1200, 60),          # per API key
    "v1_identity": Rule(30, 60),          # challenges per identity of a client
    "widget_ip": Rule(60, 60),            # embed widget calls per end-user IP
    "challenge_ip": Rule(600, 60),        # issue + submit, all sessions of an IP
    "challenge_session": Rule(120, 60),   # issue + submit within one session
    "session_complete_session": Rule(10, 60),
    "results_ip": Rule(120, 60),
    "nickname_ip": Rule(30, 3600),
    "nickname_session": Rule(10, 3600),
    "leaderboard_ip": Rule(60, 60),
    "read_ip": Rule(120, 60),             # families, solver baseline
    "admin_login_ip": Rule(10, 900),      # password guessing
}

DEFAULT_TRUSTED = "127.0.0.0/8,::1/128,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,fc00::/7"
MAX_KEYS = 50_000


def _parse_rule(text: str) -> Rule:
    count, _, seconds = text.partition("/")
    rule = Rule(int(count), float(seconds))
    if rule.count < 1 or rule.seconds <= 0:
        raise ValueError(text)
    return rule


class RateLimiter:
    def __init__(self, rules: Optional[Dict[str, Rule]] = None, enabled: Optional[bool] = None,
                 clock=time.monotonic):
        self.rules = dict(DEFAULT_RULES if rules is None else rules)
        for name in list(self.rules):
            override = os.environ.get(f"HCO_RATE_LIMIT_{name.upper()}")
            if override:
                self.rules[name] = _parse_rule(override)
        self.enabled = (os.environ.get("HCO_RATE_LIMIT_ENABLED", "1") != "0") if enabled is None else enabled
        self.trusted = [ipaddress.ip_network(n.strip())
                        for n in os.environ.get("HCO_TRUSTED_PROXIES", DEFAULT_TRUSTED).split(",") if n.strip()]
        self.ip_header = os.environ.get("HCO_CLIENT_IP_HEADER", "x-real-ip").lower()
        self.clock = clock
        self._buckets: Dict[Tuple[str, str], Tuple[float, float]] = {}
        self._lock = threading.Lock()

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()

    # -- client identity --------------------------------------------------

    def client_ip(self, request: Request) -> str:
        peer = request.client.host if request.client else "unknown"
        if self._is_trusted(peer):
            forwarded = request.headers.get(self.ip_header)
            if forwarded:
                candidate = forwarded.split(",")[-1].strip()
                try:
                    return str(ipaddress.ip_address(candidate))
                except ValueError:
                    pass
        return peer

    def _is_trusted(self, host: str) -> bool:
        try:
            addr = ipaddress.ip_address(host)
        except ValueError:
            return False
        return any(addr in net for net in self.trusted)

    # -- buckets ------------------------------------------------------------

    def hit(self, rule_name: str, key: str) -> Optional[float]:
        """Consume one token. Returns None if allowed, else seconds to wait."""
        if not self.enabled:
            return None
        rule = self.rules[rule_name]
        now = self.clock()
        with self._lock:
            tokens, last = self._buckets.get((rule_name, key), (float(rule.count), now))
            tokens = min(rule.count, tokens + (now - last) * rule.rate)
            if tokens < 1:
                self._buckets[(rule_name, key)] = (tokens, now)
                return (1 - tokens) / rule.rate
            self._buckets[(rule_name, key)] = (tokens - 1, now)
            if len(self._buckets) > MAX_KEYS:
                self._prune(now)
        return None

    def _prune(self, now: float) -> None:
        # drop buckets that have refilled completely: they carry no state
        for k, (tokens, last) in list(self._buckets.items()):
            rule = self.rules[k[0]]
            if tokens + (now - last) * rule.rate >= rule.count:
                del self._buckets[k]

    def check(self, request: Request, ip_rule: Optional[str] = None, session_rule: Optional[str] = None,
              session_id: Optional[str] = None) -> None:
        """Raise HTTP 429 if any applicable limit is exceeded."""
        waits = []
        if ip_rule:
            waits.append(self.hit(ip_rule, self.client_ip(request)))
        if session_rule and session_id:
            waits.append(self.hit(session_rule, str(session_id)[:64]))
        waits = [w for w in waits if w is not None]
        if waits:
            retry = max(1, math.ceil(max(waits)))
            raise HTTPException(status_code=429, detail="Too many requests; please slow down",
                                headers={"Retry-After": str(retry)})


limiter = RateLimiter()
