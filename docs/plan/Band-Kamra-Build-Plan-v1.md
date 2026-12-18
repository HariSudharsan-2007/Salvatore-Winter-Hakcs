---
title: "Band Kamra — Phase-wise Build Plan v1"
---

# Plan control

| Field | Value |
|---|---|
| Document | Band Kamra — Phase-wise Build Plan |
| Version | 1.0, 17 December 2026, 10:30 PM IST |
| Specification | Band Kamra Architecture Blueprint v3.1 (`Band-Kamra-Architecture-Blueprint-v3.1.md`). Section numbers below refer to it. |
| Team | Dev 1 Bharath, Dev 2 Hari, Dev 3 Shreeram, Dev 4 Mahadev |
| Working model | Strictly sequential: one developer builds at a time and hands a working, deployed system to the next |
| Clock | Build from Thu 17 Dec, 10:30 PM IST. Submission target Sun 20 Dec, 6:00 PM IST; 3-hour buffer to 9:00 PM; organiser's hard deadline midnight |
| Not in this document | Prompts of any kind, including prompts for AI coding tools. Prompt documents are written separately by the team. |

All times are IST (Asia/Kolkata). Days: Thu 17, Fri 18, Sat 19, Sun 20 December 2026.

# 1. Plan at a glance

## 1.1 How the work is split

The blueprint has a strict dependency order: the data model, auth and room-check pipeline come first; the NightWatch workflow and alerts consume them; the PWA consumes every API; deployment, verification and submission need everything. Each phase therefore ends with something the next developer can run and test without asking questions.

| Phase | Owner | Builds | Ends with (verifiable) |
|---|---|---|---|
| 1. Foundation and room check | Bharath | AWS stack, auth, data, config, engine, timeline, room check API | A photo sent by script returns an assessment, actions and timeline; photo deleted |
| 2. NightWatch, alerts and demo backend | Hari | Step Functions workflow, notifier (push and email), watches, acks, rescue card API, demo mode API | **Earliest demo path, by script:** preset photo → `CRITICAL` → demo watch → fast-forward to 2:00 AM → buddy email with rescue link |
| 3. PWA | Shreeram | Every screen, service worker, push, check-in, rescue card page, demo screen | The full demo path on real phones |
| 4. Production, verification and submission | Mahadev | Prod deploy, acceptance tests, hardening, video, writeup, blog, submission | Submitted entry |

## 1.2 Timeline

| Block | Start | End | Hours | Who works | Others |
|---|---|---|---|---|---|
| Phase 1 | Thu 17, 10:30 PM | Fri 18, 11:30 AM | 13 | Bharath | Hari sleeps by 1:00 AM to start fresh at 11:30 AM |
| Phase 2 | Fri 18, 11:30 AM | Sat 19, 1:30 AM | 14 | Hari | Bharath sleeps after handoff (12:00 PM to 8:00 PM). Shreeram sleeps Fri 4:00 PM to 12:30 AM |
| Phase 3 | Sat 19, 1:30 AM | Sat 19, 3:00 PM | 13.5 | Shreeram | Mahadev sleeps normally Fri night and rests Sat morning |
| Phase 4a | Sat 19, 3:00 PM | Sun 20, 1:00 AM | 10 | Mahadev | Earlier owners on call (rule 4.4) |
| Mahadev sleep | Sun 20, 1:00 AM | Sun 20, 7:00 AM | 6 | — | — |
| Phase 4b | Sun 20, 7:00 AM | Sun 20, 6:00 PM | 11 | Mahadev | Team members act as test buddies in the video |
| Buffer | Sun 20, 6:00 PM | Sun 20, 9:00 PM | 3 | Mahadev | All on call |

Total: about 70.5 hours from start to 9:00 PM. Every developer gets at least one full sleep block; the two overnight phases (1 and 3) go to the developers who sleep during the day before them.

## 1.3 Earliest verifiable milestones

