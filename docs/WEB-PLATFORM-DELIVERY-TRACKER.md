# Web Platform Delivery Tracker

Updated: 11 December 2026

This tracker distinguishes code present on the delivery branch from features that have passed CI or production verification. It is not a declaration that the platform is complete.

## Current delivery batch

- [x] Public navigation aligned across Home, About, Career Areas, See How We Work, Present Future, Submit Profile.
- [x] Decorative navigation arrow hidden from accessible link names.
- [x] Privacy page navigation brought into alignment.
- [x] Recruiter-only Candidate Profiles tab added, separate from job applications.
- [x] Candidate profile list/detail endpoints read from the existing website enquiries database.
- [x] Candidate resume download endpoint uses authenticated recruiter access and private/no-store response headers.
- [x] Candidate profile list, detail and resume access create recruiter audit events.
- [x] Candidate profile metadata responses do not include stored resume bytes.
- [x] Role-specific candidate form flow now creates the job application first, then stores the wider profile.
- [x] Role-linked profile submissions validate that the selected job remains published.
- [x] Generic profile notifications are suppressed for role-linked submissions to avoid duplicating the application notification.
- [x] Repeat submissions with the same job, email and resume within 24 hours receive a safe duplicate response; prior applications are preserved.
- [x] Uvicorn raw access logging is disabled; route-template-only request logs omit query strings and dynamic path values.
- [x] Synthetic API and navigation regression tests added.
- [ ] CI green on the final branch head.
- [ ] Browser test of recruiter sign-in, Candidate Profiles tab, profile detail and resume download.
- [ ] Staging deployment and regression test.
- [ ] Production deployment and post-deploy verification.

## Staffing request delivery batch

- [x] Public employer request form with company/contact details, role, skills, location, position count, work arrangement and employment type.
- [x] Optional PDF/DOCX job description upload with extension, size and file-signature checks.
- [x] Durable internal staffing-request alert and client acknowledgement notification events.
- [x] Recruiter-only Staffing Requests inbox with detail view and protected JD download.
- [x] Recruiter status tracking (new, reviewing, in progress, filled, closed) and private internal notes.
- [x] Audit events for recruiter access, JD downloads and status changes.
- [x] Privacy notice updated to cover employer and job-description data.
- [ ] CI green on the final staffing-request branch head.
- [ ] Staging deployment and synthetic request workflow verification.
- [ ] Production deployment and post-deploy verification.

## Existing product capabilities to regression-test

- Public candidate profile submission with optional PDF/DOCX resume.
- Published job listing and role-specific application.
- Private candidate resume match report with expiry/revocation.
- Recruiter sign-in, session logout and role-based access.
- Job creation, JD parsing, editing/version history, duplication, publish/pause/archive lifecycle.
- Applicant search/filtering, application detail, status updates, resume download and CSV/XLSX export.
- Candidate follow-up form and updated-resume intake.
- Resume Intelligence: JD parsing, evidence-based matching, editable review draft and DOCX export.
- Durable profile/application notification outboxes and bounded retries.
- Read-only startup ownership/retention audit.

## Release gates still requiring evidence

1. Run the complete Python, PostgreSQL integration, browser and security suites on the final branch head.
2. Verify the public form and role application using synthetic candidate data in staging.
3. Verify the recruiter workspace with an authorized recruiter account, including historical jobs and existing applications.
4. Verify email delivery, retries and provider failure behavior using an approved controlled test recipient. Do not use real candidate addresses for tests.
5. Verify database backups and a restore procedure without modifying production records.
6. Complete keyboard, screen-reader, contrast, responsive and cross-browser checks.
7. Review logs for PII leakage and confirm candidate resumes are not exposed in URLs or public responses.
8. Deploy only after the staging and data-preservation checks pass; verify the exact production commit and health afterward.

## Data-preservation constraints

- Keep Tech Talent USA's current production database and ownership model.
- Do not delete or recreate published jobs, recruiter accounts, applications, candidate records or historical recruiter activity.
- Retention cleanup remains dry-run only until separately authorized.
- Do not run destructive migrations or cleanup as part of routine deployment.
- Resume match scores remain advisory and must not drive automatic rejection or hiring decisions.
