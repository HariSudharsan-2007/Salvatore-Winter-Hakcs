---
title: "Band Kamra — Architecture Blueprint v3.1"
subtitle: "Architecture and technical specification"
date: "17 December 2026"
---

# Document control

| Field | Value |
|---|---|
| Document | Band Kamra — Architecture Blueprint |
| Version | 3.1 (supersedes v1.0, v2.0 and v3.0) |
| Date | 17 December 2026 |
| Status | Authoritative architectural contract for the Band Kamra codebase |
| Primary AWS Region | Asia Pacific (Mumbai), `ap-south-1` |
| Scope | Architecture, contracts, data model, workflows, security, failure behaviour, configuration, infrastructure, cost |
| Out of scope | Build plans, schedules, role assignments, model prompt wording, presentation material |

**Changes in v3.1.** This is a complete document; it replaces v3.0. Every v3.0 rule is retained unless this table says otherwise.

| Change | Sections |
|---|---|
| Room profile (size or dimensions, occupants, heating source, start time, buddy, location note) supplied as user-confirmed facts; rule set `co-rules.2026-12-17.2` adds `CO-R8` | 2, 10.3, 10.4, 10.10, 14.4, 15 |
| After-fix verification photo with carry-forward of earlier hazards and a before/after comparison | 10.11, 14.4, 15 |
| Illustrative closed-room versus 2-inch-opening timeline, computed by a versioned deterministic model, never shown as a CO value | 11.7, 14.4 |
| Demo mode: three presets, simulated clock and "Fast-forward to 2:00 AM", isolated from real watches and real contacts | 12.12, 14.9, 15, 16 |
| Neighbour rescue card: token-authenticated live web view for alerted contacts | 12.13, 14.8, 16.7, 17 |
| Check-in methods: tap, notification action, or spoken code in bedside mode; no gesture-only method | 12.14, 7.5, 17 |
| Email alerts through Amazon SES alongside Web Push; SMS through Amazon SNS as an optional channel, disabled by default (India DLT registration) | 6.1, 16.8, 18, 19 |
| v3.0 "demo speed" divisors (S-12) replaced by demo mode | 2.1, 12.12 |

**Normative language.** MUST, MUST NOT, SHOULD and MAY are used as in RFC 2119. Anything marked MUST is a requirement on the implementation. Items marked **[UNVERIFIED]** are dependencies that could not be confirmed against authoritative documentation on 17 December 2026; their impact is stated in section 23. Items marked **[PROVISIONAL]** are engineering choices that have not been validated by a safety expert.

**Naming conventions used throughout.**

| Kind | Convention | Example |
|---|---|---|
| API paths | `/v1/` prefix, lower-case, plural nouns | `/v1/watches/{watchId}` |
| JSON fields and DynamoDB attributes | camelCase | `cycleSeq`, `ackSecretHash` |
| Enumerated values | UPPER_SNAKE_CASE | `ACK_OK`, `INCIDENT_OPEN` |
| Step Functions states | PascalCase | `PingSleeper1` |
| Error codes | UPPER_SNAKE_CASE | `ACK_STALE` |
| Rule identifiers | `CO-C#` critical, `CO-R#` scored, `CO-M#` mitigation, `CO-F#` floor, `FI-R#` fire | `CO-C1` |
| Action identifiers | `ACT_` prefix | `ACT_NO_FIRE_IN_SLEEPING_ROOM` |
| Question identifiers | `Q_` prefix | `Q_SOURCE_PRESENT` |
| Metric names | PascalCase, namespace `BandKamra` | `PushAccepted` |
| Configuration keys | SSM path `/bk/{env}/...` | `/bk/prod/watch/pingTimeoutSec` |
| Identifiers | ULID strings with a type prefix | `chk_01JFX...`, `wch_...`, `png_...` |
| Timestamps | ISO 8601 UTC with `Z` in storage and APIs; clients display Asia/Kolkata | `2026-12-18T17:00:00Z` |

# 1. Executive overview

Band Kamra is a phone-based household hazard-prevention assistant for Indian homes that use coal angithis, wood fires, kerosene or gas heaters, and gas geysers. Carbon monoxide (CO) from indoor combustion accumulates in closed rooms while people sleep and causes deaths every winter.

The system has these capabilities:

1. **Room check.** The user confirms a short room profile and photographs the room. A multimodal model on Amazon Bedrock extracts *observations only*. A deterministic, versioned rule engine combines them with the user-confirmed profile, classifies the observed hazard level and selects corrective actions from a fixed library. Results are shown in Hindi and English and spoken with pre-rendered Amazon Polly audio.
2. **Illustrative timeline.** For rooms with a combustion source, a deterministic model draws an illustrative comparison of build-up in a closed room versus a room with a 2-inch opening. It is labelled illustrative and provisional and never shows a CO value.
3. **After-fix check.** After following the actions, the user takes a verification photo. The same pipeline runs again; earlier hazards are carried forward until the photo or the user shows they are gone, and the before/after comparison never says "safe".
4. **NightWatch.** Periodic check-ins through the night, orchestrated by an AWS Step Functions Standard workflow. The sleeper confirms with one tap or a spoken code.
5. **Escalation.** If the sleeper does not confirm, the workflow escalates to family contacts, then to neighbourhood buddies, then to repeated alerts and emergency guidance, by Web Push and email. Alerted contacts open a live neighbour rescue card. A request for help at any point triggers an emergency broadcast.
6. **Shower mode.** A single timed check-in for gas-geyser bathrooms, using the same workflow.
7. **Demo mode.** Three preset rooms and a simulated clock with "Fast-forward to 2:00 AM" run the whole flow in under 60 seconds, isolated from real watches and real contacts.

**Central principle.** *The model sees. Deterministic code decides. Predefined rules guide. Workflow orchestration escalates.*

**Safety boundary.** Band Kamra is a visual hazard-prevention assistant. It is **not** a carbon monoxide detector, medical device, fire alarm or substitute for a certified CO alarm. It MUST NOT state or imply that a room is safe or that CO is absent.

**Key decisions.**

| Decision | Summary | Section |
|---|---|---|
| No agent framework in the room check | The room check is a fixed pipeline orchestrated in Python. Strands Agents is not used. | 6.3 |
| India-only inference, fail closed | Only Bedrock `in.` geographic inference profiles (Mumbai and Hyderabad) are permitted, enforced by IAM. If no compliant model is available, the room check falls back to a manual checklist; photos are never routed elsewhere. | 6.2 |
| Critical-hazard override | Critical combustion hazards are classified `CRITICAL` regardless of score; ventilation can never downgrade them. | 10 |
| Explicit acknowledgement semantics | `ACK_OK`, `ACK_HELP` and `ACK_TIMEOUT` with an actor and attestation matrix. `ACK_HELP` never resolves an incident. | 12.4 |
| Interruptible idle periods | The wait between check-ins is a callback task, so a help request during an idle period is handled immediately. | 12.2 |
| Explicit photo deletion | Photos are deleted by the application immediately after analysis; a sweeper and an S3 lifecycle rule are backstops. | 17 |
| No runtime speech synthesis | All voice output is pre-rendered from a fixed text library, so no model-generated text is ever spoken. | 6.4 |
| User-confirmed room profile | Room size, occupants and heating source enter the engine as user-confirmed facts with a defined precedence; they can raise but never hide a visually detected source. | 10.10 |
| Carry-forward on re-check | An after-fix photo cannot clear a hazard by simply not showing it; earlier sources stay present until shown removed or confirmed removed. | 10.11 |
| Illustrative, not measured | The vent timeline is a relative index from a provisional box model; no ppm, no "safe", and it never changes `coLevel`. | 11.7 |
| Demo isolation | Demo watches use a simulated clock, are flagged on every item and payload, and can alert only contacts explicitly marked as test contacts. | 12.12 |
| Token-scoped rescue card | Alerted contacts see address and room details through a single-purpose token that expires with the incident; the card never tells anyone to enter the room. | 12.13, 16.7 |
| Push plus email; SMS optional | Web Push and Amazon SES email; Amazon SNS SMS exists behind a disabled flag because Indian DLT registration is required. | 16.8 |

# 2. Product scope and non-goals

## 2.1 In scope

| ID | Capability | Description |
|---|---|---|
| S-01 | Account | Sign-up and sign-in with Amazon Cognito; profile with name, language, address and landmark. |
| S-02 | Contacts | Invite family contacts and buddies by single-use link; accept, list, remove. |
| S-03 | Alert channels | Register and remove Web Push subscriptions per device; opt in to email alerts (verified Cognito email); SMS optional and disabled by default (16.8). |
| S-04 | Room check (photo) | Photo upload, vision extraction, deterministic assessment, clarification questions, actions, audio. |
| S-04a | Room profile | Saved, user-confirmed room profiles: size class or dimensions, occupant count, heating sources, planned start time, primary buddy, location note (10.10). |
| S-04b | After-fix check | A verification photo linked to an earlier check, with carry-forward and comparison (10.11). |
| S-04c | Illustrative timeline | Closed versus 2-inch-opening comparison for rooms with a combustion source (11.7). |
| S-05 | Room check (manual) | Checklist-only assessment without a photo; also the fallback when no compliant model is available. |
| S-06 | Emergency guidance | A static screen reachable from every screen: leave the room, call 112, do not re-enter. |
| S-07 | NightWatch | Scheduled or immediate overnight check-ins with escalation. |
| S-08 | Shower mode | One timed check-in for gas-geyser use, with escalation. |
| S-09 | Help request | Sleeper or contact can raise `ACK_HELP` at any time during an active watch. |
| S-10 | Incident view and rescue card | Signed-in contacts see the incident view; alerted contacts also receive a token link to the neighbour rescue card, which shows address, room details, stage and instructions while an incident is open (12.13). |
| S-11 | Data deletion | Delete a single check, or delete the whole account and all data. |
| S-12 | Demo mode | For users in the Cognito group `demo`: three room presets, a simulated clock with fast-forward, compressed timeouts, and alerts only to test contacts (12.12). |
| S-13 | Check-in methods | Tap in the app, tap the notification action, or say a spoken code in bedside mode (12.14). |

## 2.2 Non-goals

| ID | Non-goal | Consequence for the implementation |
|---|---|---|
| NG-01 | CO detection or measurement | No feature may claim to detect or measure CO. |
| NG-02 | Medical diagnosis | Symptom handling is limited to static emergency guidance (S-06). |
| NG-03 | Hardware sensors | No device integration. |
| NG-04 | Telephone calls; SMS by default | No Amazon Connect and no voice calls. SMS is an optional channel that is disabled unless DLT registration is complete (16.8); nothing depends on it. The app offers `tel:` links that the user dials. |
| NG-05 | Automatic emergency-service dispatch | The system never contacts 112 or any authority. |
| NG-06 | Native mobile apps | Installable PWA only. |
| NG-07 | People detection | The vision contract has no person-related fields. |
| NG-08 | Languages other than Hindi and English | — |
| NG-09 | Processing outside India | No global or non-Indian inference profile is configured or permitted. |
| NG-10 | Multi-region deployment | Single region, `ap-south-1`. |
| NG-11 | Guaranteed notification delivery | Web Push, email and SMS are best effort; the system never assumes a person received an alert. |
| NG-12 | CO concentration estimates | The timeline (11.7) is a relative illustration; no feature shows ppm, mg/m³ or exposure doses. |
| NG-13 | Telling bystanders to enter | No text instructs anyone to enter a room suspected of containing CO or gas (12.13). |
| NG-14 | Gesture-only check-in | Shake or motion gestures are not a check-in method. |

# 3. Functional and non-functional requirements

## 3.1 Functional requirements

| ID | Requirement |
|---|---|
| FR-01 | The system MUST accept one JPEG photo per room check, between 1 KB and 3 MB (3,145,728 bytes), with the long edge at most 1,568 px. |
| FR-02 | The system MUST extract observations using only the vision contract in section 9. |
| FR-03 | The system MUST compute the assessment using only the rule engine in section 10; no model output other than the validated observation may influence it. |
| FR-04 | If any critical rule fires, the response MUST carry `coLevel = CRITICAL` in the same response, even when clarification questions are pending. |
| FR-05 | Every assessment response MUST include the four mandatory disclaimers (section 11.3). |
| FR-06 | User answers MAY change facts only as permitted by the evidence-precedence table (section 10.3). |
| FR-07 | A watch MUST require at least one accepted contact. |
| FR-08 | A user MUST NOT have more than one non-terminal watch. |
| FR-09 | An unanswered check-in MUST escalate on the configured timeouts without any action from the sleeper's device. |
| FR-10 | `ACK_HELP` from any permitted actor MUST trigger an emergency broadcast and MUST NOT resolve an incident. |
| FR-11 | A stale acknowledgement MUST NOT change the state of a newer cycle. |
| FR-12 | Cancelling a watch MUST stop the workflow and notify contacts who were alerted during the open cycle. |
| FR-13 | The photo MUST be deleted by the application immediately after analysis completes or fails. |
| FR-14 | Account deletion MUST remove all user-owned data within the bounds in section 17. |
| FR-15 | Room-profile values MUST enter the engine only as facts with `origin = PROFILE` under the precedence in 10.10; they MUST NOT remove a `VISUAL_DETECTED` source. |
| FR-16 | An after-fix check MUST carry forward every combustion source that was present in the parent check until it is visually shown outside or inactive, or the user confirms it was removed (10.11). |
| FR-17 | The comparison of an after-fix check MUST NOT use the words "safe" or "fixed"; its best outcome is "lower observed risk". |
| FR-18 | The illustrative timeline MUST be computed only by the versioned model in 11.7, MUST carry `illustrative = true`, MUST NOT expose any concentration unit, and MUST NOT influence `coLevel`. |
| FR-19 | Demo watches MUST NOT notify any contact that is not marked as a test contact, and MUST NOT send SMS. |
| FR-20 | Every demo item, execution input and notification MUST carry `demo = true`, and demo items MUST expire within 24 h. |
| FR-21 | The rescue card MUST show the address only while the contact's incident is open and MUST NOT instruct anyone to enter the room. |
| FR-22 | A rescue-card `ACK_OK` MUST carry an attestation; a rescue-card `ACK_HELP` MUST NOT resolve the incident. |
| FR-23 | Email alerts MUST contain no address, assessment detail or room photo. |
| FR-24 | Every check-in MUST be possible by a single tap; the spoken code is an optional alternative. |

## 3.2 Non-functional requirements

| ID | Property | Requirement | Measured by |
|---|---|---|---|
| NFR-01 | Analysis latency | `POST /v1/checks/{checkId}/analyze`: p50 ≤ 8 s, p95 ≤ 15 s, hard limit 28 s | `AnalyzeLatencyMs` |
| NFR-02 | Check-in dispatch | Push request issued within 20 s of the scheduled check time | `CheckInDispatchDelayMs` |
| NFR-03 | Escalation timing (real mode, defaults) | Family alert dispatched ≤ 330 s after the first ping; buddy alert ≤ 540 s | Step Functions history |
| NFR-04 | Data residency | All stored data in `ap-south-1`; inference only through `in.` profiles (`ap-south-1`, `ap-south-2`) | IAM policy, audit field `modelInvocation.residency` |
| NFR-05 | Photo deletion | Deleted by the application within 60 s of analysis completion; abandoned uploads within 2 h; lifecycle backstop (section 17) | `PhotoDeleteLagSec` |
| NFR-06 | Availability | Best effort, single region; no RPO/RTO commitment | — |
| NFR-07 | Determinism | Same observation, answers and rules version MUST produce an identical assessment | Engine test vectors |
| NFR-08 | Accessibility | Primary actions ≥ 56 px touch targets; text contrast ≥ 4.5:1; every spoken string also shown as text | UI review |
| NFR-09 | Cost | Estimated under ₹1 per user per normal night (estimate, not a guarantee; section 21) | Cost Explorer tags |
| NFR-10 | Demo flow | From analyze request of a preset to the first buddy alert accepted by the push service: ≤ 60 s at p95 with the default demo timing profile | `DemoFlowDurationSec` |
| NFR-11 | Timeline determinism | Same inputs and model version MUST produce byte-identical series | Timeline test vectors (11.7.6) |
| NFR-12 | Rescue card freshness | Stage and status on the card no more than 15 s old while the page is open | Client poll interval 10 s |

# 4. Design principles

| # | Principle | Binding consequence |
|---|---|---|
| P1 | The model sees | Bedrock returns only enumerated observations with confidence values. It produces no levels, scores, advice or prose used by the product. |
| P2 | Deterministic code decides | Classification is a pure function of (observation, answers, declared sources, rules version). |
| P3 | Predefined rules guide | Every user-facing action and sentence comes from a versioned, reviewed text library. |
| P4 | Workflow orchestration escalates | Escalation timing lives in Step Functions; no device timer or polling loop is relied on. |
| P5 | Absence of evidence is not evidence of absence | `NOT_OBSERVED` never counts as "absent"; the lowest level is "lower observed risk". |
| P6 | Fail towards caution | Unknown values resolve to the more hazardous interpretation for classification. |
| P7 | Fail closed on residency | If no India-resident model is available, no photo is sent anywhere else. |
| P8 | Never stall escalation | Every waiting state has a timeout, and every task failure routes to the next escalation stage. |
| P9 | Dispatch is not receipt | Push acceptance, observed delivery and human acknowledgement are recorded separately; only human acknowledgement changes incident state. |
| P10 | Minimum data | Photos are transient; addresses are encrypted at field level and revealed only during open incidents. |
| P11 | Illustrative is not measured | Model-like visuals are relative, labelled, versioned and never feed classification. |
| P12 | Demo is never real | Demo state is flagged, short-lived and cannot reach a real contact or SMS. |
| P13 | Bystanders stay outside | Every contact-facing instruction keeps the reader outside the affected room. |

# 5. Complete system architecture

<!-- fig:architecture -->
```mermaid
flowchart LR
  subgraph Phones["Phones (PWA)"]
    SP[Sleeper phone]
    FP[Family phone]
    BP[Buddy phone, rescue card]
  end
  AMP[Amplify Hosting]
  COG[Cognito user pool]
  API[API Gateway HTTP API /v1]
  subgraph Lambdas
    LC[api-checks]
    LW[api-watches]
    LA[api-acks]
    LU[api-account]
    LR[api-rescue]
    LN[wf-notifier]
    LS[wf-steps]
    LM[maint-sweeper]
  end
  BR[Bedrock in. profiles]
  S3P[(S3 photos)]
  DDB[(DynamoDB BandKamra)]
  SCH[EventBridge Scheduler]
  SFN[Step Functions NightWatch]
  EVB[EventBridge rule: execution status]
  DLQ[(SQS scheduler DLQ)]
  PUSH[Web Push services]
  SES[Amazon SES email]
  SMS[SNS SMS, optional, off]
  KMS[KMS key]
  SSM[SSM Parameter Store]
  CW[CloudWatch]
  SP --> AMP
  SP --> API
  FP --> API
  BP --> API
  API -. JWT .-> COG
  API --> LC & LW & LA & LU & LR
  SP -- presigned POST --> S3P
  LC --> S3P
  LC --> BR
  LC --> DDB
  LW --> SCH
  LW --> SFN
  SCH --> SFN
  SCH -. failed .-> DLQ
  SFN --> LN & LS
  LN --> PUSH
  LN --> SES
  LN -. disabled .-> SMS
  PUSH --> SP & FP & BP
  SES --> FP & BP
  SES -. events .-> EVB2[EventBridge rule: SES events] --> LU
  LA --> SFN
  LA --> DDB
  LN --> DDB
  LS --> DDB
  SFN --> EVB --> LS
  LM --> S3P
  LU --> DDB
  LR --> DDB
  LR --> SFN
```

## 5.1 Component responsibility matrix

| Component | Responsibility | Owns (writes) | Reads | Never does |
|---|---|---|---|---|
| PWA (Amplify Hosting) | UI, camera capture and re-encoding, push subscription, service worker, bundled text library and voice clips, audio playback | Nothing server-side | API | Computes risk; stores photos locally after upload |
| Cognito user pool | Identity, JWT issuance, verified email, group `demo` | Users | — | Stores addresses or contacts |
| API Gateway HTTP API | Routing, JWT authorization, CORS, throttling | — | — | Business logic |
| `api-checks` | Room-check lifecycle, room profiles, after-fix checks, vision invocation, rule engine, timeline model, photo deletion, quota | `CHECK`, `ROOM`, `QUOTA` | `PROFILE`, `CONTACT` | Sends notifications |
| `api-watches` | Watch create, cancel, status, help request, incident view and closure, demo presets, demo start, fast-forward and reset | `WATCH`, `ACTIVEWATCH`, `ACK` (help, cancel), `CYCLE` (cancel) | `CONTACT`, `CYCLE`, `CURRENT`, `CHECK`, `ROOM` | Sends push directly |
| `api-acks` | Acknowledgement intake, authentication by JWT or ack secret, idempotency, callback to Step Functions | `ACK`, `CYCLE` (resolution fields), `PING` (`secretUsedAt`) | `PING`, `WATCH`, `CURRENT`, `CONTACT` | Advances escalation by itself |
| `api-account` | Profile, alert channels, invites, contacts (including test-contact flag), push subscriptions, delivery receipts, SES event intake, public config, account deletion | `PROFILE`, `INVITE`, `CONTACT`, `PUSHSUB`, `DELIVERY` (receipt and email-event fields) | — | — |
| `api-rescue` | Rescue-card view and rescue-card acknowledgements, authenticated by rescue token | `ACK`, `CYCLE` (resolution fields), `RESCUE` (`lastViewedAt`) | `RESCUE`, `WATCH`, `CYCLE`, `CURRENT`, `PROFILE`, `CHECK`, `ROOM` | Accepts JWTs; returns data after the token's incident closes beyond status |
| `wf-notifier` | Callback-task notification dispatch, token registration, dedupe, push and email sending, rescue-token issue, subscription pruning | `CURRENT`, `PING`, `SENT`, `DELIVERY`, `RESCUE`, `PUSHSUB` (delete) | `WATCH`, `CYCLE`, `CONTACT`, `PUSHSUB`, `PROFILE` | Changes cycle status; sends SMS while `alerts/sms/enabled = false`; contacts a non-test contact for a demo watch |
| `wf-steps` | Non-notification workflow tasks, idle-wait registration, simulated-clock fast-forward, execution reconciliation | `WATCH`, `CYCLE`, `CURRENT`, `ACTIVEWATCH` | All watch entities | Sends push (delegates to `wf-notifier`) |
| `maint-sweeper` | Deletes orphaned photos; fails scheduled watches that never started | `CHECK` (`photoDeletedAt`), `WATCH` (`FAILED`) | `GSI3` | — |
| Step Functions `NightWatch` | Orchestrates watch timing, cycles, escalation | Execution history | — | Stores personal data in state beyond ids |
| EventBridge Scheduler | Starts scheduled watches; runs the sweeper | — | — | — |
| EventBridge rule (execution status) | Routes NightWatch terminal status changes to `wf-steps:reconcileExecution` | — | — | — |
| Amazon SES | Email alerts to contacts who opted in; configuration set publishes delivery, bounce and complaint events to the default event bus | — | — | Receives address, photo or assessment detail |
| EventBridge rule (SES events) | Routes SES `Delivery`, `Bounce`, `Complaint` events for configuration set `bk-{env}` to `api-account:sesEvent` | — | — | — |
| Amazon SNS (SMS, optional) | Transactional SMS to Indian numbers using DLT entity and template ids; disabled by default | — | — | Used for demo watches |
| SQS `bk-{env}-scheduler-dlq` | Holds failed scheduled starts | — | — | — |
| Amazon Bedrock | Vision extraction through `in.` profiles | — | — | Receives anything other than the photo and fixed instructions |
| Amazon Polly | Offline rendering of the fixed text library to MP3 | — | — | Runs at request time |
| S3 `photos` | Transient photo storage | — | — | Versioning (disabled) |
| DynamoDB `BandKamra` | All application state | — | — | — |
| KMS key `alias/bk-{env}` | Table encryption, field encryption of addresses, SSM SecureString | — | — | — |
| SSM Parameter Store | Central configuration and VAPID private key | — | — | — |
| CloudWatch | Logs, metrics, alarms, dashboard, X-Ray traces | — | — | Receives photos, addresses or secrets |

# 6. AWS services and technology decisions

## 6.1 Service decisions

| Service | Decision | Rationale | Status |
|---|---|---|---|
| Amazon Bedrock | Converse API with forced tool use for structured output | Structured output with enumerated fields is supported for Claude Haiku 4.5 | Verified (model card) |
| Claude Haiku 4.5 | Primary vision model via `in.anthropic.claude-haiku-4-5-20251001-v1:0` | Image input supported; `in.` profile routes only between `ap-south-1` and `ap-south-2` | Verified |
| Claude Sonnet 5 | Secondary model via `in.anthropic.claude-sonnet-5` | Same residency; used only when the primary fails | Profile ID **[UNVERIFIED]**: taken from an AWS blog code sample; image support not confirmed |
| Amazon Nova 2 Lite | **Not used** | Available to Mumbai only through the Global profile, which can process data outside India | Verified (model card); excluded by NG-09 |
| Strands Agents | **Not used** | See 6.3 | Decision |
| Amazon Polly | Offline clip rendering, voice Kajal, Neural engine, `hi-IN` | Kajal is bilingual Hindi and Indian English; Neural is available in `ap-south-1` | Verified |
| AWS Lambda | Python 3.12, arm64 | Managed, pay-per-use | — |
| Step Functions Standard | `NightWatch` with `.waitForTaskToken` callbacks | Long waits, exactly-once state transitions, callback pattern, auditable history | — |
| EventBridge Scheduler | One-time `at()` schedules for watch start; one `rate(15 minutes)` schedule for the sweeper | Native Step Functions target; `ActionAfterCompletion: DELETE`; retry policy and DLQ | Verified (AWS blog and docs) |
| DynamoDB | One on-demand table, 3 GSIs, TTL, PITR | Single-digit-ms access, conditional writes, transactions | — |
| S3 | One bucket for photos, versioning disabled | Presigned POST with size and type conditions | Lifecycle timing verified as asynchronous |
| Cognito | User pool with email or phone sign-in, JWT authorizer | Standard identity for HTTP APIs | — |
| API Gateway HTTP API | JWT authorizer, per-route throttling | Lower cost and latency than REST API; 30 s integration limit respected | 30 s limit from general knowledge **[UNVERIFIED]** |
| Amplify Hosting | Static PWA hosting with branch builds | HTTPS, CDN, CI from the repository | — |
| CloudWatch and X-Ray | Logs, metrics (EMF), alarms, traces | Native | — |
| KMS | One customer-managed key per environment | Table SSE, address field encryption, SecureString | — |
| SSM Parameter Store | Central configuration | Versioned parameters, cached by Lambdas | — |
| AWS SAM | Single template for all backend resources | Infrastructure as code, one-command deploy | — |
| SQS | One standard queue as Scheduler dead-letter queue | Required to observe failed scheduled starts | — |
| Amazon SES (API v2) | Email alerts from a verified domain identity in `ap-south-1`; configuration set `bk-{env}` with an EventBridge event destination | SES is offered in `ap-south-1`; email gives contacts a second channel that does not depend on browser push support | Verified (SES endpoints list; EventBridge destination docs). Sandbox limits verified: verified recipients only, 200 messages per 24 h, 1 per second, per Region |
| Amazon SNS SMS | Optional channel, flag `alerts/sms/enabled` (default `false`) | India local routes require DLT entity id, template id and an exact template match | DLT requirement verified (AWS End User Messaging SMS docs); SNS attribute names **[UNVERIFIED]** (U15) |
| Browser Web Speech API | Optional spoken-code check-in on the client | No backend speech processing; recognition happens in the browser | Behaviour and residency of browser recognition **[UNVERIFIED]** (U16) |
| Screen Wake Lock API | Keeps the screen on in bedside mode | Allows hands-free check-in while the app is open | Browser support **[UNVERIFIED]** (U16) |

## 6.2 Model routing and residency policy

The residency policy is `INDIA_ONLY`. It is the only supported value.

1. `api-checks` invokes the model chain in order: `model.primary`, then `model.secondary` (SSM). Both MUST be `in.` inference profiles.
2. The Lambda execution role grants `bedrock:InvokeModel` and `bedrock:Converse` only on the two `in.` inference-profile ARNs in `ap-south-1`, and on the corresponding foundation-model ARNs in `ap-south-1` and `ap-south-2` with the condition `bedrock:InferenceProfileArn` equal to those profile ARNs. Any other profile is denied by IAM, so misconfiguration fails closed.
3. On startup the handler validates that both configured IDs begin with `in.`; otherwise it raises `CONFIG_INVALID` and the analyze endpoint returns `MODEL_UNAVAILABLE`.
4. There is no runtime availability probe. Availability is determined by the call result.
5. If both models fail (section 9.6), the check is marked `FAILED` with `failureReason = MODEL_UNAVAILABLE`, the photo is deleted, and the client offers the manual checklist (`POST /v1/checks/manual`).
6. Every analysis records `modelInvocation` audit metadata (section 15.3): model id, inference-profile ARN, `residency = "IN"`, attempt list with error classes, AWS request ids and latency.

A geographically different fallback with user consent is explicitly out of scope for v3.x. Introducing one requires a new version of this document. Demo presets (12.12) use the same model chain and the same residency policy; there is no recorded or cached model output.

## 6.3 Why the room check does not use an agent framework

The room-check pipeline is fixed: validate upload, call the vision model once with a forced output tool, validate, assess, select questions and actions. No step requires the model to choose tools, plan, or loop. An agent framework would add a model-controlled control flow to a safety-relevant path, extra model calls and latency, and a larger deployment package, while P1 to P3 already forbid the model from deciding anything. The pipeline is therefore plain Python orchestration in `api-checks`. The v3.1 additions (room profile, after-fix comparison, timeline, demo presets) are also fixed, deterministic steps and do not change this decision. Strands Agents is not a dependency of v3.1.

## 6.4 Voice output

All user-facing text and speech come from a fixed text library (`textlib/hi.json`, `textlib/en.json`; identifiers in section 11). The library is versioned with the frontend (`textLibVersion`). A build-time tool renders every Hindi entry with Polly (`VoiceId=Kajal`, `Engine=neural`, `LanguageCode=hi-IN`, `OutputFormat=mp3`, `SampleRate=24000`) to `frontend/public/clips/hi/{textId}.{contentHash8}.mp3` and writes `frontend/public/clips/manifest.json` (`textId` → file path). Clips ship with the PWA and are precached by the service worker, so check-in screens can play audio offline. API responses carry only text identifiers; the client resolves text and audio locally. If a clip is missing, the client shows text only. There are no runtime Polly calls and no voice bucket.

# 7. Component specifications

## 7.1 Common Lambda baseline

| Setting | Value |
|---|---|
| Runtime | Python 3.12, `arm64` |
| Libraries | AWS Lambda Powertools for Python (logger, tracer, metrics, parameters, idempotency is **not** used; idempotency is implemented with DynamoDB conditional writes as specified), `boto3`, `jsonschema`, `pywebpush` (`wf-notifier` only), `python-ulid` |
| Tracing | X-Ray active |
| Log retention | 14 days |
| Configuration | Loaded from SSM path `/bk/{env}/` with Powertools parameters, cached 300 s (section 19.4) |
| Shared code | Layer `bk-shared`: `auth.py`, `db.py`, `errors.py`, `config.py`, `ids.py`, `push.py`, `email.py`, `acks.py` (shared acknowledgement processing, 12.9), `textlib_ids.py`, `engine/`, `timeline/`, `presets/` |
| Common environment | `ENV`, `TABLE_NAME`, `CONFIG_PATH=/bk/{env}/`, `KMS_KEY_ARN`, `POWERTOOLS_SERVICE_NAME`, `POWERTOOLS_METRICS_NAMESPACE=BandKamra`, `LOG_LEVEL=INFO` |
| Error envelope | Section 14.2 |

## 7.2 Function specifications