| When | Milestone | Verified by |
|---|---|---|
| Fri 18, ~10:00 AM | Preset angithi photo returns `CRITICAL` through Bedrock `in.` profile; photo deleted | `tools/smoke_check.sh` (Phase 1) |
| Fri 18, ~11:00 PM | Demo path by script: photo → `CRITICAL` → demo watch → fast-forward → buddy email and rescue card JSON | `tools/demo_path.sh` (Phase 2) |
| Sat 19, ~11:00 AM | Demo path on phones: preset → result → timeline → fast-forward → buddy push and rescue card page | Phase 3 device test |
| Sat 19, ~11:00 PM | Demo path on prod, under 60 s, rehearsed three times | Phase 4 rehearsal |

# 2. Before the first commit (Bharath, first 30 minutes of Phase 1)

These steps have external waiting times, so they start first.

| # | Step | Why now |
|---|---|---|
| 1 | In the team AWS account, `ap-south-1`: request Bedrock model access for Anthropic Claude Haiku 4.5 (and Claude Sonnet 5 if listed). Confirm the `in.anthropic.claude-haiku-4-5-20251001-v1:0` profile is invocable. | Anthropic model access can need a use-case form; Phase 1 cannot finish without it |
| 2 | Amazon SES in `ap-south-1`: verify the sender address (or a team-owned domain) and the four team members' email addresses as identities. Submit the production-access request. | Sandbox sends only to verified addresses; demo works in the sandbox with verified team addresses. Production access can take a day |
| 3 | AWS Budgets alert at US$25 to the team email | Cost guard (blueprint 19.3, A10) |
| 4 | One IAM identity per developer (no shared root use) | Accountability; sequential deploys by the phase owner only |
| 5 | Create the public GitHub repository `band-kamra` (rules in section 3) | Git history must start after the event clock |

# 3. Repository and git rules

## 3.1 Repository

| Rule | Detail |
|---|---|
| Created | By Bharath at the start of Phase 1, after the event start (Thu 17 Dec, 8:00 AM IST). No code, template or file written before the event start may be committed. |
| Visibility | Public from the first commit (required for submission) |
| Layout | Blueprint 20.2. The blueprint itself goes in `docs/architecture/` |
| First commit | `README.md` (one paragraph), `LICENSE` (MIT), `.gitignore` (Python, Node, SAM `.aws-sam/`, `.env*`), `AI_TOOLS.md`, `docs/handoff/` |
| Secrets | Never committed: AWS credentials, `.env`, VAPID private key (SSM only), SES or DLT values. A secret scanner (for example gitleaks) runs as a pre-commit hook from the first commit. |
| Licences of assets | Preset photos are taken by the team (blueprint 12.12.1). No stock or downloaded images. |

## 3.2 Branches and handoffs

```
main ──●────────────●(handoff-1)──────────●(handoff-2)──────────●(handoff-3)──────●(release-1.0)
        \          /  \                  /  \                  /  \              /
         phase/1-foundation  phase/2-nightwatch   phase/3-pwa         phase/4-release
```

| Rule | Detail |
|---|---|
| One branch per phase | `phase/1-foundation`, `phase/2-nightwatch`, `phase/3-pwa`, `phase/4-release`, each created from the previous handoff tag |
| Commit often | Push at least every hour: it is the backup and the evidence that history matches event dates |
| Commit messages | `type(scope): summary`, types `feat`, `fix`, `test`, `docs`, `infra`, `chore`; scope is the component (`engine`, `api-checks`, `wf-notifier`, `pwa`, …) |
| Handoff merge | Pull request from the phase branch to `main`, merged with a merge commit (no squash, no rebase), then tag `handoff-N` on `main` |
| History is never rewritten | No force-push, no `--amend` after push, no rebase of pushed commits, no edited commit dates |
| Fixes to an earlier phase | Made on the current phase branch by the current owner, or on `fix/<topic>` by the earlier owner when asked (4.4), merged into the current phase branch |
| AI tools disclosure | Each developer appends to `AI_TOOLS.md` the tools they used, for what, and in which phase (required in the writeup) |
| Handoff note | `docs/handoff/phase-N.md` using the template in 4.2, committed before the tag |

## 3.3 Environments

| Environment | Stack | Who deploys | When |
|---|---|---|---|
| `dev` | `bk-dev` | Only the current phase owner | Phases 1 to 4 |
| `prod` | `bk-prod` + Amplify branch `main` | Mahadev | Phase 4 |

