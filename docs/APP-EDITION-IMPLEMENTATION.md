# Tech Talent USA App Edition

## Current implementation: installable web app (PWA)

The app edition reuses the existing Tech Talent USA FastAPI application, production database, candidate workflows, and recruiter authentication. It does not create a second user database or copy candidate records.

### Supported installation paths

- **Android:** Open the production site in a supported Chromium browser (for example Chrome), then use the browser's Install app prompt/menu.
- **macOS Chrome / Edge:** Open the site and use the browser's Install app control.
- **macOS Safari:** Use File → Add to Dock on supported macOS versions.
- **iPhone / iPad:** Use Share → Add to Home Screen.

The PWA uses a root-scoped service worker and an install manifest. Static UI assets may be cached for faster loading. API responses, recruiter workspace routes, and candidate report routes are deliberately excluded from service-worker caching. The app requires an internet connection for live jobs, candidate submissions, authentication, resumes, and recruiter data.

## Feature coverage

The installed app opens the same responsive site:
- Public candidate registration and profile submission.
- Public job discovery and application pages.
- Recruiter sign-in and workspace.
- Job requirements and applicant management.
- Resume Intelligence.

No new authentication system or separate database is introduced in this milestone.

## Native package roadmap

A signed Android APK/AAB and a signed macOS .app/.dmg are separate packaging deliverables. They require platform build environments, signing credentials, and device-level testing:
- Android: Android SDK/Gradle signing configuration; Play distribution additionally requires a Google Play developer account.
- macOS: Apple build environment and Developer ID signing/notarization for distributable builds.

The PWA milestone should be validated on real Android and macOS devices before native wrappers or store submissions are finalized. Do not commit signing keys, provisioning profiles, Apple certificates, or store credentials to this repository.