| Function | Trigger | Memory / timeout | Reserved concurrency | Extra environment | Operations |
|---|---|---|---|---|---|
| `api-checks` | HTTP API routes `/v1/checks*`, `/v1/rooms*` | 1,024 MB / 28 s | 50 | `PHOTO_BUCKET` | createCheck, analyzeCheck, answerCheck, manualCheck, createAfterFixCheck, getCheck, listChecks, deleteCheck, getTimeline, putRoom, listRooms, deleteRoom |
| `api-watches` | `/v1/watches*`, `/v1/demo/*` | 256 MB / 10 s | 50 | `STATE_MACHINE_ARN`, `SCHEDULER_GROUP`, `SCHEDULER_ROLE_ARN`, `SCHEDULER_DLQ_ARN`, `PHOTO_BUCKET` | createWatch, getActiveWatch, getWatch, cancelWatch, requestHelp, getIncident, closeIncident, listDemoPresets, startDemo, fastForwardDemo, resetDemo |
| `api-acks` | `/v1/acks` | 256 MB / 10 s | 100 | — | submitAck |
| `api-rescue` | `/v1/rescue`, `/v1/rescue/acks` (no gateway authorizer) | 256 MB / 10 s | 50 | — | getRescueCard, submitRescueAck |
| `api-account` | `/v1/me*`, `/v1/invites*`, `/v1/contacts*`, `/v1/watching`, `/v1/push/*`, `/v1/config/public`; EventBridge rule (SES events) | 256 MB / 15 s | 50 | `PHOTO_BUCKET`, `STATE_MACHINE_ARN`, `USER_POOL_ID` | profile, alert channels, invites, contacts, test-contact flag, push subscriptions, receipts, sesEvent, public config, deleteAccount |
| `wf-notifier` | Step Functions task (callback and plain) | 512 MB / 20 s | 100 | `VAPID_PRIVATE_KEY_PARAM`, `VAPID_SUBJECT`, `SES_CONFIGURATION_SET`, `SES_FROM_ADDRESS`, `APP_BASE_URL` | notify (callback), broadcast (plain) |
| `wf-steps` | Step Functions task; EventBridge rule (execution status) | 256 MB / 10 s | 100 | `STATE_MACHINE_ARN` | initWatch, nextCheck, registerIdleWait, applyFastForward, startCycle, openIncident, recordCheckInOk, resolveCycle, markHelpRequested, prepareRealert, escalationExhausted, registerClosureWait, closeCycle, completeWatch, handleSystemFailure, reconcileExecution |
| `maint-sweeper` | EventBridge Scheduler `rate(15 minutes)` | 256 MB / 60 s | 1 | `PHOTO_BUCKET`, `NOTIFIER_FUNCTION_ARN` | sweepOrphanPhotos, failOverdueScheduledWatches |

## 7.3 IAM permission boundaries

Each function has its own role. Table permissions are restricted with `dynamodb:LeadingKeys` only where the key prefix is fixed by the caller; otherwise table-level access is limited to the actions listed.

| Role | Allowed actions | Resources |
|---|---|---|
| `api-checks` | `s3:GetObject`, `s3:DeleteObject` | `arn:aws:s3:::bk-{env}-photos-{account}/u/*` |
| | `bedrock:InvokeModel`, `bedrock:Converse` | Inference profiles `arn:aws:bedrock:ap-south-1:{account}:inference-profile/in.anthropic.claude-haiku-4-5-20251001-v1:0` and the configured secondary `in.` profile |
| | `bedrock:InvokeModel`, `bedrock:Converse` with condition `bedrock:InferenceProfileArn` ∈ the two profile ARNs | Foundation-model ARNs of both models in `ap-south-1` and `ap-south-2` |
| | `dynamodb:GetItem`, `PutItem`, `UpdateItem`, `Query`, `DeleteItem`, `TransactWriteItems` | Table and `GSI3` |
| | `kms:Decrypt`, `kms:GenerateDataKey` | Environment key |
| `api-watches` | `scheduler:CreateSchedule`, `scheduler:DeleteSchedule`, `scheduler:GetSchedule` | Schedule group `bk-{env}` |
| | `iam:PassRole` | Scheduler execution role only |
| | `states:StartExecution`, `states:StopExecution`, `states:DescribeExecution`, `states:SendTaskSuccess` | `NightWatch` state machine and its executions |
| | DynamoDB read/write as above; `kms:Decrypt`, `kms:Encrypt` | Table, GSIs; key |
| `api-acks` | `states:SendTaskSuccess` | `*` (see U12) |
| | DynamoDB `GetItem`, `Query`, `PutItem`, `UpdateItem`, `TransactWriteItems` | Table |
| `api-rescue` | `states:SendTaskSuccess` | `*` (see U12) |
| | DynamoDB `GetItem`, `Query`, `PutItem`, `UpdateItem`, `TransactWriteItems`; `kms:Decrypt` | Table; key |
| `api-account` | DynamoDB full item access (no table management); `s3:DeleteObject`, `s3:ListBucket` (prefix `u/{sub}/`); `states:StopExecution`; `scheduler:DeleteSchedule`; `cognito-idp:AdminDeleteUser`; `kms:Encrypt`, `kms:Decrypt` | Table, bucket, state machine, schedule group, user pool, key |
| `wf-notifier` | DynamoDB `GetItem`, `Query`, `PutItem`, `UpdateItem`, `DeleteItem`, `BatchGetItem`; `ssm:GetParameter` with decryption; `kms:Decrypt`; `states:SendTaskSuccess`, `states:SendTaskFailure` | Table; `/bk/{env}/push/vapidPrivateKey`; key |
| | `ses:SendEmail` with condition `ses:FromAddress` = the configured sender | Domain identity and configuration set `bk-{env}` |
| | `sns:Publish` (granted only when the stack parameter `EnableSms = true`; absent otherwise) | `*` (phone-number publishing has no topic ARN) |
| `wf-steps` | DynamoDB read/write; `states:SendTaskSuccess`; `lambda:InvokeFunction` (asynchronous) on `wf-notifier` for broadcasts from `reconcileExecution` | Table; `wf-notifier` |
| `maint-sweeper` | `dynamodb:Query` on `GSI3`, `UpdateItem`, `TransactWriteItems`; `s3:DeleteObject`; `lambda:InvokeFunction` (asynchronous) on `wf-notifier` | Table; photos bucket; `wf-notifier` |
| `NightWatch` state machine | `lambda:InvokeFunction` on `wf-notifier` and `wf-steps`; CloudWatch Logs delivery; X-Ray | — |
| Scheduler execution role | `states:StartExecution` on `NightWatch`; `lambda:InvokeFunction` on `maint-sweeper`; `sqs:SendMessage` on the DLQ | — |

## 7.4 Room-check orchestration (`api-checks.analyzeCheck`)

Plain Python, no agent framework. Steps:

0. The check was created with its room profile snapshot (`roomProfile`, 10.10) and, for an after-fix check, `parentCheckId` and the parent's carried facts (10.11).
1. Load `CHECK` (owner = caller). If `status` is `NEEDS_CLARIFICATION`, `COMPLETE` or `FAILED`, return the stored result (idempotent). If `ANALYZING` and `analysisStartedAt` is less than 30 s ago, return `409 CHECK_STATE_CONFLICT`; if 30 s or more ago, mark the check `FAILED` (`ANALYSIS_TIMEOUT`), delete the photo, and return the failed `CheckView`. Otherwise require `status = CREATED`.
2. `HeadObject` on the photo; if missing, return `409 PHOTO_NOT_UPLOADED` without changing state. Content type must be `image/jpeg` and size within FR-01, else the check fails with `failureReason = PHOTO_INVALID`.
3. Conditional update `status CREATED → ANALYZING` with `analysisStartedAt`.
4. `GetObject` bytes; verify JPEG magic bytes `FF D8 FF`.
5. Invoke the model chain (section 9.6) with a 24 s total budget.
6. Validate the output (section 9.5).
7. `DeleteObject` on the photo (always, success or failure); set `photoDeletedAt`; remove the `GSI3` attributes.
8. Run the rule engine (section 10) with the check's `roomUse`, `declaredSources`, `roomProfile`, `carriedFacts` and no answers.
9. Select questions (section 10.7) and actions (section 11.2).
10. If the check has a parent, compute the comparison (10.11).
11. If the assessment has a present CO-domain fact, compute the illustrative timeline (11.7) and store it with its model version.
12. Write `CHECK` with `status = NEEDS_CLARIFICATION` (questions present) or `COMPLETE`, plus `observation`, `facts`, `assessment`, `comparison`, `timeline`, `modelInvocation`, `rulesVersion`.
13. Return the assessment response (section 14.4). After an answer round, steps 8 to 12 are repeated with the answers.

## 7.5 Frontend specification

| Area | Specification |
|---|---|
| Stack | Vite, React, TypeScript; Workbox service worker; web app manifest (`display: standalone`, `orientation: portrait`) |
| Auth | Amplify JS Auth against the Cognito user pool (SRP sign-in). The ID token is sent as `Authorization: Bearer <idToken>`. Refresh token validity 90 days. |
| Text and audio | Bundled `textlib/hi.json`, `textlib/en.json`, `clips/manifest.json`, `clips/hi/*.mp3`; all precached |
| Camera | `<input type="file" accept="image/jpeg,image/png,image/heic" capture="environment">`; decode, draw to canvas with long edge ≤ 1,568 px, re-encode JPEG quality 0.8. Re-encoding removes EXIF, including GPS. |
| Upload | Presigned POST from `POST /v1/checks`; multipart form with returned fields; then `POST /v1/checks/{checkId}/analyze` |
| Emergency guidance | Route `/emergency`, reachable from a persistent button on every screen; works offline |
| Routes | `/`, `/rooms`, `/rooms/:roomId`, `/check`, `/checks/:checkId`, `/checks/:checkId/after-fix`, `/checks/manual`, `/watch`, `/watch/:watchId`, `/bedside`, `/checkin/:pingId`, `/incident/:watchId`, `/r` (rescue card; token in the URL fragment), `/people`, `/invite/:code`, `/settings`, `/demo`, `/emergency` |
| Room profile | Form before the camera step: size class (S/M/L) or dimensions, occupants, heating sources, planned start time, primary buddy, location note; saved profiles offered for reuse (10.10) |
| Timeline | Two-line chart (closed, 2-inch opening) over the stored series, scrubbable by time with the planned start time and 2:00 AM marked; caption, legend and disclaimers from 11.7.5 always visible; no y-axis unit |
| After-fix | From a result screen, "I have fixed it, check again" opens the camera with the parent's profile; the result screen shows the comparison card (10.11) |
| Bedside mode | `/bedside` keeps the screen on with the Screen Wake Lock API where available, shows the next check time, and receives check-ins from the service worker (7.6) for tap or spoken-code check-in (12.14) |
| Rescue card | `/r` reads the token from `location.hash`, removes it from the address bar with `history.replaceState`, keeps it in memory only, and polls `GET /v1/rescue` every 10 s (12.13) |
| Demo | `/demo` is shown only to group `demo`; a persistent "DEMO, not a real alert" banner on every screen while a demo watch exists; simulated clock shown beside real time (12.12) |
| Configuration | `VITE_API_BASE_URL`, `VITE_USER_POOL_ID`, `VITE_USER_POOL_CLIENT_ID`, `VITE_VAPID_PUBLIC_KEY`, `VITE_ENV` |
| Secrets in browser storage | IndexedDB store `bk` holds `pendingAcks` (for retry) and, if the user enabled it, the spoken code word (never sent to the server); ack secrets are never persisted beyond the notification payload and the retry queue; rescue tokens are never persisted |

## 7.6 Service worker behaviour

| Event | Behaviour |
|---|---|
| `push` | Parse payload (section 14.6). If `kind = CHECKIN` and a `/bedside` client is open and visible, `postMessage({type: "CHECKIN", payload})` to it as well. If `demo = true`, prefix the title with `TXT_DEMO_PREFIX`. Call `showNotification(title, {body, tag: watchId, renotify: true, requireInteraction: true, vibrate: [400,200,400,200,400], data: payload, actions})`. For sleeper check-ins, `actions = [{action: "ACK_OK", title: <TXT_BTN_IM_OK>}, {action: "ACK_HELP", title: <TXT_BTN_NEED_HELP>}]`. Then `POST /v1/push/receipts` with `deliveryId` and `receiptToken` (best effort, no retry). |
| `notificationclick` with action `ACK_OK` or `ACK_HELP` (sleeper payloads only) | `POST /v1/acks` with `pingId`, `outcome`, `attestation: SELF`, `ackSecret`, header `Idempotency-Key: {pingId}:{outcome}`. On network failure, store in `pendingAcks` and register Background Sync tag `bk-acks` where supported; also open `/checkin/:pingId`. |
| `notificationclick` (body) | Focus or open `payload.url`. |
| `sync` (`bk-acks`) | Replay `pendingAcks`; drop entries older than 6 h. |
| `pushsubscriptionchange` | Re-subscribe with the VAPID public key and `POST /v1/push/subscriptions` with the previous `subId` in `replacesSubId`. |

# 8. End-to-end sequence diagrams

## 8.1 Room check with a critical hazard

<!-- fig:seq-roomcheck -->
```mermaid
sequenceDiagram
  participant P as Phone
  participant A as API Gateway
  participant C as api-checks
  participant S as S3 photos
  participant B as Bedrock (in.)
  participant D as DynamoDB
  P->>A: POST /v1/checks
  A->>C: createCheck (JWT claims)
  C->>D: Update QUOTA, Put CHECK (CREATED)
  C-->>P: 201 checkId + presigned POST
  P->>S: POST photo (≤ 3 MB, image/jpeg)
  P->>C: POST /v1/checks/{id}/analyze
  C->>S: HeadObject
  C->>D: CHECK CREATED → ANALYZING
  C->>S: GetObject
  C->>B: Converse, forced tool report_observations
  B-->>C: toolUse input (vision.v1)
  C->>C: validate schema + semantics
  C->>S: DeleteObject photo
  C->>C: rule engine: CO-C1 fires → CRITICAL
  C->>D: Put CHECK (NEEDS_CLARIFICATION, assessment)
  C-->>P: 200 coLevel CRITICAL + questions + actions
  P->>P: show critical banner before questions
```

## 8.2 Normal check-in

<!-- fig:seq-checkin -->
```mermaid
sequenceDiagram
  participant W as NightWatch
  participant T as wf-steps
  participant N as wf-notifier
  participant D as DynamoDB
  participant X as Push service
  participant P as Sleeper phone
  participant K as api-acks
  W->>T: registerIdleWait (token, timeout = seconds to check)
  T->>D: CURRENT = IDLE token
  W->>W: idle task times out (IDLE_ELAPSED) → StartCycle
  W->>N: notify SLEEPER_PING_1 (token)
  N->>D: Put SENT, PING, CURRENT
  N->>X: Web Push (TTL, Urgency high, Topic)
  X-->>N: 201 accepted
  X->>P: deliver (best effort)
  P->>K: POST /v1/acks ACK_OK (ackSecret)
  K->>D: Transact: Put ACK, Update CYCLE → RESOLVED_OK, mark secret used
  K->>W: SendTaskSuccess(CURRENT token, ACK_OK)
  W->>T: recordCheckInOk → nextCheck
```

## 8.3 Missed check-in, escalation, buddy confirms

<!-- fig:seq-escalation -->
```mermaid
sequenceDiagram
  participant W as NightWatch
  participant N as wf-notifier
  participant T as wf-steps
  participant D as DynamoDB
  participant F as Family phone
  participant B as Buddy phone
  participant K as api-acks
  W->>N: notify SLEEPER_PING_1
  W->>W: States.Timeout (ACK_TIMEOUT)
  W->>T: openIncident (CYCLE → INCIDENT_OPEN)
  W->>N: notify SLEEPER_PING_2
  W->>W: States.Timeout
  W->>N: notify FAMILY
  N->>F: push incident alert (no address in payload)
  W->>W: States.Timeout
  W->>N: notify BUDDY
  N->>B: push knock-now alert
  B->>K: POST /v1/acks ACK_OK CHECKED_IN_PERSON (JWT)
  K->>D: Transact: ACK, CYCLE INCIDENT_OPEN → RESOLVED_OK
  K->>W: SendTaskSuccess(token, ACK_OK)
  W->>T: resolveCycle
  W->>N: broadcast RESOLVED to alerted contacts
```

## 8.4 Help requested during an idle period

<!-- fig:seq-help -->
```mermaid
sequenceDiagram
  participant P as Sleeper phone
  participant A as api-watches
  participant D as DynamoDB
  participant W as NightWatch
  participant T as wf-steps
  participant N as wf-notifier
  P->>A: POST /v1/watches/{id}/help
  A->>D: Transact: Put ACK (ACK_HELP), Update CYCLE → HELP_REQUESTED
  A->>W: SendTaskSuccess(IDLE token, ACK_HELP)
  W->>T: markHelpRequested
  W->>N: broadcast EMERGENCY_HELP to all contacts
  W->>T: registerClosureWait (token)
  P->>A: POST /v1/watches/{id}/incident/close HANDLED
  A->>W: SendTaskSuccess(CLOSURE token, INCIDENT_CLOSED)
  W->>T: closeCycle → completeWatch
```

## 8.5 Cancellation during escalation

<!-- fig:seq-cancel -->
```mermaid
sequenceDiagram
  participant P as Sleeper phone
  participant A as api-watches
  participant D as DynamoDB
  participant W as NightWatch
  participant N as wf-notifier
  participant E as EventBridge rule
  participant T as wf-steps
  P->>A: DELETE /v1/watches/{id}
  A->>D: Transact: WATCH → CANCELLING, ACK (ACK_OK via CANCEL), CYCLE → RESOLVED_OK
  A->>W: StopExecution
  W-->>E: status ABORTED
  E->>T: reconcileExecution
  T->>D: WATCH → CANCELLED, delete ACTIVEWATCH
  T->>N: invoke broadcast CANCELLED to alerted contacts
```

## 8.6 Demo preset with fast-forward

<!-- fig:seq-demo -->
```mermaid
sequenceDiagram
  participant P as Demo phone
  participant A as api-watches
  participant C as api-checks
  participant W as NightWatch
  participant T as wf-steps
  participant N as wf-notifier
  participant B as Test buddy phone
  P->>A: POST /v1/demo/sessions presetId PRE_ANGITHI
  A->>C: create check from preset profile
  A-->>P: 201 checkId, presigned POST, watch draft
  P->>C: upload preset photo, analyze
  C-->>P: CRITICAL, actions, timeline
  P->>A: POST /v1/demo/sessions/{id}/watch
  A->>W: StartExecution (cfg.demo true)
  W->>T: registerIdleWait (sim clock 22:00)
  P->>A: POST /v1/demo/sessions/{id}/fast-forward to 02:00
  A->>W: SendTaskSuccess(IDLE token, FAST_FORWARD)
  W->>T: applyFastForward (sim offset)
  W->>N: notify SLEEPER_PING_1 (demo timeouts)
  W->>N: notify SLEEPER_PING_2, then FAMILY or none
  W->>N: notify BUDDY (test contacts only)
  N->>B: push and email marked DEMO, rescue link
```

## 8.7 Neighbour rescue card acknowledgement

<!-- fig:seq-rescue -->
```mermaid
sequenceDiagram
  participant N as wf-notifier
  participant D as DynamoDB
  participant B as Buddy browser
  participant R as api-rescue
  participant W as NightWatch
  N->>D: Put RESCUE (tokenHash, watchId, cycleSeq, contactSub)
  N->>B: push or email with /r#t=token
  B->>R: GET /v1/rescue (Authorization: Rescue token)
  R->>D: Get RESCUE, WATCH, CYCLE, CURRENT, PROFILE
  R-->>B: card: stage, room, occupants, address, instructions
  B->>R: POST /v1/rescue/acks ACK_OK SPOKE_DIRECTLY
  R->>D: Transact: ACK, CYCLE INCIDENT_OPEN to RESOLVED_OK
  R->>W: SendTaskSuccess(CURRENT token, ACK_OK)
  B->>R: GET /v1/rescue (next poll)
  R-->>B: status resolved, address withheld
```

# 9. Vision extraction contract

## 9.1 Responsibilities and limits

The vision model MUST only report observable facts about the photograph through the `report_observations` tool. It MUST NOT produce a risk level, score, recommendation, explanation or any free text. The contract has no free-text fields, so text appearing in the image has no channel through which to reach the product.

## 9.2 Invocation

| Parameter | Value |
|---|---|
| API | `bedrock-runtime` `Converse` |
| `modelId` | Inference profile ID from `model.primary` or `model.secondary` |
| `system` | Fixed instructions identified by `vision.promptVersion` (content owned outside this document) |
| `messages` | One user message: `{image: {format: "jpeg", source: {bytes}}}` followed by one fixed text block. No user-supplied text is ever included. |
| `toolConfig.tools` | Exactly one tool, `report_observations`, `inputSchema.json` = the schema in 9.3 |
| `toolConfig.toolChoice` | `{"tool": {"name": "report_observations"}}` |
| `inferenceConfig` | `maxTokens: 1500`, `temperature: 0` |
| Client timeouts | connect 2 s, read 12 s; botocore retries disabled (`max_attempts = 1`); retries per 9.6 |

## 9.3 Output JSON Schema (`vision.v1`)

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:bandkamra:schema:vision.v1",
  "type": "object",
  "additionalProperties": false,
  "required": ["schemaVersion", "imageQuality", "roomType", "roomSize",
               "combustionSources", "electricHeatSources", "ventilation",
               "sealingIndicators", "fireExposure", "textPresent"],
  "$defs": {
    "conf": { "type": "number", "minimum": 0, "maximum": 1 },
    "obs4": { "type": "object", "additionalProperties": false,
              "required": ["observation", "confidence"],
              "properties": {
                "observation": { "enum": ["OBSERVED_OPEN", "OBSERVED_CLOSED",
                                          "OBSERVED_STATE_UNCLEAR", "NOT_OBSERVED"] },
                "confidence": { "$ref": "#/$defs/conf" } } }
  },
  "properties": {
    "schemaVersion": { "const": "vision.v1" },
    "imageQuality": { "type": "object", "additionalProperties": false,
      "required": ["usable", "issues"],
      "properties": {
        "usable": { "type": "boolean" },
        "issues": { "type": "array", "uniqueItems": true, "maxItems": 6,
          "items": { "enum": ["TOO_DARK", "BLURRED", "PARTIAL_VIEW", "OBSTRUCTED",
                              "NOT_A_ROOM", "SCREEN_OR_PRINT"] } } } },
    "roomType": { "type": "object", "additionalProperties": false,
      "required": ["value", "confidence"],
      "properties": {
        "value": { "enum": ["BEDROOM", "LIVING_ROOM", "BATHROOM", "KITCHEN", "OTHER", "UNKNOWN"] },
        "confidence": { "$ref": "#/$defs/conf" } } },
    "roomSize": { "type": "object", "additionalProperties": false,
      "required": ["value", "confidence"],
      "properties": {
        "value": { "enum": ["SMALL", "MEDIUM", "LARGE", "UNKNOWN"] },
        "confidence": { "$ref": "#/$defs/conf" } } },
    "combustionSources": { "type": "array", "maxItems": 5,
      "items": { "type": "object", "additionalProperties": false,
        "required": ["sourceId", "sourceType", "presenceConfidence", "location",
                     "activeState", "evidence"],
        "properties": {
          "sourceId": { "type": "string", "pattern": "^S[1-5]$" },
          "sourceType": { "enum": ["CHARCOAL_ANGITHI", "WOOD_FIRE", "KEROSENE_HEATER",
                                   "GAS_HEATER", "GAS_GEYSER", "GAS_STOVE", "OTHER_COMBUSTION"] },
          "presenceConfidence": { "$ref": "#/$defs/conf" },
          "location": { "enum": ["INSIDE_ROOM", "OUTSIDE_ROOM", "UNKNOWN"] },
          "activeState": { "enum": ["ACTIVE_VISIBLE", "INACTIVE_VISIBLE", "UNKNOWN"] },
          "evidence": { "type": "array", "minItems": 1, "uniqueItems": true,
            "items": { "enum": ["APPLIANCE_VISIBLE", "VISIBLE_FLAME", "GLOWING_EMBERS",
                                "SMOKE_OR_HAZE", "BURNER_LIT", "PILOT_LIGHT_VISIBLE",
                                "GAS_CYLINDER_CONNECTED", "FUEL_VISIBLE",
                                "FLUE_OR_CHIMNEY_VISIBLE"] } } } } },
    "electricHeatSources": { "type": "array", "maxItems": 5,
      "items": { "type": "object", "additionalProperties": false,
        "required": ["sourceId", "sourceType", "presenceConfidence", "nearCombustibles"],
        "properties": {
          "sourceId": { "type": "string", "pattern": "^E[1-5]$" },
          "sourceType": { "enum": ["ELECTRIC_ROOM_HEATER", "ELECTRIC_GEYSER", "OTHER_ELECTRIC_HEATER"] },
          "presenceConfidence": { "$ref": "#/$defs/conf" },
          "nearCombustibles": { "enum": ["YES", "NO", "UNKNOWN"] } } } },
    "ventilation": { "type": "object", "additionalProperties": false,
      "required": ["window", "door", "ventilator", "exhaustFan"],
      "properties": {
        "window": { "$ref": "#/$defs/obs4" },
        "door": { "$ref": "#/$defs/obs4" },
        "ventilator": { "type": "object", "additionalProperties": false,
          "required": ["observation", "confidence"],
          "properties": {
            "observation": { "enum": ["OBSERVED_OPEN", "OBSERVED_BLOCKED",
                                      "OBSERVED_STATE_UNCLEAR", "NOT_OBSERVED"] },
            "confidence": { "$ref": "#/$defs/conf" } } },
        "exhaustFan": { "type": "object", "additionalProperties": false,
          "required": ["observation", "confidence"],
          "properties": {
            "observation": { "enum": ["OBSERVED_RUNNING", "OBSERVED_NOT_RUNNING",
                                      "OBSERVED_STATE_UNCLEAR", "NOT_OBSERVED"] },
            "confidence": { "$ref": "#/$defs/conf" } } } } },
    "sealingIndicators": { "type": "array", "maxItems": 5,
      "items": { "type": "object", "additionalProperties": false,
        "required": ["indicator", "confidence"],
        "properties": {
          "indicator": { "enum": ["CLOTH_UNDER_DOOR", "COVERED_VENT", "TAPED_WINDOW",
                                  "BLOCKED_VENTILATOR", "OTHER_SEALING"] },
          "confidence": { "$ref": "#/$defs/conf" } } } },
    "fireExposure": { "type": "array", "maxItems": 5,
      "items": { "type": "object", "additionalProperties": false,
        "required": ["sourceRef", "exposure", "confidence"],
        "properties": {
          "sourceRef": { "type": "string", "pattern": "^[SE][1-5]$" },
          "exposure": { "enum": ["BEDDING_NEAR_HEAT", "CLOTHING_NEAR_HEAT",
                                 "CURTAIN_NEAR_HEAT", "OTHER_COMBUSTIBLE_NEAR_HEAT"] },
          "confidence": { "$ref": "#/$defs/conf" } } } },
    "textPresent": { "type": "boolean" }
  }
}
```

## 9.4 Confidence and evidence semantics

Confidence values are model-reported and **uncalibrated** [PROVISIONAL]. The engine converts them into discrete visual statuses:

| Visual status | Condition | Meaning |
|---|---|---|
| `VISUAL_DETECTED` | confidence ≥ `vision.detectThreshold` (0.70) | The model reports the item as clearly visible. |
| `VISUAL_POSSIBLE` | `vision.possibleThreshold` (0.40) ≤ confidence < 0.70 | The item may be present. Treated as present for classification; a confirmation question is asked. |
| `VISUAL_LOW` | confidence < 0.40 | Too weak to act on. Rules do not fire on it; for combustion sources a confirmation question is asked. |
| `NO_VISIBLE_EVIDENCE` | The item type is absent from the output | The photo shows no evidence. This is **not** evidence of absence. |
| `UNKNOWN` | An enumerated field is `UNKNOWN`, `OBSERVED_STATE_UNCLEAR` or `NOT_OBSERVED` | The condition could not be observed. |

Facts combine visual status with user input into a single `evidenceStatus`:

| `evidenceStatus` | Source | Treated as present by rules |
|---|---|---|
| `VISUAL_DETECTED` | Vision | Yes |
| `VISUAL_POSSIBLE` | Vision | Yes (worst case) |
| `VISUAL_LOW` | Vision | No |
| `USER_DECLARED` | `declaredSources` in the analyze request | Yes |
| `USER_CONFIRMED` | Answer `YES` | Yes |
| `USER_DENIED` | Answer `NO` on a `VISUAL_POSSIBLE` or `VISUAL_LOW` item | No |
| `UNKNOWN` | Not observable; answer `UNSURE` | Per field rule in 10.4 |
| `NO_VISIBLE_EVIDENCE` | Not in output | No, but the result says so explicitly (`TXT_NOTE_NOT_VISIBLE`) |
| `CARRIED_FORWARD` | Present in the parent of an after-fix check and not re-observed (10.11) | Yes |
| `USER_REMOVED` | Answer `YES` to `Q_SOURCE_REMOVED` | No |

## 9.5 Validation

The output is accepted only if all checks pass:

1. The response contains exactly one `toolUse` block named `report_observations`.
2. Its `input` validates against `vision.v1` (Draft 2020-12, `additionalProperties: false`).
3. `sourceId` values are unique within each array.
4. Every `fireExposure.sourceRef` refers to an existing `sourceId`.
5. If `imageQuality.usable` is `false`, `issues` is non-empty.

A failure of any check is a `VALIDATION_ERROR` attempt outcome.

## 9.6 Retry and fallback

Attempt outcome classes:

| Class | Bedrock or client condition |
|---|---|
| `OK` | Valid output |
| `VALIDATION_ERROR` | Section 9.5 failed |
| `TRANSIENT` | `ThrottlingException`, `ServiceUnavailableException`, `InternalServerException`, `ModelTimeoutException`, `ModelNotReadyException`, `ServiceQuotaExceededException`, read or connect timeout |
| `CONFIGURATION` | `AccessDeniedException`, `ResourceNotFoundException`, `ValidationException` that names the model or profile |
| `INPUT_REJECTED` | `ValidationException` about the image |

Algorithm (each attempt starts only if at least 9 s of the 24 s budget remain):

| Attempt | Model | Starts when |
|---|---|---|
| A1 | primary | always |
| A2 | primary | A1 = `VALIDATION_ERROR` |
| A2 | secondary | A1 = `TRANSIENT` or `CONFIGURATION` |
| A3 | secondary | A1 = `VALIDATION_ERROR` and A2 ≠ `OK` |

`INPUT_REJECTED` stops immediately with `failureReason = PHOTO_REJECTED_BY_MODEL`. If no attempt returns `OK`, the check fails with `failureReason = MODEL_UNAVAILABLE` (last class `TRANSIENT` or `CONFIGURATION`) or `VISION_OUTPUT_INVALID` (last class `VALIDATION_ERROR`). In every failure case the photo is deleted, and the client offers the manual checklist. There is no fallback outside India.

## 9.7 Image-quality handling

If `imageQuality.usable = false`, all other vision fields are discarded. The assessment is computed from `declaredSources` only; if there are none, `coLevel = INCONCLUSIVE` and `TXT_RETAKE_*` texts are returned for each issue. The check can be retried by creating a new check.

## 9.8 Prompt-injection defences

| Defence | Mechanism |
|---|---|
| No text channel | The schema has no free-text fields; only enums, numbers and booleans. |
| No user text to the model | Requests contain the image and fixed instructions only. |
| Single forced tool | `toolChoice` forces `report_observations`; no other tools exist. |
| Strict validation | `additionalProperties: false`; anything outside the schema fails validation. |
| No decision authority | Even a manipulated observation only changes facts, which then pass through caution-biased rules; actions come from the fixed library. |
| Recorded signal | `textPresent` is stored for analysis; text content is never returned. |
| Profile text never reaches the model | Room names and location notes from the room profile (10.10) are never sent to Bedrock. |

# 10. Deterministic hazard assessment engine

## 10.1 Interface

The engine is a pure Python package `engine/` in the `bk-shared` layer, with no I/O.

```
assess(observation: VisionV1 | None,
       declaredSources: list[DeclaredSource],
       answers: list[Answer],
       roomUse: RoomUse,
       manualRoomFacts: ManualRoomFacts | None,
       roomProfile: RoomProfileFacts | None,
       carriedFacts: list[CarriedFact] | None,
       rules: RuleSet) -> Assessment