Because only one developer builds at a time, there are no concurrent deploys. Every handoff states the exact deployed git SHA.

# 4. Handoff protocol

## 4.1 The contract

Each handoff has three parts, all required:

1. **Deployed and working.** The `bk-dev` stack is deployed from the tagged commit, and the incoming developer can run the acceptance check alone.
2. **Documented.** `docs/handoff/phase-N.md` lists what was built, what was cut, known defects, stack outputs, test users and the exact commands of the acceptance check.
3. **Accepted.** The incoming developer runs the entry check in the first 30 minutes of their phase and either accepts or calls the previous owner (4.4). A phase does not start on a broken base.

## 4.2 Handoff note template (`docs/handoff/phase-N.md`)

| Heading | Content |
|---|---|
| Summary | Two sentences: what now works end to end |
| Git | Tag, SHA, branch |
| Stack | Stack name, outputs (API URL, user pool ids, bucket, state machine ARN), SSM keys changed |
| Test accounts | Usernames of test users, which are in group `demo`, which contacts are test contacts. Passwords shared only through the team password manager, never in the repo |
| Built | Blueprint sections implemented, with any deviation and why |
| Cut | Items dropped at the cut line, with their blueprint section |
| Known defects | Each with a reproduction step |
| Acceptance check | Exact commands and expected outputs |
| Writeup notes | Three to five bullet points for the final writeup: what was hard, which AWS services, what to show in the video |
| AI tools | What was added to `AI_TOOLS.md` |

## 4.3 Shared test fixtures (created in Phase 1, used by everyone)

| Fixture | Content |
|---|---|
| Test users | `owner1` (group `demo`), `family1`, `buddy1` (both group `demo`, accepted contacts of `owner1`, marked test contacts), `outsider1` (no relation) |
| Verified emails | The four team addresses, verified in SES |
| Preset photos | Three team-taken photos matching blueprint 12.12.1 (staged safely: an unlit angithi with visible fuel and a closed window; a bathroom with a gas geyser and no open vent; a gas room heater in a bedroom with the window closed). Never photograph a lit fire in a closed room. |
| Extra photos | 6 to 10 more team photos for model checks (open window, electric heater, dark photo, non-room photo) |

## 4.4 On-call rule

The previous owner stays reachable by phone for 2 hours after their handoff and then answers messages when awake. Only the current owner commits to the current phase branch. If a defect sits in an earlier phase's area and the current owner cannot fix it within 30 minutes, the earlier owner fixes it on `fix/<topic>`, and the current owner merges it.

# 5. Phase 1 — Foundation and room check (Bharath)

| Item | Value |
|---|---|
| Window | Thu 17, 10:30 PM to Fri 18, 11:30 AM (13 h, including a 45-minute break) |
| Goal | A deployed `bk-dev` stack with auth, data, configuration and the complete room-check pipeline, callable by script |
| Blueprint | 4, 5, 6 (all), 7.1 to 7.4, 9 (all), 10 (all), 11.1 to 11.7, 14.1 to 14.4, 14.7 (except SES events), 15.1 to 15.5 (account, room, check items), 16.1 to 16.5, 17.1 to 17.3, 19.1, 19.2, 19.4, 20.1 (base resources), 20.2 |

## 5.1 Deliverables

* SAM template with KMS key, Cognito user pool and `demo` group, HTTP API with JWT authorizer, DynamoDB table with GSIs, TTL and PITR, photos bucket with lifecycle and policy, SSM parameters, shared layer, ops SNS topic.
* Shared layer: `config.py`, `db.py`, `errors.py`, `ids.py`, `auth.py`, `textlib_ids.py`, `engine/` (rule set `co-rules.2026-12-17.2`, `assess`, `compare`), `timeline/` (`vent-timeline.2026-12-17.1`), `presets/` file.
* `api-checks`: create, analyze (Bedrock Converse with forced tool, validation, retry chain, residency checks, photo deletion), answers, manual, after-fix, timeline what-if, rooms.
* `api-account`: profile with KMS address encryption, invites, contacts, test-contact flag, push subscriptions, receipts, public config, alert-channel settings.
* Tests: engine vectors E1 to E24, timeline vectors TL1 to TL11, schema tests for `vision.v1`, forbidden-wording test (11.6).
* Scripts: `tools/seed_demo.py` (test users, contacts, group), `tools/smoke_check.sh` (create → upload → analyze → print level, actions, timeline marker, `photoDeletedAt`).
* Fixtures in 4.3, committed photos in `frontend/public/demo/`.

