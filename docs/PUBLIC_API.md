# Public API (`/v1`)

This is a versioned REST API that lets third parties use HCO as a human-presence oracle for their own users. Interactive OpenAPI documentation is served at **`/v1/docs`**, and the machine-readable spec at `/v1/openapi.json`.

## Concepts

- **Client.** A third party, identified by an API key. Keys look like `hco_<8 hex>_<43 chars>`. Only the SHA-256 of a key is stored; the key itself is shown once, when it is created.
- **Identity.** An opaque id that the client chooses for one of its users (1–128 characters from `A-Z a-z 0-9 . _ : @ -`). Identities are namespaced per client, so the same string used by two clients refers to two different identities.
- **Window.** `floor(t / HCO_WINDOW_SECONDS)`; the default window length is 1 hour.
- **Binding.** Each challenge is derived from `HMAC(server_secret, "v1:<client>:<identity>", window, index)` and signed with Ed25519 (see [CRYPTO_BINDING.md](CRYPTO_BINDING.md)).
- **Attestation.** A short-lived EdDSA JWT (`typ: hco-attestation+jwt`) stating that identity X was active in window W. An identity counts as active once it has passed the window quota (`HCO_WINDOW_QUOTA`, default 1); see [PARTICIPATION.md](PARTICIPATION.md) for the quota, the attempt limit and the per-channel identity cap.

## Endpoints

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/v1/health` | none | Liveness check. |
| GET | `/v1/keys` | none | JWKS (Ed25519 public keys), window length and issuer. |
| GET | `/v1/families` | key | Families on offer. `biometric` is excluded, because it records voice. |
| POST | `/v1/challenges` | key | `{identity, family?, difficulty?, channel?: {solver?, session?, ip?}}` → `201 {challenge_id, family, challenge, delta_resp, expires_at, window, binding}`. Returns 409 when the attempt limit or the channel cap is reached. |
| POST | `/v1/challenges/{id}/answer` | key | `{response, binding}` → `{accepted, reason, latency, verdict, window_status}`, where `verdict` is signed. `reason` is one of `ok`, `incorrect`, `late` or `channel_cap`. |
| GET | `/v1/windows/current` | none | The current window and the participation rules. |
| GET | `/v1/identities/{identity}/status` | key | Whether the identity is active in a window (`?window=`, default current). |
| POST | `/v1/attestations` | key | `{identity, window?}` → `{token, claims, expires_at}`. Returns 409 if the identity is not active in that window. |
| POST | `/v1/attestations/verify` | none | `{token, audience?}` → `{valid, claims \| error}`. |

**Errors on answer:**

| Status | Meaning |
|---|---|
| 403 | The binding was rejected: wrong identity, client, window or index, another challenge's binding, or a bad signature. |
| 404 | Unknown challenge, or a challenge that belongs to another client. |
| 409 | The challenge was already answered (replay). |
| 410 | The deadline passed. The body still holds the signed `late` verdict. |

**Rate limits:** per IP (`v1_ip`), per key (`v1_client`), and challenges per identity (`v1_identity`, 30 per minute). When a limit is hit, the API returns 429 with `Retry-After`. The limits are configurable like the other rules (`HCO_RATE_LIMIT_V1_IDENTITY=count/seconds`).

Attestation claims: `iss` (`HCO_ISSUER`, default `hco`), `sub` (identity), `aud` (client id), `iat`, `nbf`, `exp` (`iat + HCO_ATTESTATION_TTL`, default 300 s), `jti`, `hco_window`, `hco_window_start`, `hco_window_end`, `hco_passed`, `hco_quota`.

## Keys for clients

Key management uses the admin API and needs the admin token:

```bash
TOKEN=...   # from POST /api/admin/login
curl -s -X POST localhost:8080/api/admin/api-clients -H "Authorization: Bearer $TOKEN" \
     -H 'Content-Type: application/json' -d '{"name":"Example dApp"}'
# -> {"client_id": "...", "api_key": "hco_xxxxxxxx_...", ...}   (shown once)
curl -s localhost:8080/api/admin/api-clients -H "Authorization: Bearer $TOKEN"
curl -s -X POST localhost:8080/api/admin/api-clients/<client_id>/revoke -H "Authorization: Bearer $TOKEN"
```

## Example

```bash
KEY=hco_xxxxxxxx_...
CH=$(curl -s -X POST localhost:8080/v1/challenges -H "X-API-Key: $KEY" \
     -H 'Content-Type: application/json' -d '{"identity":"user-42","family":"reasoning"}')
# show $CH.challenge to the user; then, within delta_resp seconds:
curl -s -X POST "localhost:8080/v1/challenges/$(echo "$CH" | jq -r .challenge_id)/answer" \
     -H "X-API-Key: $KEY" -H 'Content-Type: application/json' \
     -d "$(echo "$CH" | jq '{response: {answer: "34"}, binding: .binding}')"
curl -s -X POST localhost:8080/v1/attestations -H "X-API-Key: $KEY" \
     -H 'Content-Type: application/json' -d '{"identity":"user-42"}'
```

To verify a token offline, fetch `/v1/keys` once and check the token with any JWT library that supports EdDSA (Ed25519). Then check `iss`, `aud` (your client id), `exp` and `hco_window`.

## Data

`/v1` data is kept in its own tables (`api_clients`, `v1_challenges`), never in the study's `sessions`/`trials`. It therefore appears in no study export or analysis. A challenge is stored as its seed, difficulty and a fingerprint, and is rebuilt when answered. Answers themselves are not stored, only the verdict.
