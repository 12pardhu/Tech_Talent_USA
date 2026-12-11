# Tech Talent USA — Whole-Product Engineering Audit & Remediation Plan

**Review date:** 11 December 2026  
**Repository:** `12pardhu/Tech_Talent_USA`  
**Production:** https://techtalentusa.com  
**Service:** Render web service `tech-talent-usa`  
**Review type:** Source-code, test-suite, deployment-configuration-name and product-workflow review.  
**Status:** Baseline assessment; remediation is to be delivered in gated phases.

## 1. Executive summary

Tech Talent USA is a FastAPI application serving a multi-page public website and a recruiter/candidate recruitment workflow. It has meaningful existing controls: secure recruiter password hashing, HttpOnly/Secure/SameSite cookies, hashed session tokens, server-side job ownership checks, shared-database rate limiting, security headers including CSP/HSTS, candidate-report token expiry/revocation, audit events for sensitive recruiter activity, PDF/DOCX limits, and automated Python/JavaScript security checks.

The review also found concrete product defects and operational gaps. The most immediate confirmed defect is that **Resume Intelligence still sends a legacy bearer token from sessionStorage**, while the current backend accepts only the rotated HttpOnly cookie session. The page also refuses to initialize when that obsolete browser token is absent. Therefore the Resume Intelligence workflow is incompatible with the deployed authentication design and is expected to fail for a signed-in recruiter until corrected.

Candidate data lifecycle, durable email delivery, browser-level regression coverage, production backup/restore evidence, monitoring, and SEO discoverability also need work. These are not all confirmed breaches; each is classified below as a defect, a control gap, or an item requiring operational verification.

## 2. Review scope and limitations

Reviewed source includes `main.py`, `recruitment.py`, `matching.py`, public and recruiter JavaScript/HTML/CSS, privacy notice, README, recruitment SRS/QA plan, dependency pins, CI workflows, and the Render service's environment-variable **names** and recent deployment status.

The review did **not**:
- run an external vulnerability scanner or intrusive penetration test against production;
- sign into production as a recruiter or candidate;
- read environment-variable values, credentials, candidate records, resumes, or database contents;
- verify Neon encryption settings, backups, restore points, or data-region configuration;
- verify Resend domain ownership, inbox delivery, spam placement, or mailbox retention;
- perform a full manual WCAG audit or cross-device browser test.

Do not interpret an unverified item as a confirmed vulnerability. Production changes must use staging/synthetic data where possible and preserve all existing jobs, applications, resumes, recruiter accounts, and enquiry records.

## 3. Cross-functional review roles

| Role | Responsibility | Required output |
|---|---|---|
| Product Manager | Scope, user journeys, acceptance criteria, prioritization | Product backlog and release gates |
| Business Analyst | Candidate, recruiter, administrator and enquiry workflows | Process maps and requirements traceability |
| UI/UX Designer | Layout, hierarchy, responsive states, feedback and consistency | Annotated UI review and approved designs |
| Frontend Engineer | HTML/CSS/JS, browser state, forms, accessibility | Fixed UI and browser tests |
| Backend/API Engineer | FastAPI routes, validation, permissions, errors and idempotency | API fixes and contract tests |
| Database Engineer | PostgreSQL/Neon schemas, migrations, indexing, retention and restore | Migration plan and verified restore |
| QA / Automation Engineer | Functional, regression, edge, mobile and cross-browser tests | Test suite and release evidence |
| Application Security Engineer | Auth, sessions, CSRF, XSS, uploads, authorization and privacy | Threat model and security tests |
| DevOps / SRE Engineer | Render, deploys, environment, logs, monitoring, rollback and recovery | Runbooks, alerts and recovery evidence |
| Performance Engineer | Core Web Vitals, API latency, query performance and load | Performance baseline and budgets |
| SEO Engineer | Crawlability, metadata, canonical URLs and structured data | Technical SEO fixes |
| Accessibility Specialist | WCAG 2.2 AA, keyboard, focus, contrast and screen readers | Automated/manual accessibility report |
| Email / Integration Engineer | Resend, notification retries, templates and delivery tracking | Reliable notification workflow |
| Privacy / Data Governance Reviewer | Consent, purpose limitation, retention, access, deletion and vendor handling | Approved data lifecycle and policy |
| Technical Writer / Release Manager | System docs, operator guides, release and rollback notes | Maintained documentation |

