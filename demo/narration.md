# Band Kamra demo narration

Voice: recorded audio supplied by the team, sped up 5%.


## About the project

- **0:00** Every winter in India, families close doors and windows against the cold, and light a coal angithi, a heater or a gas geyser.
- **0:09** In a closed room these can fill the air with carbon monoxide.
- **0:13** It has no colour and no smell, and people can die in their sleep.
- **0:18** Band Kamra, which means closed room, checks the risk before bedtime.
- **0:23** You take a photo of the room.
- **0:24** The app asks what a photo cannot show, such as whether this will be used tonight.
- **0:29** Then it gives the result and the actions, in English or in Hindi.

## Tech stack and architecture

- **0:36** Here is how it is built.
- **0:37** A React web app is hosted on AWS Amplify.
- **0:41** It calls Amazon API Gateway, which runs Python on AWS Lambda, with data in Amazon DynamoDB and photos held briefly in Amazon S3.
- **0:54** Step Functions runs NightWatch, the overnight check-in.
- **0:58** Amazon Polly and web push are built for voice and alerts.
- **1:03** Vision comes from Google Gemini, with cached results for the demo photos as a fallback.
- **1:09** Our key rule is: the model sees, the code decides.
- **1:13** The model only reports what is visible.
- **1:16** A fixed rule engine scores the hazard.

## How AWS is used

- **1:19** This is the deployed app, using our angithi preset.
- **1:23** The photo goes to S3, Lambda sends it to the model, and the photo is deleted afterwards.
- **1:29** The first result is high risk.
- **1:31** The app asks: will the angithi be used tonight?
- **1:35** We answer yes, and it reaches critical.
- **1:37** It shows what to do, and an illustration of how a closed room builds up.
- **1:43** Next, demo NightWatch.
- **1:45** We fast forward to two in the morning.
- **1:48** Step Functions pings the sleeper, gets no answer, and escalates to a buddy.
- **1:53** Behind this are Lambda functions, an HTTP API, a DynamoDB table and the Amplify site.
- **2:00** Voice clips and phone push are not yet switched on in the app.
- **2:05** To be clear, Gemini is an outside API, not an AWS service, so photos may leave India.
- **2:12** If it is unavailable, the three demo photos use cached results.
- **2:17** Amazon Bedrock support is built and tested with a fake client, but the live call is pending AWS review.

## Learning and growth

- **2:25** We learned that a safety app must say what it does not know.
- **2:29** A photo cannot measure carbon monoxide, and a lower risk result does not mean the room is safe.
- **2:35** A certified CO alarm is still the way to detect it.
- **2:39** Next, we want real Bedrock calls in India, voice clips and phone alerts.
- **2:44** Band Kamra.
- **2:45** Check the room before you sleep.
