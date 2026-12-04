# Tech Talent USA — JD + Resume Matching QA Handoff

## Staging environment

- Base URL: https://ttusa-jd-resume-staging.onrender.com
- Recruiter workspace: /recruiter
- Public opportunities: /careers
- Candidate report: /candidate-report?token=<private-token>
- API base: /api/v1/recruitment
- Render plan: Free
- Data store: dedicated SQLite file under /tmp (ephemeral; test data can disappear after restart/redeploy).

**Use synthetic test candidate data only. Do not upload real candidate resumes, contact details, immigration/work authorization information, or other personal data.** Candidate submissions are public and do not require candidate accounts, sign-in, or a QA key. The staging service uses temporary storage, so use synthetic test data only.

## First-time recruiter setup

1. Open /recruiter.
2. Expand **Create first admin account**.
3. Enter a QA mailbox, a unique strong password (12+ characters), and the private `RECRUITMENT_SETUP_KEY` supplied to the test lead.
4. Sign in with the account just created.
5. Do not paste setup keys or passwords into tickets, screenshots, or public issue comments.

## Test workflow

1. Create a draft job with a clear title, location, description, and required skills.
2. Publish the job.
3. Open /careers and confirm the published role appears with its skill tags and description.
4. Apply using a synthetic DOCX resume. Enter the staging test key when prompted.
5. Confirm the application is accepted and a private candidate report link is displayed.
6. Open the report and verify that it shows only that candidate's name, advisory required-skill coverage, matched/not-identified skills, and evidence.
7. Sign into /recruiter, open Applicants, inspect the evidence, download the resume, and change the application status.
8. Use Re-analyze and confirm the score/evidence is reproducible.

## Negative and security tests

- Unauthenticated recruiter application/job endpoints return 401.
- Wrong setup key returns 403; second initial-admin setup returns 409.
- Missing/incorrect staging test key blocks candidate submission with 403.
- Missing consent returns 422.
- Unsupported file type, bad PDF/DOCX signature, invalid DOCX package, and files over 5 MB are rejected.
- Expired or invalid candidate report tokens return 404.
- A recruiter cannot view or download an application belonging to a job owned by another recruiter.
- Sign-in attempts are throttled after repeated failures.
- A skill not found in the resume is described as **Not identified**, never as proof the candidate lacks the skill.

## Matching scope and interpretation

Candidates submit profiles through the existing public **Submit Profile** form. They can optionally select a published job under **JD + Resume Match** to receive a private report link. No candidate login or account is required. The current implementation uses PDF/DOCX text extraction and an explainable keyword + common technology alias matcher. Its percentage is **required-skill coverage only**. It is not a semantic LLM/embedding model, does not verify skill proficiency or years of experience, and does not score project depth or work authorization. Treat every result as advisory and perform human review. No automated rejection or hiring decisions are permitted.

## Release gate

- [ ] CI compilation and pytest pass for the exact release commit.
- [ ] Public job listing, application, candidate report, recruiter dashboard, and resume download pass end-to-end.
- [ ] Negative/security tests pass.
- [ ] Career Areas, About, homepage, candidate registration, contact form, and existing website routes are regression-checked.
- [ ] Dedicated durable database and private object storage are configured before real candidate data is accepted.
- [ ] Product owner approves production release.

The staging service is isolated from the production `main` branch and from Talent Finder storage. Do not merge this pull request or change the production service until the release gate is complete and the owner explicitly approves.
