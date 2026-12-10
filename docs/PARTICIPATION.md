# Participation windows (bounded participation)

This implements the per-window participation model of `hco.tex` (H4, and the identity-window budget `B_T = Σ_d s_d ≤ τ_h Σ_d m_d`) and `pocmt.tex` (C1–C3) for identities of the public `/v1` API.

## Rules

| Setting | Variable | Default | Meaning |
|---|---|---|---|
| Window length `W` | `HCO_WINDOW_SECONDS` | 3600 | Window `d = floor(t / W)`. |
| Quota `k` | `HCO_WINDOW_QUOTA` (alias `HCO_V1_MIN_PASSED`) | 1 | An identity is **active** in `d` once it has passed `k` challenges in `d`. |
| Attempts | `HCO_WINDOW_MAX_ATTEMPTS` | 10 | Challenges per identity per window, so that failing identities cannot retry without bound. It is never lower than `k`. |
| Channel cap `τ` | `HCO_CHANNEL_CAP` | 3 | Distinct identities that one channel may credit per window. |

- **(C1) No transfer between identities.** A pass is credited only to the identity bound into its challenge (see [CRYPTO_BINDING.md](CRYPTO_BINDING.md)).
- **(C2) No carry-over.** Activity counts in the window the challenge was *issued* in, and never in a later window. An attestation for window `d` requires activity in `d`.
- **(C3) Channel cap.** A channel is any of `solver` (device or solver id), `session` (the end user's session) and `ip`. The client passes these as `channel` when it requests a challenge, and they are fixed into the challenge at that point.
  - When a passed answer would credit a `(τ+1)`-th distinct identity on any of its channels in that window, it is refused with a signed verdict `accepted: false, reason: "channel_cap"`.
  - The check and the credit happen in one `BEGIN IMMEDIATE` transaction, so concurrent answers cannot overshoot the cap.
  - New challenges for further identities on a saturated channel are refused at issue time (409).
  - Identities already credited by the channel can keep going.
- **Privacy.** Channel values are stored only as `HMAC(server_secret, kind | value)`. Raw IPs and device ids are never written.

**What the cap can and cannot do.** The server only sees the channel values that the client reports, or, with the embed widget, the end user's real IP and widget session. A determined adversary with many IPs and devices still gets `τ` identities per channel, which is the paper's point: cost grows linearly with channels. A client that omits `channel` gets no cap at all.

**Study sessions are not affected.** The study's protocol, data and exports are unchanged. Participants are not `/v1` identities.

## API

- `GET /v1/windows/current` returns `{window, window_start, window_end, seconds_left, window_seconds, quota, max_attempts, channel_cap}`.
- `GET /v1/identities/{identity}/status?window=` (needs a key) returns `{identity, window, window_start, window_end, quota, passed, attempts, remaining_attempts, active}`.
- The answer response includes `window_status` with the same fields, after the answer has been counted.
- Attestations carry `hco_passed` and `hco_quota`.

## Metrics

`GET /api/admin/participation?windows=24[&client_id=…]` (admin) returns, newest window first:

- **Per window:** `active_identities` (identity-windows held in that window), `identities`, `attempts`, `passed`, `late`, `cap_refusals`, and `channel_load` per kind (`channels`, `max_identities`, `mean_identities`, `saturated`).
- **Totals:** `identity_windows_held` (`B_T` over the range), `mean_active_per_window` and `cap_refusals`.

The admin dashboard shows the same data in its **Participation** tab.
