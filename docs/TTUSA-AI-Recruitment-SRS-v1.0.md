# Software Requirements Specification (SRS)
## Tech Talent USA — AI Job Description & Resume Matching Platform
**Document ID:** TTUSA-SRS-REC-001  
**Version:** 1.0  
**Status:** Approved product direction; implementation baseline  
**Product:** Tech Talent USA  
**Scope:** V1 public job discovery, candidate application without account, private candidate report, authenticated recruiter portal

---

## 1. Purpose

This SRS defines the functional, non-functional, data, security, integration, and acceptance requirements for the AI-assisted Job Description (JD) and Resume Matching feature within Tech Talent USA.

The feature enables recruiters to publish job requirements and review candidate submissions. Candidates can browse public jobs, apply without creating an account, and privately view an indicative resume-to-JD assessment. Recruiters retain responsibility for all hiring decisions.

## 2. Product goals

1. Allow recruiters to create, publish, pause, update, and close job requirements.
2. Allow anyone to browse published jobs without signing in.
3. Allow candidates to submit an application and PDF/DOCX resume without creating an account.
4. Automatically extract resume information and compare it with the selected JD.
5. Provide both candidate-facing and recruiter-facing reports with role-appropriate detail.
6. Protect candidate personal information, resumes, recruiter notes, and other candidates' results.
7. Preserve the existing public Tech Talent USA website and its current forms and routes.

## 3. Scope

### 3.1 In scope for V1

- Public job listing and job detail pages.
- Public application form with candidate consent.
- PDF and DOCX upload with configurable file-size limit.
- Resume text extraction and structured skill identification.
- JD skill and requirement configuration.
- Explainable match score and category breakdown.
- Matched, partially matched, not identified, and unverifiable skill statuses.
- Candidate private report link with secure token and expiry.
- Recruiter authentication and role-based access.
- Recruiter dashboard, job management, application review, candidate report, and shortlist/status actions.
- Audit trail for sensitive recruiter actions.
- Candidate data retention/deletion process.
- Basic operational monitoring and retry/error states.

### 3.2 Out of scope for V1

- Public candidate profiles or resume search.
- Candidate-to-candidate comparisons visible to candidates.
- Automated rejection, ranking-based exclusion, or hiring decisions.
- Candidate account/password portal.
- Automated resume rewriting or resume editing.
- Interview scheduling, payroll, vendor management, or CRM.
- OCR for image-only/scanned resumes unless explicitly added after testing.
- Vector database or large-scale semantic candidate search.
- Automated inference of protected characteristics, immigration status, or work authorization from resume text.

## 4. Stakeholders and user classes

### 4.1 Public visitor
Can view published jobs and public company information. No account required.

### 4.2 Candidate
Can submit an application without account creation, provide consent, receive a private report link, and view only their own report and submission status.

### 4.3 Recruiter
Must authenticate. Can manage jobs within assigned scope, review applications for those jobs, view resumes and matching evidence, and update application status.

### 4.4 Administrator
Must authenticate with elevated privileges. Can manage recruiter access, all jobs and applications, configuration, retention actions, and audit records.

## 5. Product principles

- Public access should be frictionless for job discovery and candidate applications.
- Recruiter and administrative functions must never be public.
- Candidate reports are private and must not expose other candidates or internal recruiter notes.
- AI analysis is advisory, explainable, and subject to human review.
- A missing skill means the system did not find sufficient resume evidence; it does not prove the candidate lacks that skill.
- The system must not make or imply guaranteed interview, employment, or placement outcomes.
- Existing website content and behavior must remain unchanged unless separately approved.

## 6. Functional requirements

### FR-001 — Public job discovery
The system shall display only jobs with Published status. Visitors shall be able to search/filter by title, skill, location, work arrangement, and employment type without signing in.

### FR-002 — Job details
The system shall display the approved public job description, required experience, location, employment type, work arrangement, required skills, preferred skills, and application instructions.

