import importlib.util
from pathlib import Path

import boto3
from moto import mock_aws

SPEC = importlib.util.spec_from_file_location("seed_demo", Path(__file__).resolve().parents[2] / "tools" / "seed_demo.py")
seed_demo = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(seed_demo)


@mock_aws
def test_seed_is_repeatable_and_builds_contacts():
    ddb = boto3.resource("dynamodb")
    ddb.create_table(
        TableName="t", BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"} for n in ("PK", "SK")],
        KeySchema=[{"AttributeName": "PK", "KeyType": "HASH"}, {"AttributeName": "SK", "KeyType": "RANGE"}],
    )
    idp = boto3.client("cognito-idp")
    pool = idp.create_user_pool(PoolName="p")["UserPool"]["Id"]
    idp.create_group(GroupName="demo", UserPoolId=pool)
    emails = {n: f"{n}@example.test" for n in seed_demo.USERS}
    first = seed_demo.seed(idp, ddb.Table("t"), pool, emails, "Passw0rd-test")
    second = seed_demo.seed(idp, ddb.Table("t"), pool, emails, "Passw0rd-test")
    assert first == second and len(set(first.values())) == 4
    contacts = ddb.Table("t").scan()["Items"]
    contacts = [i for i in contacts if i["SK"].startswith("CONTACT#")]
    assert {(c["role"], c["testContact"]) for c in contacts} == {("FAMILY", True), ("BUDDY", True)}
    groups = idp.admin_list_groups_for_user(UserPoolId=pool, Username=emails["buddy1"])["Groups"]
    assert [g["GroupName"] for g in groups] == ["demo"]
    assert not idp.admin_list_groups_for_user(UserPoolId=pool, Username=emails["outsider1"])["Groups"]
