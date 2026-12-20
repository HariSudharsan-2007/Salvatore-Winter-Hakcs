# Band Kamra

Band Kamra is a phone-based household hazard-prevention assistant for Indian homes that use coal angithis, wood fires, kerosene or gas heaters and gas geysers: a room photo is read by a multimodal model on Amazon Bedrock (India-only inference profiles), a deterministic rule engine classifies the observed hazard, and an overnight NightWatch workflow escalates to family and neighbours if a check-in is missed. It is not a carbon monoxide detector and does not replace a certified CO alarm. The architecture is in `docs/architecture/` and the build plan in `docs/plan/`.

## Team

Band Kamra was built by all four of us.

| Member         | Area                                    |
| -------------- | --------------------------------------- |
| M R Bharath    | Foundation and room check               |
| Hari Sudharsan | NightWatch, alerts and demo backend     |
| Shreeram       | PWA                                     |
| Mahadev        | Production, verification and submission |
