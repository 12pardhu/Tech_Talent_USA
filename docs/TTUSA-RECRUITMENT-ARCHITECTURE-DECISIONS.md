# TTUSA AI Recruitment — Architecture & Security Decisions

**Status:** Implementation baseline for isolated feature branch  
**SRS:** TTUSA-SRS-REC-001 v1.0

## 1. Existing application baseline
The current site is a FastAPI application serving static HTML/CSS/JS. Its existing candidate enquiry flow and database schema are not to be repurposed as the recruitment application store. New routes and modules must be namespaced under `/jobs`, `/apply`, `/candidate-report`, and `/recruiter` (plus corresponding `/api/v1/recruitment` APIs) to avoid collisions with existing pages and `/api/enquiries`.

## 2. Isolation boundaries
- Separate recruitment PostgreSQL database from the existing Tech Talent USA enquiries database and from Talent Finder.
- Separate private object-storage bucket/container for resumes; no public bucket or static-file mount.
- Separate staging secrets and AI provider credentials; never copy production secrets into preview.
- Feature branch and staging service only until the owner approves production release.
- Existing website pages, Career Areas content, candidate registration, email notifications, and styling are regression-protected.

## 3. Proposed application modules
- `recruitment/auth`: recruiter/admin login, secure password hashing, session lifecycle, role checks.
- `recruitment/jobs`: job CRUD, publication lifecycle, immutable JD versions and structured criteria.
- `recruitment/applications`: anonymous candidate submissions, consent capture, duplicate detection.
- `recruitment/documents`: upload validation, private object storage, temporary authorized download.
- `recruitment/parsing`: PDF/DOCX extraction, source references, extraction failure/retry states.
- `recruitment/matching`: evidence-first matching, configurable weights, versioned results.
- `recruitment/reports`: candidate-safe reports, random token generation, hashed token storage, expiry and revocation.
- `recruitment/audit`: append-only sensitive-action events.
- `recruitment/notifications`: application receipt and secure report delivery with retry/idempotency.

## 4. Security invariants
1. Public endpoints may return only published job information and the submitting candidate's own acknowledgement.
2. Recruiter and admin APIs authenticate and authorize server-side on every request.
3. Recruiters may access only assigned jobs and applications; admins have scoped elevated access.
4. Candidate report tokens are generated using a cryptographically secure random generator; only token hashes are stored. Tokens are single-purpose, time-limited, revocable, and scoped to one submission.
5. Candidate report serializers use an explicit allowlist. Internal notes, other candidates, ranking, staff contact details, and recruiter-only evidence never enter candidate responses.
6. Resume files are private objects. Downloads require authorization and short-lived signed access; object keys are non-guessable.
7. Validate extension, MIME, file signature, archive contents, file size, and parser limits. Reject malformed and oversized documents. Do not trust client-provided filenames.
8. Do not log resume text, passwords, session tokens, report tokens, or full contact details.
9. AI output is untrusted input: validate against strict schemas, escape before rendering, and never allow model-generated instructions to invoke tools or modify records.
10. Matching is advisory only. Never automatically reject, shortlist, or decide hiring from a score.

## 5. Matching rules
- Initial configurable weights from SRS: technical skills 40%, relevant experience 25%, project/domain relevance 15%, location 10%, other job-specific criteria 10%.
- Validate weights sum to 100%.
- Required criteria and mandatory flags remain visible separately from aggregate score.
- A skill is matched only when supported by resume evidence; semantic similarity alone is insufficient proof.
- Status values: Matched, Partially matched, Not identified, Unable to verify.
- “Not identified” means not found in the submitted resume, not that the candidate lacks the skill.
- Record JD version, resume version, parser version, engine/model version, scoring config, evidence and timestamps for reproducibility.
- Never infer protected characteristics, immigration status, or work authorization from resume content.

## 6. Processing and reliability
- Commit the application record before queueing document analysis.
- Use an idempotency key for each processing attempt and notification.
- Store state transitions: received, queued, parsing, matching, completed, failed, retrying.
- Retry transient failures with bounded backoff; preserve application and resume on analysis failure.
- Keep original resume bytes immutable and record checksum.
- Mark match results stale when JD or resume version changes; do not overwrite historical results.

## 7. Infrastructure gates
Before integration tests with persistent data, approve a dedicated staging database and private object storage. Do not provision paid resources without explicit owner approval. Confirm retention, backups, region, access policy, storage lifecycle and AI provider data-processing terms before accepting real candidate data. Use fictional test data in staging.

## 8. Release gates
- Gate A: implementation and automated tests pass on feature branch.
- Gate B: isolated staging deployment and smoke tests pass.
- Gate C: QA signs off functional, security, privacy, accessibility, load and regression suites.
- Gate D: owner approves merge/deploy; production migration and rollback plan are rehearsed.
