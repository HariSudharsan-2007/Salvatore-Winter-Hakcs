import importlib.util
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import boto3
import pytest
from moto import mock_aws

ROOT = Path(__file__).resolve().parents[3]


def _load_watches():
    spec = importlib.util.spec_from_file_location(
        "api_watches_app", ROOT / "backend/functions/api_watches/app.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _jwt_event(method: str, path: str, sub: str, groups=None, body=None, params=None, idem="idem-key-0001"):
    claims = {"sub": sub}
    if groups:
        claims["cognito:groups"] = groups
    return {
        "rawPath": path,
        "pathParameters": params or {},
        "headers": {"Idempotency-Key": idem} if idem else {},
        "body": json.dumps(body) if body is not None else "{}",
        "requestContext": {
            "requestId": "req-1",
            "http": {"method": method},
            "authorizer": {"jwt": {"claims": claims}},
        },
    }


@pytest.fixture
def env_setup(monkeypatch):
    with mock_aws():
        monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
        monkeypatch.setenv("ENV", "dev")
        monkeypatch.setenv("TABLE_NAME", "bk-dev-main")
        monkeypatch.setenv("STATE_MACHINE_ARN", "arn:aws:states:ap-south-1:123:stateMachine:NightWatch")
        monkeypatch.setenv("PHOTO_BUCKET", "bk-dev-photos")
        s3 = boto3.client("s3", region_name="ap-south-1")
        s3.create_bucket(Bucket="bk-dev-photos", CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
        ddb = boto3.resource("dynamodb", region_name="ap-south-1")
        table = ddb.create_table(
            TableName="bk-dev-main",
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        yield table


def test_demo_full_api_flow_and_fast_forward(env_setup):
    table = env_setup
    mod = _load_watches()

    # Non-demo user rejected
    r_forbid = mod.lambda_handler(_jwt_event("GET", "/v1/demo/presets", "sub-out", groups=[]), None)
    assert r_forbid["statusCode"] == 403

    # Demo user lists presets
    r_pre = mod.lambda_handler(_jwt_event("GET", "/v1/demo/presets", "sub-own", groups=["demo"]), None)
    assert r_pre["statusCode"] == 200
    items = json.loads(r_pre["body"])["items"]
    assert any(i["presetId"] == "PRE_ANGITHI_ROOM" and i["photoPath"] == "/demo/PRE_ANGITHI_ROOM.jpg" for i in items)

    # Create demo session
    r_sess = mod.lambda_handler(
        _jwt_event("POST", "/v1/demo/sessions", "sub-own", groups=["demo"], body={"presetId": "PRE_ANGITHI_ROOM"}),
        None,
    )
    assert r_sess["statusCode"] == 201
    sess = json.loads(r_sess["body"])

    # Mark check COMPLETE and add test buddy
    table.update_item(
        Key={"PK": "USER#sub-own", "SK": f"CHECK#{sess['checkId']}"},
        UpdateExpression="SET #st = :c",
        ExpressionAttributeNames={"#st": "status"},
        ExpressionAttributeValues={":c": "COMPLETE"},
    )
    table.put_item(Item={"PK": "USER#sub-own", "SK": "CONTACT#sub-bud", "role": "BUDDY", "testContact": True})

    fake_sfn = MagicMock()
    with patch.object(mod, "_sfn", return_value=fake_sfn):
        r_watch = mod.lambda_handler(
            _jwt_event(
                "POST", f"/v1/demo/sessions/{sess['sessionId']}/watch", "sub-own",
                groups=["demo"], params={"sessionId": sess["sessionId"]},
            ),
            None,
        )
        assert r_watch["statusCode"] == 201
        watch = json.loads(r_watch["body"])
        assert watch["demo"] is True
        fake_sfn.start_execution.assert_called_once()

        # Simulate registerIdleWait having stored IDLE token
        table.put_item(Item={
            "PK": f"WATCH#{watch['watchId']}",
            "SK": "CURRENT",
            "stage": "IDLE",
            "cycleSeq": 0,
            "taskToken": "idle-tok-1",
            "tokenVersion": 1,
        })

        r_ff = mod.lambda_handler(
            _jwt_event(
                "POST", f"/v1/demo/sessions/{sess['sessionId']}/fast-forward", "sub-own",
                groups=["demo"], params={"sessionId": sess["sessionId"]}, body={"target": "02:00"},
            ),
            None,
        )
        assert r_ff["statusCode"] == 202
        fake_sfn.send_task_success.assert_called_once()

        # Reset demo cleans up
        r_reset = mod.lambda_handler(
            _jwt_event("POST", "/v1/demo/reset", "sub-own", groups=["demo"]),
            None,
        )
        assert r_reset["statusCode"] == 200
        assert json.loads(r_reset["body"])["deletedItems"] >= 3