compare(parent: Assessment, child: Assessment) -> Comparison      # 10.11
```

| Input | Type | Notes |
|---|---|---|
| `observation` | `vision.v1` object or `None` | `None` for manual checks and for failed or unusable images |
| `declaredSources` | array of `CHARCOAL_ANGITHI`, `WOOD_FIRE`, `KEROSENE_HEATER`, `GAS_HEATER`, `GAS_GEYSER`, `GAS_STOVE`, `ELECTRIC_ROOM_HEATER`, `NONE` | What the user says will be used in this room. `NONE` must be the only element if present. |
| `answers` | array of `{questionId, sourceRef?, answer: YES \| NO \| UNSURE}` | At most one answer round per check |
| `roomUse` | `SLEEPING`, `BATHING`, `OTHER` | Supplied by the user when the check is created; overrides `roomType` for all rules |
| `manualRoomFacts` | `{windowOpenTonight, sealing, roomSize}` or `None` | Manual checks only; each value `YES`/`NO`/`UNSURE` (`roomSize`: `SMALL`/`MEDIUM`/`LARGE`/`UNSURE`). Mapped to room facts with `UNSURE` → `UNKNOWN`. When a room profile is attached, `roomSize` comes from the profile and is omitted here. |
| `roomProfile` | `{sizeClass, occupants}` or `None` | The engine-relevant part of the room-profile snapshot on the check (10.10); `sizeClass` already derived from dimensions where given |
| `carriedFacts` | array or `None` | After-fix checks only: the parent's final present combustion facts (10.11) |
| `rules` | `RuleSet` | Loaded from `engine/rules/co-rules.2026-12-17.2.json`, bundled with the code |

Output (`Assessment`):

| Field | Type | Description |
|---|---|---|
| `rulesVersion` | string | e.g. `co-rules.2026-12-17.2` |
| `rulesStatus` | `PROVISIONAL` | All v3.x rules are provisional engineering rules |
| `coLevel` | `CRITICAL`, `HIGH`, `MODERATE`, `LOWER_OBSERVED`, `INCONCLUSIVE` | CO-domain classification |
| `fireLevel` | `HIGH`, `ADVISORY`, `NONE_OBSERVED` | Fire-domain classification |
| `coScore` | integer 0 to 100 | Reported for transparency; does not decide `CRITICAL` |
| `provisional` | boolean | `true` while clarification questions are unanswered |
| `firedRules` | array of rule ids | Ordered by evaluation |
| `facts` | array of `Fact` | Normalised facts with `evidenceStatus` |
| `questions` | array of `Question` | At most 3 (10.7) |
| `actionIds` | array of `ACT_*` | Ordered (11.2) |
| `noteIds` | array of `TXT_NOTE_*` | Explanatory notes |
| `disclaimerIds` | array | Always the four ids in 11.3 |

## 10.2 Hazard taxonomy

| Domain | Group | Source types | Hazard mechanism |
|---|---|---|---|
| CO | `SOLID_FUEL` | `CHARCOAL_ANGITHI`, `WOOD_FIRE` | Incomplete combustion; open fire in an enclosed room |
| CO | `HEATER_FUEL` | `KEROSENE_HEATER`, `GAS_HEATER`, `OTHER_COMBUSTION` | Combustion heater in an enclosed room |
| CO | `GEYSER_FUEL` | `GAS_GEYSER` | Gas water heater in a bathroom |
| CO | `COOKING_FUEL` | `GAS_STOVE` | Burner left on in an enclosed room |
| Fire | `ELECTRIC_HEAT` | `ELECTRIC_ROOM_HEATER`, `OTHER_ELECTRIC_HEATER` | Ignition of nearby combustibles |
| Fire | `EXPOSURE` | `fireExposure` entries | Combustibles near any heat source |
| None | — | `ELECTRIC_GEYSER` | Not a combustion source; recorded only |

## 10.3 Fact normalisation

**Combustion facts.** One fact per vision `combustionSources` item (`factId = sourceId`) and one per declared combustion source (`factId = D1…`). Declared facts have `evidenceStatus = USER_DECLARED`, `location = INSIDE`, `activity = ACTIVE`. If a declared type equals a vision item's type, the two are merged into the vision fact and the declaration upgrades its `evidenceStatus` to `USER_CONFIRMED`.

| Fact field | Derivation | Unknown handling |
|---|---|---|
| `evidenceStatus` | Section 9.4 thresholds, then answers per the precedence table below | — |
| `location` | `INSIDE_ROOM` → `INSIDE`; `OUTSIDE_ROOM` → `OUTSIDE`; `UNKNOWN` → `UNKNOWN` | `UNKNOWN` counts as `INSIDE` |
| `activity` | `ACTIVE_VISIBLE` → `ACTIVE`; `INACTIVE_VISIBLE` → `INACTIVE`; `UNKNOWN` → `UNKNOWN` | `UNKNOWN` counts as `ACTIVE` |

**Room facts.**

| Fact | Derivation | Unknown handling |
|---|---|---|
| `windowOpen` | `OBSERVED_OPEN` with confidence ≥ 0.70 → `YES`; `OBSERVED_CLOSED` with confidence ≥ 0.70 → `NO`; otherwise `UNKNOWN` | `UNKNOWN` counts as `NO` for CO-R5; never satisfies CO-M1 |
| `exhaustRunning` | `OBSERVED_RUNNING` ≥ 0.70 → `YES`; `OBSERVED_NOT_RUNNING` ≥ 0.70 → `NO`; else `UNKNOWN` | Never satisfies CO-M2 |
| `ventilatorOpen` | `OBSERVED_OPEN` ≥ 0.70 → `YES`; `OBSERVED_BLOCKED` ≥ 0.40 → `NO`; else `UNKNOWN` | Counts as `NO` |
| `sealing` | Any `sealingIndicators` item with confidence ≥ 0.40 → `YES`; else `NO_VISIBLE_EVIDENCE` | — |
| `roomSize` | Profile `sizeClass` if present (`origin = PROFILE`); else `value` if confidence ≥ 0.70; else `UNKNOWN` | `UNKNOWN` counts as `SMALL` for CO-R7 |
| `occupants` | Profile `occupants` if present (`origin = PROFILE`); else `UNKNOWN` | `UNKNOWN` never satisfies CO-R8 (see 10.10) |

**Contradiction rules.**

| Condition | Resolution |
|---|---|
| `windowOpen = YES` and a `TAPED_WINDOW` indicator | `windowOpen := UNKNOWN` |
| `ventilatorOpen = YES` and a `BLOCKED_VENTILATOR` or `COVERED_VENT` indicator | `ventilatorOpen := UNKNOWN` |
| Two vision items of the same `sourceType` | Kept as separate facts; rules evaluate each and fire once |
| `roomType` disagrees with `roomUse` | `roomUse` is used; `roomType` is recorded only |
| `declaredSources = [NONE]` and vision reports sources | Vision facts are kept; `NONE` has no effect on them |
| `NONE` combined with other declared values | Request rejected with `VALIDATION_FAILED` |

**Answer precedence.**

| Question | Current `evidenceStatus` | `YES` | `NO` | `UNSURE` or unanswered |
|---|---|---|---|---|
| `Q_SOURCE_PRESENT` | `VISUAL_POSSIBLE` | `USER_CONFIRMED` | `USER_DENIED` | unchanged (`VISUAL_POSSIBLE`, treated as present) |
| `Q_SOURCE_PRESENT` | `VISUAL_LOW` | `USER_CONFIRMED` | `USER_DENIED` | unchanged (not present) |
| `Q_SOURCE_PRESENT` | `VISUAL_DETECTED` | not asked | — | — |
| `Q_SOURCE_LOCATION` | any present | `location := INSIDE` | `location := OUTSIDE` | `UNKNOWN` |
| `Q_SOURCE_USE_TONIGHT` | any present | `activity := ACTIVE` | `activity := INACTIVE` | `UNKNOWN` |
| `Q_WINDOW_OPEN_TONIGHT` | — | `windowOpen := YES` | `windowOpen := NO` | `UNKNOWN` |
| `Q_SOURCE_REMOVED` | `CARRIED_FORWARD` (10.11) | `USER_REMOVED` | `USER_CONFIRMED` | unchanged (`CARRIED_FORWARD`, treated as present) |

`VISUAL_DETECTED` sources are never questioned, so a user answer cannot remove them. Answers for questions that were not asked are rejected with `ANSWER_NOT_EXPECTED`. When `coLevel` is `CRITICAL` or `HIGH` because of a vision-derived source, the action `ACT_RETAKE_IF_MISIDENTIFIED` is added so the user can correct a misidentification with a new photo.

## 10.4 Rule definitions (`co-rules.2026-12-17.2`, all [PROVISIONAL])

`co-rules.2026-12-17.2` equals `co-rules.2026-12-17.1` (v3.0) plus rule `CO-R8`, the `CARRIED_FORWARD` and `USER_REMOVED` evidence statuses, and question `Q_SOURCE_REMOVED`. All v3.0 test vectors (E1 to E14) give identical results under both versions.

Predicates used below:

* `PRESENT(f)`: `evidenceStatus` ∈ {`VISUAL_DETECTED`, `VISUAL_POSSIBLE`, `USER_DECLARED`, `USER_CONFIRMED`, `CARRIED_FORWARD`}
* `IN(f)`: `location` ∈ {`INSIDE`, `UNKNOWN`}
* `ACT(f)`: `activity` ∈ {`ACTIVE`, `UNKNOWN`}
* `CLOSED_ROOM`: `windowOpen` = `NO` or `sealing` = `YES`
* `NO_BATH_VENT`: `windowOpen` ≠ `YES` and `exhaustRunning` ≠ `YES` and `ventilatorOpen` ≠ `YES`
* `ANY_CO_IN`: ∃ f with a CO group, `PRESENT(f)` and `IN(f)`

**Critical rules.** Any one firing sets `coLevel = CRITICAL`. No mitigation, answer of `UNSURE`, or score can lower it.

| Rule | Condition | Actions added |
|---|---|---|
| `CO-C1` | ∃ f ∈ `SOLID_FUEL`: `PRESENT ∧ IN ∧ ACT` and `roomUse = SLEEPING` | `ACT_NO_FIRE_IN_SLEEPING_ROOM`, `ACT_SYMPTOMS_LEAVE_CALL_112` |
| `CO-C2` | ∃ f ∈ `HEATER_FUEL`: `PRESENT ∧ IN ∧ ACT` and `roomUse = SLEEPING` and `CLOSED_ROOM` | `ACT_HEATER_OFF_BEFORE_SLEEP`, `ACT_REMOVE_SEALING` (if `sealing = YES`), `ACT_KEEP_WINDOW_OPEN`, `ACT_SYMPTOMS_LEAVE_CALL_112` |
| `CO-C3` | ∃ f ∈ `GEYSER_FUEL`: `PRESENT ∧ IN` and `roomUse = BATHING` and `NO_BATH_VENT` | `ACT_BATHROOM_VENTILATION`, `ACT_USE_SHOWER_MODE`, `ACT_SYMPTOMS_LEAVE_CALL_112` |
| `CO-C4` | ∃ f ∈ `COOKING_FUEL`: `PRESENT ∧ IN ∧ ACT` and `roomUse = SLEEPING` and `CLOSED_ROOM` | `ACT_STOVE_OFF`, `ACT_KEEP_WINDOW_OPEN`, `ACT_SYMPTOMS_LEAVE_CALL_112` |

**Scored rules.** Each fires at most once per assessment, however many facts satisfy it.

| Rule | Condition | Points | Actions added |
|---|---|---|---|
| `CO-R1` | ∃ f ∈ `SOLID_FUEL`: `PRESENT ∧ IN` | +50 | `ACT_NO_FIRE_IN_SLEEPING_ROOM` |
| `CO-R2` | ∃ f ∈ `HEATER_FUEL`: `PRESENT ∧ IN ∧ ACT` | +45 | `ACT_HEATER_OFF_BEFORE_SLEEP` |
| `CO-R3` | ∃ f ∈ `GEYSER_FUEL`: `PRESENT ∧ IN` | +45 | `ACT_BATHROOM_VENTILATION`, `ACT_USE_SHOWER_MODE` |
| `CO-R4` | ∃ f ∈ `COOKING_FUEL`: `PRESENT ∧ IN ∧ ACT` | +35 | `ACT_STOVE_OFF` |
| `CO-R5` | `ANY_CO_IN` and `windowOpen` ∈ {`NO`, `UNKNOWN`} | +15 | `ACT_KEEP_WINDOW_OPEN` |
| `CO-R6` | `ANY_CO_IN` and `sealing = YES` | +15 | `ACT_REMOVE_SEALING` |
| `CO-R7` | `ANY_CO_IN` and `roomSize` ∈ {`SMALL`, `UNKNOWN`} | +10 | — |
| `CO-R8` | `ANY_CO_IN` and `roomUse = SLEEPING` and `occupants` ≥ 3 | +5 | — (note `TXT_NOTE_SEVERAL_SLEEPERS`) |

**Mitigations.** Applied only when no critical rule fired.

| Rule | Condition | Points |
|---|---|---|
| `CO-M1` | `ANY_CO_IN` and `windowOpen = YES` | −15 |
| `CO-M2` | `ANY_CO_IN` and `exhaustRunning = YES` | −10 |

**Floors.** Applied after thresholds; they can only raise the level.

| Rule | Condition | Minimum `coLevel` |
|---|---|---|
| `CO-F1` | Any of `CO-R1` to `CO-R4` fired | `MODERATE` |
| `CO-F2` | `CO-R1` fired | `HIGH` |

**Fire-domain rules.**

| Rule | Condition | `fireLevel` | Actions |
|---|---|---|---|
| `FI-R1` | Any electric source with `PRESENT` status and `nearCombustibles = YES`, or any `fireExposure` item with confidence ≥ 0.40 | `HIGH` | `ACT_HEATER_CLEARANCE` |
| `FI-R2` | Any `ELECTRIC_HEAT` source `PRESENT` (and `FI-R1` not fired) | `ADVISORY` | `ACT_HEATER_CLEARANCE` |
| — | Otherwise | `NONE_OBSERVED` | — |

Electric sources use the same thresholds as combustion sources (`PRESENT` means `VISUAL_DETECTED`, `VISUAL_POSSIBLE`, `USER_DECLARED` or `USER_CONFIRMED`).

## 10.5 Score and classification algorithm

1. If `observation` is `None` or unusable, and there are no declared facts and no `manualRoomFacts`: `coLevel = INCONCLUSIVE`, `coScore = 0`, `fireLevel = NONE_OBSERVED`; add `TXT_NOTE_INCONCLUSIVE`; stop.
2. Normalise facts (10.3) and apply answers.
3. Evaluate critical rules `CO-C1` to `CO-C4` in order.
4. Evaluate scored rules `CO-R1` to `CO-R8`; if no critical rule fired, evaluate `CO-M1` and `CO-M2`.
5. `coScore = clamp(sum, 0, 100)`.
6. If any critical rule fired: `coLevel = CRITICAL`.
7. Else: `coScore ≥ 60` → `HIGH`; `30 ≤ coScore < 60` → `MODERATE`; `coScore < 30` → `LOWER_OBSERVED`. Then apply floors `CO-F1`, `CO-F2`.
8. If no `PRESENT` combustion fact exists: add `TXT_NOTE_NO_SOURCE_VISIBLE` (never "no source").
9. Evaluate fire rules.
10. Select questions (10.7); `provisional = (questions non-empty)`.
11. Assemble actions (11.2), notes and disclaimers.

## 10.6 Behaviour for every outcome

| `coLevel` | Server behaviour | Client behaviour |
|---|---|---|
| `CRITICAL` | Returned in the same response as the questions; `provisional` may be `true` | Full-screen critical banner first (11.4), then actions, then questions |
| `HIGH` | Normal response | Red result card; NightWatch suggested |
| `MODERATE` | Normal response | Amber result card; NightWatch suggested |
| `LOWER_OBSERVED` | Normal response | Neutral card with "lower observed risk" wording and all disclaimers; NightWatch offered |
| `INCONCLUSIVE` | Normal response with `TXT_RETAKE_*` notes | Retake prompt; manual checklist offered |

## 10.7 Clarification questions

| Question | Asked when | Text ids |
|---|---|---|
| `Q_SOURCE_PRESENT` (per `sourceRef`) | A combustion fact is `VISUAL_POSSIBLE`, or `VISUAL_LOW` for `SOLID_FUEL` or `HEATER_FUEL` | `TXT_Q_SOURCE_PRESENT_{sourceType}` |
| `Q_SOURCE_USE_TONIGHT` (per `sourceRef`) | Present fact with `activity` ∈ {`INACTIVE`, `UNKNOWN`} and `roomUse = SLEEPING` | `TXT_Q_USE_TONIGHT_{sourceType}` |
| `Q_SOURCE_LOCATION` (per `sourceRef`) | Present fact with `location = UNKNOWN` | `TXT_Q_LOCATION` |
| `Q_WINDOW_OPEN_TONIGHT` | `ANY_CO_IN` and `windowOpen = UNKNOWN` | `TXT_Q_WINDOW_OPEN_TONIGHT` |
| `Q_SOURCE_REMOVED` (per `sourceRef`) | After-fix checks: a fact is `CARRIED_FORWARD` | `TXT_Q_SOURCE_REMOVED_{sourceType}` |

Selection: in after-fix checks, `Q_SOURCE_REMOVED` candidates come first; then build candidates in the table's order; within one question type order by group severity (`SOLID_FUEL`, `HEATER_FUEL`, `GEYSER_FUEL`, `COOKING_FUEL`), then `sourceRef`; take the first three. Exactly one answer round is allowed; answers are processed by re-running `assess` with the same observation. No new questions are generated after the answer round.

## 10.8 Versioning

Rule sets are immutable JSON files named `co-rules.{date}.{n}.json`, containing every threshold, point value and action mapping. `vision.detectThreshold` and `vision.possibleThreshold` are part of the rule set, not SSM. The active rule set is selected by SSM key `engine/rulesVersion`; an unknown version fails startup. Every `CHECK` stores `rulesVersion`, and re-assessment after answers always uses the version stored on the check.

## 10.9 Acceptance test vectors

The engine test suite MUST include at least these vectors (abbreviations: conf = confidence; all unspecified sources absent; window `UNKNOWN` unless stated).

| # | Input | Expected `coLevel` | `firedRules` must include | Notes |
|---|---|---|---|---|
| E1 | Angithi conf 0.9, inside, active; `SLEEPING`; window open 0.9 | `CRITICAL` | `CO-C1`, `CO-R1` | Open window cannot downgrade |
| E2 | Angithi conf 0.9, inside, inactive; `SLEEPING`; no answers | `HIGH`, question `Q_SOURCE_USE_TONIGHT` | `CO-R1`, `CO-R5`, `CO-R7`, `CO-F2` | 50+15+10 = 75; `provisional = true` |
| E3 | E2 + answer `Q_SOURCE_USE_TONIGHT = YES` | `CRITICAL` | `CO-C1` | |
| E4 | E2 + answer `UNSURE` | `CRITICAL` | `CO-C1` | `UNSURE` → `UNKNOWN` → counts as active |
| E5 | Angithi conf 0.55, inside, active; `SLEEPING` | `CRITICAL`, question `Q_SOURCE_PRESENT` | `CO-C1` | Shown immediately; `provisional = true` |
| E6 | E5 + answer `Q_SOURCE_PRESENT = NO` | `LOWER_OBSERVED` | — | `TXT_NOTE_NO_SOURCE_VISIBLE` |
| E7 | Gas heater 0.9 inside active; `SLEEPING`; window closed 0.9 | `CRITICAL` | `CO-C2` | |
| E8 | Gas heater 0.9 inside active; `SLEEPING`; window open 0.9; no sealing; size LARGE 0.9 | `MODERATE` | `CO-R2`, `CO-M1`, `CO-F1` | 45 − 15 = 30 |
| E9 | Gas geyser 0.9 inside; `BATHING`; nothing observed open | `CRITICAL` | `CO-C3` | |
| E10 | Gas geyser 0.9 inside; `BATHING`; exhaust running 0.9 | `HIGH` | `CO-R3`, `CO-R5`, `CO-R7`, `CO-M2` | 45+15+10−10 = 60; `CO-C3` does not fire |
| E11 | No sources; electric heater 0.9 near bedding YES | `LOWER_OBSERVED`, `fireLevel = HIGH` | `FI-R1` | |
| E12 | Image unusable; no declared sources | `INCONCLUSIVE` | — | |
| E13 | Image unusable; declared `CHARCOAL_ANGITHI`; `SLEEPING` | `CRITICAL` | `CO-C1` | Declaration alone suffices |
| E14 | Angithi conf 0.30 inside; `SLEEPING` | `LOWER_OBSERVED`, question `Q_SOURCE_PRESENT` | — | `provisional = true` |
| E15 | E8 + profile `sizeClass LARGE`, `occupants 4` | `MODERATE` | `CO-R2`, `CO-R8`, `CO-M1`, `CO-F1` | 45 + 5 − 15 = 35 |
| E16 | Gas heater 0.9 inside active; `SLEEPING`; window open 0.9; vision size SMALL 0.9; profile `sizeClass LARGE` | `MODERATE` | `CO-R2`, `CO-M1`, `CO-F1` | Profile size overrides vision; `CO-R7` does not fire; 30 |
| E17 | Profile `occupants` absent; otherwise E15 | `MODERATE` | `CO-R2`, `CO-M1`, `CO-F1` | `CO-R8` does not fire on `UNKNOWN` |
| E18 | Profile `occupants 6`; no CO source; electric heater 0.9 | `LOWER_OBSERVED` | `FI-R2` | `CO-R8` requires `ANY_CO_IN` |
| E19 | After-fix: parent E1 (angithi `VISUAL_DETECTED`); child photo shows no angithi, window open 0.9; no answers | `CRITICAL`, question `Q_SOURCE_REMOVED` | `CO-C1` | Carried forward; comparison `criticalRemaining = true` |
| E20 | E19 + answer `Q_SOURCE_REMOVED = YES` | `LOWER_OBSERVED` | — | Comparison `LOWER`, headline `TXT_CMP_LOWER_OBSERVED` |
| E21 | E19 + answer `UNSURE` | `CRITICAL` | `CO-C1` | Unsure keeps the source |
| E22 | After-fix: parent E1; child photo shows angithi 0.9, location `OUTSIDE_ROOM` | `LOWER_OBSERVED` | — | Child observation replaces the carried fact; no question |
| E23 | After-fix: parent E7 (`CRITICAL`); child shows gas heater 0.9 inside, `INACTIVE_VISIBLE`; window open 0.9; no answers | `LOWER_OBSERVED`, question `Q_SOURCE_USE_TONIGHT`, `provisional = true` | `CO-R7`, `CO-M1` | 10 − 15 → 0; `CO-R2` needs an active source; comparison headline `TXT_CMP_PROVISIONAL` |
| E24 | E23 + answer `Q_SOURCE_USE_TONIGHT = YES` | `MODERATE` | `CO-R2`, `CO-R7`, `CO-M1`, `CO-F1` | 45 + 10 − 15 = 40; not critical because the window is open; comparison `LOWER`, headline `TXT_CMP_LOWER_STILL_RISK` |

## 10.10 Room profile as user-confirmed facts

A room profile is a short form the user confirms before a check. It can be saved (`ROOM` item, up to 5 per user) and reused; every check stores an immutable snapshot (`CHECK.roomProfile`) so later edits never change past results.

| Field | Type and range | Engine effect | Other use |
|---|---|---|---|
| `roomName` | 1 to 40 chars | none; never sent to the model | Rescue card, lists |
| `roomUse` | `SLEEPING`, `BATHING`, `OTHER` | Pre-fills the check's `roomUse` (10.1) | — |
| `sizeClass` | `SMALL`, `MEDIUM`, `LARGE` | `roomSize` fact, `origin = PROFILE`, `evidenceStatus = USER_CONFIRMED` | Timeline volume (11.7) |
| `dimensions` | `{lengthM, widthM, heightM?}`; length and width 1.0 to 15.0; height 2.0 to 5.0, default 2.7 | Derives `sizeClass`: volume < 25 m³ `SMALL`; 25 to < 45 `MEDIUM`; ≥ 45 `LARGE` [PROVISIONAL]. For `roomUse = BATHING`: < 8 `SMALL`, 8 to < 12 `MEDIUM`, ≥ 12 `LARGE`. If both are given, `dimensions` wins. | Timeline uses the exact volume |
| `occupants` | integer 1 to 12 | `occupants` fact, `origin = PROFILE` | Rescue card "people inside" |
| `heatingSources` | `DeclaredSource[]` | Pre-fills the check's `declaredSources`; the user confirms them for each check, and only the check's `declaredSources` enter the engine | Rescue card "heater type" |
| `plannedStartLocal` | `HH:MM`, Asia/Kolkata | none | Timeline start (11.7); default watch start time |
| `primaryBuddySub` | an accepted `BUDDY` contact of the owner | none | Listed first on watches started from the check |
| `locationNote` | 0 to 80 chars, e.g. "first floor, back room" | none; never sent to the model | Rescue card only |

**Precedence.**

| Fact | Profile versus vision | Rationale |
|---|---|---|
| `roomSize` | Profile wins | The user can measure the room; a photo cannot. `CO-R7` is worth at most 10 points and cannot affect `CRITICAL`. |
| `occupants` | Profile only | The vision contract has no person fields (NG-07). |
| Combustion sources | Profile cannot remove a vision source | Declarations only add facts (10.3); a `VISUAL_DETECTED` source can only be removed by a new photo (10.11). |

`CO-R8` fires only on a known occupant count. Occupant count does not change the hazard to each person; it raises the consequence, so it is added only when the user states it. This is the single documented exception to P6.

## 10.11 After-fix verification check

An after-fix check is a new photo check with `purpose = AFTER_FIX` and `parentCheckId`. It runs the same pipeline (7.4) and the same rule set as its parent.

**Creation rules.**

| Rule | Value |
|---|---|
| Parent | Owned by the caller; `status = COMPLETE`; created within `afterFix/maxParentAgeHours` (12); not `INCONCLUSIVE` |
| Inherited | `roomUse`, `roomProfile` snapshot, `rulesVersion` |
| Re-confirmed | `declaredSources` (the client pre-fills the parent's values; the user confirms) |
| Chain | A child can be a parent; depth ≤ 5 |
| Quota | Counts towards `limits/checksPerDay` |

**Carry-forward.** For every combustion fact in the parent's final assessment with `PRESENT` status, grouped by `sourceType`:

| Child observation for that `sourceType` | Result |
|---|---|
| A vision fact of the same type exists (any confidence ≥ 0.40) | No carry; the child's own fact is used, with its own location and activity, so a source shown `OUTSIDE_ROOM` or `INACTIVE_VISIBLE` is evaluated by the normal rules |
| A declared fact of the same type exists | Merged as in 10.3 (`USER_CONFIRMED`); no carry |
| Neither | Carried fact `factId = C1…`, `evidenceStatus = CARRIED_FORWARD`, location and activity copied from the parent; question `Q_SOURCE_REMOVED` |

A carried fact counts as present until the user answers `Q_SOURCE_REMOVED = YES` (`USER_REMOVED`). An after-fix photo pointed away from the source therefore cannot lower the result.

**Comparison** (`compare`, deterministic). Levels are ordered `CRITICAL` > `HIGH` > `MODERATE` > `LOWER_OBSERVED`.

```ts
interface Comparison {
  parentCheckId: string; parentLevel: CoLevel; childLevel: CoLevel;
  levelChange: "LOWER" | "SAME" | "HIGHER" | "NOT_COMPARABLE";
  resolvedRuleIds: string[];   // fired in parent, not in child
  remainingRuleIds: string[];  // fired in both
  newRuleIds: string[];        // fired only in child
  criticalRemaining: boolean;  // any CO-C rule fired in child
  provisional: boolean;        // child has unanswered questions
  headlineTextId: string;
}
```

| Condition (first match) | `headlineTextId` | English text |
|---|---|---|
| Either level `INCONCLUSIVE` | `TXT_CMP_NOT_COMPARABLE` | Could not compare. Take the photo again in good light. |
| `provisional` | `TXT_CMP_PROVISIONAL` | Answer the questions to finish the comparison. |
| `criticalRemaining` | `TXT_CMP_HAZARD_REMAINS` | The critical hazard is still there. Follow the actions before anyone sleeps. |
| `levelChange = HIGHER` | `TXT_CMP_HIGHER` | The risk looks higher than before. |
| `levelChange = SAME` | `TXT_CMP_SAME` | No change in the observed risk. |
| `levelChange = LOWER` and child `LOWER_OBSERVED` | `TXT_CMP_LOWER_OBSERVED` | Lower observed risk than before. |
| `levelChange = LOWER` | `TXT_CMP_LOWER_STILL_RISK` | Lower than before, but risk is still observed. Follow the remaining actions. |

The comparison card always shows both levels with their labels (11.1), the resolved and remaining rules as their action texts, and all four disclaimers. It never shows a tick, a green colour or the words in 11.6. When a hazard remains, the remaining actions are shown first and NightWatch is offered with `TXT_WATCH_IS_NOT_A_FIX`.


# 11. Risk classification and safety rules

## 11.1 Classification vocabulary

The same enum, label and colour are used in the API, UI, notifications and logs.

| `coLevel` | English label | Hindi label | Text id | Colour token |
|---|---|---|---|---|
| `CRITICAL` | Critical hazard: act now | Gambhir khatra: abhi kadam uthaiye | `TXT_LEVEL_CRITICAL` | `danger-strong` |
| `HIGH` | High risk observed | Zyada khatra dikha | `TXT_LEVEL_HIGH` | `danger` |
| `MODERATE` | Moderate risk observed | Madhyam khatra dikha | `TXT_LEVEL_MODERATE` | `warning` |
| `LOWER_OBSERVED` | Lower observed risk | Kam khatra dikha | `TXT_LEVEL_LOWER_OBSERVED` | `neutral` |
| `INCONCLUSIVE` | Could not assess from this photo | Is photo se tay nahin ho paya | `TXT_LEVEL_INCONCLUSIVE` | `neutral` |

| `fireLevel` | English label | Text id |
|---|---|---|
| `HIGH` | Fire risk: heater close to things that can burn | `TXT_FIRE_HIGH` |
| `ADVISORY` | Keep heaters clear of bedding and cloth | `TXT_FIRE_ADVISORY` |
| `NONE_OBSERVED` | (no fire card shown) | — |

## 11.2 Action library

Actions are deduplicated and ordered: `ACT_SYMPTOMS_LEAVE_CALL_112` first when present, then in the order rules fired, then `ACT_GET_CO_ALARM` last for every `coLevel` except `INCONCLUSIVE`.

| Action id | English text (Hindi in `textlib/hi.json`) |
|---|---|
| `ACT_NO_FIRE_IN_SLEEPING_ROOM` | Do not sleep in a room with a burning angithi or wood fire. Before anyone sleeps, put the fire out and take it outside. |
| `ACT_HEATER_OFF_BEFORE_SLEEP` | Switch off the kerosene or gas heater before anyone sleeps. |
| `ACT_KEEP_WINDOW_OPEN` | Keep a window open while any fire, heater or burner is in use. |
| `ACT_REMOVE_SEALING` | Remove cloth or covers from under doors, vents and windows. |
| `ACT_BATHROOM_VENTILATION` | Run the exhaust fan or keep a window or ventilator open while the gas geyser is on. |
| `ACT_USE_SHOWER_MODE` | Use Band Kamra shower mode when bathing with a gas geyser. |
| `ACT_STOVE_OFF` | Turn the gas stove off; do not use it to heat a room. |
| `ACT_HEATER_CLEARANCE` | Keep heaters away from bedding, curtains and clothes. |
| `ACT_SYMPTOMS_LEAVE_CALL_112` | If anyone has a headache, dizziness, nausea or unusual sleepiness, everyone must leave the room immediately and call 112. Do not stay to put out the fire. |
| `ACT_GET_CO_ALARM` | A certified CO alarm is the only way to detect carbon monoxide. |
| `ACT_RETAKE_IF_MISIDENTIFIED` | If the app has mistaken something for a fire or heater, take a new photo. |

## 11.3 Mandatory disclaimers

Every assessment response includes all four `disclaimerIds`, and every result screen renders all four without requiring expansion.

| Id | English text |
|---|---|
| `TXT_DISCLAIMER_PHOTO_NO_CO` | A photo cannot measure carbon monoxide. |
| `TXT_DISCLAIMER_CO_INVISIBLE` | Carbon monoxide has no colour or smell and can be present without any visible sign. |
| `TXT_DISCLAIMER_NO_GUARANTEE` | A lower-risk result does not mean the room is safe. |
| `TXT_DISCLAIMER_FOLLOW_OFFICIAL` | Follow official emergency guidance (call 112) and the appliance maker's safety instructions. |

## 11.4 Critical-hazard response

1. The analyze response carries `coLevel = CRITICAL` without waiting for clarification.
2. The client shows a full-screen banner (`TXT_CRITICAL_HEADLINE`) with the critical actions and a persistent emergency button before any question or other content.
3. Audio for the headline and actions plays after the first user tap (browser autoplay rules).
4. The "Start NightWatch" control is secondary and shows `TXT_WATCH_IS_NOT_A_FIX` ("NightWatch does not make it safe to sleep with this hazard").
5. If the user later answers questions and the level drops, the client replaces the banner with the new result.

## 11.5 Emergency guidance (static, `/emergency`)

Text ids `TXT_EMERGENCY_1` to `TXT_EMERGENCY_5`, in this order:

1. Get everyone out of the room now. Help children and elderly people first.
2. Leave doors open behind you. Do not stay to put out the fire or switch off the appliance.
3. Call 112.
4. Do not go back in until emergency services say it is safe to do so.
5. Headache, dizziness, nausea, confusion or unusual sleepiness can be signs of CO poisoning.

These texts are also used in `EMERGENCY_HELP` and `EMERGENCY_NO_RESPONSE` notifications. No text anywhere instructs a person to approach or handle a burning appliance during a suspected emergency.

## 11.6 Forbidden wording

A unit test scans both text libraries (whole words, case-insensitive) and fails on any of: "safe" (except within `TXT_DISCLAIMER_NO_GUARANTEE`, `TXT_WATCH_IS_NOT_A_FIX` and `TXT_EMERGENCY_4`, which use it only in a negation), "surakshit", "no CO", "CO-free", "koi khatra nahin", "khatra nahin hai", "guaranteed", "fixed", "all clear", "ppm", "mg/m". A second test fails if "enter", "go in", "go inside", "andar jaa" or "andar jaiye" appears in any `TXT_RESCUE_*`, `TXT_EMAIL_*` or `TXT_SMS_*` text other than `TXT_RESCUE_DO_NOT_ENTER`.

## 11.7 Illustrative ventilation timeline

### 11.7.1 Purpose and limits

The timeline shows, for the user's own room, how a simple box model expects combustion products to build up over the night with the room closed, compared with a 2-inch window opening. It is an explanation aid. It is **illustrative and provisional**: it is not a measurement, not a prediction of CO concentration, and it never changes `coLevel`, `coScore`, actions or questions. Model version: `vent-timeline.2026-12-17.1`, a JSON parameter file bundled in `timeline/` (`bk-shared`), immutable once released.

### 11.7.2 When it is produced

Only when the final assessment has a `PRESENT` CO-domain fact with `IN` location, and `coLevel ≠ INCONCLUSIVE`. It is not produced for electric heaters alone (no combustion).

### 11.7.3 Inputs

| Input | Source | Default and unknown handling |
|---|---|---|
| Volume `V` (m³) | Profile `dimensions` (L × W × H), else `sizeClass` | Size class volumes: sleeping and other rooms `SMALL` 20, `MEDIUM` 35, `LARGE` 55; bathrooms 6, 10, 15. Unknown size → `LARGE`, which shows the smallest benefit from the opening (cautious) |
| Closed air-change rate `λ0` (h⁻¹) | Parameter file | 0.30; 0.15 if `sealing = YES` [PROVISIONAL] |
| Opening area `A` (m²) | Parameter file | 2 in (0.0508 m) × 0.60 m sash width = 0.0305 m² |
| Discharge coefficient `Cd` | Parameter file | 0.6 [PROVISIONAL] |
| Effective air speed `u` (m/s) | Parameter file | 0.2, a calm night [PROVISIONAL] |
| Horizon `H` (h) and step | `roomUse` | `SLEEPING`/`OTHER`: from start to 06:00 the next morning, at most 8 h, at least 2 h; step 15 min. `BATHING`: 0.5 h, step 1 min |
| Start | Profile `plannedStartLocal` | 22:00 if absent; bathing timelines start at 0 min |
| Marker | — | 02:00 for night timelines if inside the horizon; `showerMin` (default 15) for bathing |
| Emission | — | Constant over the horizon (worst case). Its magnitude cancels in the normalisation, so source type does not change the curves. |

### 11.7.4 Formulas (provisional engineering rules)

Single well-mixed zone with constant emission `G` and air-change rate `λ`: `C(t) = G / (λV) · (1 − e^(−λt))`. Opening airflow `Q = Cd · A · u · 3600` (m³/h); `λv = λ0 + Q / V`.

Both curves are expressed as an index relative to the closed room at the end of the horizon:

* `I_closed(t) = 100 · (1 − e^(−λ0·t)) / (1 − e^(−λ0·H))`
* `I_opening(t) = 100 · (λ0 / λv) · (1 − e^(−λv·t)) / (1 − e^(−λ0·H))`
* `ratioAtMarker = round(100 · I_opening(tm) / I_closed(tm))` (percent of the closed-room curve at the marker)

Values are computed in IEEE double precision and rounded half-up to one decimal place with Python `decimal`. With the defaults, `Q` = 13.17 m³/h.

### 11.7.5 Output and presentation

```ts
interface Timeline {
  modelVersion: "vent-timeline.2026-12-17.1"; illustrative: true; provisional: true;
  inputs: { volumeM3: number; volumeSource: "DIMENSIONS" | "SIZE_CLASS" | "DEFAULT_LARGE";
            lambdaClosed: number; lambdaOpening: number; startLocal: string; horizonMin: number };
  points: { tMin: number; clockLocal: string; closed: number; opening: number }[];
  marker: { tMin: number; clockLocal: string; ratioPercent: number } | null;
  captionTextId: "TXT_TL_CAPTION_NIGHT" | "TXT_TL_CAPTION_BATH";
  disclaimerTextIds: ["TXT_TL_ILLUSTRATIVE", "TXT_TL_NOT_A_FIX", "TXT_TL_PROVISIONAL"];
}
```

| Text id | English text |
|---|---|
| `TXT_TL_TITLE` | Illustration: closed room versus a 2-inch opening |
| `TXT_TL_CAPTION_NIGHT` | In this simple model, at {clock} the build-up with a 2-inch opening is about {ratio}% of the closed-room curve. |
| `TXT_TL_CAPTION_BATH` | In this simple model, after {minutes} minutes the build-up with a 2-inch opening is about {ratio}% of the closed-room curve. |
| `TXT_TL_ILLUSTRATIVE` | This is an illustration from a simple model. It is not a measurement of carbon monoxide. |
| `TXT_TL_NOT_A_FIX` | An opening slows the build-up in this model. It does not make it acceptable to sleep with a burning angithi or heater in the room. |
| `TXT_TL_PROVISIONAL` | The model's assumptions are provisional and have not been checked by a safety expert. |

Presentation rules: the y-axis is labelled `TXT_TL_AXIS` ("Relative build-up, closed room at end = 100") with no unit; both lines use neutral colours (never green); the chart is never shown above the critical banner or the actions; for `CRITICAL` results `TXT_TL_NOT_A_FIX` is shown first; the four mandatory disclaimers (11.3) remain on the same screen. The chart is interactive: the user scrubs along the time axis, and may change the room size or start time, which calls `GET /v1/checks/{checkId}/timeline` (14.4) with what-if parameters; what-if results are not stored.

### 11.7.6 Tests

| # | Inputs | Expected |
|---|---|---|
| TL1 | Night, `SMALL` (20 m³), unsealed, start 22:00 | `λv` 0.9584; at 02:00 closed 76.9, opening 33.7, ratio 44 |
| TL2 | Night, `MEDIUM` (35 m³) | `λv` 0.6762; at 02:00 opening 45.5, ratio 59 |
| TL3 | Night, `LARGE` (55 m³) or size unknown | `λv` 0.5394; at 02:00 opening 54.1, ratio 70; `volumeSource` `SIZE_CLASS` or `DEFAULT_LARGE` |
| TL4 | Night, `SMALL`, `sealing = YES` | `λ0` 0.15; at 02:00 closed 64.6, opening 25.5, ratio 40 |
| TL5 | Night, dimensions 3 × 3 × 2.7 (24.3 m³) | at 02:00 opening 37.8, ratio 49 |
| TL6 | Bathing, `SMALL` (6 m³), marker 15 min | closed 51.9, opening 40.1, ratio 77 |
| TL7 | Bathing, `LARGE` (15 m³) | closed 51.9, opening 46.6, ratio 90 |
| TL8 | Any | `opening(t) ≤ closed(t)` for every point; `closed` at the last point = 100.0 |
| TL9 | E1 with and without timeline computation | Identical `Assessment` |
| TL10 | Text scan | No `TXT_TL_*` text contains "safe", "ppm", "mg", "level of CO" or a concentration unit |
| TL11 | Electric heater only (E11) | No timeline (`timeline = null`) |


# 12. NightWatch state machine

## 12.1 Status models

| Entity | Attribute | Values | Terminal values |
|---|---|---|---|
| `WATCH` | `status` | `SCHEDULED`, `ACTIVE`, `CANCELLING`, `COMPLETED`, `CANCELLED`, `FAILED` | `COMPLETED`, `CANCELLED`, `FAILED` |
| `WATCH` | `endReason` | `SCHEDULE_END`, `SHOWER_DONE`, `INCIDENT_CLOSED`, `USER_CANCELLED`, `SYSTEM_FAILURE`, `SCHEDULE_NOT_STARTED`, `ACCOUNT_DELETED`, `DEMO_RESET` | — |
| `WATCH` | `demo` | `true` for demo watches (12.12), otherwise absent | — |
| `CYCLE` | `status` | `AWAITING_CHECKIN`, `INCIDENT_OPEN`, `HELP_REQUESTED`, `NO_RESPONSE`, `RESOLVED_OK`, `CLOSED` | `RESOLVED_OK`, `CLOSED` |
| `CYCLE` | `kind` | `CHECKIN`, `HELP` (created by a help request during an idle period) | — |
| `CYCLE` | `closeOutcome` | `HANDLED`, `FALSE_ALARM`, `CONFIRMED_OK`, `UNCONFIRMED_TIMEOUT`, `SYSTEM_FAILURE` | — |
| `CURRENT` | `stage` | `IDLE`, `SLEEPER_PING_1`, `SLEEPER_PING_2`, `FAMILY`, `BUDDY`, `REALERT`, `CLOSURE`, `NONE` | — |

"Incident" means a cycle whose `status` is `INCIDENT_OPEN`, `HELP_REQUESTED` or `NO_RESPONSE`. The API exposes it as `incident` (14.13).

## 12.2 Signals and acknowledgement outcomes

| Signal | Produced by | Delivered as |
|---|---|---|
| `ACK_OK` | A person (sleeper or contact) through `POST /v1/acks` | `SendTaskSuccess` output `{"outcome":"ACK_OK", ...}` |
| `ACK_HELP` | A person through `POST /v1/acks` or `POST /v1/watches/{watchId}/help` | `SendTaskSuccess` output `{"outcome":"ACK_HELP", ...}` |
| `ACK_TIMEOUT` | Step Functions, when a ping or alert task reaches its timeout | `States.Timeout` caught by the task |
| `IDLE_ELAPSED` | Step Functions, when `IdleUntilNextCheck` times out | `States.Timeout` (normal path) |
| `INCIDENT_CLOSED` | A person through `POST /v1/watches/{watchId}/incident/close` | `SendTaskSuccess` output `{"outcome":"INCIDENT_CLOSED", "closeOutcome": ...}` |
| `FAST_FORWARD` | The demo owner through `POST /v1/demo/sessions/{sessionId}/fast-forward`; accepted only for `demo` watches at stage `IDLE` | `SendTaskSuccess` output `{"outcome":"FAST_FORWARD", "targetSimTime": ...}` |

Callback output schema (`$.signal`):

```json
{ "outcome": "ACK_OK | ACK_HELP | INCIDENT_CLOSED | FAST_FORWARD",
  "ackId": "ack_...", "cycleSeq": 4, "actorRole": "SLEEPER | FAMILY | BUDDY",
  "channel": "SECRET | JWT | RESCUE_TOKEN | CANCEL | null", "targetSimTime": "string | null",
  "attestation": "SELF | SPOKE_DIRECTLY | CHECKED_IN_PERSON | null",
  "closeOutcome": "HANDLED | FALSE_ALARM | CONFIRMED_OK | null" }