## 4. Findings register

Severity uses Critical / High / Medium / Low. “Confirmed” means directly supported by inspected source or configuration; “Needs verification” means the implementation or provider-side state was not proven.

| ID | Severity | Area | Finding | Evidence / impact | Remediation |
|---|---|---|---|---|---|
| TTUSA-001 | **High** | Resume Intelligence / Frontend + Auth | Resume Intelligence still reads `ttusa_recruiter_token` from sessionStorage and sends `Authorization: Bearer`. | Confirmed in `static/resume-intelligence.js`; current `require_recruiter` authenticates only via `ttusa_recruiter_session` cookie and rejects legacy token formats. The page hides its app if the old token is missing. This breaks the recruiter Resume Intelligence workflow. | Use same-origin cookie credentials; remove sessionStorage/bearer code; add authenticated end-to-end tests for JD parse, analysis and DOCX export. |
| TTUSA-002 | **High** | Privacy / Database | No application-level candidate/enquiry deletion or retention workflow was found. | Privacy notice says users may request deletion and data is retained only as reasonably needed, but the inspected API has no delete/erasure endpoint or scheduled retention worker. Resume bytes are stored in the enquiries database and recruitment database. | Approve retention periods and legal holds; implement verified deletion/anonymization workflow across both databases, report tokens, follow-up tokens and backups; log completion without logging PII. |
| TTUSA-003 | **High** | Email / Reliability | Candidate and admin notifications use in-process FastAPI background tasks. | `main.py` schedules `deliver_notification` through `BackgroundTasks`; a process restart or transient provider failure can lose a notification because no durable queue/retry record was found. Submission is stored before sending, so user success and email delivery can diverge. | Add transactional outbox + durable worker, retries with backoff, idempotency, delivery status and dead-letter handling. Keep submission success independent from email provider availability. |
| TTUSA-004 | **Medium** | SEO | No `robots.txt` or `sitemap.xml` file was found in the repository. | Repository file lookup returned not found; crawl/index coverage and preferred URLs are not formally declared. | Add robots.txt, XML sitemap, canonical tags, per-page Open Graph image, structured data where appropriate; verify Search Console after deployment. |
| TTUSA-005 | **Medium** | QA | CI does not establish full browser-level user journeys. | Existing CI performs Python tests, static/security scans and JavaScript syntax checks, but no Playwright/browser workflow was found in the reviewed workflows. | Add Playwright coverage for public registration, published jobs, application, candidate report, recruiter sign-in, old jobs visibility, application detail, resume download, Resume Intelligence and logout. |
| TTUSA-006 | **Medium** | Accessibility | Accessibility conformance is not yet demonstrated. | Some semantic labels, navigation names and live regions exist, but no axe/WCAG automated job or manual keyboard/screen-reader evidence was found. | Add axe checks and keyboard/focus/contrast testing; target WCAG 2.2 AA; preserve accessible error and success states. |
| TTUSA-007 | **Medium** | SRE / Monitoring | Operational observability and recovery are not demonstrated. | Render logs and deployment status are available; no application error tracker, uptime/SLO alert, email failure alert, DB pool saturation alert or documented restore drill was verified. | Add health/readiness checks, uptime and exception alerts, structured correlation IDs, DB/email metrics, backup verification and restore runbook. |
| TTUSA-008 | **Medium** | Candidate Data / Email | Candidate resume attachments are sent to the configured notification mailbox. | `main.py` base64-encodes the uploaded resume into the notification payload. This creates an additional copy in the email provider and recipient mailbox, outside the database lifecycle. | Confirm recipients, access controls, retention and vendor terms; prefer a secure recruiter-only link over email attachments where practical; never expose resumes in public links. |
| TTUSA-009 | **Medium** | Upload Validation | Public profile intake validates file extension, size and leading signatures, but DOCX archive integrity is not checked at intake. | The profile intake route checks DOCX ZIP magic bytes; the separate recruitment upload path has stronger archive checks. The intake route currently stores rather than parses the file, so exploitability is limited but validation is inconsistent. | Reuse one hardened upload validator for every resume intake path; inspect ZIP entries, expanded size, compression ratio, CRC and parser limits before processing. |
| TTUSA-010 | **Medium** | Product / Candidate UX | Duplicate profile/application submission and retry semantics need explicit handling. | No idempotency key or confirmed duplicate-submission contract was found in the public intake flow. Network retries can create duplicate records and repeated notifications. | Add idempotency and duplicate review rules; return a clear, non-destructive duplicate response; never silently overwrite a candidate's prior application. |
| TTUSA-011 | **Medium** | Performance / DB | Production query and load behavior has not been benchmarked. | PostgreSQL pools are configured, and some indexes exist, but no load test, query plan review or Core Web Vitals baseline was found. | Measure p50/p95 API latency and Core Web Vitals; inspect indexes for recruiter job/application filters; run safe synthetic load tests against staging. |
| TTUSA-012 | **Medium** | Product / Resume Intelligence | “Resume Intelligence” is a deterministic keyword/alias matcher, not a generative-AI or semantic matching engine. | Backend response explicitly states that it uses deterministic keyword/alias matching and does not call an external generative-AI service. | Keep claims transparent in UI; show evidence and limitations; do not imply proficiency or automate hiring decisions. |
| TTUSA-013 | **Low** | SEO / Social | Canonical URLs and social preview image metadata were not found on the homepage. | Homepage has title/description and OG text but no canonical or `og:image` in the inspected head. | Add canonical URL, social preview image and per-page metadata; test link previews. |
| TTUSA-014 | **Low** | UI Consistency | Privacy page navigation differs from the main site navigation. | Privacy page nav omits some current top-level destinations, unlike the homepage and career pages. | Use one shared navigation component/template and regression-test all page headers and active states. |
| TTUSA-015 | **Needs verification** | Infrastructure / DB | Provider-side encryption, backups, retention and restore are not verified. | Render environment variable names include both `DATABASE_URL` and `RECRUITMENT_DATABASE_URL`; values and Neon account settings were not inspected. | Verify Neon encryption-at-rest, backup/PITR window, region, TLS, role grants, connection policy and successful restore using a separate staging database. |
| TTUSA-016 | **Needs verification** | Email | Resend delivery and domain authentication are not verified. | Required Resend environment variable names exist, but values, sender-domain verification, DMARC/SPF/DKIM alignment and actual inbox delivery were not tested. | Verify provider domain, SPF/DKIM/DMARC, sender identity, bounce handling and end-to-end test delivery. |
| TTUSA-017 | **Needs verification** | Auth / Browser | Real production recruiter login and all authenticated pages were not browser-tested after session rotation. | Automated API tests validate cookie behavior; no real browser session was run in this review. | Run controlled smoke tests with an authorized recruiter account; verify cookies, redirect behavior, old published jobs and logout. |
| TTUSA-018 | **Needs verification** | Proxy / Rate Limit | Client IP attribution for rate limits must be verified behind Render's proxy. | Rate limits use the request client IP and shared DB counters. Actual forwarded-IP behavior was not validated from live request logs. | Verify trusted proxy configuration and observed IPs; test per-client throttling without allowing spoofed forwarding headers. |

