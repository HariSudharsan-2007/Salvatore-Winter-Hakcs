# Band Kamra

Band Kamra is a phone-based household hazard-prevention assistant for Indian homes that use coal angithis, wood fires, kerosene or gas heaters and gas geysers: a room photo is read by a multimodal model (Google Gemini by default, Amazon Bedrock as an option), a deterministic rule engine classifies the observed hazard, and an overnight NightWatch workflow escalates to family and neighbours if a check-in is missed. It is not a carbon monoxide detector and does not replace a certified CO alarm. The architecture is in `docs/architecture/` and the build plan in `docs/plan/`.

**Where photos are processed:** with the default Gemini provider, room photos are sent to Google's Gemini API and may be processed outside India. Only the Bedrock option uses India-only inference profiles. The architecture and plan documents describe the original India-only design.

## Team

Band Kamra was built by all four of us.

| Member         | Area                                    |
| -------------- | --------------------------------------- |
| M R Bharath    | Foundation and room check               |
| Hari Sudharsan | NightWatch, alerts and demo backend     |
| Shreeram       | PWA                                     |
| Mahadev        | Production, verification and submission |
