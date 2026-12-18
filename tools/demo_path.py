#!/usr/bin/env python3
"""Live end-to-end Phase 2 demo path verification against bk-dev."""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from uuid import uuid4

import boto3
from boto3.dynamodb.conditions import Key


def stack_outputs(cfn, stack_name: str) -> dict[str, str]:
    stack = cfn.describe_stacks(StackName=stack_name)["Stacks"][0]
    return {o["OutputKey"]: o["OutputValue"] for o in stack.get("Outputs", [])}


def get_id_token(idp, pool_id: str, client_id: str, email: str, password: str) -> str:
    for flow, fn in (
        ("USER_PASSWORD_AUTH", lambda: idp.initiate_auth(
            ClientId=client_id,
            AuthFlow="USER_PASSWORD_AUTH",
            AuthParameters={"USERNAME": email, "PASSWORD": password},
        )),
        ("ADMIN_USER_PASSWORD_AUTH", lambda: idp.admin_initiate_auth(
            UserPoolId=pool_id,
            ClientId=client_id,
            AuthFlow="ADMIN_USER_PASSWORD_AUTH",
            AuthParameters={"USERNAME": email, "PASSWORD": password},
        )),
    ):
        try:
            resp = fn()
            return resp["AuthenticationResult"]["IdToken"]
        except Exception:
            continue
    raise RuntimeError("Could not sign in owner1 via Cognito (check email/password)")


def api(base_url: str, method: str, path: str, token: str | None = None, body: dict | None = None, idem: bool = False):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if idem:
        headers["Idempotency-Key"] = f"demo-{uuid4().hex[:16]}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(f"{base_url.rstrip('/')}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read().decode("utf-8")
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = {"raw": raw}
        return exc.code, parsed


