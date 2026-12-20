# Band Kamra · बंद कमरा

**Check a closed winter room for carbon monoxide hazards before you sleep.**

Many Indian homes keep warm with coal angithis, wood fires, kerosene or gas heaters, and heat water with gas geysers. In a closed room these can produce carbon monoxide, which has no colour or smell. Band Kamra looks at a photo of the room, asks what the photo cannot show, and says what to do, in English or Hindi.

> **Safety notice:** Band Kamra is not a carbon monoxide detector and does not replace a certified CO alarm. A lower-risk result does not mean a room is safe. In an emergency in India, call **112**.

**Live app:** https://salvatore-winter-hakcs.amplify.app (sign-in required; open the home page first and navigate from there)

## What it does

1. **Room check:** upload a room photo and name the heat source.
2. **Follow-up question:** for example, "Will the coal angithi be used tonight?"
3. **Result:** a hazard level, the actions to take and an illustration of how a closed room builds up compared with a 2-inch opening.
4. **Demo NightWatch:** a simulated night in which missed check-ins escalate from the sleeper to family and then a buddy.

## How it works

**The model sees, the code decides.** The vision model returns only structured observations, validated against a JSON schema. A versioned rule engine classifies the hazard.

```mermaid
flowchart LR
    A[React PWA<br/>AWS Amplify] --> B[HTTP API<br/>Amazon API Gateway]
    B --> C[AWS Lambda<br/>Python]
    C --> D[(DynamoDB)]
    C --> E[(S3<br/>temporary photos)]
    C --> F[Vision provider<br/>Gemini or Bedrock]
    F --> G[Rule engine]
    G --> H[Level and actions]
    C --> I[Step Functions<br/>NightWatch]
    I --> J[Notifier<br/>SES email, web push]
```

| Layer | Technology |
|---|---|
| Frontend | React, TypeScript, Vite, installable PWA |
| Hosting and sign-in | AWS Amplify, Amazon Cognito |
| API and compute | Amazon API Gateway, AWS Lambda (Python 3.12) |
| Data | Amazon DynamoDB, Amazon S3, AWS KMS, SSM Parameter Store |
| Workflow and alerts | AWS Step Functions, Amazon SES, web push |
| Vision | Google Gemini API (default), Amazon Bedrock (option) |
| Infrastructure | AWS SAM (`template.yaml`) |

### Vision providers

The provider is set by the SSM parameter `/bk/{env}/vision/provider` (`gemini` or `bedrock`). Gemini models are tried in the order listed in `/bk/{env}/vision/geminiModels`. If all of them fail, the three demo preset photos fall back to cached observations written by hand from those photos. Any other photo gets no result and the check is reported as failed.

## Privacy

- Photos are deleted after analysis.
- The web app re-encodes uploaded photos, which removes EXIF metadata.
- **With the default Gemini provider, photos are sent to Google's Gemini API and may be processed outside India.** Only the Bedrock option uses India-only inference profiles.

## Current status

| Feature | Status |
|---|---|
| Sign-in, room check, follow-up question, Hindi results | Working in the app |
| Demo NightWatch with fast-forward | Working in the app (needs a user in the `demo` group with a test contact) |
| Neighbour rescue card | Page and API built; not yet verified from a real alert email |
| Room profiles, contacts, settings, scheduled NightWatch, bedside and check-in screens | Screens only, not yet connected to the API |
| Web push | Backend built; the app does not subscribe yet |
| Hindi voice clips (Amazon Polly) | Renderer written; no clips published |
| Amazon Bedrock | Built and tested with a fake client; live access pending |

Known limitations:

- Opening an app route directly (for example `/demo`) returns 404 until the hosting rewrite rule is added.
- `GET /v1/config/public` and the documents in `docs/` still describe the original India-only design.
- The rule and timeline assumptions are provisional and have not been reviewed by a safety expert.

## Getting started

Requirements: Python 3.12+, Node.js 22, AWS CLI and AWS SAM CLI.

### Frontend

```bash
cd frontend
cp .env.example .env.local   # fill in the values from the stack outputs
npm ci
npm run dev                  # http://localhost:5173
```

### Tests

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install pytest moto joserfc==1.0.4 aws-lambda-powertools jsonschema python-ulid boto3 pyyaml pywebpush==2.0.1
python -m pytest backend/tests

cd frontend && npm test
```

### Deploy

```bash
sam build
sam deploy --config-env dev --parameter-overrides \
  "Env=dev AllowedOrigins=<app origins, comma separated> OpsEmail=<email> EmailFromAddress=<verified SES sender> AppBaseUrl=<app URL>"
```

For the Gemini provider, store the API key as a `SecureString` at `/bk/dev/vision/geminiApiKey`, encrypted with `alias/bk-dev`. Never commit keys.

## Repository layout

| Path | Contents |
|---|---|
| `backend/functions/` | Lambda handlers |
| `backend/layers/shared/` | Vision providers, rule engine, timeline, shared code |
| `backend/tests/` | Backend tests |
| `frontend/` | Web app and English and Hindi text libraries |
| `tools/` | Seed, smoke-check and demo scripts |
| `docs/` | Architecture blueprint, build plan and handoff notes |

## Team

Built by all four of us.

| Member | Area |
|---|---|
| M R Bharath | Foundation and room check |
| Hari Sudharsan | NightWatch, alerts and demo backend |
| Shreeram | PWA |
| Mahadev | Production, verification and submission |

## AI tools and licence

AI assistance is disclosed in [AI_TOOLS.md](AI_TOOLS.md). Released under the [MIT License](LICENSE).