### FR-003 — Recruiter authentication
The system shall require authentication for recruiter and administrator routes. Passwords shall be stored only as secure password hashes. Sessions shall use secure, HTTP-only, same-site cookies or an equivalently secure mechanism.

### FR-004 — Role and job authorization
Recruiters shall access only jobs and applications assigned to them. Administrators shall have organization-wide access. Authorization shall be enforced server-side on every protected endpoint.

### FR-005 — Job creation and lifecycle
Authorized recruiters shall create, edit, duplicate, publish, pause, close, and archive jobs. A job shall not be published until required fields and at least one required qualification are supplied. Changes to a JD shall create a new version.

### FR-006 — Public candidate application
A candidate shall be able to apply to a specific published job without creating an account. Required fields shall include candidate name, email, and resume. Additional contact and experience fields shall be configurable. Consent to process application data shall be mandatory.

### FR-007 — Upload validation
The system shall accept PDF and DOCX only, enforce a configured maximum file size (initial target: 5 MB), validate file signatures and content, normalize filenames, and reject malformed or unsupported files. Uploaded documents shall be stored privately and scanned before parsing where scanning is available.

### FR-008 — Duplicate application handling
The system shall detect likely duplicate applications using normalized email, job ID, and a resume fingerprint. It shall not silently overwrite an earlier application. The candidate shall receive a clear response and recruiters shall be able to review duplicate submissions.

### FR-009 — Resume extraction
The system shall extract text from supported PDF and DOCX files and retain page/paragraph or other source-location references where feasible. Extraction failures shall be visible and retryable. Original files shall remain unchanged.

### FR-010 — Structured resume analysis
The system shall extract candidate-stated skills, employment history, project descriptions, education/certifications, and experience evidence into structured data. The system shall distinguish explicitly stated facts from inferred or uncertain information.

### FR-011 — JD requirement analysis
The system shall store required skills, preferred skills, minimum experience, location/work arrangement, and other job-specific criteria as structured fields. Recruiters shall be able to review and correct extracted JD details before publishing.

### FR-012 — Matching analysis
The system shall compare a resume with a specific version of a JD and produce:
- Overall indicative match percentage.
- Category-level score breakdown.
- Matched skills.
- Partial/related skills.
- Skills not identified in the resume.
- Criteria that cannot be verified.
- Supporting resume evidence and source references.
- Mandatory requirement flags.

### FR-013 — Scoring configuration
The default scoring model shall be configurable and initially use:
- Technical skills: 40%.
- Relevant experience: 25%.
- Project/domain relevance: 15%.
- Location compatibility: 10%.
- Other job-specific criteria: 10%.

Weights shall total 100%. A recruiter/admin may configure job-specific weights. Missing mandatory criteria shall be separately flagged and shall not be concealed by a high aggregate score. The score shall not be represented as probability of hiring or job success.

### FR-014 — Candidate report
After analysis, the candidate shall receive a private, expiring, revocable link to view only their own:
- Indicative match percentage and plain-language explanation.
- Matched and partially matched skills.
- Skills not identified in the resume.
- Resume improvement suggestions framed as suggestions to add only when truthful.
- Submission status and timestamp.
- Disclaimer explaining AI limitations.

The candidate report shall not display other applicants, recruiter notes, internal ranking, contact details of staff, or confidential evaluation.

### FR-015 — Recruiter application review
Authorized recruiters shall view applications for their jobs, download resumes through permission-checked temporary links, inspect the complete match breakdown and evidence, and correct extraction errors where permitted.

### FR-016 — Application workflow
Recruiters shall be able to set application statuses such as New, In Review, Shortlisted, Interview, On Hold, Not Selected, and Withdrawn. Status changes shall be recorded with actor and timestamp. Candidate-facing status labels shall be mapped to safe, approved wording.

### FR-017 — Human review
The system shall not automatically reject, shortlist, or make a final hiring decision solely from the score. Recruiter actions require human review. Any automated prioritization must be clearly labeled and monitored for adverse impact before being enabled.

