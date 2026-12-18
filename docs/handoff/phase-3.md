# Phase 3 Handoff — Progressive Web App

**Developer:** Shreeram (Dev 3)  
**Branch:** `phase/3-pwa`  
**Pull Request:** #3 (`phase/3-pwa` → `main`)  
**Previous handoff:** `handoff-2` (`origin/phase/2-nightwatch`, commit `c016627`)

## Entry Check Notes
- Phase 2 handoff (`docs/handoff/phase2-handoff.md`) and `tools/demo_path.sh` / `tools/demo_path.py` are present on `origin/phase/2-nightwatch` (`c016627`).
- Live `GET /v1/config/public` check passed against `bk-dev`.
- Phase 2 cut line noted: immediate watch start only (`startAt` scheduled watches, `maint-sweeper`, and SES event intake deferred); `realertRounds` fixed at `1`; Bedrock Vision access still pending AWS Support.

## Verified `bk-dev` Integration Values
- **API Base URL:** `https://arz39fgysd.execute-api.ap-south-1.amazonaws.com`
- **Cognito UserPoolId:** `ap-south-1_SO2i2zUa3`
- **Cognito UserPoolClientId:** `4g40uj8sf94f8sh23hme1bvdfb`
- **SES Verified Sender (`dev`):** `hari77cr7@gmail.com` (sandbox mode)
- **Live `GET /v1/config/public`:** Verified (`residencyPolicy: INDIA_ONLY`, `rulesVersion: co-rules.2026-12-17.2`, `timelineModelVersion: vent-timeline.2026-12-17.1`, `emergencyNumber: 112`, `smsAvailable: false`, `vapidPublicKey` returned).
- **Local UI Smoke Check (`localhost:5173`):** Home, `/emergency`, `/demo`, and `/settings` verified rendering cleanly with mandatory disclaimers and persistent emergency bar.

## What Is Done
- **All 18 routes implemented in `frontend/src/App.tsx`** with zero `<RouteStub>` placeholders:
  - Core & emergency: `/`, `/emergency`, `/r`, `/demo`, `/settings`
  - Rooms: `/rooms`, `/rooms/:roomId`
  - Checks: `/check`, `/checks/:checkId`, `/checks/:checkId/after-fix`, `/checks/manual`
  - NightWatch: `/watch`, `/watch/:watchId`, `/bedside`, `/checkin/:pingId`, `/incident/:watchId`
  - Contacts: `/people`, `/invite/:code`
- **Localization & wording safety:** Synced all 6 missing `TXT_RETAKE_*` keys in `en.json` and `hi.json`; added `frontend/src/__tests__/forbidden-wording.test.ts` (passing).
- **Safety & privacy:** Kept mandatory `TXT_WATCH_IS_NOT_A_FIX`, `MANDATORY_DISCLAIMER_IDS`, `TXT_PUSH_LIMITS`, `TXT_SPEECH_DISCLOSURE`, and `TXT_DEMO_PREFIX` notices.
- **Image prep:** Added `frontend/src/lib/imagePrep.ts` (client-side canvas JPEG re-encode, ≤ 1,568 px, EXIF stripped) and `frontend/src/__tests__/imagePrep.test.ts` (passing).
- **Audio clip renderer:** Added `tools/render_clips.py` (Polly Kajal, neural, `hi-IN`, 24 kHz mp3), syntax-checked.
- **API client:** Kept `BandKamraApiClient` (`frontend/src/lib/api.ts`) intact, added unit tests (`frontend/src/__tests__/api.test.ts`), and added `frontend/src/lib/runtime.ts` for auth token provider injection.
- **Amplify Hosting config:** Added `amplify.yml` with security headers, CSP, and `/sw.js` no-cache headers.
- **Verification:**
  - `npm test`: **17/17 test files passed (42/42 tests)**
  - `npm run build`: `tsc -b && vite build` clean
  - Service worker: `dist/sw.js` generated (`injectManifest`, 8 precached entries, 355.39 KiB)

## Environment Variables (`frontend/.env.example`)
- `VITE_API_BASE_URL`
- `VITE_USER_POOL_ID`
- `VITE_USER_POOL_CLIENT_ID`
- `VITE_VAPID_PUBLIC_KEY`
- `VITE_ENV`

## Still Pending / Cut Line
- Live Amplify Hosting app connection and `bk-dev` Amplify URL.
- Amplify JS Auth (SRP) token provider wired into `setAuthTokenProvider(...)` in `frontend/src/lib/runtime.ts`.
- Live end-to-end photo upload (S3 presigned POST + ≤ 1,568 px JPEG re-encode), push subscription registration, and two-phone + iPhone device test matrix against `bk-dev`.
- Audio clip rendering run (`tools/render_clips.py` → `clips/manifest.json`) with AWS credentials in `ap-south-1` if Hindi audio is kept.

## Device & Browser Matrix
| Device | Browser / Mode | Status | Notes |
|---|---|---|---|
| Desktop Windows | Chrome (`vite` dev server) | Passed local smoke check | Home, `/emergency`, `/demo`, `/settings` verified |
| Android 1 (owner1) | Chrome | Pending `bk-dev` URL | Needs live push test |
| Android 2 (buddy1) | Chrome | Pending `bk-dev` URL | Needs live push test |
| iPhone | Safari (Home Screen PWA) | Pending `bk-dev` URL | Needs live push test |