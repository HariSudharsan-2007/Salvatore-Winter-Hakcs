import importlib.util
import json
import sys
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

from bk import config, db

APP = Path(__file__).resolve().parents[2] / "functions" / "api_account" / "app.py"


def _load_app():
    spec = importlib.util.spec_from_file_location("api_account_app", APP)
    module = importlib.util.module_from_spec(spec)
    sys.modules["api_account_app"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def aws(monkeypatch):
    with mock_aws():
        ddb = boto3.client("dynamodb")
        ddb.create_table(
            TableName="bk-dev-main",
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"} for n in
                                  ("PK", "SK", "GSI1PK", "GSI1SK", "GSI2PK", "GSI2SK")],
            KeySchema=[{"AttributeName": "PK", "KeyType": "HASH"}, {"AttributeName": "SK", "KeyType": "RANGE"}],
            GlobalSecondaryIndexes=[
                {"IndexName": f"GSI{i}", "Projection": {"ProjectionType": "ALL"},
                 "KeySchema": [{"AttributeName": f"GSI{i}PK", "KeyType": "HASH"},
                               {"AttributeName": f"GSI{i}SK", "KeyType": "RANGE"}]}
                for i in (1, 2)
            ],
        )
        key = boto3.client("kms").create_key()["KeyMetadata"]["Arn"]
        monkeypatch.setenv("KMS_KEY_ARN", key)
        boto3.client("s3").create_bucket(
            Bucket="bk-dev-photos", CreateBucketConfiguration={"LocationConstraint": "ap-south-1"}
        )
        idp = boto3.client("cognito-idp")
        pool = idp.create_user_pool(PoolName="t")["UserPool"]["Id"]
        idp.create_group(GroupName="demo", UserPoolId=pool)
        monkeypatch.setenv("USER_POOL_ID", pool)
        monkeypatch.setenv("APP_BASE_URL", "https://app.example.test")
        db.set_resource(None)
        db.set_kms_client(None)
        config._last_good.clear()
        values = {}
        monkeypatch.setattr(config, "_fetch", lambda name: values[name] if name in values
                            else (_ for _ in ()).throw(Exception("ParameterNotFound")))
        monkeypatch.setattr(config, "values", values, raising=False)
        yield {"pool": pool, "idp": idp, "ssm": values}


@pytest.fixture()
def app(aws):
    module = _load_app()
    module.s3_client.__globals__["_s3"] = None
    module.s3_client.__globals__["_cognito"] = None
    return module


class Client:
    def __init__(self, app, sub, email="a@example.test", email_verified=True, groups="", phone=None):
        self.app, self.sub = app, sub
        self.claims = {"sub": sub, "email": email, "email_verified": str(email_verified).lower()}
        if groups:
            self.claims["cognito:groups"] = groups
        if phone:
            self.claims.update(phone_number=phone, phone_number_verified="true")

    def call(self, route, body=None, path=None, headers=None):
        event = {
            "routeKey": route,
            "pathParameters": path or {},
            "headers": headers or {},
            "body": json.dumps(body) if body is not None else None,
            "requestContext": {"requestId": "req-1", "authorizer": {"jwt": {"claims": self.claims}}},
        }
        out = self.app.handler(event, None)
        out["json"] = json.loads(out["body"]) if out.get("body") else None
        return out


@pytest.fixture()
def make_client(app):
    return lambda sub, **kw: Client(app, sub, **kw)
