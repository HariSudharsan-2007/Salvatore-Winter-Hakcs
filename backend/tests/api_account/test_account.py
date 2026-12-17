import boto3
import pytest

from bk import db

IDEM = {"idempotency-key": "key-12345678"}


def invite(owner, role="FAMILY", key="key-12345678", name="Asha"):
    return owner.call("POST /v1/invites", {"role": role, "contactDisplayName": name}, headers={"idempotency-key": key})


def accept(client, code, key="acc-12345678"):
    return client.call("POST /v1/invites/{code}/accept", {}, path={"code": code}, headers={"idempotency-key": key})


def test_profile_roundtrip_and_encryption(make_client):
    c = make_client("owner1", groups="[demo]")
    first = c.call("GET /v1/me")
    assert first["statusCode"] == 200 and first["json"]["address"] is None and first["json"]["version"] == 0
    assert first["json"]["groups"] == ["demo"]
    body = {"displayName": "Bharath", "language": "hi",
            "address": {"line": "12 Hill Rd", "landmark": "Temple", "pinCode": "560001"}, "version": 0}
    put = c.call("PUT /v1/me", body)
    assert put["statusCode"] == 200 and put["json"]["address"]["pinCode"] == "560001" and put["json"]["version"] == 1
    raw = db.get_item("USER#owner1", "PROFILE")
    assert "12 Hill Rd" not in str(raw) and raw["addressCipher"]
    stale = c.call("PUT /v1/me", body)
    assert stale["statusCode"] == 409 and stale["json"]["error"]["code"] == "CHECK_STATE_CONFLICT"
    body.update(version=1, address=None)
    cleared = c.call("PUT /v1/me", body)
    assert cleared["json"]["address"] is None
    assert "addressCipher" not in db.get_item("USER#owner1", "PROFILE")


@pytest.mark.parametrize("patch", [
    {"displayName": ""}, {"displayName": "x" * 41}, {"language": "fr"}, {"extra": 1},
    {"address": {"line": "a", "landmark": "", "pinCode": "060001"}},
])
def test_put_me_validation(make_client, patch):
    body = {"displayName": "B", "language": "en", "address": None, "version": 0, **patch}
    out = make_client("u1").call("PUT /v1/me", body)
    assert out["statusCode"] == 400 and out["json"]["error"]["code"] == "VALIDATION_FAILED"
    assert out["json"]["error"]["messageId"] == "TXT_ERR_VALIDATION_FAILED"


def test_alert_channels(make_client, aws):
    c = make_client("u1", email="bharath@example.test")
    out = c.call("PUT /v1/me/alert-channels", {"email": True, "sms": False, "shareCallNumber": False})
    assert out["json"] == {"email": True, "emailMasked": "b***@example.test", "sms": False, "shareCallNumber": False}
    assert db.get_item("USER#u1", "PROFILE")["alertEmailCipher"]
    assert make_client("u2", email_verified=False).call(
        "PUT /v1/me/alert-channels", {"email": True, "sms": False, "shareCallNumber": False}
    )["json"]["error"]["code"] == "EMAIL_NOT_VERIFIED"
    assert c.call("PUT /v1/me/alert-channels", {"email": False, "sms": True, "shareCallNumber": False}
                  )["json"]["error"]["code"] == "SMS_NOT_AVAILABLE"
    # a PUT /v1/me after alert channels were set must still work from version 0
    assert c.call("PUT /v1/me", {"displayName": "B", "language": "en", "address": None, "version": 0})["statusCode"] == 200


