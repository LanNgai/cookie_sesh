# Cookie Sesh v1 — security remediation

This is the v1 remediation build based on the findings in the supplied security-remediation spreadsheet. **The original HTML templates are unchanged.** This is an educational local app, not a production deployment.

## Setup (Windows PowerShell)

```powershell
cd cookie_sesh_v1
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
flask --app app init-db
flask --app app create-admin
flask --app app run
```

`create-admin` asks for a username, email and a new password. There is no built-in admin password. Do not put a real or reused password into a demo.

Open the local URL printed by Flask. Use the account created by `create-admin`.

## Linux / macOS

```bash
cd cookie_sesh_v1
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
flask --app app init-db
flask --app app create-admin
flask --app app run
```

## Security changes in v1

- **Session recycle:** Each login gets a random server-side session record. Logout revokes it, so a copied old signed cookie is rejected by `user_loader`. Sessions expire after 12 hours.
- **Concurrent sessions:** v1 intentionally allows one active session per account. A new login revokes the previous session; logging out revokes the current session.
- **Secret key:** No source-code secret fallback. A local random key is created in the untracked `instance/secret_key` file with restrictive permissions where supported. For deployment, supply `SECRET_KEY` through a secret manager/environment.
- **Default admin credentials:** Removed. Use the interactive `flask --app app create-admin` command to create/promote an admin with a password you choose.
- **Debug mode:** Disabled (`debug=False`).
- **Cookie settings:** HttpOnly and SameSite=Lax. Secure is enabled when `COOKIE_SESH_HTTPS=1`.
- **HTTPS / HSTS:** Set `COOKIE_SESH_HTTPS=1` only when the app is served over HTTPS by a properly configured TLS server/proxy. In that mode HTTP is redirected and HSTS is sent on HTTPS responses. A local Flask HTTP server does not itself provide TLS or a trusted certificate.
- **Security headers:** CSP, X-Frame-Options DENY, nosniff, Referrer-Policy, Permissions-Policy. CSP permits the Google Fonts sources currently referenced by the unchanged CSS.
- **Login rate limit:** Five failed attempts per 15-minute window per IP or normalized identity. This SQLite-backed limiter is suitable for this local project; production deployments should use a shared, resilient rate-limit store and monitoring.
- **Password/email/input validation:** New passwords must be 12–128 characters and not in the small common-password denylist; username, email syntax, fortune text and category lengths are validated server-side.
- **Web technology disclosure:** App response removes X-Powered-By and Server headers when present. The actual WSGI/reverse-proxy server must also be configured not to disclose its own version.

## Notes / remaining limitations

- Templates were not edited. As a result, this version does not add per-form synchronizer CSRF tokens. It uses SameSite=Lax cookies and a same-origin Origin/Referer check for POST requests as defence in depth. This is not equivalent to a complete CSRF-token implementation; include that limitation in the report.
- The existing navigation logs out through a GET link, retained to avoid changing templates. For a production app, change logout to POST with a CSRF token.
- HSTS and Secure cookies are effective only when the app is accessed through HTTPS. Do not enable `COOKIE_SESH_HTTPS=1` on plain local HTTP or the browser will not send the session cookie.
- `COOKIE_SESH_TRUST_PROXY=1` enables one trusted proxy hop for scheme/host headers. Only set it behind a proxy you control.
- `create_all()` creates new tables but does not migrate an existing database schema. Use a fresh v1 `instance/cookie_sesh.db` for the cleanest assessment run, or migrate/backup an existing database first.
- The login rate limiter is a simple database implementation; the application is not designed for internet exposure or high traffic.

## Verification suggestions

Run and capture your own evidence:
1. Log in, copy the `cookie_sesh_session` cookie in your local browser, log out, then replay the copied cookie in a separate test client/browser. It should no longer authenticate.
2. Log in as a normal user and request `/admin`; expect 403.
3. Submit six failed login attempts in the same test IP/identity window; the rate limit should return 429 after the threshold.
4. Inspect responses for CSP, X-Frame-Options, X-Content-Type-Options, Referrer-Policy and Permissions-Policy.
5. Register with malformed email / short password; the server should reject it.
6. Confirm `debug=False` in the v1 source and that an unhandled error does not show the interactive Flask debugger.

Record actual results, screenshots and tool output in your report. Do not mark a test verified until you run it.
