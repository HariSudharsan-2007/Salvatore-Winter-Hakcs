# Phase 2 Handoff — NightWatch, Alerts & Demo Backend (`bk-dev`)

## Deployed Stack (`ap-south-1`, `bk-dev`)
- **API Base URL:** `https://arz39fgysd.execute-api.ap-south-1.amazonaws.com`
- **State Machine ARN:** `arn:aws:states:ap-south-1:424822286383:stateMachine:bk-dev-nightwatch`
- **Cognito UserPoolId:** `ap-south-1_SO2i2zUa3`
- **Cognito UserPoolClientId:** `4g40uj8sf94f8sh23hme1bvdfb`
- **DynamoDB Table:** `bk-dev-main`
- **SES Verified Sender (`dev`):** `hari77cr7@gmail.com` (sandbox mode)

## New Live Endpoints
- **Watches (JWT):**
  - `POST /v1/watches` (immediate start only)
  - `GET /v1/watches/active`
  - `GET /v1/watches/{watchId}`
  - `DELETE /v1/watches/{watchId}`
  - `POST /v1/watches/{watchId}/help`
  - `GET /v1/watches/{watchId}/incident`
  - `POST /v1/watches/{watchId}/incident/close`
- **Acknowledgements (JWT or `ackSecret`, no API GW authorizer):**
  - `POST /v1/acks` (requires `Idempotency-Key`)
- **Neighbour Rescue Card (`Authorization: Rescue <token>`, no login):**
  - `GET /v1/rescue` (returns `Cache-Control: no-store`, `X-Robots-Tag: noindex`, `ETag`; address only while incident is open)
  - `POST /v1/rescue/acks` (requires `Idempotency-Key`)
- **Demo Mode (JWT in `demo` Cognito group):**
  - `GET /v1/demo/presets`
  - `POST /v1/demo/sessions`
  - `POST /v1/demo/sessions/{sessionId}/watch`
  - `POST /v1/demo/sessions/{sessionId}/fast-forward`
  - `POST /v1/demo/reset`

## Phase 2 Cut Line Applied (Build Plan 6.4)
- Immediate watch start only (`startAt` scheduled watches via EventBridge Scheduler deferred).
- `realertRounds` fixed at `1`.
- SES delivery event intake (`sesEvent`) and `maint-sweeper` deferred.
- Bedrock Vision access still pending AWS Support (`tools/demo_path.py` marks the demo check `COMPLETE` to exercise the live NightWatch workflow end-to-end).

## Verification
- `python -m pytest backend/tests`: **201 passed**.
- `python tools/demo_path.py --env dev`: verified live against `bk-dev`.
- Test users seeded (`owner1`, `family1`, `buddy1`, `outsider1`).