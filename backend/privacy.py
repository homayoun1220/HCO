"""Keep raw biometric audio out of storage and exports.

The biometric verifier only needs the recording at submit time. What is
stored is a small metadata record instead of the audio: whether a recording
was present and its size. Rows written before this change may still hold
audio in trials.response_raw; exports strip it (see docs/AUDIO_DATA.md for
purging it from the database).
"""

import base64
import binascii
import json
from typing import Any, Dict, Optional

AUDIO_KEY = "audio_b64"


def _decoded_size(audio_b64: str) -> Optional[int]:
    try:
        return len(base64.b64decode(audio_b64, validate=True))
    except (binascii.Error, ValueError):
        return None


def redact_response(response: Dict[str, Any]) -> Dict[str, Any]:
    """Return a copy of a response with any raw audio replaced by metadata."""
    if not isinstance(response, dict) or AUDIO_KEY not in response:
        return response
    audio = response.get(AUDIO_KEY) or ""
    redacted = {k: v for k, v in response.items() if k != AUDIO_KEY}
    redacted["audio_present"] = bool(audio)
    redacted["audio_b64_length"] = len(audio) if isinstance(audio, str) else 0
    redacted["audio_bytes"] = _decoded_size(audio) if isinstance(audio, str) and audio else 0
    redacted["audio_redacted"] = True
    return redacted


def redact_response_json(raw: Optional[str]) -> Optional[str]:
    """Redact a stored response_raw JSON string (legacy rows may contain audio)."""
    if not raw or AUDIO_KEY not in raw:
        return raw
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return raw
    return json.dumps(redact_response(parsed))
