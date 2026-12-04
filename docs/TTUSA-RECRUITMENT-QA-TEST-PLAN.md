# TTUSA Recruitment Feature — QA Test Plan

**Feature:** AI JD & Resume Matching  
**Branch:** `feature/ai-jd-resume-matching-v1`  
**Baseline:** SRS TTUSA-SRS-REC-001 v1.0  
**Status:** Test cases prepared; execution requires implemented feature and isolated staging environment.

## Test execution record
QA must record Build/Commit, Environment, Tester, Date, Test ID, Actual Result, Evidence, Status (PASS/FAIL/BLOCKED), Defect ID, Severity, Fix Version and Retest Result. Do not mark unexecuted tests as passed.

## A. Public job discovery
- PUB-001: Anonymous visitor can list Published jobs.
- PUB-002: Draft, Paused, Closed and Archived jobs are not exposed publicly.
- PUB-003: Search/filter by title, skill, location, work arrangement and employment type.
- PUB-004: Job detail contains only approved public fields.
- PUB-005: Public job pages are responsive and keyboard accessible.

## B. Candidate application and consent
- APP-001: Candidate submits valid application without account creation.
- APP-002: Missing consent is rejected server-side.
- APP-003: Valid PDF upload within configured limit is accepted.
- APP-004: Valid DOCX upload within configured limit is accepted.
- APP-005: Unsupported extension, spoofed MIME, invalid signature, malformed archive and oversized upload are rejected.
- APP-006: Filename traversal and unusual Unicode filenames are normalized safely.
- APP-007: Missing required fields and invalid email are rejected with accessible errors.
- APP-008: Duplicate candidate/job submission is detected without silently overwriting the earlier application.
- APP-009: Submission is persisted before asynchronous analysis begins.
- APP-010: Candidate receives acknowledgement without exposing internal identifiers or other candidate data.

## C. Resume parsing and matching
- MAT-001: PDF text extraction returns expected text and source references.
- MAT-002: DOCX text extraction returns expected text and source references.
- MAT-003: Image-only/scanned resume produces explicit unsupported/unverifiable state, not fabricated text.
- MAT-004: Parser failure preserves application and original document and can be retried.
- MAT-005: Exact skill evidence is marked Matched with supporting source.
- MAT-006: Related but incomplete evidence is marked Partially matched.
- MAT-007: A JD skill absent from the resume is Not identified, not asserted absent from candidate capability.
- MAT-008: Insufficient evidence is Unable to verify.
- MAT-009: Weights total 100%; invalid configurations are rejected.
- MAT-010: Mandatory requirements remain separately visible even with a high overall score.
- MAT-011: Repeated processing is idempotent and does not duplicate results.
- MAT-012: Result records JD, resume, parser, engine and scoring-config versions.
- MAT-013: Prompt injection text embedded in a resume is treated as document content, not instructions.
- MAT-014: Protected characteristics and immigration/work authorization are not inferred.

## D. Candidate private report
- RPT-001: Candidate can open only their own report using a valid token.
- RPT-002: Random/unknown token is rejected.
- RPT-003: Expired token is rejected.
- RPT-004: Revoked token is rejected immediately.
- RPT-005: Candidate response excludes other applicants, internal notes, recruiter rankings, shortlist notes and staff-only fields.
- RPT-006: Token is stored hashed, not plaintext.
- RPT-007: Candidate sees score explanation, categories, evidence, skill statuses, truthful suggestions, submission status and AI limitation notice.
- RPT-008: Report page does not expose resume object key or permanent download URL.

## E. Recruiter authentication and authorization
- SEC-001: All recruiter/admin pages and APIs reject anonymous requests.
- SEC-002: Passwords are stored using a modern password hash; plaintext is never persisted.
- SEC-003: Session cookies use Secure, HttpOnly and appropriate SameSite settings in HTTPS deployment.
- SEC-004: Recruiter A cannot access Recruiter B's unassigned job or application by changing IDs.
- SEC-005: Recruiter cannot elevate own role or modify another recruiter's permissions.
- SEC-006: Admin-only actions reject recruiter role.
- SEC-007: Login rate limiting and session expiry/revocation work.
- SEC-008: CSRF protection is verified for cookie-authenticated state-changing requests.

## F. Resume storage and data protection
- DAT-001: Resume objects are private and cannot be fetched anonymously.
- DAT-002: Authorized download uses short-lived scoped access.
- DAT-003: Storage object keys are non-guessable and not derived from candidate name.
- DAT-004: No resume content or tokens appear in application logs.
- DAT-005: Retention/deletion workflow removes or anonymizes database and object data as approved.
- DAT-006: Backups and restore procedure are verified in staging.

## G. Recruiter workflow, audit and notifications
- REC-001: Authorized recruiter creates, edits, duplicates, publishes, pauses, closes and archives jobs.
- REC-002: JD edit creates a new immutable version.
- REC-003: Recruiter can inspect match evidence and correct permitted extraction errors.
- REC-004: Status transitions are validated and timestamped with actor.
- REC-005: Sensitive actions create audit events without logging secrets or resume contents.
- REC-006: Candidate receipt/report email failures are retryable without duplicate applications or repeated tokens.
- REC-007: Candidate-facing status mapping does not expose internal notes.

## H. Existing website regression
- REG-001: Homepage renders with existing content and design.
- REG-002: About, Career Areas (/services), How We Work, Contact and Privacy routes still work.
- REG-003: Existing candidate registration submission still works.
- REG-004: Existing consent, honeypot, upload validation and notification behavior remain intact.
- REG-005: Existing styles, assets, mobile navigation and responsive layout remain intact.
- REG-006: Existing email notification behavior is not broken by recruitment feature changes.

## I. Non-functional and release checks
- NFR-001: Public job listing p95 under 2 seconds under agreed test load.
- NFR-002: Application acknowledgement p95 under 3 seconds excluding file transfer.
- NFR-003: WCAG 2.2 AA checks: keyboard, focus, labels, contrast and screen reader semantics.
- NFR-004: Dependency/security scan and common web vulnerability checks completed.
- NFR-005: Load, queue retry, database outage, storage outage and AI provider timeout scenarios tested.
- NFR-006: Logs, metrics and alerts avoid sensitive candidate data.
- REL-001: Staging smoke test and rollback procedure pass.
- REL-002: No production release until every critical/high defect is closed or formally accepted and owner approves.

## Defect severity
- Critical: unauthorized exposure of resumes/candidate data, cross-candidate report access, recruiter auth bypass, destructive data loss.
- High: core application, matching, job publishing or recruiter workflow unusable; material privacy/security failure.
- Medium: incorrect score/evidence, failed notification, workflow issue with workaround.
- Low: cosmetic, copy, minor accessibility issue without blocking task completion.

## Release decision
QA sign-off requires all mandatory test cases executed, no open Critical/High defects, regression suite green, security/privacy review complete, and owner approval. A passing subset is not production approval.
