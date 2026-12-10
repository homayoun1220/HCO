"""HCO cryptographic binding (hco.tex, "Cryptographic Construction").

Binding tag:   tag = HMAC-SHA256(server_secret, "hco.binding.v1" | identity | window | index)
               (fields length-prefixed, so no two inputs encode alike)
Challenge seed: first 64 bits of the tag -> family.generate(seed, difficulty).
               Same identity, window and index -> same challenge (no re-rolling);
               without the server secret the challenge cannot be predicted.
Signatures:    the server signs every issued challenge and every verdict with
               Ed25519. Envelope: {"payload": {..., "typ": ...}, "kid": ..., "sig": ...}
               over the canonical JSON of the payload. Public keys: GET /api/keys.

Key material (env first, else generated once into HCO_KEY_DIR with mode 0600):
  HCO_SERVER_SECRET   >= 32 bytes, hex or base64url
  HCO_SIGNING_KEY     Ed25519 private key: 32-byte seed, hex or base64url
  HCO_SIGNING_KEYS_PREVIOUS  comma-separated base64url public keys still
                      accepted for verification after a key rotation
  HCO_KEY_DIR         default: the directory of HCO_DB_PATH
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import os
import threading
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

log = logging.getLogger("hco.crypto")

BINDING_DOMAIN = b"hco.binding.v1"
TYP_CHALLENGE = "hco.challenge.v1"
TYP_VERDICT = "hco.verdict.v1"


class BindingError(ValueError):
    """An answer's binding failed verification (reason in str(exc))."""


# --------------------------------------------------------------------------
# encoding helpers
# --------------------------------------------------------------------------

def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64u_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _decode_key(text: str) -> bytes:
    text = text.strip()
    try:
        return bytes.fromhex(text)
    except ValueError:
        pass
    try:
        return b64u_decode(text)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("key must be hex or base64url") from exc


