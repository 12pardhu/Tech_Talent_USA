# Tech Talent USA — Native App

Flutter project targeting Android and macOS as separately built and released native applications.

## Backend
The app uses the existing production FastAPI service at https://techtalentusa.com. Override for test environments with:

```bash
flutter run --dart-define=TTUSA_API_BASE=https://your-staging-host
```

## Local development
Install Flutter stable, Android Studio/Android SDK for Android, and Xcode on macOS for macOS builds.

```bash
cd mobile
flutter pub get
flutter analyze
flutter test
flutter run
```

## Platform project generation
Generate native platform scaffolding using the Flutter stable SDK:

```bash
flutter create --platforms=android,macos --org com.techtalentusa .
```

Review generated Android and macOS project settings before store distribution. The package identifiers should be confirmed against the publisher's Play Console and Apple Developer accounts before first release.

## Build targets
Android Play release: `flutter build appbundle --release` (requires protected upload signing configuration).
macOS App Store: `flutter build macos --release`, then archive/sign/upload using Xcode on macOS with the publisher's Apple Developer team.

## Security
- Recruiter session token is stored using platform secure storage.
- Never commit keystores, signing passwords, Apple certificates, provisioning profiles, or App Store Connect API keys.
- The application does not cache candidate resumes or API responses locally.
- Resume matching results are advisory; recruiters remain responsible for review and decisions.

## Scope notes
This is the first native client foundation. Public candidate profile registration, full job CRUD, candidate status changes, report access and draft export will be added only after their API contracts and native UX are validated. The app does not claim feature parity with every web workflow yet.
