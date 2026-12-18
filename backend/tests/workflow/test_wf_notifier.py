import base64
import importlib.util
from pathlib import Path
from unittest.mock import MagicMock, patch

import boto3
import pytest
from moto import mock_aws

ROOT = Path(__file__).resolve().parents[3]


def _load_notifier():
    spec = importlib.util.spec_from_file_location(
        "wf_notifier_app", ROOT / "backend/functions/wf_notifier/app.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def env_setup(monkeypatch):
    with mock_aws():
        monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
        monkeypatch.setenv("ENV", "dev")
        monkeypatch.setenv("TABLE_NAME", "bk-dev-main")
        monkeypatch.setenv("CONFIG_PATH", "/bk/dev/")
        monkeypatch.setenv("SES_FROM_ADDRESS", "hari77cr7@gmail.com")
        monkeypatch.setenv("APP_BASE_URL", "https://demo.bandkamra.local")
        monkeypatch.delenv("USER_POOL_ID", raising=False)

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


def test_demo_isolation_skips_real_contact_and_emails_test_buddy(env_setup):
    table, kms, key_id = env_setup
    mod = _load_notifier()

    cipher = kms.encrypt(
        KeyId=key_id,
        Plaintext=b"buddy@example.com",
        EncryptionContext={"userSub": "sub-buddy-test"},
    )["CiphertextBlob"]
    cipher_b64 = base64.b64encode(cipher).decode("ascii")

    table.put_item(Item={"PK": "USER#sub-owner", "SK": "PROFILE", "displayName": "Owner One"})
    table.put_item(Item={
        "PK": "USER#sub-buddy-test",
        "SK": "PROFILE",
        "displayName": "Buddy Test",
        "alertChannels": {"email": True, "sms": False},
        "alertEmailCipher": cipher_b64,
    })
    table.put_item(Item={
        "PK": "USER#sub-owner",
        "SK": "CONTACT#sub-buddy-test",
        "role": "BUDDY",
        "testContact": True,
    })
    table.put_item(Item={
        "PK": "USER#sub-owner",
        "SK": "CONTACT#sub-buddy-real",
        "role": "BUDDY",
        "testContact": False,
    })
    table.put_item(Item={
        "PK": "WATCH#wch_demo",
        "SK": "META",
        "watchId": "wch_demo",
        "ownerSub": "sub-owner",
        "mode": "NIGHT",
        "status": "ACTIVE",
        "demo": True,
        "lastCycleSeq": 1,
    })
    table.put_item(Item={
        "PK": "WATCH#wch_demo",
        "SK": "CYCLE#000001",
        "cycleSeq": 1,
        "status": "INCIDENT_OPEN",
        "version": 1,
    })

    fake_ses = MagicMock()
    fake_ses.send_email.return_value = {"MessageId": "msg-123"}
    with patch.object(mod, "_ses_client", return_value=fake_ses):
        res = mod.lambda_handler({
            "operation": "notify",
            "stage": "BUDDY",
            "watchId": "wch_demo",
            "taskToken": "tok-1",
            "timeoutSec": 20,
        }, None)

    assert res["notified"] == 1
    fake_ses.send_email.assert_called_once()
    sent_args = fake_ses.send_email.call_args.kwargs
    assert sent_args["Destination"]["ToAddresses"] == ["buddy@example.com"]
    assert "DEMO, not a real alert:" in sent_args["Content"]["Simple"]["Subject"]["Data"]
    body = sent_args["Content"]["Simple"]["Body"]["Text"]["Data"]
    assert "/r#t=" in body
    assert "Do not enter the room" in body

    # Verify non-test contact recorded as SKIPPED_DEMO
    items = table.scan()["Items"]
    skipped = [i for i in items if i["SK"].startswith("DELIVERY#") and i["result"] == "SKIPPED_DEMO"]
    assert len(skipped) == 1
    assert skipped[0]["recipientSub"] == "sub-buddy-real"

    # Verify rescue token stored
    rescues = [i for i in items if i["PK"].startswith("RESCUE#")]
    assert len(rescues) == 1
    assert rescues[0]["contactSub"] == "sub-buddy-test"