## 5.2 Tasks

| # | Time | Task | Blueprint |
|---|---|---|---|
| 1 | 10:30 to 11:00 PM | Section 2 steps; repository and first commit | 2, 3 |
| 2 | 11:00 PM to 1:00 AM | SAM base stack and first deploy; IAM roles per function | 20.1, 7.3, 16.5 |
| 3 | 1:00 to 2:30 AM | Shared layer basics; `api-account` endpoints; `seed_demo.py` | 7.1, 14.7, 15 |
| 4 | 2:30 to 5:00 AM | Engine: normalisation, critical, scored and floor rules, questions, actions, after-fix carry-forward and `compare`; vectors E1 to E24 | 10, 11.1 to 11.3 |
| 5 | 5:00 to 5:45 AM | Break | — |
| 6 | 5:45 to 7:00 AM | Timeline model and vectors TL1 to TL11 | 11.7 |
| 7 | 7:00 to 9:30 AM | `api-checks` end to end, with residency IAM and the model chain | 6.2, 7.4, 9, 14.4 |
| 8 | 9:30 to 10:30 AM | Take and commit preset and extra photos; run `smoke_check.sh` on all; record levels | 4.3, 12.12.1 |
| 9 | 10:30 to 11:30 AM | Fixes, handoff note, PR, tag `handoff-1` | 4 |

## 5.3 Definition of done

* `pytest backend/tests/engine backend/tests/timeline` passes (E1 to E24, TL1 to TL11).
* `smoke_check.sh PRE_ANGITHI_ROOM` returns `coLevel = CRITICAL`, the four disclaimer ids, a timeline with a 02:00 marker, and a non-null `photoDeletedAt`; the S3 object is gone.
* Analyze p50 under 8 s on the preset photos (NFR-01).
* `modelInvocation.residency = "IN"` on every check; an attempt with a non-`in.` model id fails closed.
* Logs contain no photo keys, addresses or raw model output (17.3).

## 5.4 Cut line (decide at 7:00 AM)

| Cut first | Never cut |
|---|---|
| What-if timeline query (keep the stored timeline); saved rooms CRUD (keep inline `roomProfile`); manual-check `replacesCheckId` link; sweeper (`maint-sweeper`) moves to Phase 4 | Residency IAM and fail-closed behaviour; critical override; carry-forward; photo deletion after analysis; disclaimers |

## 5.5 Handoff to Phase 2 (entry check run by Hari)

| Check | Expected |
|---|---|
| `git checkout handoff-1 && sam build && sam deploy --config-env dev` | No changes to deploy (stack matches tag) |
| `pytest backend/tests` | All pass |
| `tools/smoke_check.sh PRE_ANGITHI_ROOM` as `owner1` | `CRITICAL`, timeline present, photo deleted |
| `GET /v1/contacts` as `owner1` | `family1` and `buddy1` accepted; `testContact = true` |
| `GET /v1/config/public` | `residencyPolicy = INDIA_ONLY`, `rulesVersion = co-rules.2026-12-17.2` |

# 6. Phase 2 — NightWatch, alerts and demo backend (Hari)

| Item | Value |
|---|---|
| Window | Fri 18, 11:30 AM to Sat 19, 1:30 AM (14 h, including lunch and dinner) |
| Goal | The whole safety workflow and demo mode working by API, with email as the first verifiable alert channel |
| Blueprint | 8 (all), 12 (all), 13, 14.5, 14.6, 14.8, 14.9, 15 (watch, cycle, ping, ack, delivery, rescue, demo items), 15.5, 15.6, 16.3, 16.6 to 16.8, 18.1, 18.2, 19.3 (metrics emitted), 20.1 (state machine, rules, scheduler, SES resources) |