```

## 12.3 Attestation

| Attestation | Meaning | Allowed actor |
|---|---|---|
| `SELF` | The sleeper confirms they are fine | Sleeper |
| `SPOKE_DIRECTLY` | The contact spoke to the sleeper by phone or in person and the sleeper responded | Family, buddy |
| `CHECKED_IN_PERSON` | The contact physically checked the sleeper | Family, buddy |

## 12.4 Acknowledgement semantics

| Actor | Channel | Outcome | Attestation | Accepted when (cycle `status`) | Effect on cycle | Workflow effect |
|---|---|---|---|---|---|---|
| Sleeper | Ack secret or JWT | `ACK_OK` | `SELF` | `AWAITING_CHECKIN`, `INCIDENT_OPEN` | → `RESOLVED_OK` | Callback → `RecordCheckInOk` or `ResolveCycle` |
| Sleeper | Ack secret or JWT | `ACK_OK` | `SELF` | `NO_RESPONSE` | → `CLOSED` (`CONFIRMED_OK`) | Callback at `CLOSURE` → `CloseCycle` |
| Family or buddy | JWT or rescue token | `ACK_OK` | `SPOKE_DIRECTLY` or `CHECKED_IN_PERSON` | `INCIDENT_OPEN` | → `RESOLVED_OK` | Callback → `ResolveCycle` |
| Family or buddy | JWT or rescue token | `ACK_OK` | `SPOKE_DIRECTLY` or `CHECKED_IN_PERSON` | `NO_RESPONSE` | → `CLOSED` (`CONFIRMED_OK`) | Callback → `CloseCycle` |
| Any of the above | — | `ACK_OK` | — | `HELP_REQUESTED` | none; `409 ACK_NOT_APPLICABLE` | none (closure endpoint required) |
| Sleeper | Ack secret or JWT | `ACK_HELP` | — | `AWAITING_CHECKIN`, `INCIDENT_OPEN`, `NO_RESPONSE`, or no open cycle while watch `ACTIVE` | → `HELP_REQUESTED` (new `HELP` cycle if none open) | Callback → `HelpRequested` |
| Family or buddy | JWT or rescue token | `ACK_HELP` | — | `INCIDENT_OPEN`, `NO_RESPONSE` | → `HELP_REQUESTED` | Callback → `HelpRequested` |
| Sleeper, family or buddy | JWT | `INCIDENT_CLOSED` | — | `HELP_REQUESTED`, `NO_RESPONSE` | → `CLOSED` (`HANDLED` or `FALSE_ALARM`) | Callback → `CloseCycle` |
| Step Functions | — | `ACK_TIMEOUT` | — | any waiting stage | per 12.6 | next escalation stage |

Rules:

* **Only `ACK_OK` with a permitted attestation resolves a cycle.** `ACK_HELP` never resolves; it always opens or escalates to `HELP_REQUESTED`.
* `HELP_REQUESTED` can only end through `INCIDENT_CLOSED` or the closure timeout.
* Contacts cannot send `ACK_OK` during `AWAITING_CHECKIN` (they have not been alerted).
* An acknowledgement for a cycle in a terminal status, or for any cycle other than the watch's latest cycle, has no effect (stale).
* A rescue token authenticates exactly one contact for one cycle; it cannot close an incident (`INCIDENT_CLOSED` requires a JWT).
* The check-in method (tap, notification action, spoken code; 12.14) is recorded on the `ACK` as `method` and has no effect on semantics.

## 12.5 Workflow diagram

<!-- fig:nightwatch -->
```mermaid
stateDiagram-v2
  [*] --> InitWatch
  InitWatch --> ComputeNextCheck
  ComputeNextCheck --> IsWatchOver
  IsWatchOver --> CompleteWatch: done
  IsWatchOver --> IdleUntilNextCheck: not done
  IdleUntilNextCheck --> StartCycle: IDLE_ELAPSED
  IdleUntilNextCheck --> HelpRequested: ACK_HELP
  IdleUntilNextCheck --> ApplyFastForward: FAST_FORWARD (demo)
  ApplyFastForward --> StartCycle
  StartCycle --> PingSleeper1: no pending help
  StartCycle --> HelpRequested: pending help
  PingSleeper1 --> RecordCheckInOk: ACK_OK
  PingSleeper1 --> HelpRequested: ACK_HELP
  PingSleeper1 --> OpenIncident: ACK_TIMEOUT
  RecordCheckInOk --> ComputeNextCheck
  OpenIncident --> PingSleeper2
  PingSleeper2 --> AlertFamily: ACK_TIMEOUT
  AlertFamily --> AlertBuddy: ACK_TIMEOUT
  AlertBuddy --> PrepareRealert: ACK_TIMEOUT
  PrepareRealert --> RealertAll: rounds left
  PrepareRealert --> EscalationExhausted: exhausted
  RealertAll --> PrepareRealert: ACK_TIMEOUT
  PingSleeper2 --> RouteIncidentAck: ack
  AlertFamily --> RouteIncidentAck: ack
  AlertBuddy --> RouteIncidentAck: ack
  RealertAll --> RouteIncidentAck: ack
  RouteIncidentAck --> ResolveCycle: ACK_OK
  RouteIncidentAck --> HelpRequested: ACK_HELP
  ResolveCycle --> BroadcastResolved
  BroadcastResolved --> ComputeNextCheck
  HelpRequested --> BroadcastHelp
  BroadcastHelp --> AwaitClosure
  EscalationExhausted --> BroadcastNoResponse
  BroadcastNoResponse --> AwaitClosure
  AwaitClosure --> CloseCycle: INCIDENT_CLOSED or ACK_OK
  AwaitClosure --> HelpRequested: ACK_HELP
  AwaitClosure --> CloseCycleUnconfirmed: timeout
  CloseCycle --> BroadcastClosed
  BroadcastClosed --> CompleteWatch
  CloseCycleUnconfirmed --> CompleteWatch
  CompleteWatch --> BroadcastWatchCompleted
  BroadcastWatchCompleted --> [*]