## 5. Existing strengths to preserve

- Password hashing uses PBKDF2-HMAC-SHA256 with 310,000 iterations and constant-time digest comparison.
- Recruiter sessions use random tokens, HMAC-hashed storage, expiry and HttpOnly/Secure/SameSite cookies.
- The current recruiter API uses cookie authentication; legacy bearer authentication has been retired.
- Job/application ownership is enforced in SQL using the authenticated recruiter ID.
- Shared-database rate limiting is used for recruitment and public profile submission.
- Security headers include CSP, HSTS, X-Frame-Options, X-Content-Type-Options, Referrer-Policy and Permissions-Policy.
- Sensitive recruiter/candidate pages and APIs receive no-store cache headers and noindex response headers.
- Candidate report tokens are hashed, scoped, expiring and revocable.
- Sensitive recruiter activity is audited.
- Resume matching is presented as advisory, not a hiring decision.
- CI includes pinned dependency checks, Bandit, CodeQL, Python tests and JavaScript syntax checks.

## 6. Delivery plan — phase gates

### Phase 0 — Baseline and master specification
**Status:** Audit baseline prepared.  
Deliverables: findings register, ownership matrix, severity, acceptance criteria, data preservation rules and release gates.  
Exit gate: owner approves data retention duration and any vendor-side settings that require account access.

