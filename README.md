# Zinc Hub · key portal

Self-hosted Linkvertise checkpoint website and validation API. One verified checkpoint issues a key valid for 24 hours. Includes a responsive dark UI, copy button, session recovery, expiration display, persistent SQLite storage, and server-side verification.

## Deploy on Railway

1. Create a service from `KoSmoXD/Key-system-remake`, branch `main`.
2. Attach a persistent volume at **`/data`** and run one replica. The database and derivation secret must survive deployments.
3. Generate a public Railway domain. The app listens on Railway's `PORT`, default 8080.
4. Set `PUBLIC_URL` to that exact HTTPS origin without a trailing slash.
5. Create a Linkvertise **Target Link** whose destination is `https://YOUR-DOMAIN/checkpoint/return`.
6. Set Railway variable `LINKVERTISE_URL` to the resulting public Linkvertise link.
7. Enable Linkvertise Anti-Bypass after reviewing its account-wide effect. Put its private 64-character token in Railway variable **`LINKVERTISE_TOKEN`**. Never commit it.
8. Complete a real checkpoint in the same browser, copy the key, and test validation.

Missing configuration shows a setup message and blocks key issuance. There is no fake success mode or master key. Use `.env.example` as a variable reference; the app reads Railway environment variables directly.

## API

| Method | Route | Result |
| --- | --- | --- |
| GET | `/health` | Database health |
| GET | `/api/status` | Readiness, current browser key and expiry |
| POST | `/api/start` | Sets HttpOnly session cookie and returns Linkvertise URL |
| GET | `/checkpoint/return?hash=…` | Verifies receipt with Linkvertise and issues key |
| POST | `/api/validate` | JSON `{ "key": "ZINC-…" }` returns `{ "valid": true, "expiresAt": 1234567890 }` |

Starting a checkpoint requires an Origin matching `PUBLIC_URL`. Native validation clients need no browser cookie. Cross-origin browser API access is not enabled. Treat non-200 validation responses as service unavailable, never as success.

`examples/validate.lua` is an integration function: set its deployed origin and invoke it before loading Zinc Hub. The existing Zinc Hub loader has not been modified by this repository.

## Development

```sh
pip install -r requirements.txt
python -m unittest discover -s tests -v
COOKIE_SECURE=false PUBLIC_URL=http://localhost:8080 python app.py
```

Local HTTP can preview the website, but real checkpoint issuance requires an HTTPS `PUBLIC_URL`. Automated tests inject provider responses and do not contact Linkvertise. GitHub Actions runs the same tests.

## Security and limits

- Verification follows Linkvertise's [official Anti-Bypass specification](https://publisher.linkvertise.com/documentations/Anti_Bypass_Documentation.pdf). Receipts are short-lived and single-use; only an affirmative boolean response issues a key.
- Cookies are HttpOnly, Secure and SameSite=Lax. A pending checkpoint lasts 30 minutes.
- Key digests are stored in SQLite; a persistent server secret derives recoverable keys for browser sessions. Back up the entire `/data` volume securely.
- Database transactions prevent duplicate issuance; receipt hashes block replay. Failed verification requires a fresh checkpoint.
- Keys are bearer credentials and can be shared. Device binding is not implemented.
- Per-address application limits rely on Railway's trusted edge forwarding headers. Keep the container behind Railway's proxy. Add edge rate limiting and move to a managed database for high traffic.
- The app does not log request URLs, keys, or receipts. Platform access logs have their own retention settings.
- Client scripts can be modified. A key screen gates the normal loader but cannot prevent direct execution of public hub code.
- No Roblox passwords or account tokens are collected.

## Verification status

Automated tests cover issuance, validation, restoration, expiration, revocation, replay, direct callback denial, provider failure, missing configuration, origin checks, stale sessions, malformed input, rate limits and headers. Live Linkvertise completion requires configured account settings. In-game loader integration requires the deployed API origin.
