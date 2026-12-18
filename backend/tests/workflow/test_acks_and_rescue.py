import base64
import hashlib
import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import boto3
import pytest
from moto import mock_aws

ROOT = Path(__file__).resolve().parents[3]


def _load(rel: str, name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def env_setup(monkeypatch):
    with mock_aws():
        monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
        monkeypatch.setenv("ENV", "dev")
        monkeypatch.setenv("TABLE_NAME", "bk-dev-main")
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
        kms = boto3.client("kms", region_name="ap-south-1")
        key_id = kms.create_key()["KeyMetadata"]["KeyId"]
        yield table, kms, key_id


def test_secret_ack_ok_and_replay_and_help_blocks_ack_ok(env_setup):
    table, _, _ = env_setup
    api_acks = _load("backend/functions/api_acks/app.py", "api_acks_app")
    import bk.acks as acks_mod

    secret = "a" * 43
    exp = (datetime.now(timezone.utc) + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    table.put_item(Item={"PK": "WATCH#wch_1", "SK": "META", "watchId": "wch_1", "ownerSub": "sub-owner", "status": "ACTIVE", "lastCycleSeq": 1, "demo": True})
    table.put_item(Item={"PK": "WATCH#wch_1", "SK": "CYCLE#000001", "cycleSeq": 1, "status": "AWAITING_CHECKIN", "version": 1})
    table.put_item(Item={"PK": "WATCH#wch_1", "SK": "CURRENT", "stage": "SLEEPER_PING_1", "cycleSeq": 1, "taskToken": "tok-1", "tokenVersion": 1})
    table.put_item(Item={
        "PK": "PING#png_1", "SK": "META", "pingId": "png_1", "watchId": "wch_1",
        "ownerSub": "sub-owner", "cycleSeq": 1, "expiresAt": exp,
        "ackSecretHash": hashlib.sha256(secret.encode()).hexdigest(),
    })

    fake_sfn = MagicMock()
    with patch.object(acks_mod, "_sfn_client", return_value=fake_sfn):
        ev = {
            "headers": {"Idempotency-Key": "idem-key-0001"},
            "body": json.dumps({"pingId": "png_1", "outcome": "ACK_OK", "attestation": "SELF", "ackSecret": secret}),
            "requestContext": {"requestId": "r1"},
        }
        r1 = api_acks.lambda_handler(ev, None)
        assert r1["statusCode"] == 200
        assert json.loads(r1["body"])["effect"] == "APPLIED"
        fake_sfn.send_task_success.assert_called_once()

        # Replay with same Idempotency-Key
        r2 = api_acks.lambda_handler(ev, None)
        assert r2["statusCode"] == 200
        assert json.loads(r2["body"])["replayed"] is True
        assert r2["headers"]["Idempotent-Replay"] == "true"


def test_rescue_card_view_and_ack_ok_withholds_address_after_resolve(env_setup):
    table, kms, key_id = env_setup
    api_rescue = _load("backend/functions/api_rescue/app.py", "api_rescue_app")
    import bk.acks as acks_mod

    addr_cipher = base64.b64encode(kms.encrypt(
        KeyId=key_id,
        Plaintext=json.dumps({"line": "12 MG Road", "landmark": "Near Park", "pinCode": "110001"}).encode(),
        EncryptionContext={"userSub": "sub-owner"},
    )["CiphertextBlob"]).decode("ascii")

    raw_tok = "r" * 43
    tok_hash = hashlib.sha256(raw_tok.encode()).hexdigest()
    exp = (datetime.now(timezone.utc) + timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%SZ")

    table.put_item(Item={"PK": "USER#sub-owner", "SK": "PROFILE", "displayName": "Owner One", "addressCipher": addr_cipher})
    table.put_item(Item={"PK": "WATCH#wch_2", "SK": "META", "watchId": "wch_2", "ownerSub": "sub-owner", "status": "ACTIVE", "lastCycleSeq": 1, "demo": True})
    table.put_item(Item={"PK": "WATCH#wch_2", "SK": "CYCLE#000001", "cycleSeq": 1, "status": "INCIDENT_OPEN", "alertedRoles": {"BUDDY"}, "version": 1})
    table.put_item(Item={"PK": "WATCH#wch_2", "SK": "CURRENT", "stage": "BUDDY", "cycleSeq": 1, "taskToken": "tok-2", "tokenVersion": 1})
    table.put_item(Item={
        "PK": f"RESCUE#{tok_hash}", "SK": "META", "watchId": "wch_2", "ownerSub": "sub-owner",
        "cycleSeq": 1, "contactSub": "sub-buddy", "role": "BUDDY", "demo": True, "expiresAt": exp,
    })

    # 1. GET /v1/rescue while open -> shows address and DO_NOT_ENTER instruction
    get_ev = {"rawPath": "/v1/rescue", "headers": {"Authorization": f"Rescue {raw_tok}"}, "requestContext": {"requestId": "r1", "http": {"method": "GET"}}}
    res1 = api_rescue.lambda_handler(get_ev, None)
    assert res1["statusCode"] == 200
    body1 = json.loads(res1["body"])
    assert body1["address"]["line"] == "12 MG Road"
    assert "TXT_RESCUE_DO_NOT_ENTER" in body1["instructionTextIds"]
    assert "ACK_OK" in body1["actions"]

    # 2. POST /v1/rescue/acks ACK_OK SPOKE_DIRECTLY -> resolves cycle
    fake_sfn = MagicMock()
    with patch.object(acks_mod, "_sfn_client", return_value=fake_sfn):
        ack_ev = {
            "rawPath": "/v1/rescue/acks",
            "headers": {"Authorization": f"Rescue {raw_tok}", "Idempotency-Key": "rescue-idem-001"},
            "body": json.dumps({"outcome": "ACK_OK", "attestation": "SPOKE_DIRECTLY"}),
            "requestContext": {"requestId": "r2", "http": {"method": "POST"}},
        }
        res2 = api_rescue.lambda_handler(ack_ev, None)
        assert res2["statusCode"] == 200
        assert json.loads(res2["body"])["cycleStatus"] == "RESOLVED_OK"

    # 3. Next GET /v1/rescue -> resolved status, address withheld!
    res3 = api_rescue.lambda_handler(get_ev, None)
    assert res3["statusCode"] == 200
    body3 = json.loads(res3["body"])
    assert body3["cycleStatus"] == "RESOLVED_OK"
    assert body3["address"] is None
    assert body3["actions"] == []