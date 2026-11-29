# Cookie Sesh v1 remediation notes

This mapping is based on the uploaded `Book3.xlsx` remediation spreadsheet. It records implementation intent; it is not a substitute for independently running and evidencing the tests.

| Spreadsheet finding | v1 change | Verification still required |
|---|---|---|
| Session Recycle | Server-side `LoginSession` records; logout revokes current record; `user_loader` rejects revoked/expired token hashes. | Copy cookie before logout, log out, replay copied cookie; verify unauthenticated redirect. |
| No TLS/SSL | HTTPS-only deployment switch and HTTP-to-HTTPS redirect when enabled. App does not install a TLS certificate. | Configure trusted TLS endpoint and inspect actual browser/network traffic. |
| Debug mode true | `app.run(debug=False)`. | Trigger a controlled error locally; confirm no interactive debugger page. |
| Hard-coded secret key | No source fallback; random local key file or externally supplied `SECRET_KEY`. | Search source/history and inspect runtime config without disclosing key. |
| Hard-coded admin credential | Removed automatic `admin` account/password; interactive `create-admin` CLI. | Confirm fresh DB has no default admin; create an admin with a unique test password. |
| Missing CSP | CSP response header; restricts scripts and framing; permits local assets and the Google Fonts currently referenced by unchanged CSS. | Inspect headers and browser console for policy violations. |
| No rate limiting | SQLite-backed limit: five failed login attempts per IP or identity within 15 minutes. | Run bounded failed-login test and confirm 429 threshold. |
| Missing HSTS | HSTS sent only when HTTPS mode is enabled and request is secure. | Verify on the HTTPS endpoint; not meaningful on plain HTTP. |
| No cookie flags | HttpOnly, SameSite=Lax; Secure when HTTPS mode is enabled. | Inspect cookie attributes under HTTP-local and HTTPS-deployment configurations. |
| No password policy | Minimum 12 characters, max 128, reject numeric-only and small common-password list. | Test weak and acceptable registration passwords. A comprehensive breached-password service is not included. |
| Clickjacking | CSP `frame-ancestors 'none'` and `X-Frame-Options: DENY`. | Verify headers and attempt to frame the app in a local test page. |
| Database pollution / email | Server-side email syntax and username validation; field length checks. | Submit invalid values directly in a POST request and confirm no invalid row is stored. |
| Concurrent sessions | Explicit single-active-session policy: a new login revokes prior sessions for that account. | Log in twice and verify the first session is rejected. |
| Web tech disclosure | Removes `X-Powered-By` and `Server` response headers if present. | Inspect responses; configure the external WSGI/proxy server separately if it adds its own header. |

## Important implementation constraints

- Templates were preserved byte-for-byte; no form markup was changed.
- Because templates are unchanged, no synchronizer CSRF token was added. SameSite=Lax and same-origin Origin/Referer validation on POST are defense in depth, not a complete substitute for token-based CSRF protection.
- Existing logout link is GET and was retained to preserve templates. A production revision should convert logout to POST with a CSRF token.
- Secure cookies and HSTS require HTTPS. `COOKIE_SESH_HTTPS=1` must only be used behind a working HTTPS endpoint.
- Runtime tests were not executed in this build environment because Flask dependencies could not be installed here. Run `pytest` locally after installing the requirements.