def test_invite_accept_contacts_flow(make_client):
    owner, friend = make_client("owner1"), make_client("family1")
    owner.call("PUT /v1/me", {"displayName": "Owner", "language": "en", "address": None, "version": 0})
    made = invite(owner)
    assert made["statusCode"] == 201
    code = made["json"]["inviteCode"]
    assert len(code) == 22 and made["json"]["inviteUrl"] == f"https://app.example.test/invite/{code}"
    replay = invite(owner)
    assert replay["headers"]["Idempotent-Replay"] == "true" and replay["json"]["inviteCode"] == code
    reused = invite(owner, role="BUDDY")
    assert reused["statusCode"] == 422 and reused["json"]["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert owner.call("POST /v1/invites", {"role": "FAMILY", "contactDisplayName": "A"})["json"]["error"]["code"] == "IDEMPOTENCY_KEY_REQUIRED"
    assert friend.call("GET /v1/invites/{code}", path={"code": code})["json"] == {
        "ownerDisplayName": "Owner", "role": "FAMILY", "expiresAt": made["json"]["expiresAt"]}
    assert accept(owner, code)["json"]["error"]["code"] == "CANNOT_INVITE_SELF"
    ok = accept(friend, code)
    assert ok["statusCode"] == 200 and ok["json"] == {"ownerSub": "owner1", "ownerDisplayName": "Owner", "role": "FAMILY"}
    assert accept(make_client("late1"), code, key="acc-other-1")["json"]["error"]["code"] == "INVITE_ALREADY_USED"
    assert friend.call("GET /v1/invites/{code}", path={"code": code})["json"]["error"]["code"] == "INVITE_ALREADY_USED"
    contacts = owner.call("GET /v1/contacts")["json"]["items"]
    assert contacts == [{"contactSub": "family1", "displayName": "Asha", "role": "FAMILY",
                         "acceptedAt": contacts[0]["acceptedAt"], "hasPushSubscription": False, "testContact": False}]
    watching = friend.call("GET /v1/watching")["json"]["items"]
    assert watching == [{"ownerSub": "owner1", "ownerDisplayName": "Owner", "role": "FAMILY", "activeWatch": None}]
    assert friend.call("DELETE /v1/watching/{ownerSub}", path={"ownerSub": "owner1"})["statusCode"] == 204
    assert friend.call("DELETE /v1/watching/{ownerSub}", path={"ownerSub": "owner1"})["statusCode"] == 404


def test_invite_expiry_unknown_and_limits(make_client):
    owner = make_client("owner1")
    assert make_client("x1").call("GET /v1/invites/{code}", path={"code": "A" * 22})["statusCode"] == 404
    code = invite(owner)["json"]["inviteCode"]
    db.update_item(*("INVITE#" + __import__("hashlib").sha256(code.encode()).hexdigest(), "META"),
                   UpdateExpression="SET expiresAt = :e", ExpressionAttributeValues={":e": 1})
    assert make_client("x1").call("GET /v1/invites/{code}", path={"code": code})["json"]["error"]["code"] == "INVITE_EXPIRED"
    for i in range(3):
        c = invite(owner, key=f"limit-key-{i}")["json"]["inviteCode"]
        assert accept(make_client(f"f{i}"), c, key=f"acc-key-{i:04d}")["statusCode"] == 200
    assert invite(owner, key="limit-key-9")["json"]["error"]["code"] == "CONTACT_LIMIT_REACHED"


def test_invite_daily_quota(make_client, aws):
    aws["ssm"]["/bk/dev/limits/invitesPerDay"] = "2"
    owner = make_client("owner1")
    assert invite(owner, key="quota-key-1")["statusCode"] == 201
    assert invite(owner, key="quota-key-2")["statusCode"] == 201
    limited = invite(owner, key="quota-key-3")
    assert limited["statusCode"] == 429 and int(limited["headers"]["Retry-After"]) > 0


def test_delete_contact_and_test_flag(make_client, aws):
    owner = make_client("owner1", groups="[demo]")
    for sub in ("family1", "buddy1"):
        code = invite(owner, role="FAMILY" if sub == "family1" else "BUDDY", key=f"k-{sub}-12")["json"]["inviteCode"]
        accept(make_client(sub), code, key=f"acc-{sub}-12")
    # eligibility needs the contact in group demo
    t = owner.call("PUT /v1/contacts/{contactSub}/test", {"testContact": True}, path={"contactSub": "family1"})
    assert t["json"]["error"]["code"] == "TEST_CONTACT_NOT_ELIGIBLE"
    user = aws["idp"].admin_create_user(UserPoolId=aws["pool"], Username="family1")["User"]["Username"]
    aws["idp"].admin_add_user_to_group(UserPoolId=aws["pool"], Username=user, GroupName="demo")
    t = owner.call("PUT /v1/contacts/{contactSub}/test", {"testContact": True}, path={"contactSub": "family1"})
    assert t["json"] == {"contactSub": "family1", "testContact": True}
    assert next(c for c in owner.call("GET /v1/contacts")["json"]["items"] if c["contactSub"] == "family1")["testContact"] is True
    outsider = make_client("owner2")
    assert outsider.call("PUT /v1/contacts/{contactSub}/test", {"testContact": True},
                         path={"contactSub": "x"})["json"]["error"]["code"] == "DEMO_NOT_PERMITTED"
    assert owner.call("PUT /v1/contacts/{contactSub}/test", {"testContact": True},
                      path={"contactSub": "nobody"})["statusCode"] == 404
    # last contact cannot go while a watch is active
    owner.call("DELETE /v1/contacts/{contactSub}", path={"contactSub": "buddy1"})
    db.put_item({"PK": "USER#owner1", "SK": "ACTIVEWATCH", "watchId": "wch_1"})
    blocked = owner.call("DELETE /v1/contacts/{contactSub}", path={"contactSub": "family1"})
    assert blocked["statusCode"] == 409 and blocked["json"]["error"]["code"] == "CONTACT_REQUIRED"
    db.delete_item("USER#owner1", "ACTIVEWATCH")
    assert owner.call("DELETE /v1/contacts/{contactSub}", path={"contactSub": "family1"})["statusCode"] == 204
    assert owner.call("DELETE /v1/contacts/{contactSub}", path={"contactSub": "family1"})["statusCode"] == 404


def sub_body(endpoint="https://fcm.googleapis.com/fcm/send/abc", **extra):
    return {"endpoint": endpoint, "keys": {"p256dh": "p", "auth": "a"}, **extra}


def test_push_subscriptions(make_client):
    c = make_client("u1")
    first = c.call("POST /v1/push/subscriptions", sub_body())
    assert first["statusCode"] == 201 and len(first["json"]["subId"]) == 32
    again = c.call("POST /v1/push/subscriptions", sub_body())
    assert again["json"] == first["json"] and len(db.query_prefix("USER#u1", "PUSHSUB#")) == 1
    for bad in ("https://evil.example.test/x", "http://fcm.googleapis.com/x", "https://fcm.googleapis.com:8443/x",
                "https://user@fcm.googleapis.com/x", "https://push.apple.com/x", "https://evilfcm.googleapis.com/x"):
        assert c.call("POST /v1/push/subscriptions", sub_body(bad))["json"]["error"]["code"] == "PUSH_ENDPOINT_NOT_ALLOWED"
    assert c.call("POST /v1/push/subscriptions", sub_body("https://web.push.apple.com/q"))["statusCode"] == 201
    replaced = c.call("POST /v1/push/subscriptions", sub_body("https://updates.push.services.mozilla.com/z",
                                                               replacesSubId=first["json"]["subId"]))
    assert replaced["statusCode"] == 201
    assert not db.get_item("USER#u1", f"PUSHSUB#{first['json']['subId']}")
    for i in range(7):
        c.call("POST /v1/push/subscriptions", sub_body(f"https://wns2.notify.windows.com/{i}"))
    assert len(db.query_prefix("USER#u1", "PUSHSUB#")) == 5
    sub_id = db.query_prefix("USER#u1", "PUSHSUB#")[0]["SK"].split("#")[1]
    assert make_client("u2").call("DELETE /v1/push/subscriptions/{subId}", path={"subId": sub_id})["statusCode"] == 404
    assert c.call("DELETE /v1/push/subscriptions/{subId}", path={"subId": sub_id})["statusCode"] == 204


def test_public_config(make_client, aws):
    cfg = make_client("u1").call("GET /v1/config/public")["json"]
    assert cfg == {"vapidPublicKey": None, "residencyPolicy": "INDIA_ONLY", "rulesVersion": "co-rules.2026-12-17.2",
                   "timelineModelVersion": "vent-timeline.2026-12-17.1", "textLibVersionMin": "1",
                   "emergencyNumber": "112", "smsAvailable": False, "spokenListenSec": 20}
    aws["ssm"]["/bk/dev/push/vapidPublicKey"] = "PUB"
    assert make_client("u1").call("GET /v1/config/public")["json"]["vapidPublicKey"] == "PUB"


def test_missing_jwt_and_unknown_route(app):
    out = app.handler({"routeKey": "GET /v1/me", "requestContext": {"requestId": "r"}}, None)
    assert out["statusCode"] == 401
    assert app.handler({"routeKey": "GET /nope", "requestContext": {"requestId": "r"}}, None)["statusCode"] == 404


def test_delete_account(make_client, aws):
    owner, friend = make_client("owner1"), make_client("family1")
    owner.call("PUT /v1/me", {"displayName": "O", "language": "en", "address": None, "version": 0})
    code = invite(owner)["json"]["inviteCode"]
    accept(friend, code)
    friend.call("POST /v1/push/subscriptions", sub_body())
    boto3.client("s3").put_object(Bucket="bk-dev-photos", Key="u/family1/chk_1.jpg", Body=b"x")
    boto3.client("s3").put_object(Bucket="bk-dev-photos", Key="u/owner1/chk_2.jpg", Body=b"x")
    aws["idp"].admin_create_user(UserPoolId=aws["pool"], Username="family1")
    out = friend.call("DELETE /v1/me")
    assert out["json"] == {"deleted": True}
    assert not db.query_all(KeyConditionExpression="PK = :p", ExpressionAttributeValues={":p": "USER#family1"})
    assert owner.call("GET /v1/contacts")["json"]["items"] == []
    keys = [o["Key"] for o in boto3.client("s3").list_objects_v2(Bucket="bk-dev-photos").get("Contents", [])]
    assert keys == ["u/owner1/chk_2.jpg"]
    assert friend.call("DELETE /v1/me")["json"] == {"deleted": True}  # idempotent


def test_push_receipts(app):
    from api_account_app import post_push_receipt  # noqa: F401 - route is public
    import json
    from bk.ids import sha256_hex

    wid, did = "wch_" + "0" * 26, "dlv_" + "1" * 26
    db.put_item({"PK": f"WATCH#{wid}", "SK": f"DELIVERY#{did}", "receiptTokenHash": sha256_hex("tok")})

    def call(body):
        event = {"routeKey": "POST /v1/push/receipts", "body": json.dumps(body), "requestContext": {"requestId": "r"}}
        return app.handler(event, None)

    assert call({"deliveryId": f"{wid}/{did}", "receiptToken": "wrong"})["statusCode"] == 204
    assert "deliveredObservedAt" not in db.get_item(f"WATCH#{wid}", f"DELIVERY#{did}")
    assert call({"deliveryId": f"{wid}/{did}", "receiptToken": "tok"})["statusCode"] == 204
    first = db.get_item(f"WATCH#{wid}", f"DELIVERY#{did}")["deliveredObservedAt"]
    assert call({"deliveryId": f"{wid}/{did}", "receiptToken": "tok"})["statusCode"] == 204
    assert db.get_item(f"WATCH#{wid}", f"DELIVERY#{did}")["deliveredObservedAt"] == first
    assert call({"deliveryId": "wch_" + "9" * 26 + "/" + did, "receiptToken": "tok"})["statusCode"] == 204
    assert call({"deliveryId": did, "receiptToken": "tok"})["statusCode"] == 400