## 6.1 Deliverables

* `statemachine/nightwatch.asl.json` (12.5, 12.6), with `FAST_FORWARD` route.
* `wf-steps` (all operations in 12.7, including `applyFastForward` and `reconcileExecution`) and the execution-status EventBridge rule.
* `wf-notifier`: `notify` and `broadcast`, `CURRENT` token handling, `PING`, `SENT` dedupe, Web Push with VAPID (`tools/put_vapid_keys.py`), SES email (`email.v1`), rescue-token issue, demo recipient filter, `DELIVERY` records. SMS code path behind `alerts/sms/enabled = false`.
* `api-watches` (create immediate and scheduled, cancel, help, incident, close; demo presets, sessions, watch, fast-forward, reset), `api-acks` and shared `acks.py`, `api-rescue`.
* SES configuration set, EventBridge destination and `sesEvent` intake in `api-account`.
* `tools/push_test.html`: a static page that registers a browser push subscription for a test user (a test tool, not the app).
* `tools/demo_path.sh`: the scripted demo path.
* Integration tests: W1 to W4, W6 to W8, W10, W11, W14, W20 to W26, W28 (12.11).

## 6.2 Tasks

| # | Time | Task | Blueprint |
|---|---|---|---|
| 1 | 11:30 AM to 12:00 PM | Entry check (5.5) | — |
| 2 | 12:00 to 2:00 PM | State machine definition; `wf-steps`; execution-status rule; deploy and walk a watch through idle and check-in by hand | 12.5 to 12.8, 12.10 |
| 3 | 2:00 to 4:00 PM | `wf-notifier` with push and email, dedupe, token registration guards, rescue tokens, demo filter | 12.7, 12.13.1, 14.6, 16.6, 16.8 |
| 4 | 4:00 to 4:45 PM | Lunch | — |
| 5 | 4:45 to 6:45 PM | `api-watches` and `api-acks` with the full acknowledgement matrix, idempotency and stale protection | 12.4, 12.9, 14.5, 14.6 |
| 6 | 6:45 to 8:15 PM | Demo backend: sessions, simulated clock, demo timing profile, fast-forward, reset | 12.12, 14.9 |
| 7 | 8:15 to 9:15 PM | `api-rescue` and SES event intake | 12.13, 14.8, 16.7 |
| 8 | 9:15 to 10:00 PM | Dinner | — |
| 9 | 10:00 PM to 12:00 AM | `demo_path.sh`; integration tests listed above; push test with `push_test.html` on one Android phone | 12.11 |
| 10 | 12:00 to 1:30 AM | Fixes, handoff note, PR, tag `handoff-2` | 4 |

## 6.3 Definition of done

* `demo_path.sh PRE_ANGITHI_ROOM` as `owner1`: `CRITICAL`; demo watch `ACTIVE`; fast-forward accepted at `IDLE`; within 45 s `buddy1` receives the demo email with a rescue link; `GET /v1/rescue` with that token returns stage `BUDDY`, room details and address.
* Rescue `ACK_OK` with `SPOKE_DIRECTLY` resolves the cycle; rescue `ACK_HELP` moves it to `HELP_REQUESTED` and a later `ACK_OK` gets `409 ACK_NOT_APPLICABLE`.
* A demo watch never sends to a non-test contact (W21) and never sends SMS.
* The listed W scenarios pass; push accepted (`201`) to the test subscription.
* Step Functions history of a full escalation shows no stuck state; cancellation during escalation ends `CANCELLED` with contacts notified.

## 6.4 Cut line (decide at 6:45 PM)

| Cut first | Never cut |
|---|---|
| Scheduled start through EventBridge Scheduler (immediate start only, W15 and W16 dropped); `realertRounds` fixed at 1; SES event intake (delivery evidence); maintenance sweeper | Acknowledgement semantics (`ACK_HELP` never resolves); stale and duplicate protection; demo isolation filter; rescue-token scope and expiry; "do not enter" texts |

## 6.5 Handoff to Phase 3 (entry check run by Shreeram)

