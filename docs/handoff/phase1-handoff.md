# Phase 1 handoff: foundation and room check

**For:** Hari (Phase 2). **From:** Bharath. **Status: DRAFT.** `bk-dev` was deployed on 2026-12-18. **Bedrock access is pending (AWS Support case open)**, so the live vision check, the p50 latency measurement and U1 are not done. The smoke check and the seed script have not been run, and `handoff-1` is not tagged. This note follows the template in build plan 4.2. **File name:** the build plan says `docs/handoff/phase-1.md`; Bharath asked for `phase1-handoff.md`, so this is the name used.

## Summary

The shared layer, the base stack, `api-account` and `api-checks` are written and covered by 194 passing tests (moto and a fake Bedrock client). With Bedrock access and test users in place, a user should be able to sign in, create a room check, upload a photo, and get an assessment (rules `co-rules.2026-12-17.2`) and a ventilation timeline; the photo is deleted in every outcome.

**Proven on AWS so far:** only that CloudFormation creates the stack (`CREATE_COMPLETE`, 2026-12-18). `sam validate --lint` and `sam build` pass (SAM CLI 1.175.0) and the built layer imports under Python 3.12. No endpoint has been exercised and no live Bedrock call has been made. **Bedrock access is pending (AWS Support case open):** the live vision check, p50 latency and U1 are not done.

## Git

