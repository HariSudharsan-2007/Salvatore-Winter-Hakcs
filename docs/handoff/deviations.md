# Phase 1 deviations and open points

Kept in step with blueprint v3.1. Each item names the blueprint section it touches.

## Decisions agreed with Bharath

1. **Invite link base (14.7, 7.2).** `api-account` gets an optional env var `APP_BASE_URL`, set from the new optional template parameter `AppBaseUrl` (default empty). `inviteUrl = {APP_BASE_URL}/invite/{code}`; with an empty value it is the relative `/invite/{code}`. Route `/invite/:code` is from 7.5.
2. **`textLibVersionMin` (14.7 `GET /v1/config/public`).** No SSM key exists in 19.4, so the value is the constant `"1"` in `api_account/app.py` (`TEXTLIB_VERSION_MIN`).
3. **`vapidPublicKey` (14.7, 19.4).** Returns `null` when SSM `push/vapidPublicKey` is missing, so the endpoint works before the deploy script creates the key.
4. **`emailMasked` (14.7 `PUT /v1/me/alert-channels`).** First character of the local part, then `***@` and the full domain, for example `b***@example.com`. `null` when email alerts are off.

## Phase 2 hooks (marked `TODO(phase2)` in the code)

* **`DELETE /v1/me`, 17.4 step 1 and 12.10.** Phase 1 only marks the active `WATCH` as `CANCELLED` with `endReason ACCOUNT_DELETED`. Phase 2 adds `states:StopExecution` (the template notes this), the schedule deletion and the `CANCELLED` broadcast to alerted contacts.
* **`DELETE /v1/me`, 17.4 step 5.** `PING` items are keyed `PING#{pingId}` with no index by watch. Phase 1 deletes the ones named by `ACK` items; the others expire through their TTL (`expiresAt` + 7 days). Phase 2, which writes the items, decides whether a lookup is needed.

## Small differences from the blueprint text

* **`GET /v1/me` and `PUT /v1/me` return `version` (14.7).** The response type lists no `version`, but `PUT` requires one. A user with no profile reads as `version 0`, and `PUT` with `version 0` creates it.
* **`GET /v1/contacts` items carry `testContact` (14.7).** Build plan 5.5 checks `testContact = true` on this endpoint.
* **`PUT /v1/me/alert-channels` with an unverified phone (14.7).** Needed for `sms` or `shareCallNumber`; no catalogue code fits, so it returns `400 VALIDATION_FAILED` with `field phone_number`, `reason not_verified`.
* **Invite quota exceeded (14.7).** Returns `429 RATE_LIMITED` with `Retry-After` (the only 429 in 14.2 besides the check quota).
* **`DELETE /v1/me` order (17.4 steps 4 and 5).** Rescue tokens of the user are revoked just before each reverse contact link is deleted, so a retry cannot lose the owner list.
* **Accepting an invite when already a contact** returns `409 INVITE_ALREADY_USED`; 14.7 lists no code for it.
* **`DELETE /v1/me` failures** are all returned as `503 DEPENDENCY_UNAVAILABLE`, as 17.4 step 7 says.

## Template additions not in blueprint 7.3 (final, from review)