def _js_numbers(obj: Any) -> Any:
    """Integral floats as integers, as JavaScript writes them (12.0 -> 12).
    A browser that parses and re-serialises a payload turns 12.0 into 12;
    without this the signature over the round-tripped payload would fail."""
    if isinstance(obj, float) and obj.is_integer() and abs(obj) < 2**53:
        return int(obj)
    if isinstance(obj, dict):
        return {k: _js_numbers(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_js_numbers(v) for v in obj]
    return obj


def canonical(obj: Any) -> bytes:
    """Canonical JSON: sorted keys, no spaces, ASCII, integral floats as
    integers. Stable across a JavaScript JSON.parse/JSON.stringify round trip."""
    return json.dumps(_js_numbers(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def content_hash(obj: Any) -> str:
    return hashlib.sha256(canonical(obj)).hexdigest()


def _lp(value: str) -> bytes:
    raw = value.encode("utf-8")
    return len(raw).to_bytes(4, "big") + raw


# --------------------------------------------------------------------------
# key material
# --------------------------------------------------------------------------

@dataclass
class Keyring:
    secret: bytes
    signing_key: Ed25519PrivateKey
    kid: str
    public_raw: bytes
    previous: Dict[str, Ed25519PublicKey]


_keyring: Optional[Keyring] = None
_lock = threading.Lock()


def _key_dir() -> str:
    explicit = os.environ.get("HCO_KEY_DIR")
    if explicit:
        return explicit
    db_path = os.environ.get("HCO_DB_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "hco_study.db"))
    return os.path.dirname(os.path.abspath(db_path))


def _load_or_create(env: str, filename: str, nbytes: int) -> bytes:
    if os.environ.get(env):
        value = _decode_key(os.environ[env])
        if len(value) < nbytes:
            raise ValueError(f"{env} must be at least {nbytes} bytes")
        return value
    path = os.path.join(_key_dir(), filename)
    if os.path.exists(path):
        with open(path) as fh:
            return _decode_key(fh.read())
    os.makedirs(os.path.dirname(path), exist_ok=True)
    value = os.urandom(nbytes)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(value.hex())
    log.warning("%s not set: generated a new key in %s (set the env var in production)", env, path)
    return value


def kid_for(public_raw: bytes) -> str:
    return hashlib.sha256(public_raw).hexdigest()[:16]


def keyring() -> Keyring:
    global _keyring
    if _keyring is None:
        with _lock:
            if _keyring is None:
                secret = _load_or_create("HCO_SERVER_SECRET", "server_secret.key", 32)
                seed = _load_or_create("HCO_SIGNING_KEY", "signing_ed25519.key", 32)
                if len(seed) != 32:
                    raise ValueError("HCO_SIGNING_KEY must be a 32-byte Ed25519 seed")
                sk = Ed25519PrivateKey.from_private_bytes(seed)
                pub = sk.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
                previous = {}
                for item in filter(None, (x.strip() for x in os.environ.get("HCO_SIGNING_KEYS_PREVIOUS", "").split(","))):
                    raw = _decode_key(item)
                    previous[kid_for(raw)] = Ed25519PublicKey.from_public_bytes(raw)
                _keyring = Keyring(secret, sk, kid_for(pub), pub, previous)
    return _keyring


def reset_keys() -> None:
    """Forget loaded keys (tests, key rotation)."""
    global _keyring
    with _lock:
        _keyring = None


def public_keys() -> List[Dict[str, str]]:
    kr = keyring()
    keys = [{"kid": kr.kid, "alg": "Ed25519", "public_key": b64u(kr.public_raw), "status": "current"}]
    for kid, pk in kr.previous.items():
        raw = pk.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        keys.append({"kid": kid, "alg": "Ed25519", "public_key": b64u(raw), "status": "previous"})
    return keys


# --------------------------------------------------------------------------
# binding tag and seed
# --------------------------------------------------------------------------

def binding_tag(identity: str, window: int, index: int) -> str:
    """H(server_secret, identity, window, index) as hex HMAC-SHA256."""
    msg = BINDING_DOMAIN + _lp(identity) + _lp(str(int(window))) + _lp(str(int(index)))
    return hmac.new(keyring().secret, msg, hashlib.sha256).hexdigest()


def seed_from_binding_tag(tag: str) -> int:
    """64-bit challenge seed: the first 16 hex digits of the tag."""
    return int(tag[:16], 16)


def derive_seed(identity: str, window: int, index: int) -> int:
    return seed_from_binding_tag(binding_tag(identity, window, index))


# --------------------------------------------------------------------------
# signatures
# --------------------------------------------------------------------------

def sign(typ: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    kr = keyring()
    body = {**payload, "typ": typ}
    return {"payload": body, "kid": kr.kid, "sig": b64u(kr.signing_key.sign(canonical(body)))}


def _public_key(kid: str) -> Optional[Ed25519PublicKey]:
    kr = keyring()
    if kid == kr.kid:
        return kr.signing_key.public_key()
    return kr.previous.get(kid)


def verify_envelope(envelope: Any, typ: str) -> Dict[str, Any]:
    """Payload of a server-signed envelope, or BindingError."""
    if not isinstance(envelope, dict) or not isinstance(envelope.get("payload"), dict):
        raise BindingError("binding missing or malformed")
    payload, kid, sig = envelope["payload"], envelope.get("kid"), envelope.get("sig")
    if payload.get("typ") != typ:
        raise BindingError("wrong envelope type")
    key = _public_key(kid) if isinstance(kid, str) else None
    if key is None:
        raise BindingError("unknown signing key")
    try:
        key.verify(b64u_decode(sig), canonical(payload))
    except (InvalidSignature, TypeError, ValueError, binascii.Error):
        raise BindingError("invalid signature") from None
    return payload


def verify_with_public_key(envelope: Dict[str, Any], public_key_b64u: str) -> bool:
    """Offline verification, as a third party would do with GET /api/keys."""
    try:
        pk = Ed25519PublicKey.from_public_bytes(b64u_decode(public_key_b64u))
        pk.verify(b64u_decode(envelope["sig"]), canonical(envelope["payload"]))
        return True
    except (InvalidSignature, KeyError, TypeError, ValueError, binascii.Error):
        return False


# --------------------------------------------------------------------------
# JWT (EdDSA) for short-lived attestations
# --------------------------------------------------------------------------

def sign_jwt(claims: Dict[str, Any], typ: str = "JWT") -> str:
    kr = keyring()
    header = {"alg": "EdDSA", "typ": typ, "kid": kr.kid}
    signing_input = b64u(canonical(header)) + "." + b64u(canonical(claims))
    return signing_input + "." + b64u(kr.signing_key.sign(signing_input.encode("ascii")))


def verify_jwt(token: str) -> Dict[str, Any]:
    """Claims of a JWT signed by this server (signature only; the caller
    checks exp/nbf/aud). Raises BindingError."""
    try:
        h64, c64, s64 = token.split(".")
        header = json.loads(b64u_decode(h64))
        claims = json.loads(b64u_decode(c64))
    except (ValueError, binascii.Error, UnicodeDecodeError, AttributeError):
        raise BindingError("malformed token") from None
    if not isinstance(header, dict) or header.get("alg") != "EdDSA" or not isinstance(claims, dict):
        raise BindingError("unsupported token")
    key = _public_key(header.get("kid")) if isinstance(header.get("kid"), str) else None
    if key is None:
        raise BindingError("unknown signing key")
    try:
        key.verify(b64u_decode(s64), (h64 + "." + c64).encode("ascii"))
    except (InvalidSignature, ValueError, binascii.Error):
        raise BindingError("invalid signature") from None
    return claims


def jwks() -> Dict[str, Any]:
    """Public keys as a JSON Web Key Set (RFC 8037, OKP / Ed25519)."""
    return {"keys": [
        {"kty": "OKP", "crv": "Ed25519", "alg": "EdDSA", "use": "sig", "kid": k["kid"], "x": k["public_key"]}
        for k in public_keys()
    ]}
