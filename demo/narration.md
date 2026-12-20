# Band Kamra demo narration

Voice: Amazon Polly Kajal, neural, en-IN.

## 0:00 to 0:30  About the project

- **0:00** Every winter in India, families close doors and windows against the cold, and light a coal angithi, a heater or a gas geyser.
- **0:07** In a closed room these can fill the air with carbon monoxide.
- **0:10** It has no colour and no smell, and people can die in their sleep.
- **0:14** Band Kamra, which means closed room, checks the risk before bedtime.
- **0:19** You take a photo of the room.
- **0:21** The app asks what a photo cannot show, such as whether this will be used tonight.
- **0:26** Then it gives the result and the actions, in English or in Hindi.

## 0:30 to 1:06  Tech stack and architecture

- **0:30** Here is how it is built.
- **0:32** A React web app is hosted on AWS Amplify.
- **0:36** It calls Amazon API Gateway, which runs Python on AWS Lambda, with data in Amazon DynamoDB and photos held briefly in Amazon S3.
- **0:45** Step Functions runs NightWatch, the overnight check-in.
- **0:48** Amazon Polly and web push are built for voice and alerts.
- **0:52** Vision comes from Google Gemini, with cached results for the demo photos as a fallback.
- **0:57** Our key rule is: the model sees, the code decides.
- **1:01** The model only reports what is visible.
- **1:04** A fixed rule engine scores the hazard.

## 1:07 to 2:08  How AWS is used

- **1:07** This is the deployed app, using our angithi preset.
- **1:10** The photo goes to S3, Lambda sends it to the model, and the photo is deleted afterwards.
- **1:16** The first result is high risk.
- **1:19** The app asks: will the angithi be used tonight?
- **1:22** We answer yes, and it reaches critical.
- **1:25** It shows what to do, and an illustration of how a closed room builds up.
- **1:29** Next, demo NightWatch.
- **1:32** We fast forward to two in the morning.
- **1:34** Step Functions pings the sleeper, gets no answer, and escalates to a buddy.
- **1:39** Behind this are Lambda functions, an HTTP API, a DynamoDB table and the Amplify site.
- **1:45** Polly generated this narration.
- **1:48** Voice clips and phone push are not yet switched on in the app.
- **1:52** To be clear, Gemini is an outside API, not an AWS service, so photos may leave India.
- **1:58** If it is unavailable, the three demo photos use cached results.
- **2:02** Amazon Bedrock support is built and tested with a fake client, but the live call is pending AWS review.

## 2:09 to 2:29  Learning and growth

- **2:09** We learned that a safety app must say what it does not know.
- **2:12** A photo cannot measure carbon monoxide, and a lower risk result does not mean the room is safe.
- **2:17** A certified CO alarm is still the way to detect it.
- **2:21** Next, we want real Bedrock calls in India, voice clips and phone alerts.
- **2:26** Band Kamra.
- **2:27** Check the room before you sleep.