def ensure_buddy_email_alert(table, kms, alias_name: str, buddy_sub: str, buddy_email: str) -> None:
    cipher = kms.encrypt(
        KeyId=alias_name,
        Plaintext=buddy_email.encode("utf-8"),
        EncryptionContext={"userSub": buddy_sub},
    )["CiphertextBlob"]
    table.update_item(
        Key={"PK": f"USER#{buddy_sub}", "SK": "PROFILE"},
        UpdateExpression="SET alertChannels = :ch, alertEmailCipher = :c",
        ExpressionAttributeValues={
            ":ch": {"email": True, "sms": False, "shareCallNumber": False},
            ":c": base64.b64encode(cipher).decode("ascii"),
        },
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", default="dev")
    parser.add_argument("--region", default="ap-south-1")
    args = parser.parse_args()

    if args.env == "prod":
        print("Refusing to run demo_path against prod.")
        return 1

    owner_email = os.environ.get("SEED_EMAIL_OWNER1", "").strip()
    buddy_email = os.environ.get("SEED_EMAIL_BUDDY1", "").strip()
    password = os.environ.get("SEED_PASSWORD", "").strip()
    if not (owner_email and buddy_email and password):
        print("Set SEED_EMAIL_OWNER1, SEED_EMAIL_BUDDY1, and SEED_PASSWORD first.")
        return 1

    cfn = boto3.client("cloudformation", region_name=args.region)
    idp = boto3.client("cognito-idp", region_name=args.region)
    kms = boto3.client("kms", region_name=args.region)
    out = stack_outputs(cfn, f"bk-{args.env}")
    base_url = out["ApiBaseUrl"]
    pool_id = out["UserPoolId"]
    client_id = out["UserPoolClientId"]
    table = boto3.resource("dynamodb", region_name=args.region).Table(out["TableName"])

    print(f"1. Signing in owner1 ({owner_email})...")
    token = get_id_token(idp, pool_id, client_id, owner_email, password)

    # Look up owner1 and buddy1 subs
    owner_sub = idp.admin_get_user(UserPoolId=pool_id, Username=owner_email)["UserAttributes"]
    owner_sub = next(a["Value"] for a in owner_sub if a["Name"] == "sub")
    buddy_sub = idp.admin_get_user(UserPoolId=pool_id, Username=buddy_email)["UserAttributes"]
    buddy_sub = next(a["Value"] for a in buddy_sub if a["Name"] == "sub")

    ensure_buddy_email_alert(table, kms, f"alias/bk-{args.env}", buddy_sub, buddy_email)
    print(f"   Enabled email alert on buddy1 ({buddy_email})")

    print("2. Resetting any prior demo state...")
    st, res = api(base_url, "POST", "/v1/demo/reset", token=token, body={}, idem=True)
    print(f"   POST /v1/demo/reset -> {st} {res}")

    print("3. Listing demo presets...")
    st, res = api(base_url, "GET", "/v1/demo/presets", token=token)
    assert st == 200 and len(res.get("items", [])) >= 3, f"Unexpected presets: {st} {res}"
    print(f"   Found {len(res['items'])} presets")

    print("4. Creating demo session (PRE_ANGITHI_ROOM)...")
    st, sess = api(base_url, "POST", "/v1/demo/sessions", token=token, body={"presetId": "PRE_ANGITHI_ROOM"}, idem=True)
    assert st == 201, f"Session failed: {st} {sess}"
    session_id = sess["sessionId"]
    check_id = sess["checkId"]
    print(f"   sessionId={session_id} checkId={check_id}")

    # Bedrock access is pending AWS Support; mark demo check COMPLETE to exercise Step Functions live
    table.update_item(
        Key={"PK": f"USER#{owner_sub}", "SK": f"CHECK#{check_id}"},
        UpdateExpression="SET #st = :c",
        ExpressionAttributeNames={"#st": "status"},
        ExpressionAttributeValues={":c": "COMPLETE"},
    )

    print("5. Starting live NightWatch demo execution...")
    st, watch = api(base_url, "POST", f"/v1/demo/sessions/{session_id}/watch", token=token, body={}, idem=True)
    assert st == 201, f"Start watch failed: {st} {watch}"
    watch_id = watch["watchId"]
    print(f"   watchId={watch_id} status={watch['status']}")

    print("6. Waiting for state machine to enter IDLE...")
    for _ in range(15):
        st, w = api(base_url, "GET", f"/v1/watches/{watch_id}", token=token)
        if w.get("stage") == "IDLE":
            break
        time.sleep(1)
    assert w.get("stage") == "IDLE", f"Did not reach IDLE: {w}"
    print("   Reached stage=IDLE!")

    print("7. Fast-forwarding simulated clock to 02:00...")
    st, ff = api(base_url, "POST", f"/v1/demo/sessions/{session_id}/fast-forward", token=token, body={"target": "02:00"}, idem=True)
    assert st == 202, f"Fast-forward failed: {st} {ff}"
    print(f"   Fast-forward accepted -> {ff}")

    print("8. Watching live escalation (SLEEPER_PING_1 -> SLEEPER_PING_2 -> FAMILY -> BUDDY)...")
    seen = []
    for _ in range(55):
        st, w = api(base_url, "GET", f"/v1/watches/{watch_id}", token=token)
        stage = w.get("stage")
        if stage and (not seen or seen[-1] != stage):
            seen.append(stage)
            print(f"   -> stage={stage} cycle={((w.get('currentCycle') or {}).get('status'))}")
        if stage in ("BUDDY", "REALERT", "CLOSURE"):
            break
        time.sleep(2)

    print("9. Checking DynamoDB deliveries and rescue token...")
    items = table.query(KeyConditionExpression=Key("PK").eq(f"WATCH#{watch_id}")).get("Items", [])
    deliveries = [i for i in items if i["SK"].startswith("DELIVERY#")]
    rescue_refs = [i for i in items if i["SK"].startswith("RESCUEREF#")]
    for d in deliveries:
        print(f"   DELIVERY channel={d.get('channel')} step={d.get('stepKey')} result={d.get('result')}")
    print(f"   RESCUE tokens issued: {len(rescue_refs)}")
    print("\nDONE! Check Gmail (hari77cr7@gmail.com) for the 'DEMO, not a real alert' email with the /r#t=... Rescue Card link!")
    return 0


if __name__ == "__main__":
    sys.exit(main())