### Phase 1 — Critical workflow correctness and candidate-data safeguards
- Fix Resume Intelligence to use HttpOnly cookie authentication.
- Add browser/API regression tests for login → JD parse → resume analysis → reviewed DOCX export → logout.
- Define and implement candidate deletion/retention only after the owner approves the retention schedule.
- Reconcile privacy notice with actual email, storage and deletion behavior.
- Add idempotent submission handling and explicit duplicate response.
**Exit gate:** all relevant tests pass; no candidate data is deleted without approved policy and a tested backup.

### Phase 2 — Reliable notifications and integrations
- Add durable notification outbox/worker, bounded retries, idempotency and delivery state.
- Add email delivery monitoring, bounce handling and verified sender-domain checks.
- Minimize email attachments containing candidate resumes.
**Exit gate:** test delivery, retry and provider-outage scenarios using synthetic candidates.

### Phase 3 — QA, accessibility and UI consistency
- Add Playwright end-to-end tests and axe accessibility checks.
- Verify desktop/tablet/mobile layouts, keyboard navigation, focus, contrast and form errors.
- Normalize navigation, success/error states, and candidate/recruiter flows.
**Exit gate:** agreed WCAG 2.2 AA checks and browser matrix pass.

### Phase 4 — SRE, database and security hardening
- Verify Neon encryption, TLS, backup/PITR and restore.
- Verify proxy IP attribution and rate limits.
- Add uptime/error/DB/email alerts, health checks, structured logs and runbooks.
- Conduct an authorized, non-destructive external security assessment after staging parity is established.
**Exit gate:** restore drill and incident/rollback runbook completed.

### Phase 5 — Performance and SEO
- Add robots.txt, sitemap.xml, canonical tags, social images and structured metadata.
- Benchmark Core Web Vitals, API p95 latency and database query plans.
- Optimize images, static caching and high-traffic queries without caching private candidate data.
**Exit gate:** performance budgets and crawl validation pass.

### Phase 6 — Production release and verification
- Deploy one gated release at a time.
- Verify homepage, navigation, registration, published jobs, application success, email, recruiter sign-in, historical jobs, applicant details, downloads, Resume Intelligence, privacy requests and logout.
- Confirm Render live commit, smoke tests, logs and rollback target.
**Exit gate:** all release checks pass; no unexplained candidate data changes.

## 7. Data protection and release rules

1. Never delete, overwrite, migrate or reassign existing jobs, applications, resumes, enquiries or recruiter accounts without explicit approval and a verified backup.
2. Use synthetic candidate data for staging and automated tests.
3. Do not put passwords, API keys, tokens, resume text or candidate contact details in logs, issue comments or reports.
4. Do not add automatic resume rejection or hiring decisions based on match score.
5. Approved candidate-data retention is 365 days from original submission; cleanup must run in dry-run first, remove dependent resume/token data, retain an audit record, and never delete jobs or recruiter accounts.
6. Every production release must have a tested rollback path and post-deploy smoke test.
7. Any external penetration test must be explicitly scoped and non-destructive unless separately authorized.