| Item | Value |
|---|---|
| Branch | `phase/1-foundation` |
| Tag | `handoff-1` (not created yet; only on Bharath's instruction) |
| Deployed SHA | `e5a6e10` (built and deployed 2026-12-18; `8bc978c`, committed just before the changeset was executed, changes only this note) |
| Pushed | Yes, `phase/1-foundation` to `origin`, including this note (2026-12-18) |

## Stack

Stack `bk-dev`, region `ap-south-1`, account `424822286383`, `CREATE_COMPLETE` on 2026-12-18.

| Output | Value |
|---|---|
| `ApiBaseUrl` | `https://arz39fgysd.execute-api.ap-south-1.amazonaws.com` |
| `UserPoolId` | `ap-south-1_SO2i2zUa3` |
| `UserPoolClientId` | `4g40uj8sf94f8sh23hme1bvdfb` |
| `PhotosBucketName` | `bk-dev-photos-424822286383` |
| `TableName` | `bk-dev-main` |

Deployed with `Env=dev`, `AllowedOrigins=http://localhost:5173` and `OpsEmail` set (the address is not kept in the repo); the other parameters have their defaults, so `EmailDomain` and `EmailFromAddress` are empty.

Parameters: `Env`, `AllowedOrigins`, `OpsEmail` (empty in the repo; set it at deploy), `EmailDomain`, `EmailFromAddress`, `AppBaseUrl` (optional, empty means relative invite links), `ReservedConcurrency` (empty works on a new account), `ModelPrimary` and `ModelSecondary` (both must start with `in.`; the template refuses anything else).

SSM keys under `/bk/dev/` created by the template: `model/primary`, `model/secondary`, `model/residencyPolicy` (`INDIA_ONLY`), `vision/promptVersion`, `vision/totalBudgetMs` (24000), `engine/rulesVersion`, `engine/timelineModelVersion`, `limits/{checksPerDay,acksPer10Min,invitesPerDay,roomsPerUser,demoChecksPerDay}`, `afterFix/{maxParentAgeHours,maxDepth}`, `watch/*`, `shower/*`, `push/endpointHostAllowlist`, `api/allowedOrigins`, `cost/monthlyBudgetUsd`, `alerts/{email,sms}/enabled`, `rescue/maxTtlSec`, and a presets version marker.
Not created by the template: `push/vapidPublicKey` (already present in SSM as `/bk/dev/push/vapidPublicKey`) and the VAPID private key (never readable by the functions). Code also reads `checkin/spokenListenSec` and has a default for it (no key exists yet).

## Test accounts

Created by `python tools/seed_demo.py --env dev` (refuses any other env). Passwords and the four addresses come from environment variables and the team password manager, never from the repo.

| User | Group `demo` | Relation |
|---|---|---|
| `owner1` | yes | owner |
| `family1` | yes | accepted contact of `owner1`, `FAMILY`, `testContact = true` |
| `buddy1` | yes | accepted contact of `owner1`, `BUDDY`, `testContact = true` |
| `outsider1` | no | no relation |

**Not created yet:** the seed script has not been run, so none of these users exists in `bk-dev`. SES address verification has not been checked.

## Built

Blueprint sections with code and tests in the repo:

| Area | Where | Sections |
|---|---|---|
| Base stack | `template.yaml`, `samconfig.toml` | 5, 6.2 (IAM), 7.3, 16, 17, 19.4, 20 |
| Shared layer | `backend/layers/shared/python/bk/`: `auth`, `config`, `db`, `errors`, `ids`, `log`, `metrics`, `quota`, `rooms`, `vision`, `textlib_ids` | 7.1, 14.1 to 14.2, 15, 17.3, 19 |
| Rule engine | `bk/engine/` (`assess`, `compare`, rules file, `vision.v1` schema, vision prompt) | 9, 10 |
| Timeline | `bk/timeline/` (`vent-timeline.2026-12-17.1`) | 11.7 |
| `api-account` | `backend/functions/api_account/` | 14.7, 17.4 |
| `api-checks` | `backend/functions/api_checks/` | 6, 7.4, 14.4 |
| Text library | `frontend/textlib/en.json`, `hi.json` | 11 |
| Demo presets | `bk/presets/demo-presets.2026-12-17.1.json` and `bk/presets/__init__.py` (`load()`) | 12.12.1 |
| Tools | `tools/seed_demo.py`, `tools/smoke_check.sh` | build plan 4.3 |

Tests (`pytest backend/tests`, 194 at the last run): engine vectors E1 to E24, timeline vectors TL1 to TL11, `vision.v1` schema, the retry chain, residency (non-`in.` ids refused; template grants Bedrock only on the two `in.` profiles), photo deletion in every outcome, API contract tests for every endpoint, log content, key parity of `hi.json`, the forbidden-wording scan of 11.6 over `en.json` and `hi.json`, and the presets file against the 12.12.1 table.

## Contracts you depend on

**Conventions.** Every route needs a Cognito JWT except `POST /v1/push/receipts` and `GET /v1/config/public`. Errors are the 14.2 envelope with a catalogue code. Mutating routes need an `Idempotency-Key` header (a replay returns the stored answer with `Idempotent-Replay: true`; the same key with another body gives `IDEMPOTENCY_KEY_REUSED`). Logs carry `userRef = sha256(sub)[:12]` only.

**Routes.**
- `api-checks`: `POST /v1/checks`, `POST /v1/checks/manual`, `GET /v1/checks`, `GET` and `DELETE /v1/checks/{checkId}`, `POST /v1/checks/{checkId}/analyze`, `/answers`, `/after-fix`, `GET /v1/checks/{checkId}/timeline`, `GET /v1/rooms`, `PUT` and `DELETE /v1/rooms/{roomId}`.
- `api-account`: `/v1/me` (GET, PUT, DELETE), `PUT /v1/me/alert-channels`, `/v1/invites` and `/v1/invites/{code}` (+ `/accept`), `/v1/contacts`, `PUT /v1/contacts/{contactSub}/test`, `/v1/watching`, `/v1/push/subscriptions`, `POST /v1/push/receipts`, `GET /v1/config/public`.

**Table `bk-{env}-main`, items you use.**
- `USER#{sub}` with sort keys `PROFILE`, `CONTACT#{contactSub}` (has `testContact`, `role`), `CHECK#chk_…`, `ROOM#rm_…`, `QUOTA#…`, `IDEM#…`, `PUSHSUB#…`.
- `CHECK` fields watches rely on: `roomUse`, `roomProfile` (a snapshot; `locationNote` is stored encrypted as `locationNoteCipher`, field encryption uses the encryption context `{userSub}`), `demo`, `assessment`, `status`, `rulesVersion`.
- The photo sweeper index is `GSI3` (`GSI3PK = MAINT#PHOTO`, `GSI3SK` = created + 1 h); entries are removed only after the photo delete succeeded.

**Phase 2 contract for the notifier (agreed):** the push payload `deliveryId` is `{watchId}/{dlv_…}`; `POST /v1/push/receipts` validates that form, compares `sha256(receiptToken)` and sets `deliveredObservedAt` once. See `deviations.md`.

**Hooks left for you (marked `TODO(phase2)`):** `DELETE /v1/me` must also stop the Step Functions execution, delete schedules and broadcast `CANCELLED` (17.4 step 1, 12.10); `PING` cleanup on account delete (17.4 step 5).

**What an assessment returns.** `coLevel`, `firedRules`, `actionIds`, `disclaimerIds` (always four), `noteIds`, `questions`, `provisional`, plus a `timeline` and, for after-fix checks, a `comparison`. The model's raw observation is stored but not returned.

## Deviations

Full list with reasons: **`docs/handoff/deviations.md`**. In short: four agreed decisions (invite link base, `textLibVersionMin`, `vapidPublicKey` null, `emailMasked` format); extra IAM beyond 7.3 (`s3:PutObject` on `u/*`, read-only SSM, `cognito-idp:AdminListGroupsForUser`, `kms:Encrypt` for `api-checks`); engine and timeline readings where the text is silent; retake text ids `TXT_RETAKE_{issue}` with English drafts marked `[NEEDS-REVIEW]`; the room counter transaction; the FR-01 1,568 px edge limit not enforced on the server.

## Cut

Nothing cut from the Phase 1 scope except what is listed under "Not done". The sweeper (`maint-sweeper`) was always Phase 4.

## Not done, open points

1. **Deploy.** Done on 2026-12-18. Only stack creation is verified; no API route, IAM permission or the ops email subscription has been exercised.
2. **Live Bedrock. Pending: Bedrock access is not yet granted to account `424822286383` (AWS Support case open).** Not done: the live vision check, p50 latency (item 4) and U1. Unverified: that `ModelPrimary` works in `ap-south-1`, and **U1: `in.anthropic.claude-sonnet-5`** (the default for `ModelSecondary`) exists as an inference profile. Once access is granted, check in the console and correct the parameter if needed.
3. **Preset photos and two preset fields.** The three photos in `frontend/public/demo/` are not taken yet. Phase 2: `api-watches` derives `photoPath` from `presetId` and Hari defines the `titleTextId` values for `GET /v1/demo/presets` (14.9); neither is in the presets file. `fastForwardTarget` of the bathroom is the constant `END_OF_SHOWER`, and the bathroom `watch` has no `simStartLocal` (12.12.1 gives none). Details in `deviations.md`.
4. **Latency.** p50 under 8 s (NFR-01) is not measured (waiting on Bedrock access); the smoke check prints one timing per run.
5. **Text library is partial.** `en.json` holds the level, fire, action, disclaimer, emergency, rescue and comparison texts (blueprint 11.1 to 11.5, the comparison table, the rescue table) plus `TXT_WATCH_IS_NOT_A_FIX`, and the 11.6 scan covers them. Still missing: the `TXT_NOTE_*`, `TXT_Q_*`, `TXT_ERR_*`, email, SMS and speech texts.
   **Blueprint gaps for Bharath to decide** (the blueprint names the id and where it is shown, but gives no text; none was invented): `TXT_CRITICAL_HEADLINE` (11.4, the full-screen banner) and `TXT_RESCUE_EXPIRED` (F31, the rescue card for an invalid or expired token, with "Call 112" and "Open the app" links).
6. **Hindi and review.** `hi.json` has every key but each value is `[HI-TODO] ` plus the English. A native speaker must review before the demo; the Latin-script level labels of 11.1 are kept in `deviations.md` as input for that review. All English texts added in Phase 1 (retake, level, fire, action, disclaimer, emergency, rescue, comparison, `TXT_WATCH_IS_NOT_A_FIX`) are marked `[NEEDS-REVIEW]`; the marker must be removed when they are approved.
7. **Acceptance test W19** (expected level per preset on the deployed model) is not written.

## Handed over to Hari

These Phase 1 items are still open and pass to Hari. None of them is done.

| Item | Needs first |
|---|---|
| Run `python tools/seed_demo.py --env dev` and check SES address verification | Access to account `424822286383`; passwords and the four addresses from Bharath |
| Live vision check, U1 and p50 latency (items 2 and 4) | Bedrock access granted |
| Run the smoke check and the acceptance check | Seeded users, Bedrock access, a JPEG photo |
| Take the three preset photos (item 3) | Nothing |
| Write acceptance test W19 (item 7) | Bedrock access |

**Stays with Bharath:** the AWS Support case; the texts for `TXT_CRITICAL_HEADLINE` and `TXT_RESCUE_EXPIRED` (item 5); arranging the Hindi and English review (item 6); `AI_TOOLS.md`; the `handoff-1` tag.

## Known defects

None known from tests. The deployed stack has not been exercised, so defects on AWS may not have shown up yet.

## Acceptance check

Set up once (dev account credentials in the shell; nothing below goes into a file):

```bash
export BK_ENV=dev SMOKE_USERNAME='<owner1 sign-in email>' SMOKE_PASSWORD='<from the password manager>'
```

1. `git checkout handoff-1 && sam build && sam deploy --config-env dev --parameter-overrides "Env=dev AllowedOrigins=http://localhost:5173 OpsEmail=<ops email>"` shows no changes. Pass the same ops email as the deploy: without the override, `samconfig.toml` leaves `OpsEmail` empty and the email subscription would be removed.
2. `pytest backend/tests` passes (194 at the last run; needs `pytest moto joserfc aws-lambda-powertools jsonschema python-ulid boto3 pyyaml`).
3. `tools/smoke_check.sh PRE_ANGITHI_ROOM` prints `coLevel CRITICAL`, four disclaimer ids, a timeline marker `02:00`, a non-null `photoDeletedAt`, and ends with every check `ok` (exit 0). `PRE_GEYSER_BATHROOM` and `PRE_ROOM_HEATER` have no fixed expectation: the script prints what the pipeline returned and still checks deletion, disclaimers and timing.
4. `GET /v1/contacts` as `owner1` shows `family1` and `buddy1` accepted with `testContact = true`.
5. `GET /v1/config/public` shows `residencyPolicy = INDIA_ONLY` and `rulesVersion = co-rules.2026-12-17.2`.
6. Residency: set SSM `/bk/dev/model/primary` to a non-`in.` id; analyze must return `FAILED` with `MODEL_UNAVAILABLE` and the photo must still be gone. Restore the value afterwards.

### How to run the smoke check

`tools/smoke_check.sh PRESET_ID [photo.jpg]` with `PRESET_ID` one of `PRE_ANGITHI_ROOM`, `PRE_GEYSER_BATHROOM`, `PRE_ROOM_HEATER`. The photo defaults to `frontend/public/demo/{PRESET_ID}.jpg` (JPEG, at most 3 MB). Needs `bash`, `curl`, `jq` and the `aws` CLI.

- The room profile and declared sources come from the presets file, not from a copy in the script.
- It refuses to run unless `BK_ENV=dev`. The API address, user pool, app client and bucket come from the outputs of the `bk-dev` stack, so it cannot be pointed elsewhere; no address, key or password is in the file.
- It signs in with `ADMIN_USER_PASSWORD_AUTH` (enabled on the dev app client only), creates the check, uploads the photo with the presigned POST, calls analyze, prints the result and checks that the S3 object returns "not found".
- Exit codes: 0 all checks passed, 1 a check failed, 2 usage or setup problem. If the status is `NEEDS_CLARIFICATION` the open questions are printed; the script does not answer them.
- Tested so far only against stand-in `aws` and `curl` commands, not against AWS.

## Writeup notes

- The model only observes (a forced tool with enumerated fields, no free text); plain code decides the level, so the critical-hazard override cannot be talked out by a photo.
- Bedrock is reachable only through `in.` inference profiles in `ap-south-1`, enforced by IAM and by a config check that fails closed.
- The photo is deleted right after analysis in every outcome, with a sweeper index as a safety net.
- Hard parts: the rule and timeline vectors have to reproduce the blueprint numbers exactly, and the blueprint is silent in a few places, each recorded in `deviations.md`.
- For the video: the angithi preset, the critical result with its timeline marker, then the fix and the after-fix comparison.

## AI tools

For Bharath to add to `AI_TOOLS.md`: Claude Code (Anthropic), used to draft code, tests and these notes under Bharath's review; every commit was approved by Bharath before it was made. No other AI tool is recorded; Bharath to confirm.
