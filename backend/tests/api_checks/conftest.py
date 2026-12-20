import importlib.util
import sys
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

from bk import config, db
from checks_helpers import BUCKET, Client

APP = Path(__file__).resolve().parents[2] / "functions" / "api_checks" / "app.py"


@pytest.fixture()
def aws(monkeypatch):
    with mock_aws():
        boto3.client("dynamodb").create_table(
            TableName="bk-dev-main", BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"} for n in
                                  ("PK", "SK", "GSI1PK", "GSI1SK", "GSI2PK", "GSI2SK", "GSI3PK", "GSI3SK")],
            KeySchema=[{"AttributeName": "PK", "KeyType": "HASH"}, {"AttributeName": "SK", "KeyType": "RANGE"}],
            GlobalSecondaryIndexes=[
                {"IndexName": f"GSI{i}", "Projection": {"ProjectionType": "ALL"},
                 "KeySchema": [{"AttributeName": f"GSI{i}PK", "KeyType": "HASH"},
                               {"AttributeName": f"GSI{i}SK", "KeyType": "RANGE"}]} for i in (1, 2, 3)])
        monkeypatch.setenv("KMS_KEY_ARN", boto3.client("kms").create_key()["KeyMetadata"]["Arn"])
        boto3.client("s3").create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
        db.set_resource(None)
        db.set_kms_client(None)
        config._last_good.clear()
        values = {"/bk/dev/model/primary": "in.anthropic.claude-haiku-4-5-20251001-v1:0",
                  "/bk/dev/model/secondary": "in.anthropic.claude-sonnet-5",
                  "/bk/dev/vision/provider": "bedrock"}  # the Bedrock tests; test_gemini.py removes it
        monkeypatch.setattr(config, "_fetch", lambda name: values[name] if name in values
                            else (_ for _ in ()).throw(Exception("ParameterNotFound")))
        yield {"ssm": values}


@pytest.fixture()
def app(aws):
    spec = importlib.util.spec_from_file_location("api_checks_app", APP)
    module = importlib.util.module_from_spec(spec)
    sys.modules["api_checks_app"] = module
    spec.loader.exec_module(module)
    module._s3 = module._bedrock = module._gemini = None
    return module


@pytest.fixture()
def make_client(app):
    return lambda sub="owner1": Client(app, sub)


