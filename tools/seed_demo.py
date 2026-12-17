#!/usr/bin/env python3
"""Create the shared test users and contacts for bk-dev (build plan 4.3).

Users: owner1 (group demo), family1 and buddy1 (group demo, accepted contacts of owner1,
marked as test contacts), outsider1 (no relation). Safe to run again.

Nothing secret lives in this file. Provide, as environment variables:
  SEED_PASSWORD                      permanent password for all four users
  SEED_EMAIL_OWNER1, SEED_EMAIL_FAMILY1, SEED_EMAIL_BUDDY1, SEED_EMAIL_OUTSIDER1
                                     the verified team addresses (SES sandbox, build plan 2)

Usage: python tools/seed_demo.py --env dev
Refuses to run against prod. Stack outputs UserPoolId and TableName come from the bk-{env} stack.
"""
import argparse
import os
import sys
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

USERS = {
    # name: (display name, groups)
    "owner1": ("Owner One", ["demo"]),
    "family1": ("Family One", ["demo"]),
    "buddy1": ("Buddy One", ["demo"]),
    "outsider1": ("Outsider One", []),
}
CONTACTS = {"family1": "FAMILY", "buddy1": "BUDDY"}  # contacts of owner1


def stack_outputs(cfn, stack_name: str) -> dict:
    stack = cfn.describe_stacks(StackName=stack_name)["Stacks"][0]
    return {o["OutputKey"]: o["OutputValue"] for o in stack.get("Outputs", [])}


def ensure_user(idp, pool_id: str, email: str, password: str, groups: list) -> str:
    """Create (or reuse) a verified user and return its sub."""
    try:
        idp.admin_create_user(
            UserPoolId=pool_id,
            Username=email,
            UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"}],
            MessageAction="SUPPRESS",
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "UsernameExistsException":
            raise
    idp.admin_set_user_password(UserPoolId=pool_id, Username=email, Password=password, Permanent=True)
    for group in groups:
        idp.admin_add_user_to_group(UserPoolId=pool_id, Username=email, GroupName=group)
    user = idp.admin_get_user(UserPoolId=pool_id, Username=email)
    return next(a["Value"] for a in user["UserAttributes"] if a["Name"] == "sub")


def seed(idp, table, pool_id: str, emails: dict, password: str) -> dict:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    subs = {}
    for name, (display, groups) in USERS.items():
        subs[name] = ensure_user(idp, pool_id, emails[name], password, groups)
        table.update_item(
            Key={"PK": f"USER#{subs[name]}", "SK": "PROFILE"},
            UpdateExpression="SET displayName = :d, #l = :l, createdAt = if_not_exists(createdAt, :n), "
                             "updatedAt = :n, version = if_not_exists(version, :one)",
            ExpressionAttributeNames={"#l": "language"},
            ExpressionAttributeValues={":d": display, ":l": "en", ":n": now, ":one": 1},
        )
    owner = subs["owner1"]
    for name, role in CONTACTS.items():
        table.put_item(
            Item={
                "PK": f"USER#{owner}",
                "SK": f"CONTACT#{subs[name]}",
                "role": role,
                "contactDisplayName": USERS[name][0],
                "ownerDisplayName": USERS["owner1"][0],
                "acceptedAt": now,
                "inviteHash": "seed",
                "testContact": True,
                "GSI1PK": f"WATCHER#{subs[name]}",
                "GSI1SK": f"OWNER#{owner}",
            }
        )
    return subs


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--env", default="dev", choices=["dev"], help="only dev is allowed")
    args = parser.parse_args(argv)
    password = os.environ.get("SEED_PASSWORD")
    emails = {name: os.environ.get(f"SEED_EMAIL_{name.upper()}") for name in USERS}
    missing = [k for k, v in {"SEED_PASSWORD": password, **{f"SEED_EMAIL_{n.upper()}": e for n, e in emails.items()}}.items() if not v]
    if missing:
        print("Missing environment variables: " + ", ".join(missing), file=sys.stderr)
        return 2
    region = "ap-south-1"
    outputs = stack_outputs(boto3.client("cloudformation", region_name=region), f"bk-{args.env}")
    table = boto3.resource("dynamodb", region_name=region).Table(outputs["TableName"])
    subs = seed(boto3.client("cognito-idp", region_name=region), table, outputs["UserPoolId"], emails, password)
    for name in USERS:
        print(f"{name}: sub {subs[name]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