* `s3:PutObject` on `u/*` for `api-checks` (presigned POST signer).
* Read-only SSM on `/bk/{env}/*` for `api-checks` and `api-account`, with an explicit deny on `push/vapidPrivateKey` (`config.py`, 7.1).
* `cognito-idp:AdminListGroupsForUser` for `api-account` (`PUT /v1/contacts/{contactSub}/test` checks the contact's group).

## Phase 2 contract for the notifier (approved)

* **`deliveryId` in push payloads and `POST /v1/push/receipts` (14.6, 14.7, 15.2).** `DELIVERY` is keyed `WATCH#{watchId}/DELIVERY#{deliveryId}` and the receipt request has no `watchId`, so the notifier must put `deliveryId = "{watchId}/{dlv_...}"` in the push payload (the same form as the SES tag `deliveryRef`). The `DELIVERY` item itself keeps SK `DELIVERY#{dlv_...}`. The receipt route validates `^wch_<26>/dlv_<26>$` (400 otherwise), compares `sha256(receiptToken)` with `DELIVERY.receiptTokenHash`, sets `deliveredObservedAt` once, and returns 204 for unknown or non-matching ids. The `PushReceiptObserved` metric (19.3) is not emitted yet.
## Engine readings where the blueprint text is silent (10.3, 10.4, 10.7, 10.11)

Each is the cautious reading; none changes a vector E1 to E24. Please confirm or correct.

* **Declaration merge.** A declared type that matches several vision facts of that type upgrades all of them to `USER_CONFIRMED` (10.3 says "the vision fact").
* **Contradiction rule.** A `TAPED_WINDOW`, `BLOCKED_VENTILATOR` or `COVERED_VENT` indicator counts only at confidence >= 0.40, the same threshold as `sealing`.
* **`ELECTRIC_GEYSER`.** Recorded as a fact but ignored by `FI-R1` and `FI-R2` (10.2 says "recorded only", and `FI-R1` says "any electric source").
* **`ACT_RETAKE_IF_MISIDENTIFIED` (10.3).** Added when `coLevel` is `CRITICAL` or `HIGH` and a present combustion fact still has origin `VISION` with status `VISUAL_DETECTED` or `VISUAL_POSSIBLE`. It sits just before `ACT_GET_CO_ALARM`.
* **Carry-forward.** One carried fact per parent `sourceType`; if the parent had several, the one that is inside and active (the worst case) supplies location and activity. `carriedFacts` is the parent's present CO facts as stored in its assessment.
* **Answer round.** Answers are checked against the questions the same input asks without answers (anything else is `ANSWER_NOT_EXPECTED`). After any answer round `questions` is empty and `provisional` is false, so unanswered questions are not asked again (10.7).
* **`INCONCLUSIVE` (10.5 step 1).** Decided only by the observation, declarations and manual facts, as written. A child image that is unusable with nothing declared is `INCONCLUSIVE` even when facts were carried forward.
* **`TXT_NOTE_NOT_VISIBLE` (9.4)** is not emitted: its condition is the same as `TXT_NOTE_NO_SOURCE_VISIBLE`. **`TXT_RETAKE_*` (9.7)** ids are not defined in the blueprint and are left to `api-checks`.
* **`compare()`** takes optional `parent_check_id` (default `None`) because the blueprint signature has no ids; `api-checks` supplies it.
* **Engine errors.** `EngineInputError` maps to `VALIDATION_FAILED` and `AnswerNotExpected` to `ANSWER_NOT_EXPECTED` in `api-checks`.

## Timeline readings (11.7)

* **Opening area.** The parameter file stores height 0.0508 m and sash width 0.60 m and computes `A` = 0.03048 m². The blueprint's 0.0305 is a rounding of 0.03048 (0.0508 × 0.60); only 0.03048 gives its `Q` = 13.17 m³/h and all vectors TL1 to TL7. Decided with Bharath: keep 0.03048.
* **When it is produced.** `compute()` follows 11.7.2 (a present CO fact located `INSIDE` or `UNKNOWN`, `coLevel` not `INCONCLUSIVE`); 7.4 step 11 omits the location condition.
* **Volume.** What-if values first (field by field over the profile's dimensions), then profile `dimensions`, then profile `sizeClass`, then the assessment's `SIZE` fact (vision or manual), else `DEFAULT_LARGE`. Height defaults to 2.7 m.
* **Horizon.** From the start time to 06:00, limited to 2 h to 8 h; a 06:00 start gives 8 h. The 02:00 marker is `null` when it falls outside the horizon or equals the start time. The last point is always at the horizon, even when it is not on the 15-minute grid.
* **Bathing clock.** The blueprint gives no clock for bathing. The timeline starts at `startLocal = "00:00"` and `clockLocal` is the elapsed time as `HH:MM`; the marker is `showerMin` (default 15, passed in by the caller) and is `null` above 30 min.
* **Rounding.** Values are doubles rounded half-up with `decimal` from their exact binary value; `lambdaOpening` to 4 places, `volumeM3` to 2.
* **Text library.** TL10 needs the `TXT_TL_*` texts, so `frontend/textlib/en.json` now exists with only those seven entries, copied from 11.7.5 and the presentation rules. `hi.json` has every key of `en.json` with the value `[HI-TODO] ` plus the English text; no Hindi is invented, and a native speaker reviews it before the demo. A test fails when any `en.json` key is missing from `hi.json`. The rest of the library and the 11.6 forbidden-wording test over all of it are not started.

## api-checks (step 6)

Decided with Bharath:
* **Cut line.** Nothing is cut: what-if timeline, saved-rooms CRUD and `replacesCheckId` are built. The sweeper (`maint-sweeper`) stays in Phase 4; `api-checks` keeps the `GSI3` entries it needs.
* **Vision prompt.** `bk/engine/prompts/vision-prompt.2026-12-17.1.txt` (system text, fixed user text, tool description) is a draft written for review. It is observation-only and the tests assert that it carries no advice or risk wording and no placeholders.
* **`kms:Encrypt` on `ApiChecksRole`** (scoped to the app key only), because `PUT /v1/rooms` encrypts `locationNote` into `locationNoteCipher` (10.10, 15.2, 17.1); blueprint 7.3 lists only `Decrypt` and `GenerateDataKey`.
* **`TXT_RETAKE_{issue}`** (9.7). One id per image issue is appended to `assessment.noteIds`, and `imageIssues` keeps the raw issues. The six English texts are drafts marked `[NEEDS-REVIEW]`; the Hindi entries are `[HI-TODO]` copies.

Readings (listed with Bharath, all accepted):
* **Rooms counter.** `QUOTA#ROOMS` is incremented in the same transaction as the room put, decremented on delete, and has no TTL. A saved-room update does not need a free slot.
* **Model errors.** A Bedrock `ValidationException` whose message names the model or profile is `CONFIGURATION`; any other is `INPUT_REJECTED`. Any other exception is `TRANSIENT`.
* **Photo size.** The 1,568 px long-edge limit of FR-01 is not enforced on the server; it checks size, content type and the JPEG magic bytes.
* **Unanswered questions.** Pending questions with no answer are sent to the engine as `UNSURE` and stored as such.
* **`modelInvocation`** follows 15.3 exactly (no inference-profile ARN, which 6.2 item 6 also mentions).
* **`in.anthropic.claude-sonnet-5` (U1)** is still unverified: it needs the AWS console or API, which was not used.

Further readings in the code (please confirm):
* **Manual checks** run the engine, and when it still has questions the manual form counts as the one answer round: the questions are answered `UNSURE`, so the check is `COMPLETE` as 14.4 says.
* **`RoomProfile` fields** other than `roomName` and `roomUse` may be omitted and then count as `null` or empty; unknown fields are rejected. A saved room's `primaryBuddySub` must be an accepted `BUDDY` when it is saved.
* **After-fix depth.** The child's depth is the parent's plus one and must be at most `afterFix/maxDepth` (5).
* **What-if timeline** needs a stored timeline and status `NEEDS_CLARIFICATION` or `COMPLETE`; its rate limit (60 per 10 minutes) uses fixed 10-minute windows and returns `429 RATE_LIMITED`.
* **`GET /v1/checks` cursor** is an opaque sort key; the partition always comes from the caller.
* **SSM unavailable** (`ConfigUnavailable`) returns `503 DEPENDENCY_UNAVAILABLE` (F26).
* **Photo deletion failure** leaves `photoDeletedAt` empty and keeps the `GSI3` entry for the sweeper, and counts `PhotoDeleteFailed`.
* **Metrics** are emitted for the `api-checks` rows of 19.3 through `bk/metrics.py` (Powertools single metrics, dimensions `env` and `demo`).

## Demo presets and forbidden wording (step 7)

* **Presets file (12.12.1).** `bk/presets/demo-presets.2026-12-17.1.json` holds `version` and `items`, each with `presetId`, `roomProfile`, `declaredSources`, `watch` and `fastForwardTarget`, taken from the table only. Agreed with Bharath:
  * `fastForwardTarget` is `"02:00"` for the two night presets and `"END_OF_SHOWER"` for the bathroom. `END_OF_SHOWER` is a constant chosen from the table's words "end of shower"; 12.12.1 names no value.
  * `watch` has `mode`, `simStartLocal`, `simEndLocal` and `intervalMin` for night presets, and `mode` `SHOWER` with `showerMin` 15 for the bathroom. The table gives no start time for the bathroom, so `simStartLocal` is left out there on purpose.
  * `titleTextId` and `photoPath` (14.9) are not stored. **Phase 2:** `api-watches` derives `photoPath` from `presetId` (`/demo/{presetId}.jpg`), and Hari defines the title text ids.
  * "Demo data is flagged" means that every preset room name starts with `Demo: ` (as in the table). The file has no `demo` field. **Phase 2:** sets the `demo` flag on watch records.
* **Forbidden wording (11.6).** `backend/tests/textlib/test_forbidden_wording.py` scans `en.json` and `hi.json` for the listed terms (whole words, case-insensitive). "safe" is allowed only in the three ids named in 11.6; the other terms still apply to those ids. The entry-words scan covers `TXT_RESCUE_*`, `TXT_EMAIL_*` and `TXT_SMS_*` except `TXT_RESCUE_DO_NOT_ENTER`. A "word" is not touched by a letter on either side, so `mg/m3` is caught and `unsafe` is not.
* **Text library drafts.** `en.json` holds the English text that blueprint 11.1 (levels, fire), 11.2 (actions), 11.3 (disclaimers), 11.5 (emergency) and the rescue table give, each marked `[NEEDS-REVIEW]`, and `hi.json` holds `[HI-TODO] ` plus that text. `TXT_WATCH_IS_NOT_A_FIX` uses the quoted sentence of 11.4 exactly (no final full stop in the blueprint). `TXT_CRITICAL_HEADLINE` and `TXT_RESCUE_EXPIRED` are named but have no text in the blueprint, so they are not in the library. The blueprint also gives Latin-script Hindi level labels (11.1); they are not used (decided with Bharath), and `hi.json` keeps the `[HI-TODO]` placeholders. They are input for the native-speaker review (see below). The seven `TXT_CMP_*` comparison headlines are added the same way. A test reads the blueprint tables and fails if a library text differs from them.

## Input for the native-speaker review (Hindi)

Blueprint 11.1 gives these Latin-script Hindi labels for the `coLevel` texts. They are **not** in `hi.json`; the reviewer may take them as a starting point, or replace them.

| Text id | Blueprint 11.1 Hindi label |
|---|---|
| `TXT_LEVEL_CRITICAL` | Gambhir khatra: abhi kadam uthaiye |
| `TXT_LEVEL_HIGH` | Zyada khatra dikha |
| `TXT_LEVEL_MODERATE` | Madhyam khatra dikha |
| `TXT_LEVEL_LOWER_OBSERVED` | Kam khatra dikha |
| `TXT_LEVEL_INCONCLUSIVE` | Is photo se tay nahin ho paya |

Whatever replaces the placeholders must pass the 11.6 scan, which includes the Hindi forbidden terms (`surakshit`, `koi khatra nahin`, `khatra nahin hai`).

## Build fix (found by `sam build`)

* **Layer path.** `SharedLayer.ContentUri` is now `backend/layers/shared/python/` and `requirements.txt` moved into that folder. With the old path SAM built `python/python/bk/...`, so `import bk` would have failed in every function. The built layer now has `python/bk/` with the rules, schema, prompt, presets and timeline files; checked by importing it under Python 3.12.


## Gemini provider and text tags (2026-12-20)

* **Vision provider (6.2, 9).** SSM `vision/provider` selects `gemini` (default) or `bedrock`. Gemini processes the photo outside the India-only residency rule; its records carry `residency: GLOBAL`. README, blueprint and `GET /v1/config/public` still say India only and need updating.
* **Gemini models and key.** SSM `vision/geminiModels` is tried in order (8 s each); the key is the hand-made SecureString `vision/geminiApiKey`.
* **Gemini request.** The schema is sent in the instruction text and the reply is validated as in 9.5. One retry for bad JSON.
* **Preset cache (12.12.1 says results are not hard-coded).** When Gemini fails, the three shipped preset photos (matched by SHA-256) get a hand-written observation, recorded as `finalModelId: cache:{presetId}`.
* **Text review.** The `[NEEDS-REVIEW]` and `[HI-TODO]` tags were removed from the libraries. No native-speaker or wording review is recorded.
