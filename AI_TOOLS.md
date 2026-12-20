# AI tools used

## Used to build the project and its submission

| Tool | Purpose | Phase |
|---|---|---|
| Claude Code (Anthropic) | Drafted code, tests and handoff notes, reviewed and approved by M R Bharath | Foundation |
| Claude Code (Anthropic) | Wrote the Gemini provider and preset cache, connected the frontend sign-in, room check and demo NightWatch screens, ran tests and deployments, wrote the new Hindi question texts (checked by a teammate who knows Hindi), and produced the README and demo video | Integration and submission |
| ChatGPT | Generated the three demo preset photos in `frontend/public/demo/` | Demo assets |
| Amazon Polly (Kajal, neural) | Narration voice of the demo video | Submission |

## AI services inside the product

| Service | Role | Status |
|---|---|---|
| Google Gemini API | Reports what is visible in a room photo | Live (default provider) |
| Amazon Bedrock | Alternative vision provider | Built and tested with a fake client; live access pending |

The vision model only reports observations. A fixed rule engine decides the hazard level.