### FR-018 — Notifications
The system shall send application receipt and secure report-link notifications to candidates, and configurable new-application notifications to authorized recruiters. Email delivery failures shall be logged and retryable without duplicating applications.

### FR-019 — JD versioning and re-analysis
Each match result shall reference immutable JD and resume versions and a matching-engine version. When a JD or resume changes, prior results shall remain auditable and be marked stale until re-analysis is completed.

### FR-020 — Audit
The system shall log authentication events, access to/download of resumes, job publication/changes, application status changes, report-link creation/revocation, and administrative data actions. Logs shall avoid storing raw resume contents or secrets.

### FR-021 — Candidate privacy controls
The system shall provide a documented retention schedule, candidate request channel for access/correction/deletion, and a controlled deletion/anonymization workflow subject to applicable legal retention obligations. Candidate consent wording and privacy notice shall identify processing purpose and any external AI/document-processing providers.

## 7. Candidate-facing report rules

| Data | Candidate | Assigned recruiter | Admin |
|---|---:|---:|---:|
| Own match percentage | Yes | Yes | Yes |
| Own matched/missing skills | Yes | Yes | Yes |
| Own resume evidence | Yes | Yes | Yes |
| Own suggestions | Yes | Yes | Yes |
| Other candidates' data | No | Assigned jobs only | Yes |
| Internal notes | No | Assigned jobs only | Yes |
| Resume download | Own secure report policy | Authorized | Authorized |
| Recruiter ranking/shortlist notes | No | Authorized | Yes |

## 8. Non-functional requirements

### NFR-001 — Security
Use TLS in transit, encryption at rest for database and object storage, secure password hashing, CSRF protection where cookie sessions are used, rate limiting, input validation, secure headers, secret management, and least-privilege service credentials.

### NFR-002 — Privacy
Resume objects must be private by default. No public static path or predictable URL may expose resumes. Access links must be random, scoped, revocable, time-limited, and checked server-side.

### NFR-003 — Reliability
Application submission must be committed before asynchronous analysis begins. Processing must be idempotent and retryable. A failed AI analysis must not lose the application or uploaded resume.

### NFR-004 — Performance
Public job listing target: p95 response under 2 seconds under agreed test load. Application acknowledgement target: p95 under 3 seconds excluding file transfer. Resume analysis shall run asynchronously and show a processing state.

### NFR-005 — Accessibility
Candidate and recruiter interfaces shall target WCAG 2.2 AA, including keyboard navigation, semantic labels, focus visibility, and readable contrast.

### NFR-006 — Compatibility
Support current major desktop and mobile browsers and responsive layouts.

### NFR-007 — Maintainability
Use database migrations, structured logs, automated tests, documented environment variables, and separate development/staging/production configuration.

### NFR-008 — Observability
Monitor application errors, processing queue depth, analysis latency/failure rates, email delivery outcomes, storage errors, and authentication anomalies without logging sensitive resume text.

## 9. Data model (logical)

- users: recruiter/admin identity, password hash, status, MFA metadata.
- recruiter_profiles: user association and profile.
- jobs: owner/assignee, status, public fields, timestamps.
- job_versions: immutable JD snapshot and scoring configuration.
- job_skills: skill name, normalized key, required/preferred flag, importance.
- candidate_submissions: candidate contact data, job, consent, status, timestamps.
- resumes: private object key, original filename, MIME, size, checksum, version.
- resume_analyses: structured extracted facts, parser version, processing status.
- match_results: JD version, resume version, engine version, overall/category scores, flags.
- match_evidence: skill/criterion, status, source excerpt/reference, confidence.
- application_status_history: old/new status, actor, timestamp, reason.
- report_tokens: hashed token, submission scope, expiry, revocation.
- audit_logs: actor, action, target, timestamp, metadata.
- processing_jobs: idempotency key, retry count, state, error category.

All relationships shall enforce referential integrity and tenant/job authorization.

## 10. Matching methodology