| Check | Expected |
|---|---|
| Phase 1 entry check, rerun on `handoff-2` | Unchanged results |
| `tools/demo_path.sh PRE_ANGITHI_ROOM` | Buddy email and rescue card JSON as in 6.3 |
| Integration test suite | Listed scenarios pass |
| `docs/handoff/phase-2.md` | API changes since the blueprint (should be none), VAPID public key location, SES sandbox status |

# 7. Phase 3 — PWA (Shreeram)

| Item | Value |
|---|---|
| Window | Sat 19, 1:30 AM to 3:00 PM (13.5 h, including two breaks) |
| Goal | Every user-facing screen working on real phones against `bk-dev`, including the full demo path |
| Blueprint | 6.4, 7.5, 7.6, 10.6, 10.11 (comparison card), 11 (texts, banner, disclaimers, timeline presentation 11.7.5), 12.12 (demo screen), 12.13.2 (card page), 12.14, 13, 14 (client side), 16.5 (headers), 16.6 (registration and limits) |

## 7.1 Deliverables

* Vite, React and TypeScript app in `frontend/`, typed API client from blueprint section 14 types, Amplify Hosting app connected to the repository (branch `phase/3-pwa` builds to a dev URL), custom headers from 16.5.
* Text library `textlib/hi.json` and `en.json` with every id the backend returns; `tools/render_clips.py` and rendered Polly clips (Kajal, neural, `hi-IN`).
* Screens: sign-in, onboarding (notification permission, push limits text, iOS install guidance), room profile, camera and upload, result (critical banner first, actions, questions, disclaimers), timeline chart, after-fix and comparison card, watch start and status, check-in, bedside mode, people and invites, incident view, rescue card (`/r`), demo screen, settings (alert channels), emergency screen.
* Service worker: precache, push, notification actions, receipts, `pendingAcks` and Background Sync, bedside `postMessage`.

## 7.2 Tasks

| # | Time | Task | Blueprint |
|---|---|---|---|
| 1 | 1:30 to 2:00 AM | Entry check (6.5) | — |
| 2 | 2:00 to 3:30 AM | Scaffold, Amplify Hosting, auth, API client, emergency route and persistent button | 7.5, 16.5 |
| 3 | 3:30 to 4:30 AM | Text library and Polly clip rendering | 6.4, 11 |
| 4 | 4:30 to 6:30 AM | Room profile, camera, upload, result, questions, timeline chart, after-fix and comparison | 10.6, 10.10, 10.11, 11.4, 11.7.5 |
| 5 | 6:30 to 7:15 AM | Break | — |
| 6 | 7:15 to 9:15 AM | Service worker, push subscription, check-in page, bedside mode with tap; spoken code if time | 7.6, 12.14, 16.6 |
| 7 | 9:15 to 10:45 AM | Watch screens, people and invites, incident view, settings | 13, 14.5, 14.7 |
| 8 | 10:45 AM to 12:00 PM | Rescue card page and demo screen with DEMO banner | 12.12, 12.13 |
| 9 | 12:00 to 12:45 PM | Lunch | — |
| 10 | 12:45 to 2:15 PM | Device tests: two Android phones (Chrome) and one iPhone with the app added to the Home Screen; full demo path | 22 |
| 11 | 2:15 to 3:00 PM | Fixes, handoff note, PR, tag `handoff-3` | 4 |

## 7.3 Definition of done

* On an Android phone as `owner1`: demo screen → angithi preset → `CRITICAL` banner with actions and audio → timeline with 02:00 marker → start demo watch → fast-forward → `buddy1`'s phone shows a DEMO push within 45 s → tapping it opens the rescue card with address and "Do not enter the room" → "They answered and are OK" resolves the incident on `owner1`'s screen.
* A real check-in works from the notification action and from the in-app tap.
* No screen shows the words "safe" or "fixed" except the approved disclaimers; the timeline shows no unit and no green.
* Lighthouse PWA installable; every primary button at least 56 px.

## 7.4 Cut line (decide at 9:15 AM)

