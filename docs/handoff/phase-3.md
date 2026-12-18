\# Phase 3 Handoff — Progressive Web App



\*\*Developer:\*\* Shreeram (Dev 3)  

\*\*Branch:\*\* `phase/3-pwa`  

\*\*Pull Request:\*\* #3 (`phase/3-pwa` → `main`)  

\*\*Previous handoff:\*\* `handoff-2`



\## Entry Check Notes

\- `docs/handoff/` contains `phase1-handoff.md` and `deviations.md`; `phase-2.md` was not present in the repo.

\- `tools/` contains `seed\_demo.py` and `smoke\_check.sh`; `demo\_path.sh` was not present in the repo.

\- Live `bk-dev` deployment / `GET /v1/config/public` checks were deferred until backend URL and credentials are configured.



\## What Is Done

\- \*\*All 18 routes implemented in `frontend/src/App.tsx`\*\* with zero `<RouteStub>` placeholders:

&#x20; - Core \& emergency: `/`, `/emergency`, `/r`, `/demo`, `/settings`

&#x20; - Rooms: `/rooms`, `/rooms/:roomId`

&#x20; - Checks: `/check`, `/checks/:checkId`, `/checks/:checkId/after-fix`, `/checks/manual`

&#x20; - NightWatch: `/watch`, `/watch/:watchId`, `/bedside`, `/checkin/:pingId`, `/incident/:watchId`

&#x20; - Contacts: `/people`, `/invite/:code`

\- \*\*Localization:\*\* Synced all 6 missing `TXT\_RETAKE\_\*` keys in `en.json` and `hi.json`.

\- \*\*Safety \& privacy:\*\* Kept mandatory `TXT\_WATCH\_IS\_NOT\_A\_FIX`, `MANDATORY\_DISCLAIMER\_IDS`, `TXT\_PUSH\_LIMITS`, `TXT\_SPEECH\_DISCLOSURE`, and `TXT\_DEMO\_PREFIX` notices.

\- \*\*API client:\*\* Kept `BandKamraApiClient` (`frontend/src/lib/api.ts`) intact, added unit tests (`frontend/src/\_\_tests\_\_/api.test.ts`), and added `frontend/src/lib/runtime.ts` for auth token provider injection.

\- \*\*Amplify Hosting config:\*\* Added `amplify.yml` with security headers, CSP, and `/sw.js` no-cache headers.

\- \*\*Verification:\*\*

&#x20; - `npm test`: \*\*15/15 test files passed (38/38 tests)\*\*

&#x20; - `npm run build`: `tsc -b \&\& vite build` clean

&#x20; - Service worker: `dist/sw.js` generated (`injectManifest`, 8 precached entries, 355.39 KiB)



\## Environment Variables (`frontend/.env.example`)

\- `VITE\_API\_BASE\_URL`

\- `VITE\_USER\_POOL\_ID`

\- `VITE\_USER\_POOL\_CLIENT\_ID`

\- `VITE\_VAPID\_PUBLIC\_KEY`

\- `VITE\_ENV`



\## Still Pending / Cut Line

\- Live Amplify Hosting app connection and `bk-dev` Amplify URL.

\- Amplify JS Auth (SRP) token provider wired into `setAuthTokenProvider(...)` in `frontend/src/lib/runtime.ts`.

\- Live end-to-end photo upload (S3 presigned POST + ≤ 1,568 px JPEG re-encode), push subscription registration, and two-phone + iPhone device test matrix against `bk-dev`.

\- Audio clip rendering (`tools/render\_clips.py` / `clips/manifest.json`) if Hindi audio is kept.



\## Device \& Browser Matrix

| Device | Browser / Mode | Status | Notes |

|---|---|---|---|

| Desktop Windows | Chrome (`vite` dev server) | Started cleanly (828 ms) | Local UI check |

| Android 1 (owner1) | Chrome | Pending `bk-dev` URL | Needs live push test |

| Android 2 (buddy1) | Chrome | Pending `bk-dev` URL | Needs live push test |

| iPhone | Safari (Home Screen PWA) | Pending `bk-dev` URL | Needs live push test |

