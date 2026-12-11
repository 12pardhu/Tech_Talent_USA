# Tech Talent USA — Store Release Plan

## Separate native releases

### Android
- Product: Tech Talent USA
- Store: Google Play
- Application ID candidate: com.techtalentusa.techtalentusa
- Version baseline: 1.0.0 (versionCode 1)
- Preferred upload: signed Android App Bundle (.aab)
- Release sequence: local QA → Play internal testing → closed testing if required by the account → production review → staged rollout.
- Upload signing must be configured from protected CI secrets or a local secure keystore. Never commit a keystore or passwords.

### macOS
- Product: Tech Talent USA
- Store: Mac App Store
- Bundle ID candidate: com.techtalentusa.techtalentusa
- Version baseline: 1.0.0 (build 1)
- Release sequence: macOS build → Xcode archive → Developer ID / App Store signing → App Store Connect upload → TestFlight → App Review → release.
- A macOS runner can compile the app, but publisher team signing and App Store Connect upload require the owner's Apple Developer account and authorized credentials.

## Initial store description draft

Tech Talent USA connects technology professionals with career opportunities and gives recruiting teams a secure workspace to manage job requirements and candidate submissions.

Candidates can:
- Browse published technology opportunities.
- Submit a candidate profile and resume.
- Apply to published roles.
- Receive application confirmation through the existing platform.

Authorized recruiters can:
- Sign in to their recruiter workspace.
- Review job requirements and candidate submissions.
- Use Resume Intelligence to compare a candidate resume with a job description.
- Review evidence-based matching results. Matching is advisory and does not make hiring decisions.

## Store release blockers / owner actions

The following must be completed before production store submission:
1. Confirm ownership and access to the Google Play Console developer account.
2. Confirm ownership and access to the Apple Developer Program and App Store Connect.
3. Confirm the final Android application ID and macOS bundle ID are available to those accounts.
4. Provide store listing assets: app icon, phone/tablet screenshots, Mac screenshots, support URL, privacy policy URL, and contact details.
5. Complete platform privacy disclosures and data-safety declarations based on actual data collection, retention, analytics and sharing.
6. Configure Android upload signing and Apple signing certificates/profiles using secure account-controlled secrets.
7. Test on physical Android devices and supported macOS versions, including sign-in, logout, candidate profile submission, resume upload, application submission, recruiter jobs/applicants and Resume Intelligence.
8. Complete store review and respond to any reviewer feedback.

## CI status and limits

The native CI workflow builds an Android debug APK and an unsigned macOS app as engineering validation artifacts. These are not store-ready releases. A signed AAB and signed/notarized macOS App Store archive are intentionally gated on the publisher's signing setup.

## Current implementation gaps

The first native client is an API-connected foundation, not full web parity. Candidate job browsing, job application, candidate profile submission, recruiter sign-in, recruiter job/applicant listing and Resume Intelligence analysis are included. Job creation/editing/publishing, full candidate detail/status workflows, report management, DOCX draft export, and device-specific UI/QA remain follow-on work before store release.