| Cut first | Never cut |
|---|---|
| Spoken code (tap stays); Background Sync (manual retry stays); what-if timeline controls; Hindi audio (text stays in both languages); comparison chain views beyond one parent | Critical banner before anything else; disclaimers on every result; emergency button on every screen; DEMO banner; rescue card instructions |

## 7.5 Handoff to Phase 4 (entry check run by Mahadev)

| Check | Expected |
|---|---|
| Phase 2 entry check on `handoff-3` | Unchanged |
| Dev Amplify URL on two phones | 7.3 demo path passes |
| `docs/handoff/phase-3.md` | Device and browser matrix with results; any UI items cut |

# 8. Phase 4 — Production, verification and submission (Mahadev)

| Item | Value |
|---|---|
| Window | Sat 19, 3:00 PM to Sun 20, 1:00 AM, then Sun 20, 7:00 AM to 6:00 PM (21 h of work, 6 h sleep) |
| Goal | A production deployment that passes the acceptance scenarios, a rehearsed demo, and a complete submission |
| Blueprint | 12.11 (all), 17 (all), 18.1, 19.3 (alarms and dashboard), 20.3, 21, 22, 23 |

## 8.1 Deliverables

* `bk-prod` stack and Amplify `main` branch, SSM prod values, alarms A1 to A12 and dashboard, `maint-sweeper` if it was cut earlier.
* Test report `docs/test-report.md`: W1 to W28 results, engine and timeline results, device matrix, measured analyze latency and demo-flow duration.
* Privacy and safety checks recorded: photo deletion lag, log scan, forbidden-wording test, rescue token absent from access logs.
* README: what it is, architecture image, AWS services list, deploy steps, test users for judges (demo group), safety disclaimer.
* Demo video (under 3 minutes, YouTube unlisted or public).
* Writeup with the AI tools disclosure, compiled from the four handoff notes and `AI_TOOLS.md`.
* AWS Builder Center blog post.
* Submission form completed.

## 8.2 Tasks

| # | Time | Task |
|---|---|---|
| 1 | Sat 3:00 to 3:30 PM | Entry check (7.5) |
| 2 | 3:30 to 6:00 PM | Prod deploy (stack, Amplify `main`, SSM, VAPID keys, SES identity status), alarms, dashboard, budget |
| 3 | 6:00 to 8:00 PM | Run W1 to W28 on `dev`, fix or record; privacy and safety checks |
| 4 | 8:00 to 8:45 PM | Dinner |
| 5 | 8:45 to 11:00 PM | Polish: latency (NFR-01, NFR-10), error and empty states, copy review against 11.6, accessibility pass; README |
| 6 | 11:00 PM to 1:00 AM | Demo rehearsal three times on prod with `owner1`, `family1` and `buddy1` phones; fix blockers only; freeze `main` for features |
| 7 | Sun 1:00 to 7:00 AM | Sleep |
| 8 | 7:00 to 10:00 AM | Record and edit the video; upload; check it plays signed out |
| 9 | 10:00 AM to 12:30 PM | Writeup, AI tools disclosure, architecture image, repository clean-up (public, licence, no secrets, history check) |
| 10 | 12:30 to 1:15 PM | Lunch |
| 11 | 1:15 to 4:00 PM | Builder Center blog post |
| 12 | 4:00 to 6:00 PM | Final checks (8.4) and submit |
| — | 6:00 to 9:00 PM | Buffer; resubmit only if a link or required item is broken |

## 8.3 What the video must show

Judging counts only what the video shows, and AWS use must be visible.

| Must show | Evidence on screen |
|---|---|
| The problem in one line | Text card |
| A room check on a real phone | Preset photo → critical banner and actions |
| Built on AWS | Bedrock call (the `in.` profile in the console or logs), Step Functions execution graph moving through stages, DynamoDB or CloudWatch for the incident |
| The illustrative timeline | Closed versus 2-inch opening, with the "illustration" label visible |
| After-fix check | Comparison card ending at "Lower observed risk" |
| NightWatch escalation | Fast-forward to 2:00 AM → missed check-in → buddy alert on a second phone |
| Rescue card | "Do not enter the room", buddy confirms, incident resolved |
| Honesty | "Not a CO detector" disclaimer and DEMO banner visible |

