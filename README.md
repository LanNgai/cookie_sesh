# Cookie Sesh v1 — retest-informed security remediation

This v1 is based on both worksheets in the supplied `Vulnerabilities_RETEST(1).xlsx` file (`Report` and `Retest`). The original HTML templates and stylesheet from v0 are included unchanged.

## Run locally (Windows PowerShell)

```powershell
cd cookie_sesh_v1
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
flask --app app init-db
flask --app app create-admin
python app.py
```

## Run locally (Linux/macOS)

```bash
cd cookie_sesh_v1
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
flask --app app init-db
flask --app app create-admin
python app.py
```

The `create-admin` command prompts for an administrator username, email and new password. No default administrator or default password is created. Keep `instance/` private and out of Git; it contains the local random secret key and SQLite database.

`python app.py` starts the app using Waitress, not Flask's Werkzeug development server. Do not use `flask run` or enable debug mode for the retest of the technology-disclosure finding.

## What v1 changes

- **WV-1 Session Hijack (Retest: PASS):** Keeps HttpOnly and SameSite=Lax cookie settings, enables the Secure flag when HTTPS mode is configured, and clears pre-authentication session state before login to rotate the signed session cookie. A trusted TLS endpoint is still required for Secure cookies to protect traffic in transit.
- **WV-2 Session Recycle (Retest: FAIL):** Logout revokes the current hashed server-side session token. Previously copied cookies are rejected by the user loader. Responses also use `Cache-Control: no-store`, `Pragma: no-cache` and `Expires: 0` to prevent browser/proxy caching of pages after logout.
- **WV-3 TLS/SSL (Retest: FAIL):** Adds an HTTPS-only redirect mode and documents a TLS reverse-proxy configuration. A valid TLS certificate and HTTPS listener must be installed on the host; this local package alone cannot provide a trusted public certificate.
- **WV-4 Debug mode (Retest: PASS):** `DEBUG=False`; `python app.py` runs Waitress instead of the Werkzeug development server.
- **WV-5 Hard-coded secret key (Retest: PASS):** No source-code fallback key. For local use, a strong random key is created in `instance/secret_key` with restrictive permissions where supported. For deployment, use the environment/secrets store `SECRET_KEY` value (at least 32 characters).
- **WV-6 Hard-coded admin credential (Retest: PASS):** Removed built-in administrator account and password. Use `flask --app app create-admin` to set a unique administrator password.
- **WV-7 CSP (Retest: PASS):** Adds a restrictive Content-Security-Policy response header.
- **WV-8 Rate limiting (Retest: PASS; retest comment disliked 15 minutes):** Five failed attempts per IP or normalized identity in a rolling five-minute window. Blocked responses include `Retry-After`.
- **WV-9 HSTS (Retest: FAIL):** Sends `Strict-Transport-Security: max-age=15552000` only on HTTPS requests when HTTPS mode is enabled. It will not be present or meaningful over plain HTTP.
- **WV-10 Cookie flags (Retest: PASS):** HttpOnly and SameSite=Lax are always enabled; Secure is enabled with `COOKIE_SESH_HTTPS=1`.
- **WV-11 Password policy (Retest: PASS):** Passwords must be 12–128 characters and cannot be numeric-only or match the local common-password denylist. This is not a live breached-password check.
- **WV-12 Clickjacking (Retest: PASS):** CSP `frame-ancestors 'none'` plus `X-Frame-Options: DENY`.
- **WV-13 Database pollution (Retest: PASS):** Server-side email syntax, username, fortune text and category validation.
- **WV-14 Concurrent sessions (Retest: FORGIVEN):** Multiple browser/device sessions are deliberately permitted. Each session has its own revocable token; logout revokes only the current session. Account credential/role changes via the admin CLI revoke all sessions for that account.
- **WV-15 Web technology disclosure (Retest: FAIL):** App-level disclosure headers are removed, and Waitress replaces the Werkzeug development server for `python app.py`. The edge proxy must also suppress version disclosure; see the Nginx example. Verify the actual deployed response because the WSGI server/proxy can add its own headers.

## HTTPS deployment requirements (WV-3 / WV-9 / WV-10)

The Nginx example is in `deploy/nginx-cookie-sesh.conf`. Replace the domain and certificate paths, install a trusted certificate, and configure the reverse proxy to listen on port 443. Then configure the application environment:

```text
SECRET_KEY=<random secret with at least 32 characters>
COOKIE_SESH_HTTPS=1
COOKIE_SESH_TRUST_PROXY=1
COOKIE_SESH_TRUSTED_HOSTS=your-domain.example
```

Only set `COOKIE_SESH_TRUST_PROXY=1` when exactly one trusted reverse proxy sits in front of Waitress. Waitress should bind to `127.0.0.1` so it is not directly exposed to the network. HTTP should redirect to HTTPS at the proxy and at the app. HSTS is emitted only after the request is recognised as secure. Do not turn on HTTPS mode before the TLS endpoint/proxy is ready, or the app will continuously redirect local HTTP requests.

For a one-off local HTTPS header check, use a local self-signed certificate or the Flask CLI's temporary certificate only in an isolated test environment. A self-signed certificate is not equivalent to a trusted production TLS certificate and does not prove the public deployment finding is closed.

## Tests

Install dev requirements, then run:

```bash
pytest -q
```

The test suite covers headers/cache behaviour, cookie flags, logout replay, concurrent sessions, authorization, rate limiting, password/email validation, HTTPS redirect/HSTS configuration and absence of a default admin. It does not replace manual browser testing, an external TLS scan, a DAST retest or checking headers after deployment behind the actual WSGI server and reverse proxy.

## Important residual limitations

- **MFA is not implemented.** The report recommends MFA for administrator accounts where possible, but the existing login template has no second-factor field or enrollment flow. The HTML templates were kept untouched as requested. Treat administrator MFA as an outstanding enhancement, not as remediated.
- **No synchronizer CSRF token is added.** Existing form templates were not altered. POST requests use Origin/Referer same-origin checks as defence in depth, but this is not equivalent to a CSRF token.
- The existing navigation logs out through a GET link; it remains GET to preserve the templates. A future template-aware revision should use POST plus CSRF protection.
- The rate limiter uses SQLite and is intended for this local student project, not a high-availability public service.
- The five-minute window is a compromise to address the retest feedback. It remains possible for legitimate users behind a shared IP to be rate-limited.
- `db.create_all()` does not migrate an existing schema. Back up the old database and use a fresh v1 database for retesting, or perform a planned migration.

Do not mark any retest item as verified until your group runs the test against this exact build and captures genuine evidence.

For a non-local deployment, set `COOKIE_SESH_TRUSTED_HOSTS` to a comma-separated list of the exact allowed hostnames (for example `app.example.com`). The default allow-list is only `localhost` and `127.0.0.1`.

## Running Cookie Sesh v2

### Caddy
```
brew install caddy
winget install -e --id CaddyServer

caddy run
```

```
COOKIE_SESH_HTTPS=1 COOKIE_SESH_TRUST_PROXY=1 COOKIE_SESH_TRUSTED_HOSTS=localhost COOKIE_SESH_BIND=127.0.0.1 python3 app.py
```