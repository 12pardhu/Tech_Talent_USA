# Tech Talent USA Security Hardening

Status: Phase 1 source audit in progress  
Branch: `security/hardening-phase-1`  
Scope: repository source review only. No production probing, database access, destructive testing, or live configuration changes.

## Confirmed source-level findings

| ID | Severity | Finding | Evidence | Planned treatment |
|---|---|---|---|---|
| SEC-001 | High | Recruiter bearer token is stored in browser `sessionStorage`. | `static/recruitment.js` reads/writes `ttusa_recruiter_token`; `static/resume-intelligence.js` sends it as an Authorization header. | Migrate browser auth to HttpOnly Secure SameSite cookie; add CSRF/Origin protections and regression coverage before removing bearer compatibility. |
| SEC-002 | Medium-High | No Content-Security-Policy is set by the inspected FastAPI security middleware. | `main.py:add_security_headers` currently sets nosniff, Referrer-Policy, Permissions-Policy and X-Frame-Options only. | Inventory inline scripts/styles and third-party sources; introduce CSP in report-only mode, then enforce a tested policy. |
| SEC-003 | Medium-High | Login and application throttles are process-local dictionaries. | `recruitment.py:LOGIN_ATTEMPTS`, `APPLICATION_ATTEMPTS`. | Replace with shared rate-limit storage or edge throttling; do not use an in-memory-only production control. |
| SEC-004 | High | Candidate report and follow-up credentials are bearer secrets in URL paths/query strings. | Candidate report page reads `?token=`; follow-up page uses token URL; backend accepts token as path parameter. | Add no-store/referrer protections, avoid third-party resources on token pages, consider one-time exchange to secure cookie, retain expiry/revocation. |
| SEC-005 | Medium-High | Resume and candidate details are stored in the recruitment database; production protection controls are not verifiable from source alone. | `applications.resume_bytes`, `candidate_details.updated_resume_bytes`, exported workbooks. | Verify Neon encryption/backups/access controls, access logs, retention/deletion process and export handling. No claim of a confirmed data leak. |
| SEC-006 | Medium | HSTS is not set in the inspected app middleware. | `main.py:add_security_headers`. | Verify Render/edge headers and all subdomains before enabling HSTS. |
| SEC-007 | Medium | Cookie-authenticated state-changing requests need explicit CSRF/Origin review. | Login sets SameSite=Strict cookie; authenticated endpoints accept cookie through `require_recruiter`; no explicit Origin/CSRF validation was found in inspected source. | Add trusted-origin validation and CSRF token strategy for cookie-authenticated mutations; test same-site and cross-site behavior. |
| SEC-008 | Medium | Frontend uses dynamic `innerHTML` extensively. Some user-controlled strings are escaped, but every sink needs a complete data-flow audit. | `static/recruitment.js`, `static/resume-intelligence.js`. | Replace unsafe sinks or prove contextual escaping for every interpolated field; add hostile-input tests. |

## Positive controls observed

- Passwords use PBKDF2-HMAC-SHA256 with 310,000 iterations and random salt.
- Session tokens are random and only an HMAC digest is stored in the database.
- Cookie login sets HttpOnly, Secure and SameSite=Strict.
- SQL statements inspected use parameterized values.
- Job update and recruiter application/candidate-detail queries include ownership checks.
- PDF/DOCX uploads have extension, size and signature checks; application DOCX uploads also have ZIP safety checks.
- Candidate report tokens have expiry and a recruiter revocation route.
- Security headers include X-Content-Type-Options, Referrer-Policy, Permissions-Policy and X-Frame-Options.

## Verification limitations

- This is not a live penetration test or authenticated black-box assessment.
- Render/Neon settings, edge headers, database encryption/backups, secret rotation and production access logs have not been inspected.
- No real candidate records or production database rows were accessed.
- The repository test file contains an end-to-end synthetic application flow, but the complete test suite has not yet been executed in this audit.

## Implementation order

1. Complete route and frontend data-flow inventory; add security regression tests.
2. Move recruiter browser authentication to HttpOnly cookies and implement CSRF/Origin controls.
3. Add shared rate limiting and safe token-page handling.
4. Harden CSP/security headers after inventorying inline assets.
5. Verify candidate data retention, deletion, backups, exports and access controls.
6. Run tests and review the complete diff before any production deployment.
