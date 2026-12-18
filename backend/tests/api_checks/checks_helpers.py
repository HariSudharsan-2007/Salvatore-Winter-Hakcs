"""Helpers for the api-checks tests: a fake Bedrock client, observation builders and an HTTP-event client."""
import json

import boto3
from botocore.exceptions import ClientError


BUCKET = "bk-dev-photos"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 2000


class FakeBedrock:
    """Stands in for bedrock-runtime. `script` is a list of responses or exceptions, used in order."""

    def __init__(self, script):
        self.script, self.calls = list(script), []

    def converse(self, **kwargs):
        self.calls.append(kwargs)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def tool_response(observation, request_id="req-1"):
    return {"output": {"message": {"role": "assistant", "content": [
        {"toolUse": {"toolUseId": "t1", "name": "report_observations", "input": observation}}]}},
        "usage": {"inputTokens": 100, "outputTokens": 50}, "ResponseMetadata": {"RequestId": request_id}}


def client_error(code, message="x"):
    return ClientError({"Error": {"Code": code, "Message": message}, "ResponseMetadata": {"RequestId": "err-1"}}, "Converse")


def observation(sources=(), usable=True, issues=(), window=("NOT_OBSERVED", 0.0), size=("UNKNOWN", 0.0), electrics=()):
    return {
        "schemaVersion": "vision.v1",
        "imageQuality": {"usable": usable, "issues": list(issues)},
        "roomType": {"value": "UNKNOWN", "confidence": 0.0},
        "roomSize": {"value": size[0], "confidence": size[1]},
        "combustionSources": list(sources), "electricHeatSources": list(electrics),
        "ventilation": {"window": {"observation": window[0], "confidence": window[1]},
                        "door": {"observation": "NOT_OBSERVED", "confidence": 0.0},
                        "ventilator": {"observation": "NOT_OBSERVED", "confidence": 0.0},
                        "exhaustFan": {"observation": "NOT_OBSERVED", "confidence": 0.0}},
        "sealingIndicators": [], "fireExposure": [], "textPresent": False,
    }


def angithi(conf=0.9, location="INSIDE_ROOM", active="ACTIVE_VISIBLE", sid="S1"):
    return {"sourceId": sid, "sourceType": "CHARCOAL_ANGITHI", "presenceConfidence": conf, "location": location,
            "activeState": active, "evidence": ["GLOWING_EMBERS"]}




class Client:
    def __init__(self, app, sub, email="a@example.test"):
        self.app, self.sub = app, sub
        self.claims = {"sub": sub, "email": email, "email_verified": "true"}

    def call(self, route, body=None, path=None, headers=None, query=None):
        event = {"routeKey": route, "pathParameters": path or {}, "headers": headers or {},
                 "queryStringParameters": query, "body": json.dumps(body) if body is not None else None,
                 "requestContext": {"requestId": "req-1", "authorizer": {"jwt": {"claims": self.claims}}}}
        out = self.app.handler(event, None)
        out["json"] = json.loads(out["body"]) if out.get("body") else None
        return out

    def post(self, route, body, key, path=None):
        return self.call(route, body, path=path, headers={"idempotency-key": key})


def photo_exists(sub, check_id):
    try:
        boto3.client("s3").head_object(Bucket=BUCKET, Key=f"u/{sub}/{check_id}.jpg")
        return True
    except ClientError:
        return False


def upload(sub, check_id, data=JPEG, content_type="image/jpeg"):
    boto3.client("s3").put_object(Bucket=BUCKET, Key=f"u/{sub}/{check_id}.jpg", Body=data, ContentType=content_type)
