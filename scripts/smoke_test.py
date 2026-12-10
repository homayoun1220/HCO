#!/usr/bin/env python3
"""End-to-end API smoke test — simulates a full 20-trial study session.

Usage:
    HCO_ADMIN_PASSWORD=... python scripts/smoke_test.py [BASE_URL]

The final CSV-export check needs admin access: set HCO_ADMIN_PASSWORD (the
script logs in) or HCO_ADMIN_TOKEN. Without either, the export check is
skipped. Run this against a local or staging stack only: it creates a real
session row (prolific_pid SMOKE_TEST) in whatever database the server uses.
"""

import json
import os
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8080"
TRIALS_PER_FAMILY = 5
FAMILIES = ["perceptual", "reasoning", "attention", "biometric"]


def req(method: str, path: str, body: dict | None = None, token: str | None = None, raw: bool = False):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(f"{BASE}{path}", data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=30) as resp:
        text = resp.read().decode()
    return text if raw else json.loads(text)


def admin_token() -> str | None:
    token = os.environ.get("HCO_ADMIN_TOKEN", "").strip()
    if token:
        return token
    password = os.environ.get("HCO_ADMIN_PASSWORD", "").strip()
    if not password:
        return None
    return req("POST", "/api/admin/login", {"password": password})["token"]


def main() -> int:
    print(f"Smoke test → {BASE}\n")

    health = req("GET", "/api/health")
    print(f"✓ health: {health['status']}")

    session = req("POST", "/api/session/start", {
        "prolific_pid": "SMOKE_TEST",
        "study_id": "SMOKE",
    })
    sid = session["session_id"]
    order = session["block_order"]
    print(f"✓ session: {sid[:8]}… order={order}")

    passed = 0
    trial_num = 0
    for family in order:
        for t_idx in range(TRIALS_PER_FAMILY):
            trial_num += 1
            ch = req("POST", "/api/challenge/issue", {
                "session_id": sid,
                "family": family,
                "trial_index": t_idx,
            })
            cid = ch["challenge_id"]

            if family == "perceptual":
                response = {"selected_index": 0}
            elif family == "reasoning":
                response = {"answer": "42"}
            elif family == "attention":
                response = {"click": {"x": 200, "y": 200}}
            else:
                response = {"audio_b64": "x" * 200}

            result = req("POST", "/api/challenge/submit", {
                "session_id": sid,
                "challenge_id": cid,
                "response": response,
                "binding": ch["binding"],
            })
            if result.get("passed"):
                passed += 1
            print(
                f"  trial {trial_num:2d}/20 [{family:11s}] "
                f"latency={result['latency']:.2f}s passed={result['passed']}"
            )

    done = req("POST", "/api/session/complete", {"session_id": sid})
    print(f"\n✓ complete: code={done['completion_code']} score={done['score']}")

    token = admin_token()
    if token is None:
        print("- export: skipped (set HCO_ADMIN_PASSWORD or HCO_ADMIN_TOKEN to check it)")
    else:
        csv_text = req("GET", "/api/admin/export", token=token, raw=True)
        csv_lines = csv_text.strip().splitlines()
        session_rows = [line for line in csv_lines[1:] if sid in line]
        if len(session_rows) != 20:
            print(f"Smoke test FAILED: export has {len(session_rows)} rows for this session, expected 20",
                  file=sys.stderr)
            return 1
        print(f"✓ export: {len(csv_lines) - 1} trial rows in CSV ({len(session_rows)} from this session)")

    print(f"\nResult: {passed}/20 passed in smoke test")
    print("Smoke test PASSED")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except urllib.error.URLError as exc:
        print(f"Smoke test FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