```

## 12.6 State specification

All Lambda tasks share the retrier `R-LAMBDA`: `ErrorEquals` = `Lambda.ServiceException`, `Lambda.AWSLambdaException`, `Lambda.SdkClientException`, `Lambda.TooManyRequestsException`; `IntervalSeconds` 1; `MaxAttempts` 3; `BackoffRate` 2.

| State | Type | Resource / operation | Input → `ResultPath` | Success transition | Catch and timeout transitions |
|---|---|---|---|---|---|
| `InitWatch` | Task | `wf-steps` `initWatch` | `$.watchId` → `$.init` | `InitOutcome` | `States.ALL` → `HandleSystemFailure` |
| `InitOutcome` | Choice | — | `$.init.duplicate` | `true` → `DuplicateExecution`; else `ComputeNextCheck` | — |
| `DuplicateExecution` | Succeed | — | — | — | — |
| `ComputeNextCheck` | Task | `wf-steps` `nextCheck` | → `$.next` | `IsWatchOver` | `States.ALL` → `HandleSystemFailure` |
| `IsWatchOver` | Choice | — | `$.next.done` | `true` → `CompleteWatch`; else `IdleUntilNextCheck` | — |
| `IdleUntilNextCheck` | Task `.waitForTaskToken` | `wf-steps` `registerIdleWait`; `TimeoutSecondsPath $.next.secondsUntilCheck` | → `$.signal` | Choice `RouteIdleSignal` | `States.Timeout` → `StartCycle`; other errors → `IdleFallbackWait` |
| `IdleFallbackWait` | Wait | `SecondsPath $.next.secondsUntilCheck` | — | `StartCycle` | — |
| `RouteIdleSignal` | Choice | — | `$.signal.outcome` | `ACK_HELP` → `HelpRequested`; `FAST_FORWARD` → `ApplyFastForward`; default → `StartCycle` | — |
| `ApplyFastForward` | Task | `wf-steps` `applyFastForward` | `$.signal` → `$.ff` | `StartCycle` | `States.ALL` → `StartCycle` |
| `StartCycle` | Task | `wf-steps` `startCycle` | → `$.cycle` | Choice `AfterStartCycle` | `States.ALL` → `PingSleeper1` (`$.degraded`) |
| `AfterStartCycle` | Choice | — | `$.cycle.pendingHelp` | `true` → `HelpRequested`; else `PingSleeper1` | — |
| `PingSleeper1` | Task `.waitForTaskToken` | `wf-notifier` `notify` stage `SLEEPER_PING_1`; `TimeoutSecondsPath $.cfg.pingTimeoutSec` | → `$.signal` | Choice `RouteCheckInAck` | `States.Timeout`, `States.TaskFailed`, `States.ALL` → `OpenIncident` |
| `RouteCheckInAck` | Choice | — | `$.signal.outcome` | `ACK_OK` → `RecordCheckInOk`; `ACK_HELP` → `HelpRequested`; default → `OpenIncident` | — |
| `RecordCheckInOk` | Task | `wf-steps` `recordCheckInOk` | — | `ComputeNextCheck` | `States.ALL` → `ComputeNextCheck` |
| `OpenIncident` | Task | `wf-steps` `openIncident` | → `$.open` | Choice `AfterOpenIncident` | `States.ALL` → `PingSleeper2` (`$.degraded`) |
| `AfterOpenIncident` | Choice | — | `$.open.cycleStatus` | `RESOLVED_OK` → `RecordCheckInOk`; `HELP_REQUESTED` → `HelpRequested`; default → `PingSleeper2` | — |
| `PingSleeper2` | Task `.waitForTaskToken` | `notify` stage `SLEEPER_PING_2`; timeout `$.cfg.secondPingTimeoutSec` | → `$.signal` | `RouteIncidentAck` | timeout / failure → `AlertFamily` |
| `AlertFamily` | Task `.waitForTaskToken` | `notify` stage `FAMILY`; timeout `$.cfg.familyTimeoutSec` | → `$.signal` | `RouteIncidentAck` | timeout / failure (including `BK.NoRecipients`) → `AlertBuddy` |
| `AlertBuddy` | Task `.waitForTaskToken` | `notify` stage `BUDDY`; timeout `$.cfg.buddyTimeoutSec` | → `$.signal` | `RouteIncidentAck` | timeout / failure → `PrepareRealert` |
| `PrepareRealert` | Task | `wf-steps` `prepareRealert` | → `$.realert` | Choice `RealertOrExhaust` | `States.ALL` → `EscalationExhausted` |
| `RealertOrExhaust` | Choice | — | `$.realert.exhausted` | `true` → `EscalationExhausted`; else `RealertAll` | — |
| `RealertAll` | Task `.waitForTaskToken` | `notify` stage `REALERT` (sleeper, family, buddies); timeout `$.cfg.realertEverySec` | → `$.signal` | `RouteIncidentAck` | timeout / failure → `PrepareRealert` |
| `RouteIncidentAck` | Choice | — | `$.signal.outcome` | `ACK_OK` → `ResolveCycle`; `ACK_HELP` → `HelpRequested`; default → `PrepareRealert` | — |
| `ResolveCycle` | Task | `wf-steps` `resolveCycle` | — | `BroadcastResolved` | `States.ALL` → `BroadcastResolved` |
| `BroadcastResolved` | Task | `wf-notifier` `broadcast` kind `RESOLVED` | — | `ComputeNextCheck` | `States.ALL` → `ComputeNextCheck` |
| `HelpRequested` | Task | `wf-steps` `markHelpRequested` | → `$.help` | `BroadcastHelp` | `States.ALL` → `BroadcastHelp` |
| `BroadcastHelp` | Task | `broadcast` kind `EMERGENCY_HELP` | — | `AwaitClosure` | `States.ALL` → `AwaitClosure` |
| `EscalationExhausted` | Task | `wf-steps` `escalationExhausted` | — | `BroadcastNoResponse` | `States.ALL` → `BroadcastNoResponse` |
| `BroadcastNoResponse` | Task | `broadcast` kind `EMERGENCY_NO_RESPONSE` | — | `AwaitClosure` | `States.ALL` → `AwaitClosure` |
| `AwaitClosure` | Task `.waitForTaskToken` | `wf-steps` `registerClosureWait`; timeout `$.cfg.closureTimeoutSec` | → `$.signal` | Choice `RouteClosure` | `States.Timeout` → `CloseCycleUnconfirmed`; other errors → `ClosureFallbackWait` |
| `ClosureFallbackWait` | Wait | `SecondsPath $.cfg.closureTimeoutSec` | — | `CloseCycleUnconfirmed` | — |
| `RouteClosure` | Choice | — | `$.signal.outcome` | `INCIDENT_CLOSED` or `ACK_OK` → `CloseCycle`; `ACK_HELP` → `HelpRequested` | — |
| `CloseCycle` | Task | `wf-steps` `closeCycle` (outcome from signal) | — | `BroadcastClosed` | `States.ALL` → `BroadcastClosed` |
| `BroadcastClosed` | Task | `broadcast` kind `INCIDENT_CLOSED` | — | `CompleteWatch` | `States.ALL` → `CompleteWatch` |
| `CloseCycleUnconfirmed` | Task | `closeCycle` outcome `UNCONFIRMED_TIMEOUT` | — | `CompleteWatch` | `States.ALL` → `CompleteWatch` |
| `CompleteWatch` | Task | `wf-steps` `completeWatch` | — | `BroadcastWatchCompleted` | `States.ALL` → `HandleSystemFailure` |
| `BroadcastWatchCompleted` | Task | `broadcast` kind `WATCH_COMPLETED` (sleeper only) | — | `WatchSucceeded` | `States.ALL` → `WatchSucceeded` |
| `WatchSucceeded` | Succeed | — | — | — | — |
| `HandleSystemFailure` | Task | `wf-steps` `handleSystemFailure` | — | `BroadcastMonitoringStopped` | `States.ALL` → `BroadcastMonitoringStopped` |
| `BroadcastMonitoringStopped` | Task | `broadcast` kind `MONITORING_STOPPED` (sleeper and contacts) | — | `WatchFailed` | `States.ALL` → `WatchFailed` |
| `WatchFailed` | Fail | `Error: BK.SystemFailure` | — | — | — |

Every Task state also has `R-LAMBDA`. `TimeoutSecondsPath` values are integers ≥ 1, computed by `wf-steps`. Each escalation-path bookkeeping failure continues to the next notification stage rather than to `HandleSystemFailure` (principle P8); the `$.degraded` flag is set and `EscalationDegraded` is emitted.

## 12.7 Task operations

| Operation | Reads | Writes (all conditional) | Returns |
|---|---|---|---|
| `initWatch` | `WATCH`, SSM `watch/*`, `shower/*` or, for `demo` watches, `demo/timing/*` | `WATCH` → `ACTIVE`, sets `executionArn` and the `cfg` snapshot (demo timing profile for `demo` watches, 12.12); condition `#status IN (SCHEDULED, ACTIVE) AND (attribute_not_exists(executionArn) OR executionArn = :me)`; removes `GSI3*` | `{duplicate, cfg}`; `duplicate = true` when the condition fails (another execution owns the watch, or the watch is `CANCELLED`/terminal) |
| `nextCheck` | `WATCH` | `WATCH.nextCheckAt` (and `nextCheckSimAt` for demo) | `{done, secondsUntilCheck}`; `done` when `mode = NIGHT` and the next check time > `endAt`, or `mode = SHOWER` and one cycle finished. For demo watches all times are simulated (12.12) and `secondsUntilCheck = max(1, ceil((nextCheckSim − simNow) / clockRate))` |
| `applyFastForward` | `WATCH` (`demo = true`) | `WATCH.sim.offsetSec` so that `simNow = targetSimTime`; `nextCheckSimAt = targetSimTime`; condition `demo = true AND #status = ACTIVE` | `{simNow}` |
| `registerIdleWait` | `WATCH.pendingHelp` | `CURRENT` = `{stage: IDLE, taskToken, tokenVersion+1}` | If `pendingHelp` is set: immediately `SendTaskSuccess(ACK_HELP)` |
| `startCycle` | `WATCH` | If `WATCH.pendingHelp` is set: no cycle is created here (`markHelpRequested` creates the `HELP` cycle). Otherwise `WATCH.lastCycleSeq` +1 (condition `status = ACTIVE`) and Put `CYCLE` (`AWAITING_CHECKIN`, `kind CHECKIN`) | `{cycleSeq, pendingHelp}` |
| `openIncident` | `CYCLE` | `AWAITING_CHECKIN` → `INCIDENT_OPEN`, `incidentOpenedAt` | `{cycleStatus}` (current status if the condition failed) |
| `recordCheckInOk` | — | `WATCH.lastCheckInOkAt` | — |
| `resolveCycle` | `CYCLE` | `INCIDENT_OPEN` → `RESOLVED_OK` if not already (idempotent) | — |
| `markHelpRequested` | `CYCLE`, `WATCH` | Open cycle → `HELP_REQUESTED`; if no open cycle, `startCycle` with `kind HELP`; clears `WATCH.pendingHelp` | `{cycleSeq}` |
| `prepareRealert` | `CYCLE` | `CYCLE.realertRound` +1 | `{round, exhausted: round > cfg.realertRounds}` |
| `escalationExhausted` | `CYCLE` | `INCIDENT_OPEN` → `NO_RESPONSE` | — |
| `registerClosureWait` | `CYCLE` | `CURRENT` = `{stage: CLOSURE, taskToken}` | If the cycle is already `CLOSED`: immediately `SendTaskSuccess(INCIDENT_CLOSED)` |
| `closeCycle` | `CYCLE` | non-terminal → `CLOSED` with `closeOutcome` | — |
| `completeWatch` | `WATCH` | `ACTIVE` → `COMPLETED` with `endReason`; delete `ACTIVEWATCH`; `CURRENT.stage = NONE` | — |
| `handleSystemFailure` | `WATCH`, `CYCLE` | `WATCH` → `FAILED`; open cycle → `CLOSED` (`SYSTEM_FAILURE`); delete `ACTIVEWATCH` | — |
| `reconcileExecution` | EventBridge event, `WATCH` | If execution `ABORTED`: `CANCELLING` → `CANCELLED`, delete `ACTIVEWATCH`, async broadcast `CANCELLED`. If `FAILED` or `TIMED_OUT` and watch non-terminal: as `handleSystemFailure` plus async broadcast `MONITORING_STOPPED` | — |

`notify` (wf-notifier, callback) for stage *s*:

1. Read `WATCH` and the latest `CYCLE`. If `WATCH.status` is `CANCELLING` or terminal: `SendTaskFailure(BK.WatchInactive)`.
2. If the cycle is `RESOLVED_OK`: `SendTaskSuccess` with the stored resolution (`ACK_OK`). If `HELP_REQUESTED`: `SendTaskSuccess(ACK_HELP)`. This guard recovers callbacks lost in races.
3. Write `CURRENT = {stage: s, cycleSeq, taskToken, tokenVersion + 1, timeoutAt}`.
4. Resolve recipients: `SLEEPER_PING_*` → sleeper; `FAMILY` → accepted family contacts; `BUDDY` → accepted buddies (the primary buddy first); `REALERT` → all. For a `demo` watch, contacts are filtered to `testContact = true` whose user is in group `demo` (12.12.4); filtered contacts get a `DELIVERY` with `result = SKIPPED_DEMO` and no message. If none remain: `SendTaskFailure(BK.NoRecipients)`.
5. For each recipient: create `PING` (`pingId`, `stepKey = c{cycleSeq}:{s}:{round}`, recipient role, `ackSecretHash` for the sleeper only, `expiresAt = timeoutAt + 6 h`).
6. Dedupe: `PutItem SENT#{stepKey}` with `attribute_not_exists`. If it exists (task retry), skip sending and return (token already registered in step 3).
7. For contact recipients at `FAMILY`, `BUDDY` and `REALERT`, issue or reuse a rescue token (12.13.1). Send Web Push to every subscription of each recipient (14.6, 16.6); send email to contacts with email alerts enabled (14.6, 16.8); send SMS only if enabled and not demo (16.8). Record one `DELIVERY` item per message and channel. Channels are sent in parallel and none is waited on beyond its own timeout.
8. Record `CYCLE.alertedRoles` (set add).

`broadcast` (plain task) applies the same recipient resolution, demo filter, channels and rescue-token rules for its kind, without a task token and without `PING` items.

## 12.8 Relationship between execution, watch, cycle and token

| Execution status | `WATCH.status` | Latest `CYCLE.status` | `CURRENT.stage` | Active token |
|---|---|---|---|---|
| `RUNNING` (before `InitWatch`) | `SCHEDULED` | — | — | none |
| `RUNNING`, idle | `ACTIVE` | none or terminal | `IDLE` | idle token |
| `RUNNING`, check-in | `ACTIVE` | `AWAITING_CHECKIN` | `SLEEPER_PING_1` | ping token |
| `RUNNING`, escalation | `ACTIVE` | `INCIDENT_OPEN` | `SLEEPER_PING_2`, `FAMILY`, `BUDDY` or `REALERT` | stage token |
| `RUNNING`, emergency | `ACTIVE` | `HELP_REQUESTED` or `NO_RESPONSE` | `CLOSURE` | closure token |
| `SUCCEEDED` | `COMPLETED` | terminal | `NONE` | none |
| `ABORTED` | `CANCELLING` → `CANCELLED` | `RESOLVED_OK` or terminal | `NONE` | none |
| `FAILED` / `TIMED_OUT` | `FAILED` | `CLOSED` (`SYSTEM_FAILURE`) or terminal | `NONE` | none |

Invariants: (1) at most one non-terminal cycle per watch, and it is the cycle with the highest `cycleSeq`; (2) `CURRENT.cycleSeq` equals that cycle's `cycleSeq` whenever `CURRENT.stage` ∉ {`IDLE`, `NONE`}; (3) a user has an `ACTIVEWATCH` item if and only if they have a watch with a non-terminal status.

## 12.9 Acknowledgement processing (`api-acks`, `api-watches`)

1. Authenticate (16.4). Load `PING` by `pingId`; resolve `watchId`, `cycleSeq`, recipient role.
2. Authorise the actor and outcome against 12.4.
3. Idempotency: compute `ackId = "ack_" + base32(sha256(watchId | actorSub | Idempotency-Key))[:26]`. If `ACK#ackId` exists, return its stored response (`200`, `replayed: true`).
4. Staleness: if `cycleSeq` ≠ `WATCH.lastCycleSeq`, or the cycle status is terminal, `PutItem ACK` with `effect = NO_EFFECT_STALE` and return `200`.
5. `TransactWriteItems`: (a) `Put ACK` with `attribute_not_exists`; (b) `Update CYCLE` with the status transition from 12.4 and condition `#status IN (:allowed)`; (c) `ConditionCheck WATCH` `#status = ACTIVE`; (d) for secret-channel acks, `Update PING` `SET secretUsedAt` with condition `attribute_not_exists(secretUsedAt)`.
6. If the transaction is cancelled because of (b): re-read the cycle; `PutItem ACK` with `effect = NO_EFFECT_ALREADY_RESOLVED` or `NO_EFFECT_STALE`; return `200`.
7. Read `CURRENT`. If `CURRENT.cycleSeq = cycleSeq` (or `stage = IDLE` for help), call `SendTaskSuccess(CURRENT.taskToken, signal)`.
8. On `TaskTimedOut`, `TaskDoesNotExist` or `InvalidToken`: wait 200 ms, re-read `CURRENT` once, retry if `tokenVersion` changed. If it still fails, return `202` with `effect = APPLIED_PENDING_WORKFLOW`; the `notify` and `register*` guards will deliver the outcome at the next stage.
9. For `ACK_HELP` while `CURRENT.stage = IDLE` and no callback succeeded: set `WATCH.pendingHelp`; `registerIdleWait` delivers it.

Concurrency outcomes: two simultaneous `ACK_OK`s → exactly one transitions the cycle; the other returns `NO_EFFECT_ALREADY_RESOLVED`. `ACK_OK` racing `ACK_HELP` on `INCIDENT_OPEN` → whichever commits first wins; if `ACK_OK` wins and then `ACK_HELP` arrives, the cycle is `RESOLVED_OK`, so help is applied as a new `HELP` cycle (12.4 row "no open cycle while watch `ACTIVE`") and is never lost.

## 12.10 Watch initiation and cancellation

**Immediate start.** `createWatch` writes `WATCH (ACTIVE)` and `ACTIVEWATCH` in one transaction, then `StartExecution(name = watchId, input = {"watchId": ...})`. Because Standard execution names are unique, a retried start with the same name and input does not create a second execution.

**Scheduled start.** `createWatch` writes `WATCH (SCHEDULED)` and `ACTIVEWATCH`, then `CreateSchedule`:

| Field | Value |
|---|---|
| `Name` | `watchId` |
| `GroupName` | `bk-{env}` |
| `ScheduleExpression` | `at(YYYY-MM-DDThh:mm:ss)` (UTC) |
| `ScheduleExpressionTimezone` | `UTC` |
| `FlexibleTimeWindow` | `{"Mode": "OFF"}` |
| `Target` | State machine ARN, `RoleArn` = scheduler role, `Input` = `{"watchId": ...}` |
| `RetryPolicy` | `MaximumEventAgeInSeconds: 300`, `MaximumRetryAttempts: 3` |
| `DeadLetterConfig` | `bk-{env}-scheduler-dlq` |
| `ActionAfterCompletion` | `DELETE` |

Duplicate executions from scheduler retries are absorbed by `initWatch` (`duplicate = true` → `DuplicateExecution`). `maint-sweeper` marks a `SCHEDULED` watch `FAILED` (`endReason SCHEDULE_NOT_STARTED`) if it is still `SCHEDULED` 5 minutes after `startAt`, and broadcasts `MONITORING_STOPPED` to the sleeper.

**Cancellation** (`DELETE /v1/watches/{watchId}`, owner only):

| Watch state | Behaviour |
|---|---|
| `SCHEDULED` | `DeleteSchedule` (ignore `ResourceNotFoundException`); if an execution named `watchId` exists, treat as `ACTIVE`; else transaction `WATCH → CANCELLED`, delete `ACTIVEWATCH`. `200`. |
| `ACTIVE`, latest cycle `HELP_REQUESTED` or `NO_RESPONSE` | `409 WATCH_CANCEL_BLOCKED` (close the incident first) |
| `ACTIVE`, otherwise | Transaction: `WATCH → CANCELLING`; if the latest cycle is `AWAITING_CHECKIN` or `INCIDENT_OPEN`: cycle → `RESOLVED_OK` with `resolvedVia = CANCEL` and an `ACK` (`ACK_OK`, `SELF`, channel `CANCEL`). Then `StopExecution(cause = "USER_CANCELLED")`. `202`. `reconcileExecution` completes the transition and notifies alerted contacts. |
| `CANCELLING` | `202` (idempotent) |
| Terminal | `409 WATCH_NOT_ACTIVE` |

## 12.11 Workflow acceptance scenarios

Each scenario MUST pass as an integration test against a deployed `dev` stack. Scenarios W1 to W14, W17 and W18 run as demo watches (12.12) between test users whose contacts are test contacts, so they use the compressed timing profile; the escalation logic is identical to real watches. W15 and W16 need a scheduled start, which demo watches do not have, so they run as real watches between test users with a start 2 minutes ahead and are cancelled or completed by the test.

| # | Scenario | Expected end state |
|---|---|---|
| W1 | Night watch, sleeper answers every check-in with `ACK_OK` | Execution `SUCCEEDED`; watch `COMPLETED` (`SCHEDULE_END`); all cycles `RESOLVED_OK`; no contact notified |
| W2 | First ping unanswered, second ping answered by sleeper | Cycle `INCIDENT_OPEN` → `RESOLVED_OK`; no family alert sent; watch continues |
| W3 | No answer until buddy sends `ACK_OK` `CHECKED_IN_PERSON` | Family and buddy alerted; cycle `RESOLVED_OK` (`resolvedBy.actorRole = BUDDY`); `RESOLVED` broadcast; watch continues |
| W4 | Family sends `ACK_HELP` at `FAMILY` stage | Cycle `HELP_REQUESTED`; `EMERGENCY_HELP` to all contacts; `CURRENT.stage = CLOSURE`; after `INCIDENT_CLOSED` (`HANDLED`) watch `COMPLETED` (`INCIDENT_CLOSED`) |
| W5 | `ACK_OK` sent while cycle is `HELP_REQUESTED` | `409 ACK_NOT_APPLICABLE`; cycle unchanged |
| W6 | Nobody answers anything | Realert rounds run `realertRounds` times; cycle `NO_RESPONSE`; `EMERGENCY_NO_RESPONSE` sent; after closure timeout cycle `CLOSED` (`UNCONFIRMED_TIMEOUT`), watch `COMPLETED` |
| W7 | Sleeper presses help during an idle period | New `HELP` cycle; emergency broadcast within 10 s of the request |
| W8 | Duplicate `POST /v1/acks` with the same Idempotency-Key | Second response identical, `replayed = true`; one `ACK` item |
| W9 | Two different actors send `ACK_OK` simultaneously | One `APPLIED`, one `NO_EFFECT_ALREADY_RESOLVED` |
| W10 | Ack for cycle *n−1* while cycle *n* is `INCIDENT_OPEN` | `NO_EFFECT_STALE`; cycle *n* unchanged and still escalating |
| W11 | Owner cancels during `INCIDENT_OPEN` | Execution `ABORTED`; watch `CANCELLED`; alerted contacts receive `CANCELLED` |
| W12 | Owner cancels during `HELP_REQUESTED` | `409 WATCH_CANCEL_BLOCKED` |
| W13 | `wf-notifier` forced to throw for `FAMILY` | Workflow proceeds to `AlertBuddy` without waiting for the family timeout |
| W14 | Watch has no buddy contacts | `AlertBuddy` fails with `BK.NoRecipients` → `PrepareRealert` immediately |
| W15 | Scheduled watch, schedule deleted before firing | Watch `CANCELLED`; no execution |
| W16 | Scheduler delivers the same start twice | One effective execution; the second ends in `DuplicateExecution` |
| W17 | `wf-steps` forced to fail in `CompleteWatch` | Watch `FAILED`; `MONITORING_STOPPED` broadcast; execution `FAILED` |
| W18 | Shower mode, no answer | Same escalation as night mode with `TXT_SHOWER_*` texts; watch ends after closure |
| W19 | Each preset analysed by the deployed model | `PRE_ANGITHI_ROOM` `CRITICAL`; `PRE_GEYSER_BATHROOM` `CRITICAL`; `PRE_ROOM_HEATER` `CRITICAL` (closed window in photo) |
| W20 | Demo angithi preset, start watch, fast-forward to 02:00, nobody answers | Cycle starts at sim 02:00; buddy test contact alerted ≤ 45 s after fast-forward; all items `demo = true` |
| W21 | Demo watch whose owner has a real (non-test) contact and one test buddy | Only the test buddy receives push or email; `ContactSkippedDemo` metric = 1 |
| W22 | Fast-forward during `SLEEPER_PING_1` | `409 DEMO_NOT_IDLE`; workflow unaffected |
| W23 | Buddy presses "They answered and are OK" (`SPOKE_DIRECTLY`) on the rescue card during `BUDDY` | Cycle `RESOLVED_OK`; `ACK.channel = RESCUE_TOKEN`; next card poll shows resolved status without address |
| W24 | Buddy presses "Need emergency help" on the card | Cycle `HELP_REQUESTED`; `EMERGENCY_HELP` broadcast; a following `ACK_OK` from the card → `409 ACK_NOT_APPLICABLE` |
| W25 | Rescue token used 31 minutes after the cycle resolved, and after 12 h | `410 RESCUE_EXPIRED` in both cases |
| W26 | SES returns an error for a buddy's email | Push still sent; `DELIVERY` for email `REJECTED`; escalation timing unchanged |
| W27 | Spoken-code check-in in bedside mode | `ACK_OK`, `method = SPOKEN_CODE`, same effect as tap |
| W28 | `POST /v1/demo/reset` during escalation | Execution `ABORTED`; watch `CANCELLED` (`DEMO_RESET`); demo items deleted; no `CANCELLED` broadcast to non-test contacts |

## 12.12 Demo mode

Demo mode lets a user in the Cognito group `demo` run the complete product flow quickly and repeatably. It uses the real pipeline (Bedrock, engine, timeline, Step Functions, push, email) with three differences: a simulated clock, a compressed timing profile, and hard isolation from real people.

### 12.12.1 Presets

Presets are versioned, bundled data (`presets/demo-presets.2026-12-17.1.json` in `bk-shared`); the photos are static PWA assets (`frontend/public/demo/{presetId}.jpg`, JPEG ≤ 1 MB, EXIF removed) uploaded through the normal presigned POST, so the photo is analysed by the real model under the residency policy and deleted afterwards like any other photo.

| `presetId` | Room profile | `declaredSources` | Watch | Fast-forward target |
|---|---|---|---|---|
| `PRE_ANGITHI_ROOM` | "Demo: bedroom with angithi", `SLEEPING`, `SMALL`, 4 occupants, start 22:00 | `CHARCOAL_ANGITHI` | NIGHT, sim 22:00 to 06:00, interval 60 | 02:00 |
| `PRE_GEYSER_BATHROOM` | "Demo: bathroom with gas geyser", `BATHING`, `SMALL`, 1 occupant | `GAS_GEYSER` | SHOWER, 15 sim minutes | end of shower |
| `PRE_ROOM_HEATER` | "Demo: bedroom with gas room heater", `SLEEPING`, `MEDIUM`, 2 occupants, start 22:30 | `GAS_HEATER` | NIGHT, sim 22:30 to 06:00, interval 60 | 02:00 |

The expected assessment of each preset photo is not hard-coded; the result shown is whatever the pipeline returns. An acceptance test (W19) asserts the expected `coLevel` for each preset against the deployed model and fails if a model update changes it.

### 12.12.2 Simulated clock

| Field (`WATCH.sim`) | Meaning |
|---|---|
| `simStartAt` | Simulated local start, e.g. `2026-12-18T22:00+05:30` stored as UTC |
| `realStartAt` | Real UTC time the execution started |
| `clockRate` | Simulated seconds per real second, `demo/clockRate` (default 60) |
| `offsetSec` | Simulated seconds added by fast-forward (initially 0) |

`simNow = simStartAt + (realNow − realStartAt) · clockRate + offsetSec`. The simulated clock affects only demo check times and displayed times; every timeout, TTL and expiry is in real seconds. The state machine is unchanged apart from the `FAST_FORWARD` signal: the idle task's real timeout is derived from simulated time by `nextCheck`, and fast-forward ends the idle task through its callback token. No EventBridge Scheduler schedule is created for a demo watch (demo watches start immediately), so simulated time never has to be reconciled with a scheduler. Fast-forward is accepted only at stage `IDLE`; at any other stage it returns `409 DEMO_NOT_IDLE`. A fast-forward target earlier than `simNow` is rejected with `422 DEMO_TARGET_IN_PAST`.

### 12.12.3 Timing profile (`demo/timing/*`)

| Key | Default (s, real) |
|---|---|
| `pingTimeoutSec` | 10 |
| `secondPingTimeoutSec` | 8 |
| `familyTimeoutSec` | 8 |
| `buddyTimeoutSec` | 20 |
| `realertEverySec` | 10 |
| `realertRounds` | 1 |
| `closureTimeoutSec` | 300 |

Budget after fast-forward: about 1 s to `PingSleeper1`, 10 s, `OpenIncident`, 8 s, `AlertFamily` (or immediate `BK.NoRecipients` if no family test contact), 8 s, then the buddy alert at about 30 s. With an analysis of up to 15 s, the scripted run fits NFR-10.

### 12.12.4 Isolation

| Control | Specification |
|---|---|
| Authorization | All `/v1/demo/*` routes require group `demo` (`403 DEMO_NOT_PERMITTED`). |
| Flags | `demo = true` on `WATCH`, `CYCLE`, `PING`, `ACK`, `RESCUE`, `DELIVERY`, demo `CHECK` items and in `$.cfg`; `demo: true` in every push payload; `TXT_DEMO_PREFIX` ("DEMO, not a real alert:") on every title, email subject and rescue card. |
| Recipients | `wf-notifier` resolves recipients for a demo watch only from contacts with `CONTACT.testContact = true` whose own user is also in group `demo`. Other contacts are never notified, even if they are the only contacts. |
| Email | Demo email goes only to addresses whose domain or address is in `demo/emailAllowlist`, in addition to the test-contact rule. In an SES sandbox, recipients must also be verified identities. |
| SMS | Never sent for demo watches, whatever `alerts/sms/enabled` says. |
| Separation from real watches | A demo watch occupies the user's `ACTIVEWATCH` slot, so a real watch and a demo watch cannot overlap. A demo watch cannot be created from or turned into a real watch. |
| Retention | Demo items get `ttl = createdAt + 24 h`. `POST /v1/demo/reset` stops a running demo execution (`endReason DEMO_RESET`) and deletes the caller's demo items. |
| Metrics | Demo traffic is emitted with dimension `demo = true` and excluded from alarms A4 to A6. |
| Production | Demo routes exist in every environment but require group membership granted by an operator (`tools/seed_demo.py`). |

Setting a contact as a test contact requires both sides: the owner sets the flag (`PUT /v1/contacts/{contactSub}/test`), and it takes effect only while the contact's user is in group `demo`.

## 12.13 Neighbour rescue card

The rescue card is a live web view for an alerted family member or buddy. It gives them what they need to get help without opening the app or signing in.

### 12.13.1 Issue and lifecycle

| Event | Effect on `RESCUE` items |
|---|---|
| `notify` at `FAMILY`, `BUDDY` or `REALERT`, or `broadcast` of `EMERGENCY_HELP` / `EMERGENCY_NO_RESPONSE` | For each contact recipient without a live token for this cycle: create token (32 random bytes, base64url), store `RESCUE#{sha256(token)}` with `watchId`, `cycleSeq`, `contactSub`, `role`, `demo`, `expiresAt = now + rescue/maxTtlSec` (12 h). The token is placed in the push payload URL and the email link as `/r#t={token}`. |
| Cycle becomes `RESOLVED_OK` or `CLOSED` | Token stays valid for `rescue/afterCloseSec` (1,800) for status only; address and room details are withheld. |
| Watch cancelled, contact removed, account deleted | Tokens for that watch or contact are revoked (`revokedAt`). |
| `expiresAt` reached or revoked | `410 RESCUE_EXPIRED`. |

### 12.13.2 Content

| Section | Content | Shown when |
|---|---|---|
| Header | `TXT_DEMO_PREFIX` if demo; owner display name; "needs a check" or current status text | Always |
| Status | Cycle status, current stage, time the incident opened, last successful check-in, who has already responded (roles only) | Always |
| Room | Room name, location note, room use, heating sources (labels), people inside (`occupants`) from the check's profile snapshot | Incident open |
| Address | Line, landmark, PIN code, and a `geo:`/maps link built from the text only (no coordinates are stored) | Incident open and the token's role is in `alertedRoles` |
| Instructions | `TXT_RESCUE_1` to `TXT_RESCUE_5`, below | Always |
| Actions | Call 112 (`tel:112`), call the owner (`tel:` of the owner's phone only if the owner enabled `shareCallNumber`), "They answered and are OK" (choose `SPOKE_DIRECTLY` or `CHECKED_IN_PERSON`), "Need emergency help" (`ACK_HELP`) | Incident open |

| Text id | English text |
|---|---|
| `TXT_RESCUE_1` | Call 112 now if you think someone inside is unwell or not answering. |
| `TXT_RESCUE_DO_NOT_ENTER` | Do not enter the room. Fumes from a fire or heater can make you collapse too. |
| `TXT_RESCUE_3` | Knock and call out loudly. Call the person's phone. |
| `TXT_RESCUE_4` | From outside only, open an outer door or window to let air in, if you can reach it from outside. |
| `TXT_RESCUE_5` | If you smell gas, do not switch lights on or off and do not use a flame or lighter. Wait for emergency services. |

The card never contains an instruction to enter, to carry anyone out, or to switch off an appliance (P13, NG-13).

### 12.13.3 Acknowledgement semantics for the card

| Button | Request | Accepted when | Effect |
|---|---|---|---|
| "They answered and are OK" | `ACK_OK` with `SPOKE_DIRECTLY` or `CHECKED_IN_PERSON` (attestation is mandatory and chosen by the contact) | `INCIDENT_OPEN`, `NO_RESPONSE` | As 12.4: `RESOLVED_OK` or `CLOSED` (`CONFIRMED_OK`) |
| "Need emergency help" | `ACK_HELP` | `INCIDENT_OPEN`, `NO_RESPONSE` | `HELP_REQUESTED`; emergency broadcast; never resolves |
| (none) | `ACK_OK` while `HELP_REQUESTED` | — | `409 ACK_NOT_APPLICABLE`; the card shows "Help has been requested. Sign in to the app to close the incident when it is over." |

Processing is identical to 12.9 with channel `RESCUE_TOKEN` and the actor taken from the token. Idempotency key: `{tokenHash[:16]}:{outcome}`. The page refreshes every 10 s with `If-None-Match`; the response carries `ETag` and `Cache-Control: no-store`.

## 12.14 Check-in methods

| Method | Where | Mechanism | Recorded `method` |
|---|---|---|---|
| Notification action | Lock screen or notification shade | Service worker `notificationclick` with action `ACK_OK` (7.6) | `NOTIFICATION_ACTION` |
| Tap | `/checkin/:pingId` or `/bedside` | Large "I'm OK" button (≥ 96 px) | `TAP` |
| Spoken code | `/bedside` only, opt-in | The page plays `TXT_SAY_CODE` and listens with the browser Web Speech API for the user's code word, chosen at setup from a fixed list of 12 Hindi and English number words and stored only on the device. A match within `checkin/spokenListenSec` (20 s) submits `ACK_OK`; no match falls back to the tap button and the normal timeout. | `SPOKEN_CODE` |

Rules: the tap path is always available (FR-24); spoken code never replaces it. Audio and transcripts are never sent to Band Kamra servers; only the resulting acknowledgement is. Where the browser offers on-device recognition (`processLocally`), the client requests it; otherwise the opt-in screen states that the browser may send audio to its own speech service (`TXT_SPEECH_DISCLOSURE`), which is outside Band Kamra's India residency commitment. "I need help" is never triggered by voice, to avoid accidental emergency broadcasts. Shake or other motion gestures are not used (NG-14).

# 13. Shower mode

Shower mode is a watch with `mode = SHOWER`, executed by the same `NightWatch` state machine.

| Aspect | Specification |
|---|---|
| Start | Immediate only (`startAt` must be absent) |
| Duration | `showerMin` ∈ [5, 30], default `shower.defaultMin` (15) |
| Check-ins | Exactly one cycle, at `start + showerMin` |
| Timeouts | `cfg.pingTimeoutSec = shower.pingTimeoutSec` (120), `secondPingTimeoutSec = shower.secondPingTimeoutSec` (60); family, buddy, realert and closure timeouts as for night mode |
| Escalation | Identical to night mode; notification texts use `TXT_SHOWER_*` variants ("No check-in after bathing") |
| Early finish | The "Done" button calls `DELETE /v1/watches/{watchId}`; the watch ends `CANCELLED` with `endReason USER_CANCELLED`. |
| Completion | After `RecordCheckInOk`, `nextCheck` returns `done = true`; `endReason = SHOWER_DONE` |
| Requirement | At least one accepted contact (FR-07) |
| Demo | Preset `PRE_GEYSER_BATHROOM` runs shower mode with the demo timing profile; fast-forward jumps to the end of the shower (12.12) |

# 14. API specifications

## 14.1 Conventions

| Item | Specification |
|---|---|
| Base URL | `https://{apiId}.execute-api.ap-south-1.amazonaws.com` (custom domain optional); all paths start with `/v1` |
| Authentication | `Authorization: Bearer <Cognito ID token>` unless the endpoint says otherwise. Rescue endpoints use `Authorization: Rescue <token>` (14.8). The HTTP API JWT authorizer validates issuer `https://cognito-idp.ap-south-1.amazonaws.com/{userPoolId}` and audience = app client id. The caller's identity is the `sub` claim. |
| Content type | `application/json; charset=utf-8` for requests and responses |
| Idempotency | Endpoints marked *Idempotency-Key required* accept header `Idempotency-Key` (8 to 64 chars, `[A-Za-z0-9:_-]`). The server stores the request hash and response for 24 h. Same key and same body → stored response with header `Idempotent-Replay: true`. Same key, different body → `422 IDEMPOTENCY_KEY_REUSED`. |
| Throttling | HTTP API route throttling: default 20 requests/s, burst 40; `/v1/acks` 50/s, burst 100. Per-user limits are enforced in the application where stated. |
| CORS | Allowed origins: the Amplify app domain(s) from SSM `api/allowedOrigins`; methods `GET, POST, PUT, DELETE`; headers `Authorization, Content-Type, Idempotency-Key, If-None-Match`; exposed header `ETag` |
| Time | ISO 8601 UTC strings |
| Unknown fields | Request objects reject unknown properties (`VALIDATION_FAILED`) |
| Types below | TypeScript notation is normative; JSON Schemas and an OpenAPI 3.1 document are generated from it in the repository |

## 14.2 Error envelope and catalogue

```ts
interface ErrorResponse {
  error: {
    code: ErrorCode;          // catalogue below
    messageId: string;        // TXT_ERR_<code>, resolved by the client
    requestId: string;        // API Gateway request id, also in logs
    details?: { field?: string; reason?: string }[];
  }
}
```

| Code | HTTP | Meaning |
|---|---|---|
| `AUTH_REQUIRED` | 401 | Missing or invalid JWT (also returned by the authorizer) |
| `ACK_SECRET_INVALID` | 401 | Ack secret does not match the ping |
| `FORBIDDEN` | 403 | Authenticated, but not owner or permitted contact |
| `DEMO_NOT_PERMITTED` | 403 | Caller not in group `demo` |
| `RESCUE_TOKEN_INVALID` | 401 | Rescue token missing, malformed, unknown or revoked |
| `NOT_FOUND` | 404 | Resource absent, or exists but caller has no access (no existence leak) |
| `VALIDATION_FAILED` | 400 | Body, path or query invalid |
| `IDEMPOTENCY_KEY_REQUIRED` | 400 | Header missing where required |
| `CANNOT_INVITE_SELF` | 400 | Owner tried to accept own invite |
| `PUSH_ENDPOINT_NOT_ALLOWED` | 400 | Endpoint host not in the push-service allowlist |
| `IDEMPOTENCY_KEY_REUSED` | 422 | Same key, different body |
| `ANSWER_NOT_EXPECTED` | 422 | Answer for a question that was not asked |
| `CHECK_STATE_CONFLICT` | 409 | Operation not valid for the check's status |
| `PHOTO_NOT_UPLOADED` | 409 | Analyze called before the upload exists |
| `WATCH_ALREADY_ACTIVE` | 409 | User already has a non-terminal watch |
| `CONTACT_REQUIRED` | 409 | No accepted contact for a new watch, or removal would leave an active watch without contacts |
| `WATCH_NOT_ACTIVE` | 409 | Watch is terminal |
| `WATCH_CANCEL_BLOCKED` | 409 | Incident in `HELP_REQUESTED` or `NO_RESPONSE`; close it first |
| `INCIDENT_NOT_OPEN` | 409 | No closable incident |
| `ACK_NOT_APPLICABLE` | 409 | Outcome or attestation not permitted for this actor and cycle state |
| `INVITE_ALREADY_USED` | 409 | — |
| `PARENT_CHECK_INVALID` | 409 | After-fix parent not owned, not `COMPLETE`, too old, `INCONCLUSIVE` or chain too deep |
| `ROOM_LIMIT_REACHED` | 409 | More than 5 saved room profiles |
| `EMAIL_NOT_VERIFIED` | 409 | Email alerts requested but the Cognito email is not verified |
| `SMS_NOT_AVAILABLE` | 409 | SMS requested while `alerts/sms/enabled = false` |
| `TEST_CONTACT_NOT_ELIGIBLE` | 409 | Contact's user is not in group `demo` |
| `DEMO_NOT_IDLE` | 409 | Fast-forward requested while the demo watch is not at stage `IDLE` |
| `DEMO_TARGET_IN_PAST` | 422 | Fast-forward target earlier than the simulated now |
| `RESCUE_EXPIRED` | 410 | Rescue token past `expiresAt`, or past the after-close window |
| `CONTACT_LIMIT_REACHED` | 409 | More than 3 family or 3 buddies |
| `ACK_EXPIRED` | 410 | Ping secret expired |
| `INVITE_EXPIRED` | 410 | — |
| `RATE_LIMITED` | 429 | Gateway or application rate limit; `Retry-After` header set |
| `CHECK_QUOTA_EXCEEDED` | 429 | More than `limits/checksPerDay` checks today (Asia/Kolkata day) |
| `INTERNAL_ERROR` | 500 | Unhandled error |
| `DEPENDENCY_UNAVAILABLE` | 503 | DynamoDB, Step Functions or Scheduler unavailable after retries |

Model failures are **not** HTTP errors: the analyze call returns `200` with `status: "FAILED"` and a `failureReason` (14.4).

## 14.3 Shared types

```ts
type RoomUse = "SLEEPING" | "BATHING" | "OTHER";
type DeclaredSource = "CHARCOAL_ANGITHI" | "WOOD_FIRE" | "KEROSENE_HEATER" | "GAS_HEATER"
                    | "GAS_GEYSER" | "GAS_STOVE" | "ELECTRIC_ROOM_HEATER" | "NONE";
type SizeClass = "SMALL" | "MEDIUM" | "LARGE";
interface RoomProfile {             // 10.10
  roomName: string; roomUse: RoomUse;
  sizeClass: SizeClass | null;
  dimensions: { lengthM: number; widthM: number; heightM?: number } | null;  // one of sizeClass or dimensions required
  occupants: number | null;         // 1..12
  heatingSources: DeclaredSource[];
  plannedStartLocal: string | null; // "HH:MM" Asia/Kolkata
  primaryBuddySub: string | null;   // accepted BUDDY contact
  locationNote: string | null;      // 0..80 chars
}
interface RoomView extends RoomProfile { roomId: string; derivedSizeClass: SizeClass; volumeM3: number | null; updatedAt: string; version: number }
type CoLevel = "CRITICAL" | "HIGH" | "MODERATE" | "LOWER_OBSERVED" | "INCONCLUSIVE";
type FireLevel = "HIGH" | "ADVISORY" | "NONE_OBSERVED";
type EvidenceStatus = "VISUAL_DETECTED" | "VISUAL_POSSIBLE" | "VISUAL_LOW" | "USER_DECLARED"
                    | "USER_CONFIRMED" | "USER_DENIED" | "UNKNOWN" | "NO_VISIBLE_EVIDENCE"
                    | "CARRIED_FORWARD" | "USER_REMOVED";
type CheckStatus = "CREATED" | "ANALYZING" | "NEEDS_CLARIFICATION" | "COMPLETE" | "FAILED";
type FailureReason = "PHOTO_INVALID" | "PHOTO_REJECTED_BY_MODEL" | "MODEL_UNAVAILABLE"
                   | "VISION_OUTPUT_INVALID" | "ANALYSIS_TIMEOUT";
type AnswerValue = "YES" | "NO" | "UNSURE";

interface Fact {
  factId: string;                 // "S1".."S5", "E1".."E5", "D1"..,"C1".. (carried), "W" (window), "V", "X", "SEAL", "SIZE", "OCC"
  domain: "CO" | "FIRE" | "ROOM";
  sourceType: string | null;      // vision or declared enum, null for room facts
  evidenceStatus: EvidenceStatus;
  location: "INSIDE" | "OUTSIDE" | "UNKNOWN" | null;
  activity: "ACTIVE" | "INACTIVE" | "UNKNOWN" | null;
  value: string | null;           // room facts: "YES" | "NO" | "UNKNOWN" | size enum | occupant count
  origin: "VISION" | "DECLARED" | "ANSWER" | "MANUAL" | "PROFILE" | "CARRIED";
}
interface Question {
  questionId: "Q_SOURCE_PRESENT" | "Q_SOURCE_USE_TONIGHT" | "Q_SOURCE_LOCATION" | "Q_WINDOW_OPEN_TONIGHT"
            | "Q_SOURCE_REMOVED";
  sourceRef: string | null;
  textId: string;
  options: AnswerValue[];         // always ["YES","NO","UNSURE"]
}
interface Assessment {
  rulesVersion: string; rulesStatus: "PROVISIONAL";
  coLevel: CoLevel; fireLevel: FireLevel; coScore: number; provisional: boolean;
  firedRules: string[]; facts: Fact[]; questions: Question[];
  actionIds: string[]; noteIds: string[]; disclaimerIds: string[];
}
interface CheckView {
  checkId: string; status: CheckStatus; source: "PHOTO" | "MANUAL";
  purpose: "INITIAL" | "AFTER_FIX"; parentCheckId: string | null; demo: boolean;
  roomUse: RoomUse; declaredSources: DeclaredSource[];
  roomId: string | null; roomProfile: RoomProfile | null;   // immutable snapshot
  assessment: Assessment | null; failureReason: FailureReason | null;
  comparison: Comparison | null;  // 10.11, after-fix checks only
  timeline: Timeline | null;      // 11.7
  imageIssues: string[];          // vision imageQuality.issues when unusable
  createdAt: string; completedAt: string | null; photoDeletedAt: string | null;
}
type WatchStatus = "SCHEDULED" | "ACTIVE" | "CANCELLING" | "COMPLETED" | "CANCELLED" | "FAILED";
type CycleStatus = "AWAITING_CHECKIN" | "INCIDENT_OPEN" | "HELP_REQUESTED" | "NO_RESPONSE" | "RESOLVED_OK" | "CLOSED";
type Stage = "IDLE" | "SLEEPER_PING_1" | "SLEEPER_PING_2" | "FAMILY" | "BUDDY" | "REALERT" | "CLOSURE" | "NONE";
interface CycleView {
  cycleSeq: number; kind: "CHECKIN" | "HELP"; status: CycleStatus;
  startedAt: string; incidentOpenedAt: string | null; alertedRoles: ("SLEEPER"|"FAMILY"|"BUDDY")[];
  resolvedBy: { actorRole: string; attestation: string | null; at: string; via: "ACK" | "CANCEL" } | null;
  helpRequestedBy: { actorRole: string; at: string } | null;
  closeOutcome: "HANDLED" | "FALSE_ALARM" | "CONFIRMED_OK" | "UNCONFIRMED_TIMEOUT" | "SYSTEM_FAILURE" | null;
}
interface WatchView {
  watchId: string; mode: "NIGHT" | "SHOWER"; status: WatchStatus; demo: boolean;
  sim: { simNow: string; clockRate: number } | null;      // demo only
  endReason: string | null; checkId: string | null;
  startAt: string; endAt: string | null; intervalMin: number | null; showerMin: number | null;
  nextCheckAt: string | null; stage: Stage; currentCycle: CycleView | null;
  contacts: { contactSub: string; displayName: string; role: "FAMILY" | "BUDDY"; primary: boolean }[];
  createdAt: string;
}
```

## 14.4 Room checks

### POST /v1/checks — create a check

| Item | Specification |
|---|---|
| Auth | JWT. *Idempotency-Key required.* |
| Authorization | Any signed-in user; resources created under the caller's `sub` |
| Request | `{ roomUse: RoomUse; declaredSources: DeclaredSource[]; roomId?: string; roomProfile?: RoomProfile }` — `declaredSources` 0 to 7 unique items; `NONE` only alone. At most one of `roomId` (saved profile, snapshotted) or `roomProfile` (one-off). If a profile is given, its `roomUse` must equal `roomUse`. |
| Response 201 | `{ checkId: string; upload: { url: string; fields: Record<string,string>; maxBytes: 3145728; contentType: "image/jpeg" }; uploadExpiresAt: string }` |
| Errors | 400 `VALIDATION_FAILED` (including a `primaryBuddySub` that is not an accepted buddy), 404 (`roomId`), 429 `CHECK_QUOTA_EXCEEDED` |
| Rate limit | `limits/checksPerDay` (20) per user, counted at creation |
| DynamoDB | Update `QUOTA#CHECKS#{date}` `ADD count 1` with condition `count < :limit`; Put `CHECK` (`CREATED`, `GSI3PK = MAINT#PHOTO`, `GSI3SK = createdAt + 1 h`) |
| Side effects | Presigned POST for key `u/{sub}/{checkId}.jpg`, conditions: `content-length-range 1024 3145728`, `Content-Type = image/jpeg`, exact key, expiry 300 s |

### POST /v1/checks/{checkId}/analyze — run the vision pipeline

| Item | Specification |
|---|---|
| Auth | JWT |
| Authorization | Check owner |
| Request | `{}` |
| Response 200 | `CheckView` with `status` ∈ {`NEEDS_CLARIFICATION`, `COMPLETE`, `FAILED`} |
| Errors | 404 `NOT_FOUND`, 409 `PHOTO_NOT_UPLOADED`, 409 `CHECK_STATE_CONFLICT`. An invalid photo is not an HTTP error: the response is `200` with `status = FAILED`, `failureReason = PHOTO_INVALID`. |
| Idempotency | Natural: repeated calls after completion return the stored `CheckView` |
| DynamoDB | Get `CHECK`; conditional update to `ANALYZING`; final Put/Update `CHECK`; remove `GSI3*` |
| Side effects | Bedrock invocation (section 9); `s3:DeleteObject` of the photo in all outcomes |
| Security | Photo bytes are never logged; model output is logged only as rule-level facts (no raw JSON) at DEBUG in non-prod |

### POST /v1/checks/{checkId}/answers — answer clarification questions

| Item | Specification |
|---|---|
| Auth | JWT. *Idempotency-Key required.* |
| Authorization | Check owner |
| Request | `{ answers: { questionId: string; sourceRef: string \| null; answer: AnswerValue }[] }` — 1 to 3 items; each must match a pending question |
| Response 200 | `CheckView` with `status = COMPLETE` and a re-computed `assessment` (`provisional = false`) |
| Errors | 404, 409 `CHECK_STATE_CONFLICT` (status ≠ `NEEDS_CLARIFICATION`), 422 `ANSWER_NOT_EXPECTED` |
| DynamoDB | Update `CHECK` with condition `status = NEEDS_CLARIFICATION AND revision = :r`; sets `answers`, `assessment`, `revision + 1` |
| Notes | Unanswered pending questions are treated as `UNSURE` |

### POST /v1/checks/{checkId}/after-fix — create an after-fix verification check

| Item | Specification |
|---|---|
| Auth | JWT. *Idempotency-Key required.* |
| Authorization | Owner of the parent check |
| Request | `{ declaredSources: DeclaredSource[] }` (re-confirmed; may be empty) |
| Response 201 | As `POST /v1/checks` plus `parentCheckId` |
| Errors | 404, 409 `PARENT_CHECK_INVALID`, 429 `CHECK_QUOTA_EXCEEDED` |
| DynamoDB | Get parent `CHECK`; quota; Put child `CHECK` (`purpose AFTER_FIX`, `parentCheckId`, inherited `roomUse`, `roomProfile`, `rulesVersion`, `carriedFacts` copied from the parent's final facts, `depth = parent.depth + 1`) |
| Then | Upload and `POST /v1/checks/{childId}/analyze` as usual; the response includes `comparison` |

### GET /v1/checks/{checkId}/timeline — what-if timeline

| Item | Specification |
|---|---|
| Auth | JWT; check owner |
| Query | `sizeClass?`, `lengthM?`, `widthM?`, `heightM?`, `startLocal?` (`HH:MM`); omitted values come from the check |
| Response 200 | `Timeline` (11.7.5); not stored |
| Errors | 404; 409 `CHECK_STATE_CONFLICT` if the check has no timeline (no present CO source, or not complete); 400 |
| Rate limit | 60 per user per 10 minutes |

### Rooms

| Endpoint | Auth | Request | Response | Errors | DynamoDB |
|---|---|---|---|---|---|
| `GET /v1/rooms` | JWT, self | — | 200 `{ items: RoomView[] }` | — | Query `USER#sub`, `begins_with ROOM#` |
| `PUT /v1/rooms/{roomId}` | JWT, self; *Idempotency-Key* | `RoomProfile & { version?: number }` (`roomId` client-generated `rm_` ULID) | 200 `RoomView` | 400, 409 `ROOM_LIMIT_REACHED`, 409 `CHECK_STATE_CONFLICT` (version) | Put `ROOM` with `version` condition; count ≤ 5 |
| `DELETE /v1/rooms/{roomId}` | JWT, self | — | 204 | 404 | Delete `ROOM`; existing check snapshots unaffected |

### POST /v1/checks/manual — checklist assessment without a photo

| Item | Specification |
|---|---|
| Auth | JWT. *Idempotency-Key required.* |
| Request | `{ roomUse: RoomUse; declaredSources: DeclaredSource[] (1..7); windowOpenTonight: AnswerValue; sealing: AnswerValue; roomSize?: "SMALL"\|"MEDIUM"\|"LARGE"\|"UNSURE"; roomId?: string; roomProfile?: RoomProfile; replacesCheckId?: string }` — `roomSize` is required without a profile and must be absent with one |
| Response 201 | `CheckView` with `source = MANUAL`, `status = COMPLETE` |
| Rate limit | Shares the daily check quota |
| DynamoDB | Quota update; Put `CHECK` |
| Notes | Used directly by users and as the fallback after `MODEL_UNAVAILABLE` or `VISION_OUTPUT_INVALID` (`replacesCheckId` links the failed check) |

### GET /v1/checks/{checkId}, GET /v1/checks, DELETE /v1/checks/{checkId}

| Endpoint | Auth / authorization | Request | Response | Errors | DynamoDB and side effects |
|---|---|---|---|---|---|
| `GET /v1/checks/{checkId}` | JWT, owner | — | 200 `CheckView` | 404 | Get `CHECK` |
| `GET /v1/checks?limit=1..20&cursor=` | JWT, owner | Query | 200 `{ items: CheckView[]; nextCursor: string \| null }` (newest first) | 400 | Query `PK = USER#sub`, `begins_with(SK, "CHECK#")`, `ScanIndexForward = false` |
| `DELETE /v1/checks/{checkId}` | JWT, owner | — | 204 | 404 | `s3:DeleteObject` (idempotent), Delete `CHECK` |

## 14.5 Watches

### POST /v1/watches — create a watch

| Item | Specification |
|---|---|
| Auth | JWT. *Idempotency-Key required.* |
| Authorization | Caller becomes owner |
| Request | `{ mode: "NIGHT" \| "SHOWER"; checkId?: string; startAt?: string; endAt?: string; intervalMin?: 30\|45\|60\|90\|120; showerMin?: number }`. The client pre-fills `startAt` from the check's `plannedStartLocal`. If the check's profile names a `primaryBuddySub`, that buddy is marked `primary` and listed first; all accepted buddies are still alerted at `BUDDY`. A `demo` check cannot be used (`VALIDATION_FAILED`). |
| Validation | NIGHT: `endAt` and `intervalMin` required; `startAt` absent (immediate) or `now + 60 s ≤ startAt ≤ now + 24 h`; `endAt − (startAt ?? now)` ∈ [1 h, 12 h]. SHOWER: `startAt`, `endAt`, `intervalMin` absent; `showerMin` ∈ [5, 30] (default 15). `checkId`, if given, must belong to the caller. |
| Response 201 | `WatchView` (`status` `ACTIVE` or `SCHEDULED`) |
| Errors | 400 `VALIDATION_FAILED`, 409 `WATCH_ALREADY_ACTIVE`, 409 `CONTACT_REQUIRED`, 503 `DEPENDENCY_UNAVAILABLE` |
| DynamoDB | Query contacts (≥ 1 accepted); `TransactWriteItems`: Put `ACTIVEWATCH` (`attribute_not_exists`), Put `WATCH` |
| Side effects | Immediate: `StartExecution(name = watchId)`. Scheduled: `CreateSchedule` (12.10). If the AWS call fails after retries, the transaction is compensated (delete `ACTIVEWATCH`, `WATCH → FAILED`) and 503 is returned. |
| Demo | Real watches never use demo timing. Demo watches are created only through `/v1/demo/*` (14.9). |

### GET /v1/watches/active and GET /v1/watches/{watchId}

| Endpoint | Authorization | Response | Errors | DynamoDB |
|---|---|---|---|---|
| `GET /v1/watches/active` | Owner | 200 `{ watch: WatchView \| null }` | — | Get `ACTIVEWATCH`, Get `WATCH`, Get `CURRENT`, Get latest `CYCLE` |
| `GET /v1/watches/{watchId}` | Owner or accepted contact | 200 `WatchView` (contacts receive `contacts: []`) | 404 | Same |

### DELETE /v1/watches/{watchId} — cancel

| Item | Specification |
|---|---|
| Auth | JWT. Idempotent by nature. |
| Authorization | Owner only |
| Response | 200 `WatchView` (`CANCELLED`, scheduled case) or 202 `WatchView` (`CANCELLING`) |
| Errors | 404, 409 `WATCH_CANCEL_BLOCKED`, 409 `WATCH_NOT_ACTIVE` |
| Behaviour | Section 12.10 |

### POST /v1/watches/{watchId}/help — request help

| Item | Specification |
|---|---|
| Auth | JWT. *Idempotency-Key required.* |
| Authorization | Owner at any time while `ACTIVE`; accepted contact only while the latest cycle is `INCIDENT_OPEN` or `NO_RESPONSE` |
| Request | `{}` |
| Response | 200 or 202 `AckResult` (14.6) with outcome `ACK_HELP` |
| Errors | 404, 409 `WATCH_NOT_ACTIVE`, 409 `ACK_NOT_APPLICABLE` |
| Behaviour | Section 12.9 with outcome `ACK_HELP` and no `pingId` |

### GET /v1/watches/{watchId}/incident

| Item | Specification |
|---|---|
| Auth / authorization | JWT; owner or accepted contact |
| Response 200 | `{ watchId; ownerDisplayName; incident: CycleView \| null; address: { line; landmark; pinCode } \| null; emergencyTextIds: string[]; lastCheckInOkAt: string \| null }` |
| Address rule | Returned only to a contact whose role is in `alertedRoles` while the cycle status is `INCIDENT_OPEN`, `HELP_REQUESTED` or `NO_RESPONSE`; never to anyone otherwise (the owner sees their own address in `/v1/me`) |
| DynamoDB / KMS | Get `WATCH`, latest `CYCLE`, `CONTACT`, `PROFILE`; `kms:Decrypt` of `addressCipher` only when the rule passes |
| Audit | Each address disclosure emits log event `ADDRESS_DISCLOSED` with `watchId`, `cycleSeq`, viewer role (no address content) |

### POST /v1/watches/{watchId}/incident/close

| Item | Specification |
|---|---|
| Auth | JWT. *Idempotency-Key required.* |
| Authorization | Owner, or a contact whose role is in `alertedRoles` |
| Request | `{ closeOutcome: "HANDLED" \| "FALSE_ALARM" }` |
| Response | 200 or 202 `{ cycleSeq; cycleStatus: "CLOSED"; effect }` |
| Errors | 404, 409 `INCIDENT_NOT_OPEN` (status not `HELP_REQUESTED`/`NO_RESPONSE`) |
| DynamoDB | Transaction: Put `ACK` (outcome `INCIDENT_CLOSED`), Update `CYCLE` → `CLOSED` with condition status ∈ {`HELP_REQUESTED`, `NO_RESPONSE`} |
| Side effects | `SendTaskSuccess` on the `CLOSURE` token (12.9 steps 7 to 8) |

## 14.6 Acknowledgements and push payload

### POST /v1/acks

| Item | Specification |
|---|---|
| Auth | Either JWT, or no JWT with `ackSecret` in the body (route configured without authorizer; the function enforces one of the two). *Idempotency-Key required.* |
| Authorization | Section 12.4 matrix. Secret channel: actor is the sleeper, outcome `ACK_OK` (attestation `SELF`) or `ACK_HELP` only. |
| Request | `{ pingId: string; outcome: "ACK_OK" \| "ACK_HELP"; attestation: "SELF" \| "SPOKE_DIRECTLY" \| "CHECKED_IN_PERSON" \| null; method?: "TAP" \| "NOTIFICATION_ACTION" \| "SPOKEN_CODE"; ackSecret?: string }` — `attestation` required for `ACK_OK`, must be `null` for `ACK_HELP`; `method` defaults to `TAP`; `SPOKEN_CODE` only with `ACK_OK`; `ackSecret` is 43 base64url chars |
| Response | 200 or 202 `AckResult` |
| Errors | 400 `VALIDATION_FAILED`, 401 `AUTH_REQUIRED` / `ACK_SECRET_INVALID`, 403 `FORBIDDEN`, 404 (unknown `pingId`), 409 `ACK_NOT_APPLICABLE`, 410 `ACK_EXPIRED` |
| Rate limit | 30 acks per actor per 10 minutes (application counter in `QUOTA#ACKS#{bucket}`) |
| DynamoDB | Section 12.9 |
| Security | Secret compared in constant time against `ackSecretHash` (SHA-256); single use for `ACK_OK`; never logged |

```ts
interface AckResult {
  ackId: string;
  effect: "APPLIED" | "APPLIED_PENDING_WORKFLOW" | "NO_EFFECT_ALREADY_RESOLVED" | "NO_EFFECT_STALE";
  outcome: "ACK_OK" | "ACK_HELP";
  cycleSeq: number; cycleStatus: CycleStatus; replayed: boolean;
}
```

HTTP 202 is used only for `APPLIED_PENDING_WORKFLOW`; all other effects return 200.

### Web Push payload (`push.v1`)

The payload is encrypted end-to-end with `aes128gcm` (RFC 8291) by `pywebpush`; the push service cannot read it. Maximum size 3,000 bytes.

```ts
interface PushPayloadV1 {
  v: 1;
  kind: "CHECKIN" | "INCIDENT_FAMILY" | "INCIDENT_BUDDY" | "INCIDENT_REALERT"
      | "EMERGENCY_HELP" | "EMERGENCY_NO_RESPONSE" | "RESOLVED" | "INCIDENT_CLOSED"
      | "CANCELLED" | "WATCH_COMPLETED" | "MONITORING_STOPPED";
  watchId: string; cycleSeq: number | null;
  pingId: string | null;          // CHECKIN and INCIDENT_* kinds
  ackSecret: string | null;       // CHECKIN and INCIDENT_REALERT to the sleeper only
  titleId: string; bodyId: string; // text-library ids; client renders in user language
  ownerDisplayName: string | null; // contact alerts only; never address
  url: string;                    // "/checkin/{pingId}" or "/incident/{watchId}"
  deliveryId: string; receiptToken: string;
  sentAt: string;
  demo: boolean;                  // true for demo watches; client prefixes TXT_DEMO_PREFIX
  rescueUrl: string | null;       // "/r#t={rescueToken}" for contact incident and emergency kinds
}
```

### Email alert (`email.v1`)

Sent by `wf-notifier` with SES v2 `SendEmail` (Simple content, UTF-8, configuration set `bk-{env}`, `From` = `alerts/email/fromAddress`) to contacts who enabled email (14.7), for kinds `INCIDENT_FAMILY`, `INCIDENT_BUDDY`, `INCIDENT_REALERT`, `EMERGENCY_HELP`, `EMERGENCY_NO_RESPONSE`, `RESOLVED`, `INCIDENT_CLOSED`, `CANCELLED`, `MONITORING_STOPPED`. Never sent to the sleeper for check-ins.

| Part | Content |
|---|---|
| Subject | `TXT_EMAIL_SUBJECT_{kind}` in the recipient's language, with `TXT_DEMO_PREFIX` for demo, and the owner's display name |
| Body (text and HTML) | `TXT_EMAIL_BODY_{kind}`; the rescue link `{APP_BASE_URL}/r#t={token}` where applicable; `TXT_RESCUE_1` and `TXT_RESCUE_DO_NOT_ENTER`; the push-limits statement; a link to alert settings |
| Never included | Address, landmark, PIN code, room photo, assessment details, ack secrets |
| Headers | `List-Unsubscribe` pointing to the alert-settings page; SES tags `kind`, `env`, `demo` |
| Records | One `DELIVERY` per recipient with `channel = EMAIL`, `result = ACCEPTED` and `sesMessageId` on success |

| Header | Value |
|---|---|
| `TTL` | `CHECKIN`: `cfg.pingTimeoutSec`; incident kinds: stage timeout; emergency kinds: 3,600; others: 43,200 |
| `Urgency` | `high` for `CHECKIN`, `INCIDENT_*`, `EMERGENCY_*`; `normal` otherwise |
| `Topic` | `{watchId}-{kind-group}` (≤ 32 chars, base64url-safe), so a newer undelivered alert of the same group replaces an older one |

## 14.7 Account, contacts and push subscriptions

| Endpoint | Auth | Authorization | Request | Response | Errors | DynamoDB / side effects |
|---|---|---|---|---|---|---|
| `GET /v1/me` | JWT | self | — | 200 `{ sub; displayName; language: "hi"\|"en"; address: {line; landmark; pinCode} \| null; groups: string[] }` | — | Get `PROFILE`; decrypt address |
| `PUT /v1/me` | JWT | self | `{ displayName (1–40); language; address: {line (1–200); landmark (0–100); pinCode (^[1-9][0-9]{5}$)} \| null; version }` | 200 same as GET | 400, 409 `CHECK_STATE_CONFLICT` on version mismatch | Encrypt address with KMS (encryption context `{userSub}`); Put with `version` condition |
| `DELETE /v1/me` | JWT | self | — | 200 `{ deleted: true }` | 503 (retryable, idempotent) | Section 17.4 |
| `POST /v1/invites` | JWT, *Idempotency-Key* | self | `{ role: "FAMILY"\|"BUDDY"; contactDisplayName (1–40) }` | 201 `{ inviteCode; inviteUrl; expiresAt }` (code shown once) | 400, 409 `CONTACT_LIMIT_REACHED`, 429 | Put `INVITE#{sha256(code)}`; quota 10/day |
| `GET /v1/invites/{code}` | JWT | any | — | 200 `{ ownerDisplayName; role; expiresAt }` | 404, 410 `INVITE_EXPIRED`, 409 `INVITE_ALREADY_USED` | Get `INVITE` |
| `POST /v1/invites/{code}/accept` | JWT, *Idempotency-Key* | any except owner | `{}` | 200 `{ ownerSub; ownerDisplayName; role }` | 400 `CANNOT_INVITE_SELF`, 404, 409, 410 | Transaction: Update `INVITE` set `usedAt` (condition `attribute_not_exists(usedAt) AND expiresAt > :now`), Put `CONTACT` (`attribute_not_exists`) |
| `GET /v1/contacts` | JWT | self | — | 200 `{ items: { contactSub; displayName; role; acceptedAt; hasPushSubscription }[] }` | — | Query `CONTACT#`; Query `PUSHSUB#` per contact (count) |
| `DELETE /v1/contacts/{contactSub}` | JWT | owner | — | 204 | 404, 409 `CONTACT_REQUIRED` | Delete `CONTACT` (condition: not the last contact while a watch is non-terminal) |
| `GET /v1/watching` | JWT | self (as contact) | — | 200 `{ items: { ownerSub; ownerDisplayName; role; activeWatch: { watchId; status; stage; cycleStatus } \| null }[] }` | — | Query `GSI1` `WATCHER#{sub}`; Get `ACTIVEWATCH`, `WATCH`, `CURRENT`, `CYCLE` per owner |
| `DELETE /v1/watching/{ownerSub}` | JWT | the contact | — | 204 | 404 | Delete `CONTACT` (`PK USER#{ownerSub}`, `SK CONTACT#{sub}`) |
| `POST /v1/push/subscriptions` | JWT | self | `{ endpoint (https, ≤ 1024); keys: { p256dh; auth }; userAgent? (≤ 200); replacesSubId? }` | 201 `{ subId }` | 400 `PUSH_ENDPOINT_NOT_ALLOWED` | `subId = sha256(endpoint)[:32]`; Put `PUSHSUB` (upsert); delete `replacesSubId`; evict oldest beyond 5 |
| `DELETE /v1/push/subscriptions/{subId}` | JWT | owner of sub | — | 204 | 404 | Delete `PUSHSUB` |
| `POST /v1/push/receipts` | none | holder of `receiptToken` | `{ deliveryId; receiptToken }` | 204 (also for unknown ids) | 400 | Update `DELIVERY` set `deliveredObservedAt` if `sha256(token)` matches and not set |
| `GET /v1/config/public` | none | — | — | 200 `{ vapidPublicKey; residencyPolicy: "INDIA_ONLY"; rulesVersion; timelineModelVersion; textLibVersionMin; emergencyNumber: "112"; smsAvailable: boolean; spokenListenSec: number }` | — | SSM (cached) |
| `PUT /v1/me/alert-channels` | JWT | self | `{ email: boolean; sms: boolean; shareCallNumber: boolean }` | 200 `{ email; emailMasked; sms; shareCallNumber }` | 409 `EMAIL_NOT_VERIFIED`, 409 `SMS_NOT_AVAILABLE` | Email address taken from the verified `email` claim, KMS-encrypted to `PROFILE.alertEmailCipher`; phone from the verified `phone_number` claim to `phoneCipher` when `sms` or `shareCallNumber` is true |
| `PUT /v1/contacts/{contactSub}/test` | JWT | owner, caller in group `demo` | `{ testContact: boolean }` | 200 `{ contactSub; testContact }` | 403 `DEMO_NOT_PERMITTED`, 404, 409 `TEST_CONTACT_NOT_ELIGIBLE` | Update `CONTACT.testContact` |

Push-service allowlist (SSM `push/endpointHostAllowlist`): `fcm.googleapis.com`, `*.push.apple.com`, `updates.push.services.mozilla.com`, `*.notify.windows.com`. Requests to other hosts are refused to prevent server-side request forgery.

**SES event intake** (`api-account` operation `sesEvent`, EventBridge rule, not an HTTP route): for `Delivery` set `DELIVERY.deliveredObservedAt` (delivered to the recipient's mail server, not read); for `Bounce` (permanent) or `Complaint` set `PROFILE.alertChannels.email = false` with `emailDisabledReason`, and emit `EmailBounced` or `EmailComplaint`. Events are matched by the `sesMessageId` stored on `DELIVERY` through the SES tag `deliveryRef = {watchId}/{deliveryId}`.

## 14.8 Rescue card

Authentication: header `Authorization: Rescue <token>` (43 base64url chars). The token is never placed in a path or query string, so it does not appear in API Gateway access logs. The routes have no gateway authorizer; `api-rescue` validates the token by `sha256` lookup, constant-time comparison, `revokedAt` and expiry. Rate limit: 60 requests per token per 10 minutes and 20 tokens per source IP per 10 minutes (application counters).

### GET /v1/rescue

| Item | Specification |
|---|---|
| Response 200 | `RescueCardView` below; headers `ETag`, `Cache-Control: no-store`, `X-Robots-Tag: noindex` |
| Response 304 | `If-None-Match` matches |
| Errors | 401 `RESCUE_TOKEN_INVALID`, 410 `RESCUE_EXPIRED` |
| DynamoDB / KMS | Get `RESCUE`, `WATCH`, latest `CYCLE`, `CURRENT`, `PROFILE`, `CHECK` (profile snapshot); `kms:Decrypt` of the address only when 12.13.2 allows; `ADDRESS_DISCLOSED` audit event with `channel = RESCUE_TOKEN` |

```ts
interface RescueCardView {
  demo: boolean; ownerDisplayName: string; viewerRole: "FAMILY" | "BUDDY";
  cycleSeq: number; cycleStatus: CycleStatus; stage: Stage; incidentOpenedAt: string | null;
  lastCheckInOkAt: string | null; respondedRoles: ("SLEEPER" | "FAMILY" | "BUDDY")[];
  room: { roomName: string; locationNote: string | null; roomUse: RoomUse;
          heatingSources: DeclaredSource[]; occupants: number | null } | null;   // incident open only
  address: { line: string; landmark: string; pinCode: string } | null;            // incident open and viewer alerted
  ownerCallNumber: string | null;   // only if shareCallNumber
  instructionTextIds: string[];     // TXT_RESCUE_1, TXT_RESCUE_DO_NOT_ENTER, TXT_RESCUE_3..5
  actions: ("ACK_OK" | "ACK_HELP")[];  // empty when not applicable
  expiresAt: string;
}
```

### POST /v1/rescue/acks

| Item | Specification |
|---|---|
| Auth | Rescue token. *Idempotency-Key required* (client uses `{tokenHash16}:{outcome}`) |
| Request | `{ outcome: "ACK_OK" \| "ACK_HELP"; attestation: "SPOKE_DIRECTLY" \| "CHECKED_IN_PERSON" \| null }` — attestation required for `ACK_OK`, `null` for `ACK_HELP` |
| Response | 200 or 202 `AckResult` |
| Errors | 401, 410, 409 `ACK_NOT_APPLICABLE`, 400 |
| Behaviour | 12.9 with channel `RESCUE_TOKEN`, actor = token's contact and role; staleness against the token's `cycleSeq` |

## 14.9 Demo mode

All routes: JWT, caller in group `demo` (`403 DEMO_NOT_PERMITTED`), *Idempotency-Key required* for `POST`.

| Endpoint | Request | Response | Errors | Behaviour |
|---|---|---|---|---|
| `GET /v1/demo/presets` | — | 200 `{ version; items: { presetId; titleTextId; photoPath; roomProfile; declaredSources; watch: { mode; simStartLocal; simEndLocal?; intervalMin?; showerMin? }; fastForwardTarget }[] }` | — | From the bundled preset file |
| `POST /v1/demo/sessions` | `{ presetId }` | 201 `{ sessionId; checkId; upload; uploadExpiresAt; photoPath }` | 400, 409 `WATCH_ALREADY_ACTIVE`, 429 (`limits/demoChecksPerDay`, 30) | Put `DEMOSESSION`; Put demo `CHECK` (`demo = true`, preset profile and sources, `ttl` 24 h) |
| `POST /v1/demo/sessions/{sessionId}/watch` | `{}` | 201 `WatchView` (`demo = true`) | 404, 409 `CHECK_STATE_CONFLICT` (check not analysed), 409 `CONTACT_REQUIRED` (`details.reason = TEST_CONTACT_REQUIRED`), 409 `WATCH_ALREADY_ACTIVE` | Transaction: `ACTIVEWATCH`, `WATCH` (`demo`, `sim`), then `StartExecution`; no schedule |
| `POST /v1/demo/sessions/{sessionId}/fast-forward` | `{ target: "HH:MM" \| "NEXT_CHECK" }` | 202 `{ simNow; targetSimTime }` | 404, 409 `DEMO_NOT_IDLE`, 422 `DEMO_TARGET_IN_PAST` | Read `CURRENT` (`stage = IDLE`); `SendTaskSuccess(idle token, FAST_FORWARD)`; on token error re-read once, else 409 |
| `POST /v1/demo/reset` | `{}` | 200 `{ deletedItems }` | — | Stop the caller's demo execution (`DEMO_RESET`), delete demo `CHECK`, `WATCH` partition, `RESCUE`, `DEMOSESSION` items and photos; idempotent |

# 15. DynamoDB data model

## 15.1 Table

| Property | Value |
|---|---|
| Name | `bk-{env}-main` (referred to as `BandKamra`) |
| Keys | `PK` (S), `SK` (S) |
| Billing | On-demand |
| Encryption | SSE with the environment customer-managed KMS key |
| Point-in-time recovery | Enabled (35 days). Note: PITR backups retain deleted data for up to 35 days (section 17.5). |
| TTL attribute | `ttl` (epoch seconds) |
| Deletion protection | Enabled in `prod` |

| Index | Partition key | Sort key | Projection | Purpose |
|---|---|---|---|---|
| `GSI1` | `GSI1PK` | `GSI1SK` | ALL | Contacts by contact user |
| `GSI2` | `GSI2PK` | `GSI2SK` | INCLUDE `status`, `mode`, `startAt` | Watches by owner |
| `GSI3` | `GSI3PK` | `GSI3SK` | KEYS_ONLY | Sparse maintenance queue |

## 15.2 Entities

| Entity | PK | SK | Key attributes | Index attributes | TTL |
|---|---|---|---|---|---|
| `PROFILE` | `USER#{sub}` | `PROFILE` | `displayName`, `language`, `addressCipher` (base64 KMS ciphertext of `{line, landmark, pinCode}`, encryption context `userSub`), `alertChannels` (`{email, sms, shareCallNumber, emailDisabledReason}`), `alertEmailCipher`, `phoneCipher`, `createdAt`, `updatedAt`, `version` | — | none |
| `ROOM` | `USER#{sub}` | `ROOM#{roomId}` | `RoomProfile` fields, `derivedSizeClass`, `volumeM3`, `updatedAt`, `version` (`locationNote` KMS-encrypted as `locationNoteCipher`) | — | none |
| `DEMOSESSION` | `USER#{sub}` | `DEMO#{sessionId}` | `presetId`, `presetVersion`, `checkId`, `watchId`, `createdAt` | — | `createdAt` + 24 h |
| `QUOTA` | `USER#{sub}` | `QUOTA#{kind}#{bucket}` | `count` | — | bucket end + 1 day |
| `CONTACT` | `USER#{ownerSub}` | `CONTACT#{contactSub}` | `role`, `contactDisplayName`, `ownerDisplayName`, `acceptedAt`, `inviteHash`, `testContact` | `GSI1PK = WATCHER#{contactSub}`, `GSI1SK = OWNER#{ownerSub}` | none |
| `INVITE` | `INVITE#{sha256(code)}` | `META` | `ownerSub`, `role`, `contactDisplayName`, `createdAt`, `expiresAt`, `usedAt`, `usedBy` | — | `expiresAt` + 1 day |
| `PUSHSUB` | `USER#{sub}` | `PUSHSUB#{subId}` | `endpoint`, `p256dh`, `auth`, `userAgent`, `createdAt`, `lastAcceptedAt`, `consecutiveFailures` | — | `lastAcceptedAt` (or `createdAt`) + 90 days, refreshed on each accepted push |
| `CHECK` | `USER#{sub}` | `CHECK#{checkId}` | `status`, `source`, `purpose`, `parentCheckId`, `depth`, `carriedFacts`, `demo`, `roomId`, `roomProfile` (snapshot; `locationNote` encrypted), `comparison`, `timeline`, `roomUse`, `declaredSources`, `manualRoomFacts`, `photoKey`, `photoDeletedAt`, `observation`, `imageIssues`, `answers`, `assessment`, `rulesVersion`, `modelInvocation`, `failureReason`, `revision`, `createdAt`, `completedAt` | `GSI3PK = MAINT#PHOTO`, `GSI3SK = {createdAt + 1 h}` while the photo is not deleted | `createdAt` + 30 days (24 h if `demo`) |
| `ACTIVEWATCH` | `USER#{sub}` | `ACTIVEWATCH` | `watchId`, `createdAt` | — | none (deleted on terminal) |
| `WATCH` | `WATCH#{watchId}` | `META` | `ownerSub`, `mode`, `status`, `endReason`, `checkId`, `demo`, `sim` (12.12.2), `nextCheckSimAt`, `demoSessionId`, `primaryBuddySub`, `startAt`, `endAt`, `intervalMin`, `showerMin`, `executionArn`, `scheduleName`, `cfg`, `nextCheckAt`, `lastCycleSeq`, `lastCheckInOkAt`, `pendingHelp`, `createdAt`, `updatedAt`, `version` | `GSI2PK = OWNER#{ownerSub}`, `GSI2SK = WATCH#{createdAt}#{watchId}`; `GSI3PK = MAINT#SCHED`, `GSI3SK = {startAt + 5 min}` while `SCHEDULED` | set to end + 30 days on terminal |
| `CURRENT` | `WATCH#{watchId}` | `CURRENT` | `stage`, `cycleSeq`, `taskToken`, `tokenVersion`, `registeredAt`, `timeoutAt` | — | `createdAt` + 31 days |
| `CYCLE` | `WATCH#{watchId}` | `CYCLE#{cycleSeq:06d}` | `cycleSeq`, `kind`, `status`, `startedAt`, `incidentOpenedAt`, `stageReached`, `alertedRoles` (string set), `realertRound`, `resolvedBy`, `helpRequestedBy`, `closeOutcome`, `closedAt`, `version` | — | `startedAt` + 31 days |
| `PING` | `PING#{pingId}` | `META` | `watchId`, `ownerSub`, `cycleSeq`, `stage`, `stepKey`, `recipientSub`, `recipientRole`, `ackSecretHash`, `secretUsedAt`, `createdAt`, `expiresAt` | — | `expiresAt` + 7 days |
| `SENT` | `WATCH#{watchId}` | `SENT#{stepKey}` | `createdAt` | — | + 31 days |
| `DELIVERY` | `WATCH#{watchId}` | `DELIVERY#{deliveryId}` | `channel` (`PUSH`, `EMAIL`, `SMS`), `stepKey`, `recipientSub`, `subId` (push), `sesMessageId` (email), `snsMessageId` (SMS), `result`, `httpStatus`, `attempts`, `acceptedAt`, `receiptTokenHash`, `deliveredObservedAt` | — | + 31 days |
| `ACK` | `WATCH#{watchId}` | `ACK#{ackId}` | `pingId`, `cycleSeq`, `actorSub`, `actorRole`, `outcome`, `attestation`, `channel` (`SECRET`, `JWT`, `RESCUE_TOKEN`, `CANCEL`), `method` (`TAP`, `NOTIFICATION_ACTION`, `SPOKEN_CODE`), `effect`, `requestHash`, `response`, `receivedAt` | — | + 31 days |
| `RESCUE` | `RESCUE#{sha256(token)}` | `META` | `watchId`, `ownerSub`, `cycleSeq`, `contactSub`, `role`, `demo`, `createdAt`, `expiresAt`, `revokedAt`, `lastViewedAt` | — | `expiresAt` + 1 day |
| `RESCUEREF` | `WATCH#{watchId}` | `RESCUEREF#{cycleSeq:06d}#{contactSub}` | `tokenHash`, `expiresAt` (one live token per contact per cycle; used for revocation) | — | + 31 days |
| `IDEMPOTENCY` | `USER#{sub}` | `IDEM#{route}#{key}` | `requestHash`, `response`, `statusCode` | — | + 24 h |

`DELIVERY.result` ∈ {`ACCEPTED`, `GONE`, `REJECTED`, `RETRY_EXHAUSTED`, `TIMEOUT`, `SKIPPED_DEMO`, `SUPPRESSED`}. `stepKey` = `c{cycleSeq}:{stage}:{round}`. Every item under a demo `WATCH#` partition carries `demo = true` and `ttl ≤ createdAt + 24 h`, overriding the TTLs above.

## 15.3 Audit metadata on `CHECK.modelInvocation`

```json
{ "residency": "IN", "promptVersion": "vision-prompt.2026-12-17.1", "schemaVersion": "vision.v1",
  "finalModelId": "in.anthropic.claude-haiku-4-5-20251001-v1:0",
  "attempts": [ { "n": 1, "modelId": "...", "class": "OK", "latencyMs": 5120,
                  "awsRequestId": "...", "inputTokens": 3210, "outputTokens": 540 } ],
  "totalLatencyMs": 5230 }
```

## 15.4 Access patterns

| # | Pattern | Operation |
|---|---|---|
| AP-01 | Profile by user | Get `USER#sub / PROFILE` |
| AP-02 | Checks by user, newest first | Query `USER#sub`, `begins_with CHECK#`, descending |
| AP-03 | Contacts of a user | Query `USER#sub`, `begins_with CONTACT#` |
| AP-04 | Users I watch over | Query `GSI1` `WATCHER#sub` |
| AP-05 | Active watch of a user | Get `USER#sub / ACTIVEWATCH` → Get `WATCH#id / META` |
| AP-06 | Watch history of a user | Query `GSI2` `OWNER#sub`, descending |
| AP-07 | All state of one watch | Query `WATCH#id` |
| AP-08 | Latest cycle | Query `WATCH#id`, `begins_with CYCLE#`, descending, limit 1 |
| AP-09 | Ping by id | Get `PING#id / META` |
| AP-10 | Push subscriptions of a user | Query `USER#sub`, `begins_with PUSHSUB#` |
| AP-11 | Invite by code | Get `INVITE#{sha256(code)} / META` |
| AP-12 | Photos due for sweeping | Query `GSI3` `MAINT#PHOTO`, `GSI3SK ≤ now` |
| AP-13 | Scheduled watches overdue | Query `GSI3` `MAINT#SCHED`, `GSI3SK ≤ now` |
| AP-14 | Daily quota | Update `USER#sub / QUOTA#CHECKS#{date}` |
| AP-15 | Saved rooms of a user | Query `USER#sub`, `begins_with ROOM#` |
| AP-16 | Rescue token lookup | Get `RESCUE#{sha256(token)} / META` |
| AP-17 | Rescue tokens of a watch (revocation) | Query `WATCH#id`, `begins_with RESCUEREF#` |
| AP-18 | Live token for a contact in a cycle | Get `WATCH#id / RESCUEREF#{cycleSeq}#{contactSub}` |
| AP-19 | Delivery by SES message | Get `WATCH#id / DELIVERY#id` from the SES tag `deliveryRef` |
| AP-20 | Demo sessions of a user | Query `USER#sub`, `begins_with DEMO#` |
| AP-21 | Test contacts for a demo watch | Query `USER#owner`, `begins_with CONTACT#`, filter `testContact = true` |

## 15.5 Conditional writes, transactions and concurrency

| Operation | Mechanism |
|---|---|
| One active watch per user | Transaction: Put `ACTIVEWATCH` with `attribute_not_exists(PK)` + Put `WATCH` |
| Cycle sequence allocation | `UpdateItem WATCH SET lastCycleSeq = lastCycleSeq + 1` with `#status = ACTIVE`, `ReturnValues = UPDATED_NEW` |
| Cycle transitions | `UpdateItem CYCLE` with `#status IN (...)` and `version = :v`, then `version + 1` |
| Ack recording | Transaction (12.9 step 5) |
| Token registration | `UpdateItem CURRENT SET ... tokenVersion = tokenVersion + 1`; readers detect changes by `tokenVersion` |
| Push dedupe | `PutItem SENT#{stepKey}` with `attribute_not_exists` |
| Secret single use | `UpdateItem PING SET secretUsedAt` with `attribute_not_exists(secretUsedAt)` (inside the ack transaction) |
| Invite single use | Transaction (14.7) |
| Profile update | `version` condition |
| Rescue token issue | `PutItem RESCUEREF` with `attribute_not_exists` (or expired), then Put `RESCUE`; a retried `notify` reuses the existing token reference and does not create a second token |
| Room profile limit | Transaction: `ConditionCheck` on a `QUOTA#ROOMS` counter `< 5` + Put `ROOM` |
| Fast-forward | `SendTaskSuccess` on the idle token is single-use; a second fast-forward finds `stage ≠ IDLE` and returns `409 DEMO_NOT_IDLE` |
| Watch terminal transition | `UpdateItem WATCH` with `#status IN (non-terminal)` + Delete `ACTIVEWATCH` in one transaction |

## 15.6 Race conditions

| Race | Resolution |
|---|---|
| Two `ACK_OK` at once (sleeper and buddy) | Cycle update condition admits one; the other records `NO_EFFECT_ALREADY_RESOLVED` |
| `ACK_OK` vs stage timeout | If the ack commits first, the callback succeeds or (token expired) the next `notify` guard sees `RESOLVED_OK` and returns `ACK_OK` immediately. If the timeout moves the workflow first, the ack still resolves the same cycle because `cycleSeq` is unchanged. |
| `ACK_OK` vs `ACK_HELP` | First commit wins; a later `ACK_HELP` becomes a new `HELP` cycle (12.9) |
| Ack for an older cycle | `cycleSeq` ≠ `lastCycleSeq` → `NO_EFFECT_STALE`; newer cycle untouched |
| Retry of a `notify` task | `SENT` marker prevents a second push; the new token replaces the old in `CURRENT` |
| Cancel vs schedule firing | `initWatch` requires `status ∈ {SCHEDULED}` or own `executionArn`; a `CANCELLED` watch makes `initWatch` return `duplicate = true` → `DuplicateExecution` (no notifications) |
| Cancel during `notify` | `notify` checks `WATCH.status` before sending; `StopExecution` ends the execution regardless |
| Help during idle with lost callback | `WATCH.pendingHelp` is consumed by `registerIdleWait`; if the idle task already timed out, `startCycle` checks `pendingHelp` and routes to `HelpRequested` |
| Account deletion during a watch | `DELETE /v1/me` stops the execution first (`endReason ACCOUNT_DELETED`), then deletes data; `reconcileExecution` ignores watches already deleted |
| Rescue `ACK_OK` vs app `ACK_OK` from another contact | Same cycle condition; one `APPLIED`, the other `NO_EFFECT_ALREADY_RESOLVED` |
| Fast-forward vs natural idle timeout | Whichever ends the idle task first wins; if the timeout wins, `SendTaskSuccess` fails with `TaskTimedOut`, `CURRENT` is re-read, and the API returns `409 DEMO_NOT_IDLE` (the cycle has already started) |
| Demo reset vs running notify | `notify` checks `WATCH.status` first (12.7 step 1); reset deletes items only after `StopExecution` returns |

# 16. Authentication, authorization and security

## 16.1 Cognito user pool

| Setting | Value |
|---|---|
| Sign-in identifiers | Email or phone number (verified). Phone verification uses Cognito's built-in messaging; if SMS to Indian numbers is not available for the account, email is the only identifier **[UNVERIFIED]** |
| Password policy | Minimum 8 characters, upper, lower, number |
| MFA | Optional (TOTP) |
| App client | Public client, no secret, SRP auth, refresh-token rotation off |
| Token validity | ID and access tokens 60 min; refresh token 90 days |
| Groups | `demo` (granted only by an operator) |
| Attributes used | `email`, `email_verified` (email alerts require `true`), `phone_number`, `phone_number_verified` (SMS and call-number sharing require `true`) |
| Account deletion | `AdminDeleteUser` from `api-account` |

## 16.2 Authorization matrix

| Resource / action | Owner | Accepted family contact | Accepted buddy | Anyone else |
|---|---|---|---|---|
| Profile read/update/delete | ✓ | — | — | — |
| Checks (all) | ✓ | — | — | — |
| Create, cancel watch | ✓ | — | — | — |
| Read watch (`GET /v1/watches/{id}`) | ✓ | ✓ (no contact list) | ✓ (no contact list) | 404 |
| Read incident, address | ✓ (no address) | ✓ address only if alerted and incident open | same | 404 |
| `ACK_OK` | `SELF` | `SPOKE_DIRECTLY` / `CHECKED_IN_PERSON` during `INCIDENT_OPEN` or `NO_RESPONSE` | same | 403 |
| `ACK_HELP` | any time while `ACTIVE` | during `INCIDENT_OPEN` or `NO_RESPONSE` | same | 403 |
| Close incident | ✓ | if alerted | if alerted | 403 |
| Manage contacts | ✓ | leave only | leave only | — |
| Push subscriptions | own only | own only | own only | — |
| Rooms, after-fix checks, timeline | ✓ | — | — | — |
| Rescue card view and rescue acks | — | holder of a valid token issued to them | same | 401 |
| Demo routes, test-contact flag | ✓ if in group `demo` | — | — | 403 |

Every handler resolves the caller's relationship with a single read (`PROFILE` ownership by `PK`, or `CONTACT` item `USER#{ownerSub}/CONTACT#{callerSub}`). A missing relationship returns `404 NOT_FOUND` for reads and `403 FORBIDDEN` for actions on resources whose existence the caller already knows (from a notification).

## 16.3 Secrets and tokens

| Secret | Generation | Storage | Lifetime | Exposure |
|---|---|---|---|---|
| Ack secret | 32 random bytes (`secrets.token_bytes`), base64url (43 chars) | `PING.ackSecretHash` = SHA-256 | Until `PING.expiresAt` (stage timeout + 6 h); `ACK_OK` single use | Only inside the encrypted push payload to the sleeper's own subscriptions |
| Receipt token | 16 random bytes, base64url | `DELIVERY.receiptTokenHash` | 31 days (item TTL) | Encrypted push payload |
| Invite code | 16 random bytes, base64url (22 chars) | `INVITE` PK = SHA-256 | 7 days, single use | Shown once to the owner; shared by the owner |
| Step Functions task token | Step Functions | `CURRENT.taskToken` (table encrypted with CMK) | Until the task completes or times out | Never leaves the backend; never logged |
| VAPID private key | P-256 key generated once per environment | SSM SecureString `/bk/{env}/push/vapidPrivateKey` (CMK) | Rotated only with re-subscription of all clients | `wf-notifier` only |
| JWTs | Cognito | Browser (Amplify Auth storage) | 16.1 | Never logged |
| Rescue token | 32 random bytes, base64url (43 chars) | `RESCUE` PK = SHA-256 | Until `expiresAt` (≤ 12 h) or `afterCloseSec` after the cycle ends; revocable | Encrypted push payload; email link fragment (16.7) |

## 16.4 Acknowledgement authentication

1. If `Authorization` is present, the function validates the JWT itself (the `/v1/acks` route has no gateway authorizer) using the user pool JWKS (cached 1 h), issuer, audience, `token_use = id`, and expiry.
2. Else `ackSecret` must be present; the function loads `PING`, rejects if `expiresAt < now` (`410 ACK_EXPIRED`) or the hash differs (`401 ACK_SECRET_INVALID`, constant-time compare). Secret-channel actors are always `SLEEPER`.
3. If both are present, the JWT is used and the secret ignored.

## 16.5 Transport and application security

| Control | Specification |
|---|---|
| TLS | HTTPS only (API Gateway and Amplify defaults); S3 bucket policy denies `aws:SecureTransport = false` |
| S3 photos bucket | Block Public Access on; SSE-KMS with the environment key; versioning **disabled**; object ownership enforced; no replication; CORS allows `POST` from allowed origins only |
| Content Security Policy (Amplify custom headers) | `default-src 'self'; connect-src 'self' https://{api-domain} https://cognito-idp.ap-south-1.amazonaws.com https://bk-{env}-photos-{account}.s3.ap-south-1.amazonaws.com; img-src 'self' blob: data:; media-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'` |
| Other headers | `Strict-Transport-Security: max-age=31536000`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` |
| Input validation | JSON Schema validation at handler entry; unknown properties rejected |
| SSRF | Push endpoints restricted to the allowlist (14.7) |
| Dependency scanning | Lockfiles committed; CI fails on known critical vulnerabilities |

## 16.6 Push notification architecture

**Three distinct facts are recorded and never conflated:**

| Level | Evidence | Stored as | May change incident state? |
|---|---|---|---|
| Accepted | Push service returned `201 Created` | `DELIVERY.result = ACCEPTED`, `acceptedAt` | No |
| Delivered (observed) | Service worker called `/v1/push/receipts` | `DELIVERY.deliveredObservedAt` | No |
| Acknowledged | Person submitted an ack | `ACK` item | Yes (12.4) |

Absence of a receipt does not mean the notification was not delivered (the device may lack connectivity to send the receipt), and a receipt does not mean a person saw it.

| Topic | Specification |
|---|---|
| Registration | After sign-in and notification permission, the client subscribes with `applicationServerKey = vapidPublicKey` and calls `POST /v1/push/subscriptions`. Re-registration on every app start if the subscription changed. |
| Ownership | A subscription belongs to the `sub` that registered it. On sign-out the client calls `DELETE /v1/push/subscriptions/{subId}` and `PushSubscription.unsubscribe()`; the next user to sign in on that device registers a new subscription. |
| Expiry | Item TTL 90 days after the last accepted push or registration; `pushsubscriptionchange` re-registers |
| Invalid subscription removal | `404` or `410` from the push service → delete `PUSHSUB` immediately; `400`, `403`, `413` → `consecutiveFailures + 1`, delete at 3 |
| Retry | `429` and `5xx`: up to 2 retries with 500 ms and 1,000 ms backoff (honouring `Retry-After` ≤ 2 s); per-request timeout 5 s; all sends for one `notify` run in parallel (thread pool of 10) |
| Rate limiting | At most one push per recipient per `stepKey`; realerts at most every `realertEverySec`; no other pushes are sent during a watch |
| Duplicates | `SENT` marker per `stepKey`; `tag = watchId` with `renotify` makes the device show only the newest; `Topic` header lets the service replace undelivered older messages |
| Offline devices | The push service holds the message until `TTL`; expired messages are dropped by the service. Escalation does not wait for the device. |
| Do Not Disturb, battery saver | The OS may silence or delay notifications; the app cannot override this. The onboarding screen asks users to allow Band Kamra notifications to bypass Do Not Disturb where the OS offers it. |
| iOS | Web Push works only for a web app added to the Home Screen, on iOS/iPadOS 16.4 or later **[UNVERIFIED — from general knowledge]**. The client detects iOS Safari not in standalone mode and shows the install instructions; contacts on iOS who have not installed cannot receive alerts. |
| Android | Chrome and Chromium-based browsers deliver via FCM while the browser is closed; OEM battery optimisation may delay delivery. |
| Payload security | End-to-end encryption (RFC 8291); no address, photo or assessment detail in payloads; ack secret only in sleeper payloads |
| Ack authentication | Section 16.4 |
| Escalation independence | Stage timeouts are enforced by Step Functions; no stage waits for delivery or receipt. A contact with zero subscriptions is still counted as "alerted" for the incident view, and the `ContactUnreachable` metric is emitted. |

**Limitation statement (shown in onboarding and settings, `TXT_PUSH_LIMITS`):** Alerts are sent over the internet and can be delayed or missed if a phone is off, offline, silenced or restricting background activity. Band Kamra cannot guarantee that anyone receives or sees an alert.

## 16.7 Rescue token security

| Threat | Control |
|---|---|
| Token leakage through logs and referrers | Token is carried in the URL fragment (`/r#t=`), which browsers do not send to servers; the page moves it to memory and clears the fragment; API calls send it in the `Authorization` header; access logs exclude headers; `Referrer-Policy: no-referrer` |
| Forwarded link or compromised mailbox | Scope is one contact, one cycle; the address is shown only while that incident is open; lifetime ≤ 12 h; revoked on cancel, contact removal and account deletion; all disclosures audited (`ADDRESS_DISCLOSED`) |
| Guessing | 256-bit tokens; lookup by hash; per-IP and per-token rate limits (14.8); uniform `401` for unknown and revoked tokens |
| Privilege | A token cannot close an incident, read other cycles, list contacts, or call any JWT endpoint |
| Caching and indexing | `Cache-Control: no-store`, `X-Robots-Tag: noindex`; the `/r` page sets `<meta name="robots" content="noindex">` |
| Demo | Demo tokens are issued only to test contacts and the card shows `TXT_DEMO_PREFIX` |

## 16.8 Email and SMS channels

| Aspect | Email (Amazon SES) | SMS (Amazon SNS, optional) |
|---|---|---|
| Default | On for contacts who opt in with a verified email | Off: `alerts/sms/enabled = false`; the IAM grant exists only when the stack parameter `EnableSms = true` |
| Recipients | Contacts only (family, buddies); never the sleeper's check-ins | Contacts only, for `INCIDENT_BUDDY`, `EMERGENCY_HELP`, `EMERGENCY_NO_RESPONSE` |
| Prerequisites | Verified domain identity with DKIM in `ap-south-1`; production access granted (out of the sandbox, which allows only verified recipients, 200 messages per 24 h, 1 per second, per Region) | DLT registration in India: principal entity id, registered alphabetic sender id and transactional templates; message text must match the registered template exactly |
| Request | SES v2 `SendEmail`, configuration set `bk-{env}`, tags `kind`, `env`, `demo`, `deliveryRef` | `Publish` to the phone number with `SMSType = Transactional`, sender id, entity id and template id attributes (names in U15) |
| Content | 14.6 `email.v1`; no address | Fixed template `TXT_SMS_{kind}`: owner display name, "needs a check", rescue link; no address |
| Delivery evidence | Accepted (`MessageId`), delivered to mail server (SES `Delivery` event); never "read" | Accepted (`MessageId`) only |
| Failure handling | Throttling: 1 retry after 1 s; other errors: `REJECTED`; bounce or complaint disables email for that contact (14.7) | No retry; `REJECTED` |
| Escalation | Never waits for email or SMS (P8, P9) | Same |
| Demo | Test contacts and `demo/emailAllowlist` only | Never |
| Dedupe | Same `SENT#{stepKey}` marker as push; one email per recipient per step | Same |

# 17. Privacy and data retention

## 17.1 Data classification

| Data | Class | Location | Encryption | Retention | Visible to |
|---|---|---|---|---|---|
| Room photo | Restricted | S3 `u/{sub}/{checkId}.jpg` | SSE-KMS | Deleted by application after analysis (17.2) | `api-checks` only |
| Vision observation (`observation`) | Confidential | `CHECK` | Table CMK | 30 days | Owner |
| Assessment | Confidential | `CHECK` | Table CMK | 30 days | Owner |
| Address, landmark, PIN code | Restricted | `PROFILE.addressCipher` | KMS field encryption + table CMK | Until changed or account deleted | Owner; alerted contacts during an open incident |
| Contact links, display names | Confidential | `CONTACT` | Table CMK | Until removed | Owner, the contact |
| Push endpoints and keys | Confidential | `PUSHSUB` | Table CMK | 90 days after last use | `wf-notifier` |
| Watch, cycle, ping, ack, delivery records | Confidential | Watch items | Table CMK | 31 days | Owner; contacts (incident view) |
| Ack secrets, invite codes | Secret | Hashes only | — | As in 16.3 | — |
| Application logs | Internal | CloudWatch Logs | Default | 14 days | Operators |
| Room profile (name, size, occupants, heating sources, start time) | Confidential | `ROOM`, `CHECK.roomProfile` | Table CMK | Saved rooms until deleted; snapshots with the check (30 days) | Owner; alerted contacts during an open incident (rescue card) |
| Room location note | Restricted | `ROOM.locationNoteCipher`, check snapshot | KMS field encryption + table CMK | As above | Owner; alerted contacts during an open incident |
| Alert email and phone | Restricted | `PROFILE.alertEmailCipher`, `phoneCipher` | KMS field encryption + table CMK | Until disabled or account deleted | `wf-notifier`; owner's call number to contacts only if `shareCallNumber` |
| Rescue tokens | Secret | Hash only | — | ≤ 12 h + 1 day | — |
| Timeline and comparison | Confidential | `CHECK` | Table CMK | 30 days | Owner |
| Demo data | Confidential | Items with `demo = true` | Table CMK | ≤ 24 h | Owner; test contacts |
| Spoken code word | Personal | Device IndexedDB only | Browser storage | Until the user changes it or clears the app | Device only; never sent |

## 17.2 Photo deletion guarantee

| Mechanism | Trigger | Bound |
|---|---|---|
| Application delete (primary) | `analyzeCheck` deletes the photo in all outcomes (success, failure, timeout handler) | Within 60 s of analysis completion |
| `DELETE /v1/checks/{id}` and account deletion | User action | Immediate |
| Sweeper (secondary) | `maint-sweeper` every 15 min deletes photos whose check has `GSI3SK ≤ now` (uploaded but not analysed for 1 h) | Within about 1 h 15 min of check creation |
| S3 lifecycle (backstop) | Rule `ExpirePhotos`: prefix `u/`, expire current versions after 1 day | Asynchronous: S3 queues expired objects and removes them after a delay that AWS does not bound |

The system therefore guarantees deletion by the application, normally within a minute of analysis and at most about 1 h 15 min for abandoned uploads, provided the sweeper is running. The lifecycle rule is a safeguard and is never described as an exact 24-hour deletion. Because versioning is disabled, `DeleteObject` permanently removes the object. `PhotoDeleteFailed` alarms on any failed delete.

## 17.3 Logging and tracing rules

* MUST NOT appear in logs, traces, metrics or error messages: photo bytes or keys beyond `checkId`, raw model output, addresses, room names and location notes, display names, email addresses, phone numbers, push endpoints and keys, ack secrets, receipt tokens, rescue tokens, invite codes, task tokens, JWTs, `Authorization` headers, speech transcripts.
* Log `userSub` only as `userRef = sha256(sub)[:12]`.
* X-Ray annotations: `watchId`, `checkId`, `cycleSeq`, `stage` only. Request/response bodies are not captured.
* Step Functions execution input and state contain ids, configuration and enums only; logging level `ALL` with `includeExecutionData = false` in `prod`.
* API Gateway access logs use the format in 19.2 without request bodies or headers other than `User-Agent`.

## 17.4 Account deletion (`DELETE /v1/me`)

Executed synchronously, idempotently, in this order:

1. If `ACTIVEWATCH` exists: `StopExecution` (`cause = ACCOUNT_DELETED`) or `DeleteSchedule`; mark the watch `CANCELLED` with `endReason ACCOUNT_DELETED`; broadcast `CANCELLED` to alerted contacts.
2. Delete all S3 objects under `u/{sub}/`.
3. Delete every item with `PK = USER#{sub}` (profile, rooms, checks, demo sessions, quotas, contacts, push subscriptions, active watch, idempotency).
4. Delete reverse contact links: Query `GSI1` `WATCHER#{sub}` and delete each `CONTACT` item.
5. Delete watch items: Query `GSI2` `OWNER#{sub}`, then all items under each `WATCH#{id}`; delete `PING` and `RESCUE` items referenced by those watches (through `RESCUEREF`). For each owner found in step 4, revoke this user's live rescue tokens on that owner's active watch (`RESCUEREF` items with this `contactSub`).
6. `AdminDeleteUser`.
7. Return `200`. On any failure return `503`; the client retries; every step is idempotent.

## 17.5 Residual copies

* DynamoDB point-in-time recovery keeps restorable copies of deleted items for up to 35 days. This is disclosed in the privacy notice (`TXT_PRIVACY_BACKUPS`).
* CloudWatch Logs contain no restricted data (17.3).
* Amazon Bedrock India cross-Region inference: per AWS, requests route only between `ap-south-1` and `ap-south-2`, customer data is not stored in the destination Region, and inputs and outputs are not stored by default. Bedrock may apply automated abuse detection to inputs. **[UNVERIFIED for Claude Sonnet 5 secondary]**

## 17.6 Residency statement (authoritative wording for the privacy notice)

"Your room photo is processed only by AWS services in India (Mumbai and Hyderabad). If those services are unavailable, the photo is not sent anywhere else; you are offered a checklist instead. The photo is deleted by the app as soon as it has been checked."

Spoken-code check-in (opt-in, `TXT_SPEECH_DISCLOSURE`): "Voice check-in uses your browser's speech recognition. Band Kamra never receives your voice. Depending on your browser, your voice may be processed by the browser maker's service, which may be outside India."

# 18. Error handling and resilience

## 18.1 Failure-mode matrix

| # | Failure | Detection | Retry policy | Fallback | User-visible response | Workflow consequence | Logs and metrics |
|---|---|---|---|---|---|---|---|
| F1 | Bedrock throttling | `ThrottlingException`, `ServiceQuotaExceededException` | Next attempt per 9.6 | Secondary `in.` model | If all fail: check `FAILED` (`MODEL_UNAVAILABLE`), manual checklist offered | — | `ModelAttempt{class=TRANSIENT}`, `ModelUnavailable` |
| F2 | Bedrock regional unavailability (`in.` profile down) | `ServiceUnavailableException`, connect timeouts on both models | 9.6 | None outside India (fail closed) | As F1 | — | `ModelUnavailable`; alarm A3 |
| F3 | Model timeout | Read timeout 12 s or `ModelTimeoutException` | 9.6 | Secondary | As F1 | — | `ModelAttempt{class=TRANSIENT}` |
| F4 | Invalid model output | Validation (9.5) | One repair attempt on primary, then secondary | Manual checklist | Check `FAILED` (`VISION_OUTPUT_INVALID`) | — | `VisionInvalid` |
| F5 | Low-confidence interpretation | Engine (9.4, 10.7) | — | Worst-case rules + questions | Provisional result; critical shown immediately | — | `ClarificationAsked` |
| F6 | Bedrock configuration error | `AccessDeniedException`, `ResourceNotFoundException` | Secondary once | Manual checklist | As F1 | — | `ModelAttempt{class=CONFIGURATION}`; alarm A3 |
| F7 | Photo upload failure | S3 POST non-2xx at client; analyze finds no object | Client retries the POST up to 3 times; new presigned POST after expiry (new check) | — | "Upload failed, try again" | — | Client error event; `PHOTO_NOT_UPLOADED` count |
| F8 | Analyze exceeds Lambda time | Lambda timeout at 28 s; API Gateway 503 | None automatic | Sweeper deletes the photo; next `analyze` call sees `ANALYZING` > 30 s and marks `FAILED` (`ANALYSIS_TIMEOUT`) | "Could not check the photo"; manual checklist | — | Lambda `Duration`, `Errors`; alarm A2 |
| F9 | DynamoDB throttling or 5xx | SDK errors | SDK standard retry mode, 5 attempts | — | API: `503 DEPENDENCY_UNAVAILABLE` (client retries with same Idempotency-Key). Workflow: Lambda error → `R-LAMBDA`, then Catch per 12.6 | Escalation continues (degraded) | `DependencyError{service=dynamodb}` |
| F10 | Lambda timeout or crash in workflow task | Task failure | `R-LAMBDA` (3 attempts) | Catch → next stage (escalation path) or `HandleSystemFailure` (non-escalation path) | Contacts get the next stage alert; on system failure, `MONITORING_STOPPED` | Never stalls (P8) | `WorkflowTaskFailed{operation}`; alarm A5 |
| F11 | API Gateway errors (5xx) | Client receives 5xx | Client retries idempotent calls 3 times with jitter; acks queued in `pendingAcks` | — | "Network problem, retrying" | Acks may arrive late (handled as late acks) | API `5xx` metric; alarm A1 |
| F12 | Polly failure | Build-time only | Rebuild | Text without audio | Text shown | — | Build log |
| F13 | Push service failure (429/5xx) | HTTP status | 2 retries (16.6) | Other subscriptions and recipients continue | — | Stage timeout continues regardless | `PushRetryExhausted`; alarm A6 |
| F14 | Invalid push subscription | 404/410 | None | Subscription deleted | Contact list shows "alerts not set up" | Recipient may be unreachable; escalation continues | `PushGone`, `ContactUnreachable` |
| F15 | Duplicate notification | `SENT` marker exists | — | Skip send | — | None | `PushDeduplicated` |
| F16 | Duplicate acknowledgement | `ACK` item or Idempotency-Key exists | — | Stored response returned | Same result as the first | None | `AckReplayed` |
| F17 | Late acknowledgement | Cycle terminal or newer cycle exists | — | Recorded with `NO_EFFECT_*` | "Already handled" message | None | `AckStale` |
| F18 | Expired task token | `TaskTimedOut` / `TaskDoesNotExist` / `InvalidToken` on `SendTaskSuccess` | Re-read `CURRENT` once (12.9) | Durable cycle status picked up by the next `notify`/`register*` guard | `202 APPLIED_PENDING_WORKFLOW` shown as "Received" | Next stage resolves immediately | `CallbackDeferred` |
| F19 | Scheduler failure to start | DLQ message; sweeper finds overdue `SCHEDULED` watch | Scheduler retry policy (3 attempts, 300 s) | Watch `FAILED` (`SCHEDULE_NOT_STARTED`) | `MONITORING_STOPPED` push to the sleeper; app banner | No monitoring | `ScheduleNotStarted`; DLQ depth alarm A7 |
| F20 | Step Functions execution failure | EventBridge status-change rule | — | `reconcileExecution` marks watch `FAILED`, closes open cycle (`SYSTEM_FAILURE`), broadcasts `MONITORING_STOPPED` | Sleeper and alerted contacts notified | Watch ends | `ExecutionFailed`; alarm A4 |
| F21 | Cancellation during escalation | `DELETE` request | — | 12.10 | Contacts receive `CANCELLED` | Execution `ABORTED` | `WatchCancelled{stage}` |
| F22 | Region outage (`ap-south-1`) | AWS Health, all alarms | — | None (NG-10) | App unreachable; the onboarding and settings state this dependency | Running watches stop progressing; no alerts | External |
| F23 | Authentication expiry | 401 `AUTH_REQUIRED` | Client refreshes with refresh token once | Sign-in screen; sleeper acks still possible by secret | "Please sign in" (contacts must sign in to view incident) | None | `AuthRefreshFailed` (client) |
| F24 | Unauthorized access attempt | 403/404 from authorization checks | — | — | Generic error | None | `AuthorizationDenied{route}`; alarm A8 on spikes |
| F25 | KMS unavailable | KMS errors | SDK retries | Incident view returns without address (`addressUnavailable: true`) | Contacts see "Address temporarily unavailable" | None | `KmsError` |
| F26 | SSM unavailable | Parameter fetch error | Retry 3 | Last cached values (in-memory, up to 15 min stale); cold start without cache fails the request with 503 | — | Workflow uses `$.cfg` snapshot, unaffected | `ConfigLoadFailed` |
| F27 | SES throttling or error | `TooManyRequestsException`, 4xx/5xx | 1 retry after 1 s | Push to the same recipient continues | — | None; escalation timing unchanged | `EmailRejected{reason}` |
| F28 | SES sandbox or unverified identity | `MessageRejected` naming an unverified address | None | Push only | Settings shows "Email alerts not active" | None | `EmailRejected{reason=SANDBOX}`; alarm A11 |
| F29 | Email bounce or complaint | SES event | — | Email disabled for that contact | Contact sees "Email alerts turned off" in settings | None | `EmailBounced`, `EmailComplaint` |
| F30 | SMS failure, missing DLT data or template mismatch | SNS error or no delivery | None | Push and email continue | — | None | `SmsRejected` |
| F31 | Rescue token invalid, revoked or expired | Lookup | — | Card shows `TXT_RESCUE_EXPIRED` with "Call 112" and "Open the app" links | 401 / 410 | None | `RescueTokenRejected{reason}` |
| F32 | Rescue card cannot decrypt the address (KMS) | KMS error | SDK retries | Card without address, `addressUnavailable: true` | "Address temporarily unavailable" | None | `KmsError` |
| F33 | Demo watch with no eligible test contact | `startDemo` check | — | — | `409 CONTACT_REQUIRED` (`TEST_CONTACT_REQUIRED`) | Not started | `DemoStartRejected` |
| F34 | Demo recipient resolves to a non-test contact (defect) | `wf-notifier` recipient filter | — | Contact skipped; `DELIVERY.result = SKIPPED_DEMO` | — | Continues with remaining recipients or `BK.NoRecipients` | `ContactSkippedDemo`; alarm A12 on any value with `testContact = false` reaching send stage |
| F35 | Fast-forward race or wrong stage | Stage check, `TaskTimedOut` | Re-read once | — | `409 DEMO_NOT_IDLE` | None | `DemoFastForwardRejected` |
| F36 | Preset photo analysis fails | As F1 to F4 | 9.6 | Manual checklist with preset values | Same as a real check | — | As F1 to F4 |
| F37 | After-fix parent invalid | Creation checks | — | — | `409 PARENT_CHECK_INVALID` | — | — |
| F38 | Timeline inputs invalid in a what-if request | Validation | — | Stored timeline unchanged | `400 VALIDATION_FAILED` | — | — |
| F39 | Speech recognition unavailable, denied or no match | Client API errors, timeout | — | Tap button stays; normal ping timeout applies | "Tap I'm OK" prompt | None | Client event `SPEECH_UNAVAILABLE` (no audio) |
| F40 | Wake lock unavailable or released | Client | Re-request on `visibilitychange` | Notification path | Bedside screen notes "screen may turn off" | None | Client event |

## 18.2 Retry summary

| Caller → callee | Policy |
|---|---|
| `api-checks` → Bedrock | Custom chain (9.6); botocore retries off |
| All Lambdas → DynamoDB, S3, KMS, SSM, Scheduler, Step Functions APIs | botocore `standard` mode, `max_attempts = 5` |
| Step Functions → Lambda | `R-LAMBDA` |
| `wf-notifier` → push services | 16.6 |
| Scheduler → Step Functions | `RetryPolicy` 3 attempts / 300 s, DLQ |
| PWA → API | Idempotent calls: 3 retries, exponential backoff with jitter (0.5 s, 1 s, 2 s); acks also via `pendingAcks` |

# 19. Observability and configuration

## 19.1 Correlation identifiers

| Id | Created by | Propagated to |
|---|---|---|
| `requestId` | API Gateway | Lambda logs, error responses |
| `traceId` | X-Ray | All Lambda segments |
| `checkId` | `api-checks` | Logs, `modelInvocation`, metrics dimension (no) |
| `watchId` | `api-watches` | Execution name, schedule name, all watch logs, push payload |
| `executionArn` | Step Functions | `WATCH`, logs of `wf-*` |
| `cycleSeq`, `stage`, `stepKey` | `wf-steps`, `wf-notifier` | Logs, `PING`, `DELIVERY`, `ACK` |
| `ackId`, `pingId`, `deliveryId` | Respective handlers | Logs |

## 19.2 Structured log schema

Every log line is one JSON object (Powertools logger):

```json
{ "ts": "2026-12-18T17:00:03.120Z", "level": "INFO", "service": "wf-notifier", "env": "prod",
  "event": "PUSH_SENT", "requestId": null, "traceId": "1-...", "userRef": "a1b2c3d4e5f6",
  "watchId": "wch_...", "cycleSeq": 3, "stage": "FAMILY", "stepKey": "c3:FAMILY:0",
  "deliveryId": "dlv_...", "result": "ACCEPTED", "httpStatus": 201, "latencyMs": 212 }
```

Required `event` names include: `ROOM_SAVED`, `AFTER_FIX_CREATED`, `COMPARISON_COMPUTED`, `TIMELINE_COMPUTED`, `EMAIL_SENT`, `EMAIL_EVENT`, `SMS_SENT`, `RESCUE_TOKEN_ISSUED`, `RESCUE_CARD_VIEWED`, `RESCUE_ACK`, `DEMO_SESSION_CREATED`, `DEMO_FAST_FORWARD`, `DEMO_RESET`, `CHECK_CREATED`, `ANALYSIS_STARTED`, `MODEL_ATTEMPT`, `ANALYSIS_COMPLETED`, `PHOTO_DELETED`, `PHOTO_DELETE_FAILED`, `WATCH_CREATED`, `WATCH_STARTED`, `CYCLE_STARTED`, `INCIDENT_OPENED`, `PUSH_SENT`, `ACK_RECEIVED`, `CALLBACK_SENT`, `CALLBACK_DEFERRED`, `HELP_REQUESTED`, `INCIDENT_CLOSED`, `WATCH_ENDED`, `ADDRESS_DISCLOSED`, `AUTHZ_DENIED`.

## 19.3 Metrics and alarms

Namespace `BandKamra`; every metric has dimension `env`.

| Metric | Unit | Extra dimensions | Emitted by |
|---|---|---|---|
| `AnalyzeLatencyMs` | ms | `outcome` | `api-checks` |
| `ModelAttempt` | count | `modelId`, `class` | `api-checks` |
| `ModelUnavailable`, `VisionInvalid` | count | — | `api-checks` |
| `AssessmentLevel` | count | `coLevel`, `rulesVersion` | `api-checks` |
| `ClarificationAsked` | count | `questionId` | `api-checks` |
| `PhotoDeleteLagSec`, `PhotoDeleteFailed` | s, count | `path` (`inline`, `sweeper`, `user`) | `api-checks`, `maint-sweeper` |
| `CheckInDispatchDelayMs` | ms | `mode` | `wf-notifier` |
| `PushAccepted`, `PushGone`, `PushRejected`, `PushRetryExhausted`, `PushDeduplicated` | count | `stage` | `wf-notifier` |
| `PushReceiptObserved` | count | `stage` | `api-account` |
| `AckReceived` | count | `outcome`, `actorRole`, `effect` | `api-acks`, `api-watches` |
| `AckLatencySec` | s | `stage` | `api-acks` |
| `CallbackDeferred` | count | — | `api-acks` |
| `IncidentOpened`, `EscalationStageReached` | count | `stage` | `wf-steps` |
| `HelpRequested` | count | `actorRole` | `wf-steps` |
| `EscalationDegraded`, `WorkflowTaskFailed` | count | `operation` | `wf-steps`, `wf-notifier` |
| `ContactUnreachable` | count | `role` | `wf-notifier` |
| `ScheduleNotStarted`, `ExecutionFailed` | count | — | `maint-sweeper`, `wf-steps` |
| `EmailAccepted`, `EmailRejected`, `EmailDeliveredObserved`, `EmailBounced`, `EmailComplaint` | count | `kind`, `reason` | `wf-notifier`, `api-account` |
| `SmsAccepted`, `SmsRejected` | count | `kind` | `wf-notifier` |
| `RescueTokenIssued`, `RescueCardViewed`, `RescueTokenRejected` | count | `role`, `reason` | `wf-notifier`, `api-rescue` |
| `AfterFixComparison` | count | `levelChange`, `criticalRemaining` | `api-checks` |
| `TimelineComputed` | count | `volumeSource` | `api-checks` |
| `DemoFlowDurationSec` | s | `presetId` | `wf-notifier` (time from the demo check's `analysisStartedAt` to the first accepted `BUDDY` push) |
| `ContactSkippedDemo`, `DemoFastForwardRejected`, `DemoStartRejected` | count | — | `wf-notifier`, `api-watches` |

All metrics carry the dimension `demo` (`true`/`false`); alarms A1 to A10 filter on `demo = false`.

| Alarm | Condition | Action |
|---|---|---|
| A1 | API 5xx > 5 in 5 min | SNS topic `bk-{env}-ops` (email) |
| A2 | `api-checks` errors > 3 in 5 min or p95 `AnalyzeLatencyMs` > 20,000 for 15 min | ops |
| A3 | `ModelUnavailable` ≥ 3 in 10 min, or any `ModelAttempt{class=CONFIGURATION}` | ops |
| A4 | `ExecutionFailed` ≥ 1, or Step Functions `ExecutionsFailed` ≥ 1 | ops |
| A5 | `WorkflowTaskFailed` ≥ 3 in 15 min or `EscalationDegraded` ≥ 1 | ops |
| A6 | `PushRetryExhausted` / (`PushAccepted` + `PushRetryExhausted`) > 20% over 15 min | ops |
| A7 | DLQ `ApproximateNumberOfMessagesVisible` ≥ 1 | ops |
| A8 | `AuthorizationDenied` > 50 in 5 min | ops |
| A9 | `PhotoDeleteFailed` ≥ 1 | ops |
| A10 | AWS Budgets: forecast > 80% of monthly budget (`cost/monthlyBudgetUsd`, default 25) | ops |
| A11 | `EmailRejected` > 20% of email sends over 1 h, or any `EmailRejected{reason=SANDBOX}` in `prod` | ops |
| A12 | `ContactSkippedDemo` ≥ 1 where the skipped contact reached the send stage (defect signal) | ops |

The ops SNS topic is the only SNS use; it carries no user data.

**Dashboard `bk-{env}`:** analysis latency and outcomes, model attempts by class, assessment levels by rules version, check-in dispatch delay, push accepted/gone/retry-exhausted, receipts observed, acks by outcome and effect, incidents by stage reached, DLQ depth, execution failures, estimated cost.

**Cost monitoring:** all resources carry tags `app=band-kamra`, `env={env}`, `component={function or resource}`; cost-allocation tags activated; Budget A10.

## 19.4 Central configuration

All operational values live under `/bk/{env}/` in SSM Parameter Store (String unless noted). Lambdas load them through the shared `config.py` (Powertools parameters, 300 s cache). `initWatch` copies watch-related values into the execution's `$.cfg`, so a running watch never changes behaviour mid-night. Rule thresholds are versioned in the rule set (10.8), not in SSM.

| Key | Type | Default | Allowed | Consumers |
|---|---|---|---|---|
| `model/primary` | String | `in.anthropic.claude-haiku-4-5-20251001-v1:0` | must start with `in.` | `api-checks` |
| `model/secondary` | String | `in.anthropic.claude-sonnet-5` **[UNVERIFIED]** | must start with `in.` | `api-checks` |
| `model/residencyPolicy` | String | `INDIA_ONLY` | `INDIA_ONLY` | `api-checks` |
| `vision/promptVersion` | String | `vision-prompt.2026-12-17.1` | — | `api-checks` |
| `vision/totalBudgetMs` | Integer | 24000 | 10000–25000 | `api-checks` |
| `engine/rulesVersion` | String | `co-rules.2026-12-17.2` | bundled versions | `api-checks` |
| `limits/checksPerDay` | Integer | 20 | 1–100 | `api-checks` |
| `limits/acksPer10Min` | Integer | 30 | — | `api-acks` |
| `limits/invitesPerDay` | Integer | 10 | — | `api-account` |
| `watch/pingTimeoutSec` | Integer | 180 | 60–600 | `initWatch` |
| `watch/secondPingTimeoutSec` | Integer | 120 | 30–600 | `initWatch` |
| `watch/familyTimeoutSec` | Integer | 180 | 60–900 | `initWatch` |
| `watch/buddyTimeoutSec` | Integer | 300 | 60–900 | `initWatch` |
| `watch/realertRounds` | Integer | 3 | 0–10 | `initWatch` |
| `watch/realertEverySec` | Integer | 120 | 60–600 | `initWatch` |
| `watch/closureTimeoutSec` | Integer | 7200 | 600–43200 | `initWatch` |
| `shower/defaultMin` | Integer | 15 | 5–30 | `api-watches` |
| `shower/pingTimeoutSec` | Integer | 120 | 60–600 | `initWatch` |
| `shower/secondPingTimeoutSec` | Integer | 60 | 30–600 | `initWatch` |
| `push/vapidPublicKey` | String | generated | — | `api-account` |
| `push/vapidPrivateKey` | SecureString | generated | — | `wf-notifier` |
| `push/endpointHostAllowlist` | StringList | 14.7 | — | `api-account` |
| `api/allowedOrigins` | StringList | Amplify domains | — | CORS (deploy time) |
| `cost/monthlyBudgetUsd` | Integer | 25 | — | Budget (deploy time) |
| `engine/timelineModelVersion` | String | `vent-timeline.2026-12-17.1` | bundled versions | `api-checks` |
| `afterFix/maxParentAgeHours` | Integer | 12 | 1–24 | `api-checks` |
| `afterFix/maxDepth` | Integer | 5 | 1–10 | `api-checks` |
| `limits/roomsPerUser` | Integer | 5 | 1–10 | `api-checks` |
| `limits/demoChecksPerDay` | Integer | 30 | 1–200 | `api-watches` |
| `alerts/email/enabled` | String | `true` | `true`, `false` | `wf-notifier` |
| `alerts/email/fromAddress` | String | `alerts@{verified domain}` | verified identity | `wf-notifier` |
| `alerts/sms/enabled` | String | `false` | `true` only with `EnableSms` and DLT data | `wf-notifier`, `api-account` |
| `alerts/sms/senderId`, `alerts/sms/entityId`, `alerts/sms/templateIds` | String / StringList | unset | DLT registration values | `wf-notifier` |
| `rescue/maxTtlSec` | Integer | 43200 | 3600–43200 | `wf-notifier` |
| `rescue/afterCloseSec` | Integer | 1800 | 0–7200 | `api-rescue` |
| `checkin/spokenListenSec` | Integer | 20 | 5–60 | `api-account` → client (public config) |
| `demo/clockRate` | Integer | 60 | 1–600 | `api-watches` |
| `demo/timing/*` | Integer | 12.12.3 | each ≥ 1 | `initWatch` |
| `demo/emailAllowlist` | StringList | empty | addresses or `@domain` | `wf-notifier` |
| `demo/presetVersion` | String | `demo-presets.2026-12-17.1` | bundled versions | `api-watches` |

# 20. Infrastructure as code specification

## 20.1 SAM template (`template.yaml`)

| Logical id | Type | Key properties |
|---|---|---|
| `KmsKey` + `KmsAlias` | `AWS::KMS::Key` | Alias `alias/bk-{env}`; key policy grants use to the function roles in 7.3 and to the DynamoDB, S3, SSM and SQS service principals in this account |
| `UserPool`, `UserPoolClient`, `DemoGroup` | Cognito | 16.1 |
| `HttpApi` | `AWS::Serverless::HttpApi` | Stage `$default`; JWT authorizer `CognitoJwt` (default); routes `POST /v1/acks`, `POST /v1/push/receipts`, `GET /v1/config/public`, `GET /v1/rescue`, `POST /v1/rescue/acks` with `Auth: NONE`; throttling 14.1; access logs to `/aws/apigw/bk-{env}` |
| `MainTable` | `AWS::DynamoDB::Table` | 15.1 |
| `PhotosBucket` + policy | `AWS::S3::Bucket` | 16.5; lifecycle `ExpirePhotos`; CORS |
| `SharedLayer` | `AWS::Serverless::LayerVersion` | `bk-shared` |
| `ApiChecksFn`, `ApiWatchesFn`, `ApiAcksFn`, `ApiRescueFn`, `ApiAccountFn`, `WfNotifierFn`, `WfStepsFn`, `MaintSweeperFn` | `AWS::Serverless::Function` | 7.2; one role each (7.3); `sns:Publish` statement on `WfNotifierFn` only under condition `EnableSms` |
| `SesIdentity` | `AWS::SES::EmailIdentity` | Domain from parameter `EmailDomain`, Easy DKIM; DNS records output for the domain owner |
| `SesConfigSet` + `SesEventDestination` | `AWS::SES::ConfigurationSet`, `AWS::SES::ConfigurationSetEventDestination` | `bk-{env}`; EventBridge destination (default bus); events `DELIVERY`, `BOUNCE`, `COMPLAINT`, `REJECT` |
| `SesEventsRule` | `AWS::Events::Rule` | Source `aws.ses`, configuration set `bk-{env}` → `ApiAccountFn` (operation `sesEvent`) |
| `NightWatchStateMachine` | `AWS::Serverless::StateMachine` | `Type: STANDARD`; `DefinitionUri: statemachine/nightwatch.asl.json` with substitutions for function ARNs; logging level `ALL`, `IncludeExecutionData` false in prod; tracing enabled |
| `ExecutionStatusRule` | `AWS::Events::Rule` | Source `aws.states`, detail-type `Step Functions Execution Status Change`, `stateMachineArn` = NightWatch, status ∈ {`FAILED`, `TIMED_OUT`, `ABORTED`} → `WfStepsFn` (operation `reconcileExecution`) |
| `ScheduleGroup` | `AWS::Scheduler::ScheduleGroup` | `bk-{env}` |
| `SchedulerRole` | `AWS::IAM::Role` | 7.3 |
| `SchedulerDlq` | `AWS::SQS::Queue` | `bk-{env}-scheduler-dlq`, retention 4 days, SSE |
| `SweeperSchedule` | `AWS::Scheduler::Schedule` | `rate(15 minutes)` → `MaintSweeperFn` |
| `ConfigParameters` | `AWS::SSM::Parameter` (per key, except SecureString created by a deploy script) | 19.4 |
| `OpsTopic` | `AWS::SNS::Topic` | Alarm notifications |
| `Alarms`, `Dashboard` | CloudWatch | 19.3 |
| `Budget` | `AWS::Budgets::Budget` | A10 |

Parameters: `Env` (`dev` | `prod`), `AllowedOrigins`, `OpsEmail`, `EmailDomain`, `AppBaseUrl`, `EnableSms` (`false` default; condition `SmsEnabled`). Outputs: `ApiBaseUrl`, `UserPoolId`, `UserPoolClientId`, `PhotosBucketName`, `StateMachineArn`.

## 20.2 Repository layout

```
band-kamra/
├── template.yaml
├── samconfig.toml                 # dev and prod config-envs, region ap-south-1
├── statemachine/nightwatch.asl.json
├── backend/
│   ├── layers/shared/python/bk/   # auth, db, errors, config, ids, push, textlib_ids
│   │   ├── engine/                # assess(), compare(), rules/co-rules.*.json, schemas/vision.v1.json
│   │   ├── timeline/              # vent-timeline.*.json, compute()
│   │   └── presets/               # demo-presets.*.json
│   ├── functions/
│   │   ├── api_checks/  api_watches/  api_acks/  api_rescue/  api_account/
│   │   ├── wf_notifier/ wf_steps/    maint_sweeper/
│   └── tests/                     # engine vectors (10.9), timeline vectors (11.7.6), contract tests, workflow scenarios (12.11)
├── frontend/
│   ├── src/  public/clips/  public/demo/  textlib/
│   └── amplify.yml                # build spec and custom headers (16.5)
├── tools/
│   ├── render_clips.py            # Polly rendering (6.4)
│   ├── put_vapid_keys.py          # creates SecureString and public key parameters
│   └── seed_demo.py               # demo users, test contacts, group membership
└── openapi/bandkamra.v1.yaml      # generated from section 14 types
```

## 20.3 Environments

| Environment | Stack | Amplify branch | Notes |
|---|---|---|---|
| `dev` | `bk-dev` | `dev` | `IncludeExecutionData` true; table deletion protection off |
| `prod` | `bk-prod` | `main` | Deletion protection on; alarms to `OpsEmail` |

Amplify environment variables are set from the stack outputs (`VITE_API_BASE_URL`, `VITE_USER_POOL_ID`, `VITE_USER_POOL_CLIENT_ID`) and SSM (`VITE_VAPID_PUBLIC_KEY`).

# 21. Cost model

All figures are **theoretical estimates** from list prices; **none are measured**. Exchange rate assumed: ₹88 per US$. Prices marked † are from general knowledge for `us-east-1` and must be re-verified for `ap-south-1`.

## 21.1 Unit prices used

| Item | Price used | Source status |
|---|---|---|
| Claude Haiku 4.5 on Bedrock | $1.00 / M input tokens, $5.00 / M output tokens | † Anthropic list price; Bedrock `in.` profile price not confirmed (pricing page did not show it) |
| Claude Sonnet 5 (secondary) | unknown | Not estimated |
| Polly Neural | $16 / M characters | Verified (pricing page); build-time only |
| Step Functions Standard | $0.025 / 1,000 state transitions | † |
| Lambda arm64 | $0.0000133334 / GB-s; $0.20 / M requests | † |
| API Gateway HTTP API | $1.00 / M requests | † |
| DynamoDB on-demand | $0.625 / M write request units; $0.125 / M read request units | † |
| S3 Standard | $0.005 / 1,000 POST/PUT; $0.0004 / 1,000 GET; storage negligible | † |
| EventBridge Scheduler | $1.00 / M invocations after 14 M free per month | † |
| KMS | $1 / key-month; $0.03 / 10,000 requests | † |
| CloudWatch Logs ingestion | $0.50 / GB | † |
| Web Push delivery | No AWS charge; push services are free to senders | — |
| Amazon SES email | $0.10 / 1,000 emails (pay-as-you-go) | Verified (SES pricing page, 17 Dec 2026); the optional Essentials plan lists $0.16 / 1,000 |
| Amazon SNS SMS to India | unknown | Not estimated (U17); disabled by default |

## 21.2 Per-user-per-night scenarios

Assumptions: one room check (image about 1,600 input tokens after resizing to ≤ 1,568 px, plus about 1,600 tokens of instructions and tool schema; about 600 output tokens); 8-hour night, 60-minute interval (8 cycles); 2 push subscriptions per recipient.

| Component | Normal night | Escalation to buddy, resolved | Room check with model retry |
|---|---|---|---|
| Bedrock | 3,200 in + 600 out = $0.0062 | $0.0062 | 2 × $0.0062 = $0.0124 (secondary priced as primary; unknown) |
| Step Functions | ≈ 70 transitions = $0.0018 | ≈ 95 = $0.0024 | $0.0018 |
| Lambda | ≈ 45 invocations, ≈ 12 GB-s = $0.0002 | ≈ 60, 14 GB-s = $0.0002 | $0.0003 |
| API Gateway | ≈ 25 requests = $0.00003 | ≈ 35 = $0.00004 | $0.00003 |
| DynamoDB | ≈ 120 WRU, 150 RRU = $0.0001 | ≈ 200 WRU, 250 RRU = $0.0002 | $0.0001 |
| S3 | 1 POST, 1 GET, 1 DELETE ≈ $0.00001 | same | same |
| KMS requests | ≈ 60 = $0.0002 | ≈ 80 = $0.0002 | $0.0002 |
| CloudWatch Logs | ≈ 300 KB = $0.00015 | ≈ 450 KB = $0.0002 | $0.0002 |
| SES email | 0 | ≈ 6 emails (family and buddies, resolved) = $0.0006 | 0 |
| Scheduler | 1 = negligible | negligible | negligible |
| **Total (US$)** | **≈ $0.0087** | **≈ $0.0100** | **≈ $0.0150** |
| **Total (₹)** | **≈ ₹0.77** | **≈ ₹0.88** | **≈ ₹1.32** |

An after-fix check adds one more Bedrock call (≈ $0.0062, ₹0.55). The timeline and comparison are computed inside the same Lambda invocation and add no measurable cost. A demo run costs about the same as the escalation column; rescue-card polling adds about 30 API requests and 120 read units per viewer per incident (≈ $0.00005).

Fixed monthly costs (not per user): KMS key $1; CloudWatch alarms ≈ $0.10 each (10 alarms ≈ $1); dashboard (first 3 free †); Amplify Hosting build minutes and data transfer (usage-dependent); SNS email negligible.

The sub-₹1 figure is an estimate for a normal night under these assumptions. It is not a commitment for production spending. Actual cost must be measured from Cost Explorer with the tags in 19.3.

# 22. Architecture constraints and external dependencies

| Dependency or constraint | Effect on the system |
|---|---|
| Bedrock `in.` geographic profiles (Mumbai, Hyderabad) | Single point of dependency for photo analysis; on failure the app degrades to manual checks |
| Anthropic models on Bedrock require account-level model access | Analysis fails with `CONFIGURATION` until enabled |
| API Gateway HTTP API integration timeout (30 s †) | Bounds the synchronous analysis budget (28 s Lambda, 24 s model) |
| Bedrock Converse image limits (≈ 3.75 MB, 8,000 px per side †) | FR-01 keeps uploads at ≤ 3 MB and ≤ 1,568 px |
| Web Push services (FCM, Apple, Mozilla, Microsoft) | Delivery is outside AWS control and best effort (16.6) |
| Browser support for Web Push, service workers and Background Sync | Background Sync unavailable on some browsers; acks then rely on the user opening the app |
| iOS Home Screen installation requirement | iOS users who do not install the PWA receive no alerts |
| OS notification policies (Do Not Disturb, battery optimisation) | Alerts may be silent or delayed |
| Single region | No disaster recovery; outage stops monitoring (F22) |
| Step Functions Standard execution history (25,000 events †) | A 12-hour watch at 30-minute intervals with full escalation uses well under 2,000 events |
| Cognito SMS in India | Phone sign-in may be unavailable (16.1) |
| Users' connectivity | Ack delivery requires network access on the acknowledging device |
| SES sandbox and production access | Until production access is granted in `ap-south-1`, email reaches only verified addresses (200 per day, 1 per second); real-contact email must not be relied on before then |
| Sender domain and DKIM | Email requires a domain the team controls with DNS records published |
| India DLT registration for SMS | SMS stays disabled until entity id, sender id and exact templates are registered; message text cannot change without re-registration |
| Browser speech recognition | Availability, languages (Hindi) and on-device processing vary by browser; the feature is optional |
| Screen Wake Lock | Bedside mode depends on browser support and the device staying charged |
| Preset photos | Demo results depend on the current model; W19 detects drift |

# 23. Technical assumptions and items requiring external validation

| # | Item | Status | Impact if wrong | Required action |
|---|---|---|---|---|
| U1 | `in.anthropic.claude-sonnet-5` is the correct inference-profile ID and supports image input | **[UNVERIFIED]** (ID from an AWS blog code sample) | Secondary model unusable; only one model in the chain | Confirm in the Bedrock console or model card; if unavailable, set `model/secondary` equal to `model/primary` (a second attempt on the same model) |
| U2 | Bedrock pricing for Haiku 4.5 via the `in.` profile | **[UNVERIFIED]** | Cost model off by the regional premium, if any | Check the Bedrock pricing page (Anthropic tab) for Asia Pacific (Mumbai) |
| U3 | Converse image size and dimension limits | **[UNVERIFIED]** | Upload limits may need adjustment | Confirm in Bedrock documentation |
| U4 | HTTP API 30 s integration timeout | **[UNVERIFIED]** | Analysis budget must change | Confirm in API Gateway quotas |
| U5 | iOS Web Push requires Home Screen installation, iOS 16.4+ | **[UNVERIFIED]** | Install guidance wrong | Confirm with WebKit documentation |
| U6 | Prices marked † in 21.1 | **[UNVERIFIED]** for `ap-south-1` | Cost estimate shifts | Verify on each service's pricing page |
| U7 | Model confidence values are meaningful | **[PROVISIONAL]** — uncalibrated | Thresholds 0.40 / 0.70 may misclassify | Calibrate on a labelled photo set and issue a new rule version |
| U8 | Rule set `co-rules.2026-12-17.2` (critical conditions, points, thresholds) | **[PROVISIONAL]** — engineering judgement, not expert-validated | Over- or under-classification | Review by a fire-safety or occupational-health expert before any public release; record the reviewer and version |
| U9 | Hindi and English texts (actions, disclaimers, emergency guidance) | **[PROVISIONAL]** | Misunderstood guidance | Review by native speakers and against official Indian emergency guidance |
| U10 | Cognito SMS delivery to Indian numbers | **[UNVERIFIED]** | Phone sign-in unavailable | Test in the target account; fall back to email |
| U11 | Bedrock data-handling statements for the `in.` profile (no storage in destination Region, zero data retention by default) | Verified for the profile family per AWS blog (29 Sep 2026); per-model confirmation **[UNVERIFIED]** | Privacy wording would need change | Confirm in Bedrock data-protection documentation |
| U12 | Whether `states:SendTaskSuccess` and `states:SendTaskFailure` support resource-level scoping | **[UNVERIFIED]** | Roles use `Resource: *` for these two actions | Check the Step Functions service authorization reference and scope if supported |
| U13 | The timeline parameters (`λ0` 0.30, `Cd` 0.6, `u` 0.2 m/s, room volumes, 2-inch × 60 cm opening) | **[PROVISIONAL]** | The illustration may overstate or understate the benefit of an opening | Review by a building-ventilation engineer; issue a new `vent-timeline` version |
| U14 | Volume thresholds for size classes and `CO-R8` (+5 for ≥ 3 occupants) | **[PROVISIONAL]** | Minor score changes | Include in the rule-set review (U8) |
| U15 | SNS `Publish` message-attribute names for India DLT (`AWS.MM.SMS.EntityId`, `AWS.MM.SMS.TemplateId`) and sender-id attribute | **[UNVERIFIED]**: the DLT requirement is verified for AWS End User Messaging SMS; the SNS attribute names are from memory | SMS rejected | Confirm in the SNS developer guide before enabling SMS |
| U16 | Web Speech API Hindi support, `processLocally` availability, and Screen Wake Lock support on target Android browsers | **[UNVERIFIED]**; `processLocally` exists in the specification (MDN) but browser support was not confirmed | Spoken code unavailable on some devices | Test on target devices; the tap path is always available |
| U17 | SMS price to Indian numbers | **[UNVERIFIED]** | Unknown cost if enabled | Check the SMS pricing page before enabling |
| U18 | Exact SES event type list published to EventBridge | **[UNVERIFIED]**: EventBridge destination (default bus) verified; the event list was not shown on the page read | Delivery evidence incomplete | Confirm in "Monitoring SES events using EventBridge" |

## 23.1 Verified facts and sources (checked 16–17 December 2026)

| Fact | Source |
|---|---|
| Claude Haiku 4.5 accepts image input; `in.anthropic.claude-haiku-4-5-20251001-v1:0` available from `ap-south-1` via Geo (Mumbai, Hyderabad); no In-Region on-demand; structured output supported | [Bedrock model card: Claude Haiku 4.5](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-anthropic-claude-haiku-4-5.html) |
| India geographic cross-Region inference routes only between `ap-south-1` and `ap-south-2`; data not stored in destination Region; logs in source Region | [AWS ML blog, 29 Sep 2026](https://aws.amazon.com/blogs/machine-learning/amazon-bedrock-expands-claude-model-availability-to-india-cross-region-inference/) |
| IAM for geographic inference profiles requires the profile ARN and the foundation-model ARN in each destination Region, optionally conditioned on `bedrock:InferenceProfileArn` | [Bedrock: inference profile prerequisites](https://docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles-prereq.html) |
| Nova 2 Lite in Mumbai only via the Global profile | [Bedrock model card: Nova 2 Lite](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-2-lite.html) |
| Polly Kajal: Hindi/Indian English bilingual, Neural and Generative | [Polly available voices](https://docs.aws.amazon.com/polly/latest/dg/available-voices.html) |
| Polly Neural available in `ap-south-1` | [Polly neural voices](https://docs.aws.amazon.com/polly/latest/dg/NTTS-main.html) |
| Polly Neural $16 per million characters | [Polly pricing](https://aws.amazon.com/polly/pricing/) |
| S3 lifecycle expiration is queued and asynchronous; delay possible | [S3 lifecycle expiration considerations](https://docs.aws.amazon.com/AmazonS3/latest/userguide/lifecycle-expire-general-considerations.html) |
| Amazon SES is offered in `ap-south-1` (API and SMTP endpoints) and `ap-south-2` (API only) | [SES endpoints and quotas](https://docs.aws.amazon.com/general/latest/gr/ses.html) |
| SES sandbox: verified recipients only, 200 messages per 24 h, 1 per second; sandbox status is per Region | [SES: request production access](https://docs.aws.amazon.com/ses/latest/dg/request-production-access.html) |
| SES publishes sending events to the EventBridge default bus through a configuration-set event destination | [SES EventBridge destination](https://docs.aws.amazon.com/ses/latest/dg/event-publishing-add-event-destination-eventbridge.html) |
| SES pay-as-you-go $0.10 per 1,000 emails | [SES pricing](https://aws.amazon.com/ses/pricing/) |
| India SMS requires entity id, template id, matching message type and exact template text | [AWS End User Messaging SMS: India entity and template ids](https://docs.aws.amazon.com/sms-voice/latest/userguide/registrations-sms-senderid-india-specify-ids.html) |
| `SpeechRecognition.processLocally` requires on-device recognition when `true`; default lets the browser choose | [MDN: processLocally](https://developer.mozilla.org/docs/Web/API/SpeechRecognition/processLocally) |
| EventBridge Scheduler can delete one-time schedules after completion and target Step Functions | [AWS Compute blog](https://aws.amazon.com/blogs/compute/automatically-delete-schedules-upon-completion-with-amazon-eventbridge-scheduler), [Step Functions docs](https://docs.aws.amazon.com/step-functions/latest/dg/using-eventbridge-scheduler.html) |