V1 shall use a hybrid, evidence-first approach:
1. Normalize skill names and known aliases.
2. Compare required and preferred skills using exact and curated synonym matching.
3. Use semantic comparison only to identify potentially related experience; semantic similarity alone must not mark a skill as proven.
4. Evaluate experience from dated employment/project evidence and clearly label uncertain estimates.
5. Evaluate location and other criteria only from candidate-provided information.
6. Produce per-criterion evidence and confidence.
7. Calculate weighted scores from configured categories.
8. Show mandatory criteria separately.
9. Record scoring/model versions and input versions for reproducibility.

The UI shall distinguish: Matched, Partially matched, Not identified, and Unable to verify. The system shall never infer protected characteristics or immigration/work authorization status from a resume.

## 11. Integrations

- Email provider for application acknowledgement and private report links.
- AI provider for structured extraction/matching, subject to approved privacy and data-processing configuration.
- Private object storage for resume documents.
- Optional malware scanning service.
- PostgreSQL for transactional application data.
- Background worker/queue for parsing, analysis, and notifications.

Provider selection and credentials are deployment configuration and shall not be committed to source control.

## 12. Operational and deployment requirements

- Implement on an isolated feature branch and separate preview service/environment.
- Use a separate staging database and storage bucket.
- Do not use production candidate records for development/testing.
- Preserve current public routes, content, candidate registration, email notifications, and Career Areas page.
- Run migrations and backups before any production cutover.
- Production deployment requires explicit owner approval after acceptance testing.
- Rollback must restore the previous application version without destructive data migration.

## 13. Acceptance criteria

V1 shall not be declared production-ready until all of the following pass:

1. Anonymous visitor can browse published jobs and cannot access drafts/closed jobs.
2. Candidate can submit a valid PDF and DOCX application without account creation.
3. Consent is required and recorded.
4. Invalid file type, malformed document, and oversized upload are rejected safely.
5. Candidate receives an application acknowledgement.
6. Resume parsing and matching run asynchronously with visible processing/failure states.
7. Match report shows percentage, category breakdown, matched/partial/not-identified skills, evidence, and disclaimer.
8. Candidate secure link can access only the candidate's own report; expired/revoked links fail.
9. Recruiter login is required for all recruiter routes and APIs.
10. Recruiter A cannot access Recruiter B's unassigned jobs or applications.
11. Recruiter can create, edit, publish, pause, close, and version a JD.
12. Recruiter can inspect resume evidence and update application status.
13. Other candidates and internal notes are never visible to a candidate.
14. AI failure does not lose application data; retries are idempotent.
15. JD edits preserve historical match results and mark them stale.
16. Audit events are recorded for sensitive actions.
17. Existing public site pages and forms pass regression tests.
18. Accessibility, security, load, backup, and recovery checks are completed.

## 14. Release plan

### Release 0 — Foundation
SRS, architecture decision records, isolated branch/preview, schema and migrations, secure storage decision, test fixtures.

### Release 1 — Core workflow
Recruiter authentication, job management, public job listings, anonymous candidate application, consent, secure file storage.

### Release 2 — AI processing
PDF/DOCX extraction, structured skill extraction, explainable matching, score versioning, candidate and recruiter reports.

### Release 3 — Operations
Notifications, candidate status, shortlist workflow, audit, retention/deletion, monitoring, security and regression testing.

### Release 4 — Controlled launch
Fictional test dataset, recruiter UAT, accessibility/security review, owner approval, production rollout and rollback validation.

## 15. Open decisions / implementation gates

The following must be confirmed before production launch:
- Final candidate consent and privacy notice language, including AI provider disclosure.
- Approved AI provider and data-processing terms.
- Private object storage provider and retention policy.
- Recruiter identity provisioning and password reset/MFA policy.
- Exact report-link expiry duration and candidate verification flow.
- Final scoring thresholds and category weights, validated with representative test resumes.
- Applicable legal review for employment-related AI use and relevant jurisdictions.
- Production budget and Render/database/storage/AI usage limits.

**End of SRS — TTUSA-SRS-REC-001 v1.0**
