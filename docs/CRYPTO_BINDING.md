# Identity binding

This implements the binding part of the paper's construction (`hco.tex`, "Cryptographic Construction").

## Construction

| Paper | Implementation |
|---|---|
| identity `pk_v` | `participant_id` of the session (server-issued, random). Third parties pass their own identity strings in the public API. |
| window `d` | `floor(t / W)`, with `W = HCO_WINDOW_SECONDS` (default 3600). |
| index `j` | The `j`-th challenge issued to this identity in window `d`, counting from 0. |
| `H(pk_v ‖ d ‖ j ‖ η_d)` | `tag = HMAC-SHA256(server_secret, "hco.binding.v1" ‖ len‖identity ‖ len‖d ‖ len‖j)`. The server secret plays the role of the unpredictable per-window nonce: without it, nobody can compute a future challenge. |
| challenge `χ` | Generated deterministically from the first 64 bits of the tag (`family.generate(seed, difficulty)`). |
| signatures | The server signs every issued challenge (`hco.challenge.v1`) and every verdict (`hco.verdict.v1`) with Ed25519. |

Envelope format: `{"payload": {..., "typ": ...}, "kid": "<key id>", "sig": "<base64url>"}`. The signature is computed over the canonical JSON of `payload`: sorted keys, no spaces, ASCII only.

- **Challenge payload fields:** `tag`, `identity`, `window`, `index`, `trial_index`, `family`, `difficulty`, `delta_resp`, `issued_at`, `expires_at`, `content_sha256` (the SHA-256 of the canonical JSON of the public challenge).
- **Verdict payload fields:** `tag`, `identity`, `window`, `index`, `trial_index`, `family`, `correct`, `passed`, `accepted`, `reason` (`ok` / `incorrect` / `late`), `latency`, `verified_at`.

`GET /api/keys` publishes the current public key (plus any previous keys) for offline verification.

## Checks on every answer

`POST /api/challenge/submit` must include `binding`, which is the signed challenge envelope exactly as it was issued. The server checks the following, in order:

1. The trial exists (404) and belongs to the submitting session (403).
2. **Replay:** the trial has not been answered already (409). The database update is conditional (`status = 'issued'`), so two concurrent submissions cannot both be recorded.
3. The envelope is a challenge envelope, signed with a known key, and the signature is valid (403).
4. The envelope refers to this trial (403 "another challenge"), and its **identity**, **window** and **index** equal the stored ones (403).
5. The tag recomputed as `HMAC(secret, identity, window, index)` equals the trial's tag (403). This catches rows that were not produced by the server.
6. **Deadline:** `latency > delta_resp` produces `accepted: false, reason: "late"` in a signed verdict. The study API still records the trial (with status 200) as a latency failure, because that measurement is the point of the study.

Asking again for an issued slot (same session, family and `trial_index`) returns **the same** challenge, with the same signature and the original issue time. A client therefore cannot re-roll challenges, and the deadline keeps running. Once a slot has been answered, asking for it again returns 409.

## Keys

| Variable | Meaning |
|---|---|
| `HCO_SERVER_SECRET` | HMAC key, at least 32 bytes, hex or base64url. |
| `HCO_SIGNING_KEY` | Ed25519 private key as a 32-byte seed, hex or base64url. |
| `HCO_SIGNING_KEYS_PREVIOUS` | Comma-separated base64url public keys that are still accepted and published after a rotation. |
| `HCO_KEY_DIR` | Where keys are generated when the variables are unset. Default: the directory of `HCO_DB_PATH` (in Docker, the `/data` volume). Files are created with mode 0600. |

Rotating `HCO_SERVER_SECRET` invalidates every open challenge, because their tags no longer recompute. Rotate it between windows. To rotate the signing key, move the old public key into `HCO_SIGNING_KEYS_PREVIOUS`.

**Back up the key files together with the database.** Without the secret, the stored tags cannot be re-verified.

## What is not implemented

- **Identity key pairs.** Identities here are opaque strings. The paper's user signature `σ_v = Sign(sk_v, …)` is not implemented, so a party holding an identity string *and* its session can answer for it.
- **A public randomness beacon (drand) for `η_d`.** Unpredictability comes from the server secret instead. As a result, challenges are verifiable only by the server (signatures are publicly verifiable; the tag is not).
- **Trials issued before this change** have no window, index or signature. They cannot be answered (403 on submit, 409 on re-issue).
