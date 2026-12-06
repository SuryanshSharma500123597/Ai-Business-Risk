# AI Business Risk: Android app

Flutter app for Android. It is a second client of the project's FastAPI backend; it calculates no
risk itself and holds no sample data. The website in `frontend/` is a separate product.

## Architecture

```text
screen -> Repository -> ApiClient -> FastAPI /api/v1
```

| Path | Contents |
|---|---|
| `lib/core/` | API client and error mapping, session and token storage, theme, formatting |
| `lib/data/` | typed models of the responses, one repository for all calls |
| `lib/shared/` | loader with loading/error/retry states, widgets, charts (drawn in code) |
| `lib/features/` | auth, dashboard, companies, financials, analysis, simulation, history, settings |
| `test/` | offline tests with a fake server; a live contract test |

- State: a `ChangeNotifier` session and plain widget state. Navigation: Flutter's `Navigator`.
  The mobile skill suggests Riverpod, go_router and fl_chart; they were not needed, so the app
  adds only `http`, `flutter_secure_storage`, `intl` and Flutter's `material_ui`.
- The sign-in token is kept in `flutter_secure_storage`; the password is never stored. Android
  backup is off. There is no refresh token: when the token expires you sign in again.

## Screens

Splash, sign in and register, dashboard, companies, company detail, add and edit company,
monthly financial data with review, run assessment and progress, results, Isolation Forest
anomaly detection, experimental bankruptcy models, explanation and findings, report, Digital Twin
with what-if, scenarios, stress testing, history, settings and profile.

## Design

Dark navy is the primary theme, with a light theme and a system option. Tokens follow
`.claude/skills/ai-business-risk-mobile-designer/templates/design-system.md` and are in
`lib/core/theme.dart`. Risk colours mark severity only, always beside the word. The score scale is
broken at the backend's band limits (25, 50, 75). The seven-sided amber mark is shared with the
website. No Figma file was made (the owner chose to leave it out).

## Tools

Installed in `E:\dev` (outside the repository): Flutter 3.50.2, Android SDK 36, build tools 36.0.0,
NDK 28.2, an emulator with an Android 35 image. Java 23 was already on the PC.
In each new PowerShell window, load them first:

```powershell
. E:\dev\env.ps1
```

## Server address

Change it on the sign-in screen or in Settings. Changing it signs you out.

| Where the app runs | Address | Needs |
|---|---|---|
| Android emulator (default) | `http://10.0.2.2:8000` | backend on this PC |
| Phone on USB | `http://127.0.0.1:8000` | `adb reverse tcp:8000 tcp:8000` |
| Phone on Wi-Fi, debug APK only | `http://<PC address>:8000` | backend started with `--host 0.0.0.0`; trusted network only |
| Any, release APK | `https://...` | a deployed HTTPS backend |

A release build refuses plain `http` to any other machine, because the password and token would
travel unencrypted. Another default can be compiled in with
`--dart-define=API_BASE_URL=https://your-backend.example`.

## Run the backend

From the project root:

```powershell
.\scripts\start_demo.ps1
```

This also starts the website; the app only needs the API on port 8000.

## Build

From `mobile/`, after loading `E:\dev\env.ps1`:

```powershell
flutter build apk --debug
```

```powershell
flutter build apk --release
```

Output: `mobile\build\app\outputs\flutter-apk\app-debug.apk` and `app-release.apk`.

## Install on a phone

1. On the phone enable Developer options and USB debugging, then connect it by cable.
2. Install, then forward the port so the phone can reach the PC:

```powershell
adb install -r build\app\outputs\flutter-apk\app-release.apk
```

```powershell
adb reverse tcp:8000 tcp:8000
```

3. In the app choose "Change server address" and enter `http://127.0.0.1:8000`.

Without a cable you can copy the APK to the phone and open it (allow installs from that source).

## Release signing

The release APK is signed with the debug key. That is enough for a demonstration, not for
distribution. For a real release:

1. Create a keystore outside the repository with `keytool -genkeypair -v -keystore <path> -keyalg
   RSA -keysize 2048 -validity 10000 -alias upload`.
2. Put the path, alias and passwords in `android/key.properties`, which must never be committed.
3. Add a `release` signing config that reads it in `android/app/build.gradle.kts`.

## Tests

```powershell
flutter analyze
```

```powershell
flutter test
```

The live test creates an account and companies, so point it only at a throwaway database:

```powershell
flutter test test/live_backend_test.dart --dart-define=LIVE_API=http://127.0.0.1:8000
```

## What has been verified (2026-12-06)

- `flutter analyze` clean; 23 offline tests pass, and the live contract test passes against the real
  backend (on a throwaway database).
- The experimental bankruptcy-model screen and the anomaly opt-in state were checked on the emulator
  with synthetic data.
- Debug and release APKs build, install fresh and launch with no crash on an Android 15 emulator.
- A thin-data company shows "Not determined" with its possible range on the dashboard and in the
  results. Most of the screen checks below ran before that last change.
- By hand on the emulator with the release APK: register, wrong password, sign in, session kept
  after restart, synthetic and manual company, monthly data entry with review and save, edit and
  delete company, assessment with anomaly detection and a scenario, results, anomaly screen,
  supervised ML screen (then a placeholder), explanation (no AI provider), digital twin and minimum-change search,
  scenario creation, stress test, report, history, settings, light theme, airplane mode and
  recovery, 320 dp phone with 1.3x text, tablet size.

**Not verified:** any physical phone; a release APK against an HTTPS server; the explanation with
a real AI provider; confirming or cancelling an AI-translated scenario; Android versions other
than 15 (the APK declares 7.0 and later). Landscape is usable but cramped.

## Emulator

```powershell
E:\dev\Android\Sdk\emulator\emulator.exe -avd abr_test
```

## Known limitations

- **Supervised ML is experimental** (`docs/ml-engine/supervised-integration.md`): it was added at
  the owner's instruction against the research recommendation. The server computes it; the model
  files are not distributed, so on another machine each model reports itself unavailable.
- **Engine:** the Stage 4 re-audit (`docs/audits/STAGE4_GATE_AUDIT.md`, registry 3.0.0) closed the
  three High defects but passes only with limits. One that affects what the app shows: an
  operating loss with no interest expense scores as fully covered (M1). That engine work was
  uncommitted and still changing on 2026-12-06; run the live test again once it is final.
- **Incomplete data:** where missing indicators could move a score into another category, the
  backend assigns none. The app shows "Not determined" with the possible range. Runs stored
  before registry 3.0.0 have no range.
- Stored financial figures cannot be shown or edited: the API does not return them.
- No document upload: the backend has no such endpoint.
- Scenarios from free text (AI translation) are not offered. A paused one created elsewhere can be
  confirmed or cancelled.
- Weights, breach policies, audit log and agent trace are on the website only.
- The dashboard covers up to 20 companies (the API has no summary endpoint).
- Android only. Portrait phones are the design target.
