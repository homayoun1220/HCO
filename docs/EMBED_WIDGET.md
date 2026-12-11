# Embed widget

The embed widget lets a third-party site run an HCO human check with one script tag and receive a short-lived signed attestation that the identity was active in the current window.

```html
<script src="https://HCO-HOST/widget/v1.js" async></script>

<form action="/claim" method="post">
  <input name="wallet" value="0x1234…">
  <div class="hco-widget" data-sitekey="site_…" data-identity="0x1234…"
       data-lang="en" data-callback="onHuman"></div>
  <button>Claim</button>   <!-- the token arrives in a hidden input "hco_token" -->
</form>
```

You can also render it from JavaScript:

```js
const handle = HCO.render(document.getElementById('box'), {
  sitekey: 'site_…', identity: wallet, lang: 'es',      // en (default) | es
  family: 'reasoning',                                   // optional
  onSuccess: ({ token, claims, expires_at }) => { … },
  onError: ({ reason }) => { … },
})
handle.remove()
```

## How it works

1. `v1.js` inserts an iframe pointing to `https://HCO-HOST/embed?sitekey=…&identity=…&origin=<your origin>&wid=<random>`.
2. The iframe checks the site key and origin (`GET /v1/widget/config`) and that the browser reports the same parent origin (`location.ancestorOrigins`, or the referrer). If anything does not match, it shows "not set up for this website" and sends no messages at all.
3. The user presses **"I'm human — start"** and solves puzzles until the identity reaches the window quota. Each puzzle is issued by `POST /v1/widget/challenges` and answered through `POST /v1/widget/challenges/{id}/answer`, with the same binding, signature, replay and deadline checks as the keyed API.
4. On success, the iframe posts `{source: 'hco-widget', v: 1, wid, type: 'success', token, claims, expires_at}` with `postMessage(…, targetOrigin = your origin)`. `v1.js` accepts a message only if it comes from the HCO origin, from its own iframe, and carries its own widget id.

**Your server must verify the token.** Use `GET /v1/keys` (JWKS, Ed25519) or `POST /v1/attestations/verify`, then check:

- `iss` is `hco` (or `HCO_ISSUER`);
- `aud` is your client id;
- `sub` is the identity you are about to credit;
- `exp` is in the future;
- `hco_window` is the window you care about.

To make each token single-use, remember its `jti`. The demo page shows these checks in `verifyOnServer()`.

## Channels and caps

The widget reports two participation channels:

- the end user's IP, as seen by HCO's reverse proxy;
- a random session id kept in the iframe's `sessionStorage`.

Each of them can activate at most `HCO_CHANNEL_CAP` identities per window ([PARTICIPATION.md](PARTICIPATION.md)). A visitor who goes past the cap sees "This device or network has already verified the maximum number of identities for this hour."

## Operator setup

Create a client with its allowed origins. The response contains the secret API key (shown once), the **public site key**, and the origins:

```bash
curl -s -X POST localhost:8080/api/admin/api-clients -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"name":"Example Drop","allowed_origins":["http://localhost:9000"]}'
curl -s -X PUT localhost:8080/api/admin/api-clients/<client_id>/origins -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"allowed_origins":["https://drop.example"]}'
```

| Variable | Default | Meaning |
|---|---|---|
| `HCO_WIDGET_FAMILIES` | `odd_one_out,shape_count,visual_search,reasoning` | Families the widget may show. Families the widget cannot render are dropped. |
| `HCO_RATE_LIMIT_WIDGET_IP` | `60/60` | Widget calls per end-user IP. |

nginx serves `/embed` without framing restrictions. Every other page now sends `Content-Security-Policy: frame-ancestors 'none'` and `X-Frame-Options: DENY`.

## Try the demo airdrop page locally

The demo is a fictional "Example Drop" claim form. Nothing is sent anywhere.

**With Docker** (`docker compose up --build`):

1. Log in as admin to get `$TOKEN`. Create a client with `"allowed_origins":["http://localhost:8080"]`.
2. Open `http://localhost:8080/demo/airdrop.html?sitekey=<site_key>`.

The website's **Demo** page (`/widget-demo`) links to this page when the frontend is built with `VITE_DEMO_SITEKEY=<site_key>` (Docker build arg). Leave it empty in production, where `/demo/*` is blocked; the page then says the live demo is for local installations.

**Cross-origin** (the parent page on another origin, as on a real site), with the stack or the dev servers running:

```bash
cd frontend/public/demo && python3 -m http.server 9000 --bind 127.0.0.1
# client with "allowed_origins":["http://127.0.0.1:9000"], then open:
# http://127.0.0.1:9000/airdrop.html?sitekey=<site_key>&hco=http://localhost:8080
```

To use it: enter any `0x…` address, press **Check I'm human**, then **I'm human — start**, solve the puzzle, and press **Claim**. The demo then verifies the token in the browser with WebCrypto Ed25519, which needs a current browser on `localhost` or HTTPS. A second claim for the same wallet in the same window is refused.

## Tests

- **Backend** (`tests/test_widget.py`): site keys, the origin allow-list and its normalisation, revocation, the full flow up to a verified attestation, the IP and session caps, spoofed `X-Real-IP` from an untrusted peer being ignored, family restriction, rate limiting, CORS, and the nginx framing policy.
- **Frontend:**
  - `embedProtocol.test.js`: parameter validation, the parent-origin check and message filtering.
  - `widgetScript.test.js`: the real `v1.js` builds a URL the embed page accepts and only accepts its own iframe's messages.
- **End to end** (Chromium, run by hand): the demo on origin `:9000` embeds the widget from `:5173`. The challenge is solved, the token lands in the form, and the claim is verified. A page on another origin that frames the widget with the same site key gets the "not set up" state and no messages.