## 8.4 Final checks before submitting

| Check | Pass when |
|---|---|
| Repository | Public; first commit after Thu 17 Dec 8:00 AM IST; no force-push in history; no secrets (scanner clean) |
| README | Opens with what it is, AWS services, how to run, test account for judges |
| Video | Under 3:00, plays signed out, shows AWS use |
| Writeup | Covers idea and impact, AWS architecture, design and usability, what works, limitations, AI tools used |
| Prod demo | One last end-to-end run passes |
| Links | Repository, video, blog and live app links open in a private window |

## 8.5 Cut line (decide at Sat 11:00 PM)

| Cut first | Never cut |
|---|---|
| Scenarios beyond W1 to W7, W11, W20 to W24; dashboard polish; blog length (a short post is fine); Hindi narration in the video | Prod deploy; the demo path on prod; the video; the writeup with AI tools disclosure; the public repository |

# 9. Requirement traceability

| Blueprint area | Phase | Owner |
|---|---|---|
| 5 to 6 Architecture and AWS services | 1 (base), 2 (workflow, SES), 4 (prod) | Bharath, Hari, Mahadev |
| 7 Component specifications | 1 (`api-checks`, `api-account`), 2 (`wf-*`, `api-watches`, `api-acks`, `api-rescue`), 3 (frontend, service worker) | Bharath, Hari, Shreeram |
| 8 Sequence diagrams | 1 (8.1), 2 (8.2 to 8.7) | Bharath, Hari |
| 9 Vision contract | 1 | Bharath |
| 10 Engine, room profile, after-fix | 1 (logic), 3 (screens) | Bharath, Shreeram |
| 11 Risk rules, texts, timeline | 1 (model, ids), 3 (texts, presentation) | Bharath, Shreeram |
| 12 NightWatch, demo, rescue, check-in | 2 (backend), 3 (screens), 4 (acceptance) | Hari, Shreeram, Mahadev |
| 13 Shower mode | 2 | Hari |
| 14 APIs | 1 (14.1 to 14.4, 14.7), 2 (14.5, 14.6, 14.8, 14.9) | Bharath, Hari |
| 15 Data model | 1 (account, rooms, checks), 2 (watch partition, rescue, demo) | Bharath, Hari |
| 16 Security | 1 (16.1 to 16.5), 2 (16.6 to 16.8), 4 (review) | Bharath, Hari, Mahadev |
| 17 Privacy | 1, 2 (implementation), 4 (verification) | Bharath, Hari, Mahadev |
| 18 Failure handling | 1, 2 (implementation), 4 (tests) | Bharath, Hari, Mahadev |
| 19 Observability and config | 1 (config, logs), 2 (metrics), 4 (alarms, dashboard) | Bharath, Hari, Mahadev |
| 20 IaC | 1 (base), 2 (workflow resources), 4 (prod) | Bharath, Hari, Mahadev |
| 21 to 23 Cost, constraints, assumptions | 4 (check against reality, update README) | Mahadev |

# 10. Risks to the schedule

| Risk | Early sign | Response |
|---|---|---|
| Bedrock model access not granted in time | Step 1 of section 2 still pending at Fri 2:00 AM | Bharath builds the pipeline against the manual checklist path and finishes the vision call when access arrives; escalate through AWS support chat |
| SES stays in the sandbox | No approval by Sat | Demo uses verified team addresses only (works in the sandbox); state it in the README |
| A phase overruns | Cut-line time reached with must-haves open | Apply the cut line at the stated time; the next phase starts on time with the cuts listed in the handoff note |
| iOS push unreliable | Phase 3 device test | Use Android phones for the video; document the iOS limitation (blueprint 16.6) |
| Preset photo gives an unexpected level | Phase 1 task 8 | Retake the photo with clearer evidence; do not change rules to fit a photo |
| Exhaustion in overnight phases | Mistakes, slow progress | Breaks are in the plan; the on-call rule allows a short call with the previous owner instead of guessing |
| Prod differs from dev | Phase 4 task 2 | Same template and config script for both; rehearse on prod, not dev |
