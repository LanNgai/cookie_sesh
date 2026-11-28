# Retest-informed v1 remediation matrix

The `Retest` worksheet's original outcomes are preserved below; they are not overwritten or represented as new test results.

| ID | Finding | Original retest outcome | v1 change | Remaining verification / limitation |
|---|---|---|---|---|
| WV-1 | Session Hijack | PASS | Session rotation, random server-side token, HttpOnly/SameSite, Secure when HTTPS is enabled | Repeat cookie replay/hijack checks over a trusted HTTPS endpoint; TLS is WV-3 |
| WV-2 | Session Recycle | FAIL | Revoke server-side token at logout; no-store/no-cache headers on responses | Replay copied cookie after logout and check browser back/forward cache behaviour |
| WV-3 | No TLS/SSL enabled | FAIL | HTTPS redirect mode and reverse-proxy deployment example | Requires trusted certificate, port 443 and external TLS verification; code alone is not TLS |
| WV-4 | Debug mode set to true | PASS | Debug disabled; Waitress used by `python app.py` | Verify deployed process does not use `flask run` / Werkzeug debug server |
| WV-5 | Hard Coded Secret Key | PASS | Env secret or randomly generated local instance key; no source fallback | Check repo and version history; configure secret store in deployment |
| WV-6 | Hard Coded Admin Credential | PASS | No seeded default admin; interactive admin creation command | Confirm fresh DB has no pre-created administrator or known password |
| WV-7 | Lack of CSP | PASS | CSP header including `frame-ancestors 'none'` | Inspect deployed responses and verify legitimate page assets still load |
| WV-8 | No Rate Limiting Enabled | PASS | Five failed attempts per rolling five-minute window; `Retry-After` header | Repeat bounded failed-login test; assess shared-IP impact |
| WV-9 | No HSTS | FAIL | HSTS emitted on HTTPS requests in HTTPS mode | Only verify on HTTPS endpoint; cannot be verified on plain HTTP |
| WV-10 | No Cookie Flags | PASS | HttpOnly, SameSite=Lax and configurable Secure flag | Inspect actual Set-Cookie header over HTTPS |
| WV-11 | No Password Policy | PASS | 12–128 char minimum/maximum, numeric-only and local common-password checks | Test weak/strong passwords; no live breached-password database and no MFA |
| WV-12 | Clickjack | PASS | CSP frame-ancestors none and X-Frame-Options DENY | Re-test response headers and iframe embedding |
| WV-13 | Database Pollution | PASS | Server-side email, username and content validation | Send malformed values directly and verify no row is inserted |
| WV-14 | Concurrent Sessions | FORGIVEN | Multiple independent sessions allowed; per-session logout revocation | Verify both sessions work, then logout one and confirm only that one is revoked |
| WV-15 | Web Tech Disclosure | FAIL | Waitress instead of Werkzeug dev server; remove app-level technology headers; Nginx version hiding example | Inspect headers through actual deployed server/proxy; infrastructure may add its own generic Server header |

## Not fully closed by this code-only build

WV-3 and WV-9 require an operational HTTPS endpoint and trusted certificate. WV-15 requires verifying the actual server/proxy response. WV-11's recommendation to add administrator MFA remains open because the unchanged login template has no second-factor workflow. CSRF synchronizer tokens also remain a known limitation because templates were intentionally not changed.


## Source spreadsheet consistency note

Two description cells appear inconsistent with their corresponding finding titles/remediation text: the WV-11 “No Password Policy” description refers to concurrent sessions, and the WV-15 “Web Tech Disclosure” description also repeats concurrent-session wording. For implementation, this build follows each row's finding title and remediation text; for WV-15 it also follows the Retest worksheet comment that specifically says Python Werkzeug was still disclosed in the response.
