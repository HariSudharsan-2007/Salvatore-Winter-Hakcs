import importlib.util
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import boto3
import pytest
from moto import mock_aws

ROOT = Path(__file__).resolve().parents[3]


def _load_wf_steps():
    spec = importlib.util.spec_from_file_location(
        "wf_steps_app", ROOT / "backend/functions/wf_steps/app.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def env_and_table(monkeypatch):
    with mock_aws():
        monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
        monkeypatch.setenv("ENV", "dev")
        monkeypatch.setenv("TABLE_NAME", "bk-dev-main")
        monkeypatch.setenv("CONFIG_PATH", "/bk/dev/")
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


def test_asl_is_valid_json_with_required_states():
    asl = json.loads((ROOT / "statemachine/nightwatch.asl.json").read_text(encoding="utf-8"))
    assert asl["StartAt"] == "InitWatch"
    for state in (
        "InitWatch", "ComputeNextCheck", "IdleUntilNextCheck", "ApplyFastForward",
        "StartCycle", "PingSleeper1", "OpenIncident", "PingSleeper2",
        "AlertFamily", "AlertBuddy", "PrepareRealert", "RealertAll",
        "HelpRequested", "AwaitClosure", "CompleteWatch", "HandleSystemFailure",
    ):
        assert state in asl["States"]


def test_demo_watch_init_next_fast_forward_and_cycle(env_and_table):
    mod = _load_wf_steps()
    env_and_table.put_item(Item={
        "PK": "WATCH#wch_01",
        "SK": "META",
        "watchId": "wch_01",
        "ownerSub": "sub-owner-1",
        "mode": "NIGHT",
        "status": "ACTIVE",
        "demo": True,
        "startAt": "2026-12-18T16:30:00Z",
        "endAt": "2026-12-19T00:30:00Z",
        "intervalMin": 60,
        "lastCycleSeq": 0,
        "sim": {"simStartAt": "2026-12-18T16:30:00Z", "clockRate": 60, "offsetSec": 0},
    })
    env_and_table.put_item(Item={"PK": "USER#sub-owner-1", "SK": "ACTIVEWATCH", "watchId": "wch_01"})

    res = mod.lambda_handler({"operation": "initWatch", "watchId": "wch_01", "executionArn": "arn:exec:1"}, None)
    assert res["init"]["duplicate"] is False
    assert res["cfg"]["demo"] is True
    assert res["cfg"]["pingTimeoutSec"] == 10

    # Duplicate execution with a different ARN is absorbed
    dup = mod.lambda_handler({"operation": "initWatch", "watchId": "wch_01", "executionArn": "arn:exec:2"}, None)
    assert dup["init"]["duplicate"] is True

    nxt = mod.lambda_handler({"operation": "nextCheck", "watchId": "wch_01"}, None)
    assert nxt["done"] is False
    assert 1 <= nxt["secondsUntilCheck"] <= 60

    ff = mod.lambda_handler({
        "operation": "applyFastForward",
        "watchId": "wch_01",
        "signal": {"outcome": "FAST_FORWARD", "targetSimTime": "2026-12-18T20:30:00Z"},
    }, None)
    assert ff["simNow"] == "2026-12-18T20:30:00Z"

    cyc = mod.lambda_handler({"operation": "startCycle", "watchId": "wch_01"}, None)
    assert cyc == {"cycleSeq": 1, "pendingHelp": False}

    inc = mod.lambda_handler({"operation": "openIncident", "watchId": "wch_01"}, None)
    assert inc["cycleStatus"] == "INCIDENT_OPEN"

    r1 = mod.lambda_handler({"operation": "prepareRealert", "watchId": "wch_01"}, None)
    assert r1 == {"round": 1, "exhausted": False}
    r2 = mod.lambda_handler({"operation": "prepareRealert", "watchId": "wch_01"}, None)
    assert r2 == {"round": 2, "exhausted": True}

    mod.lambda_handler({"operation": "completeWatch", "watchId": "wch_01"}, None)
    w = env_and_table.get_item(Key={"PK": "WATCH#wch_01", "SK": "META"})["Item"]
    assert w["status"] == "COMPLETED"
    assert "Item" not in env_and_table.get_item(Key={"PK": "USER#sub-owner-1", "SK": "ACTIVEWATCH"})


def test_reconcile_aborted_cancels_watch_and_broadcasts(env_and_table, monkeypatch):
    mod = _load_wf_steps()
    monkeypatch.setenv("NOTIFIER_FUNCTION_ARN", "arn:aws:lambda:ap-south-1:123:function:wf-notifier")
    env_and_table.put_item(Item={
        "PK": "WATCH#wch_02",
        "SK": "META",
        "watchId": "wch_02",
        "ownerSub": "sub-owner-1",
        "mode": "NIGHT",
        "status": "CANCELLING",
        "endReason": "USER_CANCELLED",
        "demo": True,
    })
    env_and_table.put_item(Item={"PK": "USER#sub-owner-1", "SK": "ACTIVEWATCH", "watchId": "wch_02"})

    fake_lam = MagicMock()
    with patch.object(mod, "_lambda_client", return_value=fake_lam):
        out = mod.lambda_handler({
            "source": "aws.states",
            "detail": {"name": "wch_02", "status": "ABORTED"},
        }, None)
    assert out["reconciled"] == "CANCELLED"
    fake_lam.invoke.assert_called_once()
    w = env_and_table.get_item(Key={"PK": "WATCH#wch_02", "SK": "META"})["Item"]
    assert w["status"] == "CANCELLED"