## 8. Immediate next implementation

**Start with TTUSA-001:** update `static/resume-intelligence.js` to remove obsolete `sessionStorage`/Bearer-token logic and use same-origin cookies. Add regression coverage for the authenticated analysis and DOCX export routes. This is a source-confirmed mismatch and can be fixed without changing the database or candidate records.

## 9. Acceptance checklist

- [ ] Resume Intelligence works after normal recruiter sign-in without local/session storage tokens.
- [ ] Recruiter cannot access another recruiter's jobs or applications.
- [ ] Existing published jobs and historical applications remain visible.
- [ ] Candidate application succeeds once and duplicate/retry behavior is clear.
- [ ] Candidate receives a success message even if email delivery is delayed; delivery is tracked and retryable.
- [ ] Resume download requires authenticated, ownership-checked access.
- [ ] Privacy requests can be processed through an auditable, approved retention/deletion workflow.
- [ ] Public pages pass keyboard, responsive and accessibility checks.
- [ ] robots.txt, sitemap.xml, canonical URLs and social metadata are validated.
- [ ] Neon backup/restore and monitoring are verified.
- [ ] CI and browser E2E checks pass.
- [ ] Render confirms the exact intended commit is live and smoke tests pass.

## 10. Approved candidate-data retention policy

**Approved period: 365 days from the original submission timestamp.** This applies to candidate profile enquiries, job applications, uploaded resumes, follow-up candidate details and their associated report/follow-up access tokens stored in the website databases.

- The cleanup utility defaults to read-only dry-run mode. Permanent deletion requires the explicit `--execute` flag.
- Eligible application dependencies are deleted in foreign-key-safe order: report tokens, follow-up tokens, candidate details, then application/resume records.
- Candidate profile enquiry rows and attached resume bytes are removed after the same 365-day cutoff.
- Job postings, job versions, recruiter accounts, recruiter sessions and historical audit records are not part of this cleanup.
- Each executed run records counts and the cutoff timestamp without logging candidate PII.
- Email copies already sent to Resend or recipient mailboxes are outside the website database and require a separate provider/mailbox retention policy.
- The scheduled production job must be configured with least-privilege database access and verified in dry-run mode before its first destructive execution.

Implementation evidence: `scripts/retention_cleanup.py`; tests: `tests/test_retention_cleanup.py`.

---
**Document owner:** Tech Talent USA  
**Document status:** Living engineering audit; update findings and evidence after each phase.  
**Important:** This document is an engineering assessment, not legal advice or a certification of security compliance.

## 11. Delivery status — 11 December 2026

| Phase | Status | Evidence / remaining gate |
|---|---|---|
| 0 — Audit baseline | Completed | This report and the phased findings register are in the repository. |
| 1 — Critical workflow correctness | Deployed | Resume Intelligence now uses the recruiter cookie session; regression tests passed. |
| 2 — Notification reliability | Deployed, scheduling pending | Durable candidate-profile outbox and bounded retries are live. The recurring Render worker still needs production database and Resend variables configured. A production job-application acknowledgement previously received Resend HTTP 403; provider reason must be verified. |
| 3 — Browser QA and accessibility | Test framework deployed | Playwright smoke suite and browser CI job are merged. First main-branch browser execution and any resulting UI fixes remain to be completed. |
| 4 — Data governance and operations | Retention utility deployed; automation pending | 365-day cleanup supports dry-run and explicit execution. Production dry-run review and secure recurring schedule are not yet configured; no production candidate records have been deleted. |
| 5 — SEO foundation | Deployed | Public robots/sitemap and homepage canonical metadata are in production. Search Console and real crawler verification remain. |
| 6 — Final release verification | In progress | Confirm production route/browser smoke results, email provider acceptance, database readiness, and rollback/restore evidence before closing the audit. |

**Production data safety:** no existing jobs, applications, recruiter accounts, candidate records or resumes were deleted or rewritten during these phases. The retention script is not scheduled for destructive execution.
