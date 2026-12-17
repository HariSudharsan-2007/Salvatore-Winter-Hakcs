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

## Open questions

* **`POST /v1/push/receipts` (14.7, 15.2).** The request carries `deliveryId` and `receiptToken`, but `DELIVERY` is keyed `WATCH#{watchId}/DELIVERY#{deliveryId}` and has no index. The route is **not implemented** until this is settled. Proposal: the notifier (Phase 2) mints `deliveryId` as `{watchId}/{dlv_...}`, matching the SES tag `deliveryRef`.
