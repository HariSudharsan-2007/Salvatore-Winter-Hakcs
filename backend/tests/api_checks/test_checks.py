"""api-checks endpoints and the analysis pipeline (blueprint 7.4, 14.4, 15, 17.2)."""
import pytest

from bk import db

from checks_helpers import (FakeBedrock, JPEG, angithi, client_error, observation, photo_exists, tool_response, upload)

P = "in.anthropic.claude-haiku-4-5-20251001-v1:0"
S = "in.anthropic.claude-sonnet-5"
# window not observed, so the engine also asks about it: a critical result that is still provisional
GOOD_OBS = observation([angithi(0.9)], size=("LARGE", 0.9))


def create(client, key="create-key-1", use="SLEEPING", declared=(), **extra):
    return client.post("POST /v1/checks", {"roomUse": use, "declaredSources": list(declared), **extra}, key)


def analyze(client, check_id):
    return client.call("POST /v1/checks/{checkId}/analyze", {}, path={"checkId": check_id})


def run_check(app, client, script, use="SLEEPING", declared=(), key="create-key-1", **extra):
    app._bedrock = FakeBedrock(script)
    made = create(client, key, use, declared, **extra)
    assert made["statusCode"] == 201, made
    check_id = made["json"]["checkId"]
    upload(client.sub, check_id)
    return check_id, analyze(client, check_id), app._bedrock


# ------------------------------------------------------------------ create
def test_create_check_returns_a_presigned_post_and_stores_the_check(make_client):
    c = make_client()
    out = create(c, declared=["GAS_STOVE"])
    body = out["json"]
    assert out["statusCode"] == 201 and body["checkId"].startswith("chk_") and len(body["checkId"]) == 30
    up = body["upload"]
    assert up["maxBytes"] == 3145728 and up["contentType"] == "image/jpeg"
    assert up["fields"]["key"] == f"u/owner1/{body['checkId']}.jpg" and up["fields"]["Content-Type"] == "image/jpeg"
    assert "policy" in up["fields"] and up["url"].startswith("https://")
    item = db.get_item("USER#owner1", f"CHECK#{body['checkId']}")
    assert item["status"] == "CREATED" and item["GSI3PK"] == "MAINT#PHOTO" and item["rulesVersion"] == "co-rules.2026-12-17.2"
    assert item["photoKey"] == up["fields"]["key"] and item["declaredSources"] == ["GAS_STOVE"] and item["revision"] == 0
    assert item["ttl"] > db.now_epoch() + 29 * 86400


def test_create_is_idempotent_and_validated(make_client):
    c = make_client()
    first = create(c)
    again = create(c)
    assert again["headers"]["Idempotent-Replay"] == "true" and again["json"]["checkId"] == first["json"]["checkId"]
    assert create(c, use="BATHING")["json"]["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert c.call("POST /v1/checks", {"roomUse": "SLEEPING", "declaredSources": []})["json"]["error"]["code"] == "IDEMPOTENCY_KEY_REQUIRED"
    for n, body in enumerate([{"roomUse": "KITCHEN", "declaredSources": []},
                              {"roomUse": "SLEEPING", "declaredSources": ["NONE", "GAS_STOVE"]},
                              {"roomUse": "SLEEPING", "declaredSources": ["GAS_STOVE", "GAS_STOVE"]},
                              {"roomUse": "SLEEPING", "declaredSources": [], "extra": 1},
                              {"roomUse": "SLEEPING"}]):
        out = c.post("POST /v1/checks", body, f"bad-key-{n:04d}")
        assert out["statusCode"] == 400 and out["json"]["error"]["code"] == "VALIDATION_FAILED", body


def test_daily_check_quota(make_client, aws):
    aws["ssm"]["/bk/dev/limits/checksPerDay"] = "2"
    c = make_client()
    assert create(c, "quota-key-01")["statusCode"] == 201 and create(c, "quota-key-02")["statusCode"] == 201
    third = create(c, "quota-key-03")
    assert third["statusCode"] == 429 and third["json"]["error"]["code"] == "CHECK_QUOTA_EXCEEDED"
    assert int(third["headers"]["Retry-After"]) > 0


def test_room_profile_snapshot_and_validation(make_client):
    c = make_client()
    profile = {"roomName": "Back room", "roomUse": "SLEEPING", "sizeClass": "SMALL", "occupants": 3,
               "locationNote": "first floor, back room"}
    made = create(c, roomProfile=profile)
    item = db.get_item("USER#owner1", f"CHECK#{made['json']['checkId']}")
    snap = item["roomProfile"]
    assert snap["derivedSizeClass"] == "SMALL" and "locationNote" not in snap and snap["locationNoteCipher"]
    assert "first floor" not in str(item)
    view = c.call("GET /v1/checks/{checkId}", path={"checkId": made["json"]["checkId"]})["json"]
    assert view["roomProfile"]["locationNote"] == "first floor, back room" and view["roomProfile"]["occupants"] == 3
    bad = [{**profile, "roomUse": "BATHING"}, {**profile, "sizeClass": None},
           {**profile, "occupants": 13}, {**profile, "primaryBuddySub": "nobody"}, {**profile, "x": 1},
           {**profile, "dimensions": {"lengthM": 0.5, "widthM": 3}}]
    for n, p in enumerate(bad):
        out = create(c, f"bad-profile-{n:03d}", roomProfile=p)
        assert out["statusCode"] == 400, p
    both = create(c, "both-key-0001", roomProfile=profile, roomId="rm_" + "0" * 26)
    assert both["statusCode"] == 400
    assert create(c, "no-room-key-01", roomId="rm_" + "0" * 26)["statusCode"] == 404


# ------------------------------------------------------------------ analyze
def test_critical_result_deletes_the_photo_and_records_residency(app, make_client, capsys):
    c = make_client()
    check_id, out, fake = run_check(app, c, [tool_response(GOOD_OBS)])
    view = out["json"]
    assert out["statusCode"] == 200 and view["status"] == "NEEDS_CLARIFICATION"
    a = view["assessment"]
    assert a["coLevel"] == "CRITICAL" and "CO-C1" in a["firedRules"] and a["provisional"] is True
    assert len(a["disclaimerIds"]) == 4 and a["actionIds"][0] == "ACT_SYMPTOMS_LEAVE_CALL_112"
    assert view["timeline"]["modelVersion"] == "vent-timeline.2026-12-17.1" and view["timeline"]["marker"]
    assert view["photoDeletedAt"] and not photo_exists("owner1", check_id) and "observation" not in view
    item = db.get_item("USER#owner1", f"CHECK#{check_id}")
    inv = item["modelInvocation"]
    assert inv["residency"] == "IN" and inv["schemaVersion"] == "vision.v1" and inv["finalModelId"] == P
    assert inv["promptVersion"] == "vision-prompt.2026-12-17.1" and inv["attempts"][0]["class"] == "OK"
    assert "GSI3PK" not in item and item["revision"] == 1 and item["observation"]["combustionSources"]
    assert [c_["modelId"] for c_ in fake.calls] == [P]
    logs = capsys.readouterr()
    text = logs.out + logs.err
    assert "u/owner1" not in text and ".jpg" not in text and "CHARCOAL_ANGITHI" not in text and "a@example.test" not in text


def test_replays_after_completion_return_the_stored_view(app, make_client):
    c = make_client()
    check_id, first, fake = run_check(app, c, [tool_response(GOOD_OBS)])
    assert analyze(c, check_id)["json"] == first["json"] and len(fake.calls) == 1


def test_photo_not_uploaded_changes_nothing(app, make_client):
    c = make_client()
    check_id = create(c)["json"]["checkId"]
    out = analyze(c, check_id)
    assert out["statusCode"] == 409 and out["json"]["error"]["code"] == "PHOTO_NOT_UPLOADED"
    assert db.get_item("USER#owner1", f"CHECK#{check_id}")["status"] == "CREATED"


@pytest.mark.parametrize("data,ctype", [(b"\xff\xd8\xff" + b"0" * 100, "image/jpeg"), (b"GIF89a" + b"0" * 2000, "image/jpeg"),
                                        (JPEG, "image/png"), (b"\xff\xd8\xff" + b"0" * (3145728), "image/jpeg")])
def test_invalid_photo_fails_without_calling_the_model_and_is_deleted(app, make_client, data, ctype):
    c = make_client()
    app._bedrock = FakeBedrock([])
    check_id = create(c)["json"]["checkId"]
    upload("owner1", check_id, data, ctype)
    out = analyze(c, check_id)["json"]
    assert out["status"] == "FAILED" and out["failureReason"] == "PHOTO_INVALID" and out["photoDeletedAt"]
    assert not photo_exists("owner1", check_id) and app._bedrock.calls == []


def test_model_failure_marks_the_check_failed_and_still_deletes_the_photo(app, make_client):
    c = make_client()
    check_id, out, fake = run_check(app, c, [client_error("ThrottlingException"), client_error("ServiceUnavailableException")])
    view = out["json"]
    assert view["status"] == "FAILED" and view["failureReason"] == "MODEL_UNAVAILABLE" and view["assessment"] is None
    assert view["photoDeletedAt"] and not photo_exists("owner1", check_id)
    inv = db.get_item("USER#owner1", f"CHECK#{check_id}")["modelInvocation"]
    assert [a["class"] for a in inv["attempts"]] == ["TRANSIENT", "TRANSIENT"] and inv["residency"] == "IN"
    assert [x["modelId"] for x in fake.calls] == [P, S]


def test_invalid_output_three_times_is_vision_output_invalid(app, make_client):
    bad = tool_response({"x": 1})
    check_id, out, fake = run_check(app, make_client(), [bad, bad, bad])
    assert out["json"]["failureReason"] == "VISION_OUTPUT_INVALID" and [x["modelId"] for x in fake.calls] == [P, P, S]
    assert not photo_exists("owner1", check_id)


def test_non_in_model_fails_closed_and_the_photo_is_still_deleted(app, make_client, aws):
    aws["ssm"]["/bk/dev/model/primary"] = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
    check_id, out, fake = run_check(app, make_client(), [tool_response(GOOD_OBS)])
    view = out["json"]
    assert view["status"] == "FAILED" and view["failureReason"] == "MODEL_UNAVAILABLE" and view["photoDeletedAt"]
    assert fake.calls == [] and not photo_exists("owner1", check_id)
    assert db.get_item("USER#owner1", f"CHECK#{check_id}")["modelInvocation"]["residency"] == "IN"


def test_unusable_image_adds_retake_notes_and_keeps_the_raw_issues(app, make_client):
    unusable = observation(usable=False, issues=["TOO_DARK", "BLURRED"])
    check_id, out, _ = run_check(app, make_client(), [tool_response(unusable)])
    view = out["json"]
    assert view["status"] == "COMPLETE" and view["imageIssues"] == ["TOO_DARK", "BLURRED"]
    assert view["assessment"]["coLevel"] == "INCONCLUSIVE"
    assert view["assessment"]["noteIds"] == ["TXT_NOTE_INCONCLUSIVE", "TXT_RETAKE_TOO_DARK", "TXT_RETAKE_BLURRED"]
    assert view["timeline"] is None and db.get_item("USER#owner1", f"CHECK#{check_id}")["observation"] is None


def test_declaration_alone_still_gives_critical_for_an_unusable_image(app, make_client):
    unusable = observation([angithi(0.9)], usable=False, issues=["TOO_DARK"])
    _, out, _ = run_check(app, make_client(), [tool_response(unusable)], declared=["CHARCOAL_ANGITHI"])
    a = out["json"]["assessment"]
    assert a["coLevel"] == "CRITICAL" and not any(f["origin"] == "VISION" for f in a["facts"] if f["domain"] == "CO")


def test_failed_photo_deletion_keeps_the_sweeper_entry(app, make_client, monkeypatch):
    c = make_client()
    check_id = create(c)["json"]["checkId"]
    upload("owner1", check_id)
    app._bedrock = FakeBedrock([tool_response(GOOD_OBS)])
    real = app.s3_client()

    class Broken:
        def __getattr__(self, name):
            return getattr(real, name)

        def delete_object(self, **kw):
            raise RuntimeError("boom")
    app._s3 = Broken()
    view = analyze(c, check_id)["json"]
    item = db.get_item("USER#owner1", f"CHECK#{check_id}")
    assert view["status"] == "NEEDS_CLARIFICATION" and view["photoDeletedAt"] is None
    assert item["GSI3PK"] == "MAINT#PHOTO" and photo_exists("owner1", check_id)


def test_analyzing_state_conflicts_then_times_out(app, make_client):
    c = make_client()
    check_id = create(c)["json"]["checkId"]
    upload("owner1", check_id)
    sk = f"CHECK#{check_id}"
    recent = app.now_iso(db.now_epoch() - 5)
    db.update_item("USER#owner1", sk, UpdateExpression="SET #s = :a, analysisStartedAt = :t",
                   ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":a": "ANALYZING", ":t": recent})
    out = analyze(c, check_id)
    assert out["statusCode"] == 409 and out["json"]["error"]["code"] == "CHECK_STATE_CONFLICT"
    old = app.now_iso(db.now_epoch() - 60)
    db.update_item("USER#owner1", sk, UpdateExpression="SET analysisStartedAt = :t", ExpressionAttributeValues={":t": old})
    view = analyze(c, check_id)["json"]
    assert view["status"] == "FAILED" and view["failureReason"] == "ANALYSIS_TIMEOUT" and not photo_exists("owner1", check_id)


def test_other_users_cannot_see_or_run_a_check(app, make_client):
    c = make_client()
    check_id = create(c)["json"]["checkId"]
    other = make_client("intruder1")
    assert analyze(other, check_id)["statusCode"] == 404
    assert other.call("GET /v1/checks/{checkId}", path={"checkId": check_id})["statusCode"] == 404
    assert other.call("DELETE /v1/checks/{checkId}", path={"checkId": check_id})["statusCode"] == 404
    assert other.call("GET /v1/checks/{checkId}", path={"checkId": "../x"})["statusCode"] == 404
    assert other.call("GET /v1/checks")["json"]["items"] == []


# ------------------------------------------------------------------ answers
def answers(client, check_id, items, key="answers-key-1"):
    return client.post("POST /v1/checks/{checkId}/answers", {"answers": items}, key, path={"checkId": check_id})


def test_answers_recompute_the_assessment_once(app, make_client):
    c = make_client()
    possible = observation([angithi(0.55, active="INACTIVE_VISIBLE")], window=("OBSERVED_OPEN", 0.9), size=("LARGE", 0.9))
    check_id, out, _ = run_check(app, c, [tool_response(possible)])
    qs = out["json"]["assessment"]["questions"]
    assert {q["questionId"] for q in qs} == {"Q_SOURCE_PRESENT", "Q_SOURCE_USE_TONIGHT"}
    done = answers(c, check_id, [{"questionId": "Q_SOURCE_PRESENT", "sourceRef": "S1", "answer": "NO"}])
    view = done["json"]
    assert done["statusCode"] == 200 and view["status"] == "COMPLETE" and view["assessment"]["provisional"] is False
    assert view["assessment"]["coLevel"] == "LOWER_OBSERVED" and view["assessment"]["questions"] == []
    stored = db.get_item("USER#owner1", f"CHECK#{check_id}")
    assert stored["revision"] == 2 and len(stored["answers"]) == 2  # the unanswered question is stored as UNSURE
    assert [a["answer"] for a in stored["answers"] if a["questionId"] == "Q_SOURCE_USE_TONIGHT"] == ["UNSURE"]
    replay = answers(c, check_id, [{"questionId": "Q_SOURCE_PRESENT", "sourceRef": "S1", "answer": "NO"}])
    assert replay["headers"]["Idempotent-Replay"] == "true" and replay["json"] == view
    again = answers(c, check_id, [{"questionId": "Q_SOURCE_PRESENT", "sourceRef": "S1", "answer": "YES"}], "answers-key-2")
    assert again["statusCode"] == 409 and again["json"]["error"]["code"] == "CHECK_STATE_CONFLICT"


def test_unanswered_questions_count_as_unsure(app, make_client):
    c = make_client()
    check_id, out, _ = run_check(app, c, [tool_response(GOOD_OBS)])
    pending = out["json"]["assessment"]["questions"]
    assert [q["questionId"] for q in pending] == ["Q_WINDOW_OPEN_TONIGHT"]
    view = answers(c, check_id, [{"questionId": q["questionId"], "sourceRef": q["sourceRef"], "answer": "UNSURE"}
                                 for q in pending[:1]])["json"]
    assert view["status"] == "COMPLETE" and view["assessment"]["coLevel"] == "CRITICAL"


def test_answers_validation(app, make_client):
    c = make_client()
    possible = observation([angithi(0.55)], window=("OBSERVED_OPEN", 0.9))
    check_id, _, _ = run_check(app, c, [tool_response(possible)])
    out = answers(c, check_id, [{"questionId": "Q_SOURCE_LOCATION", "sourceRef": "S1", "answer": "YES"}], "ans-key-0001")
    assert out["statusCode"] == 422 and out["json"]["error"]["code"] == "ANSWER_NOT_EXPECTED"
    dup = [{"questionId": "Q_SOURCE_PRESENT", "sourceRef": "S1", "answer": "YES"}] * 2
    assert answers(c, check_id, dup, "ans-key-0002")["json"]["error"]["code"] == "VALIDATION_FAILED"
    assert answers(c, check_id, [], "ans-key-0003")["statusCode"] == 400
    assert answers(c, check_id, [{"questionId": "Q_SOURCE_PRESENT", "sourceRef": "S1", "answer": "MAYBE"}],
                   "ans-key-0004")["statusCode"] == 400
    created = create(c, "create-key-9")["json"]["checkId"]
    assert answers(c, created, [{"questionId": "Q_SOURCE_PRESENT", "sourceRef": "S1", "answer": "YES"}],
                   "ans-key-0005")["json"]["error"]["code"] == "CHECK_STATE_CONFLICT"


# ------------------------------------------------------------------ after-fix
def finish_parent(app, c, obs_=GOOD_OBS, **extra):
    check_id, out, _ = run_check(app, c, [tool_response(obs_)], **extra)
    pending = out["json"]["assessment"]["questions"]
    if pending:
        out = answers(c, check_id, [{"questionId": q["questionId"], "sourceRef": q["sourceRef"], "answer": "UNSURE"}
                                    for q in pending], "parent-ans-01")
    assert out["json"]["status"] == "COMPLETE"
    return check_id


def after_fix(c, parent, key="after-fix-key1", declared=()):
    return c.post("POST /v1/checks/{checkId}/after-fix", {"declaredSources": list(declared)}, key, path={"checkId": parent})


def test_after_fix_carries_the_source_and_compares(app, make_client):
    c = make_client()
    parent = finish_parent(app, c)
    made = after_fix(c, parent)
    assert made["statusCode"] == 201 and made["json"]["parentCheckId"] == parent and made["json"]["upload"]
    child = made["json"]["checkId"]
    item = db.get_item("USER#owner1", f"CHECK#{child}")
    assert item["purpose"] == "AFTER_FIX" and item["depth"] == 1 and item["roomUse"] == "SLEEPING"
    assert [f["sourceType"] for f in item["carriedFacts"]] == ["CHARCOAL_ANGITHI"]
    upload("owner1", child)
    app._bedrock = FakeBedrock([tool_response(observation(window=("OBSERVED_OPEN", 0.9)))])
    view = analyze(c, child)["json"]
    assert view["assessment"]["coLevel"] == "CRITICAL" and view["assessment"]["questions"][0]["questionId"] == "Q_SOURCE_REMOVED"
    cmp = view["comparison"]
    assert cmp["parentCheckId"] == parent and cmp["criticalRemaining"] is True and cmp["headlineTextId"] == "TXT_CMP_PROVISIONAL"
    done = answers(c, child, [{"questionId": "Q_SOURCE_REMOVED", "sourceRef": "C1", "answer": "YES"}], "child-ans-0001")["json"]
    assert done["assessment"]["coLevel"] == "LOWER_OBSERVED" and done["comparison"]["headlineTextId"] == "TXT_CMP_LOWER_OBSERVED"
    assert done["comparison"]["levelChange"] == "LOWER"


def test_after_fix_parent_rules(app, make_client, aws):
    c = make_client()
    unfinished = create(c, "unfinished-k-1")["json"]["checkId"]
    for parent in (unfinished, "chk_" + "0" * 26):
        out = after_fix(c, parent, "bad-parent-key")
        assert out["json"]["error"]["code"] in ("PARENT_CHECK_INVALID", "NOT_FOUND")
    assert after_fix(c, unfinished, "bad-parent-ky2")["json"]["error"]["code"] == "PARENT_CHECK_INVALID"
    inconclusive, _, _ = run_check(app, c, [tool_response(observation(usable=False, issues=["TOO_DARK"]))], key="inc-key-0001")
    assert after_fix(c, inconclusive, "bad-parent-ky3")["json"]["error"]["code"] == "PARENT_CHECK_INVALID"
    parent = finish_parent(app, c, key="parent-key-001")
    old = app.now_iso(db.now_epoch() - 13 * 3600)
    db.update_item("USER#owner1", f"CHECK#{parent}", UpdateExpression="SET createdAt = :t", ExpressionAttributeValues={":t": old})
    assert after_fix(c, parent, "bad-parent-ky4")["json"]["error"]["code"] == "PARENT_CHECK_INVALID"
    other = make_client("intruder1")
    assert after_fix(other, parent, "bad-parent-ky5")["statusCode"] == 404


def test_after_fix_chain_depth_is_limited(app, make_client, aws):
    c = make_client()
    parent = finish_parent(app, c)
    db.update_item("USER#owner1", f"CHECK#{parent}", UpdateExpression="SET #d = :d", ExpressionAttributeNames={"#d": "depth"},
                   ExpressionAttributeValues={":d": 5})
    assert after_fix(c, parent)["json"]["error"]["code"] == "PARENT_CHECK_INVALID"
    db.update_item("USER#owner1", f"CHECK#{parent}", UpdateExpression="SET #d = :d", ExpressionAttributeNames={"#d": "depth"},
                   ExpressionAttributeValues={":d": 4})
    assert after_fix(c, parent, "after-fix-key2")["statusCode"] == 201


# ------------------------------------------------------------------ manual
def manual(client, key="manual-key-001", **body):
    base = {"roomUse": "SLEEPING", "declaredSources": ["GAS_HEATER"], "windowOpenTonight": "NO", "sealing": "NO",
            "roomSize": "SMALL"}
    return client.post("POST /v1/checks/manual", {**base, **body}, key)


def test_manual_check(make_client):
    c = make_client()
    out = manual(c)
    view = out["json"]
    assert out["statusCode"] == 201 and view["source"] == "MANUAL" and view["status"] == "COMPLETE"
    assert view["assessment"]["coLevel"] == "CRITICAL" and "CO-C2" in view["assessment"]["firedRules"]
    assert view["timeline"] and view["photoDeletedAt"] is None
    unsure = manual(c, "manual-key-002", windowOpenTonight="UNSURE", roomSize="UNSURE", declaredSources=["GAS_STOVE"])["json"]
    assert unsure["status"] == "COMPLETE" and unsure["assessment"]["questions"] == [] and unsure["assessment"]["provisional"] is False
    only_electric = manual(c, "manual-key-003", declaredSources=["NONE"])["json"]
    assert only_electric["assessment"]["coLevel"] == "LOWER_OBSERVED" and only_electric["timeline"] is None


def test_manual_validation_and_replaces(app, make_client):
    c = make_client()
    assert manual(c, "manual-bad-001", roomSize=None)["statusCode"] == 400
    body = {"roomUse": "SLEEPING", "declaredSources": ["GAS_HEATER"], "windowOpenTonight": "NO", "sealing": "NO"}
    assert c.post("POST /v1/checks/manual", body, "manual-bad-002")["statusCode"] == 400  # roomSize needed without a profile
    profile = {"roomName": "R", "roomUse": "SLEEPING", "sizeClass": "SMALL"}
    assert manual(c, "manual-bad-003", roomProfile=profile)["statusCode"] == 400  # roomSize must be absent with one
    with_profile = c.post("POST /v1/checks/manual", {**body, "roomProfile": profile}, "manual-ok-0001")
    assert with_profile["statusCode"] == 201
    assert manual(c, "manual-bad-004", declaredSources=[])["statusCode"] == 400
    assert manual(c, "manual-bad-005", declaredSources=["NONE", "GAS_HEATER"])["statusCode"] == 400
    failed, out, _ = run_check(app, c, [client_error("ThrottlingException")] * 2, key="failed-key-001")
    assert out["json"]["status"] == "FAILED"
    linked = manual(c, "manual-link-001", replacesCheckId=failed)
    assert linked["statusCode"] == 201
    assert db.get_item("USER#owner1", f"CHECK#{linked['json']['checkId']}")["replacesCheckId"] == failed
    ok_check = manual(c, "manual-link-002")["json"]["checkId"]
    assert manual(c, "manual-link-003", replacesCheckId=ok_check)["statusCode"] == 400
    assert manual(c, "manual-link-004", replacesCheckId="chk_" + "0" * 26)["statusCode"] == 404


# ------------------------------------------------------------------ get, list, delete, timeline
def test_list_get_and_delete(app, make_client):
    c = make_client()
    ids = [manual(c, f"list-key-{i:04d}")["json"]["checkId"] for i in range(3)]
    page = c.call("GET /v1/checks", query={"limit": "2"})["json"]
    assert [i["checkId"] for i in page["items"]] == ids[::-1][:2] and page["nextCursor"]
    rest = c.call("GET /v1/checks", query={"limit": "2", "cursor": page["nextCursor"]})["json"]
    assert [i["checkId"] for i in rest["items"]] == [ids[0]] and rest["nextCursor"] is None
    for query in ({"limit": "0"}, {"limit": "21"}, {"limit": "x"}, {"cursor": "!!"}, {"other": "1"},
                  {"cursor": __import__("base64").urlsafe_b64encode(b"USER#other").decode()}):
        assert c.call("GET /v1/checks", query=query)["statusCode"] == 400, query
    pending = create(c, "list-key-9999")["json"]["checkId"]
    upload("owner1", pending)
    assert c.call("DELETE /v1/checks/{checkId}", path={"checkId": pending})["statusCode"] == 204
    assert not photo_exists("owner1", pending) and db.get_item("USER#owner1", f"CHECK#{pending}") is None
    assert c.call("DELETE /v1/checks/{checkId}", path={"checkId": pending})["statusCode"] == 404
    assert c.call("GET /v1/checks/{checkId}", path={"checkId": ids[0]})["json"]["checkId"] == ids[0]


def test_what_if_timeline(app, make_client):
    c = make_client()
    check_id, out, _ = run_check(app, c, [tool_response(GOOD_OBS)])
    path = {"checkId": check_id}
    stored = out["json"]["timeline"]
    same = c.call("GET /v1/checks/{checkId}/timeline", path=path)["json"]
    assert same == stored
    small = c.call("GET /v1/checks/{checkId}/timeline", path=path, query={"sizeClass": "SMALL", "startLocal": "23:00"})["json"]
    assert small["inputs"]["volumeM3"] == 20.0 and small["inputs"]["startLocal"] == "23:00" and small["inputs"]["horizonMin"] == 420
    dims = c.call("GET /v1/checks/{checkId}/timeline", path=path, query={"lengthM": "3", "widthM": "3"})["json"]
    assert dims["inputs"]["volumeM3"] == 24.3 and dims["inputs"]["volumeSource"] == "DIMENSIONS"
    assert db.get_item("USER#owner1", f"CHECK#{check_id}")["timeline"]["inputs"]["volumeM3"] == stored["inputs"]["volumeM3"]
    for query in ({"sizeClass": "HUGE"}, {"lengthM": "abc"}, {"lengthM": "nan", "widthM": "3"}, {"lengthM": "99", "widthM": "3"},
                  {"startLocal": "25:00"}, {"unknown": "1"}):
        out = c.call("GET /v1/checks/{checkId}/timeline", path=path, query=query)
        assert out["statusCode"] == 400 and out["json"]["error"]["code"] == "VALIDATION_FAILED", query
    no_timeline = manual(c, "tl-key-000001", declaredSources=["NONE"])["json"]["checkId"]
    assert c.call("GET /v1/checks/{checkId}/timeline", path={"checkId": no_timeline})["json"]["error"]["code"] == "CHECK_STATE_CONFLICT"
    assert make_client("intruder1").call("GET /v1/checks/{checkId}/timeline", path=path)["statusCode"] == 404


def test_what_if_rate_limit(app, make_client):
    c = make_client()
    check_id = manual(c)["json"]["checkId"]
    for _ in range(60):
        assert c.call("GET /v1/checks/{checkId}/timeline", path={"checkId": check_id})["statusCode"] == 200
    limited = c.call("GET /v1/checks/{checkId}/timeline", path={"checkId": check_id})
    assert limited["statusCode"] == 429 and limited["json"]["error"]["code"] == "RATE_LIMITED"


# ------------------------------------------------------------------ rooms
RID = "rm_" + "A" * 26


def put_room(client, room_id=RID, key="room-key-0001", **body):
    base = {"roomName": "Back room", "roomUse": "SLEEPING", "sizeClass": "MEDIUM"}
    return client.post("PUT /v1/rooms/{roomId}", {**base, **body}, key, path={"roomId": room_id})


def test_rooms_crud_limit_and_versions(make_client, aws):
    c = make_client()
    created = put_room(c, locationNote="first floor", dimensions={"lengthM": 4, "widthM": 3}, occupants=2)
    room = created["json"]
    assert created["statusCode"] == 200 and room["version"] == 1 and room["derivedSizeClass"] == "MEDIUM"
    assert room["volumeM3"] == 32.4 and room["locationNote"] == "first floor" and room["roomId"] == RID
    stored = db.get_item("USER#owner1", f"ROOM#{RID}")
    assert "first floor" not in str(stored) and stored["locationNoteCipher"]
    assert c.call("GET /v1/rooms")["json"]["items"][0]["locationNote"] == "first floor"
    replay = put_room(c, locationNote="first floor", dimensions={"lengthM": 4, "widthM": 3}, occupants=2)
    assert replay["headers"]["Idempotent-Replay"] == "true"
    stale = put_room(c, key="room-key-0002")  # existing room, no version
    assert stale["statusCode"] == 409 and stale["json"]["error"]["code"] == "CHECK_STATE_CONFLICT"
    updated = put_room(c, key="room-key-0003", version=1, roomName="Renamed")["json"]
    assert updated["version"] == 2 and updated["roomName"] == "Renamed" and updated["volumeM3"] is None
    assert put_room(c, key="room-key-0004", version=1)["json"]["error"]["code"] == "CHECK_STATE_CONFLICT"
    assert put_room(c, key="room-key-0005", version=5)["statusCode"] == 409
    for n in range(4):
        assert put_room(c, "rm_" + chr(66 + n) * 26, f"room-fill-{n:04d}")["statusCode"] == 200
    full = put_room(c, "rm_" + "Z" * 26, "room-fill-9999")
    assert full["statusCode"] == 409 and full["json"]["error"]["code"] == "ROOM_LIMIT_REACHED"
    assert put_room(c, key="room-key-0006", version=2)["statusCode"] == 200  # updating does not need a free slot
    assert c.call("DELETE /v1/rooms/{roomId}", path={"roomId": RID})["statusCode"] == 204
    assert c.call("DELETE /v1/rooms/{roomId}", path={"roomId": RID})["statusCode"] == 404
    assert put_room(c, "rm_" + "Z" * 26, "room-fill-9998")["statusCode"] == 200  # the slot is free again


def test_room_validation_and_bathroom_size(make_client):
    c = make_client()
    def bath(room_id, key, length, width):
        return put_room(c, room_id, key, roomUse="BATHING", sizeClass=None, dimensions={"lengthM": length, "widthM": width})["json"]
    assert (bath(RID, "bath-key-0001", 1.5, 1.5)["derivedSizeClass"], bath(RID.replace("A", "C"), "bath-key-0002", 2, 2)["derivedSizeClass"],
            bath(RID.replace("A", "F"), "bath-key-0003", 2, 3)["derivedSizeClass"]) == ("SMALL", "MEDIUM", "LARGE")
    assert c.call("GET /v1/rooms")["json"]["items"][0]["volumeM3"] == 6.075
    bad_bodies = [{"roomName": ""}, {"roomName": "x" * 41}, {"sizeClass": None}, {"occupants": 0}, {"unknown": 1},
                  {"plannedStartLocal": "25:00"}, {"heatingSources": ["NONE", "GAS_HEATER"]},
                  {"locationNote": "x" * 81}, {"primaryBuddySub": "nobody"}]
    for n, extra in enumerate(bad_bodies):
        assert put_room(c, "rm_" + "D" * 26, f"bad-room-{n:04d}", **extra)["statusCode"] == 400, extra
    assert c.post("PUT /v1/rooms/{roomId}", {"roomName": "R", "roomUse": "SLEEPING", "sizeClass": "SMALL"},
                  "bad-room-id-01", path={"roomId": "not-an-id"})["statusCode"] == 400


def test_saved_room_snapshot_is_immutable_and_buddy_must_be_accepted(app, make_client):
    c = make_client()
    db.put_item({"PK": "USER#owner1", "SK": "CONTACT#buddy1", "role": "BUDDY", "acceptedAt": "x"})
    db.put_item({"PK": "USER#owner1", "SK": "CONTACT#family1", "role": "FAMILY", "acceptedAt": "x"})
    assert put_room(c, key="buddy-key-001", primaryBuddySub="buddy1")["statusCode"] == 200
    assert put_room(c, "rm_" + "E" * 26, "buddy-key-002", primaryBuddySub="family1")["statusCode"] == 400
    made = create(c, "snap-key-0001", roomId=RID)
    check_id = made["json"]["checkId"]
    put_room(c, key="snap-room-0002", version=1, roomName="Changed later", sizeClass="LARGE")
    view = c.call("GET /v1/checks/{checkId}", path={"checkId": check_id})["json"]
    assert view["roomId"] == RID and view["roomProfile"]["roomName"] == "Back room" and view["roomProfile"]["sizeClass"] == "MEDIUM"
    assert create(c, "snap-key-0003", use="BATHING", roomId=RID)["statusCode"] == 400
    assert c.call("DELETE /v1/rooms/{roomId}", path={"roomId": RID})["statusCode"] == 204
    assert c.call("GET /v1/checks/{checkId}", path={"checkId": check_id})["json"]["roomProfile"]["roomName"] == "Back room"


def test_profile_feeds_the_engine_and_the_timeline(app, make_client):
    c = make_client()
    profile = {"roomName": "R", "roomUse": "SLEEPING", "sizeClass": "SMALL", "occupants": 4}
    gas = observation([{**angithi(0.9), "sourceType": "GAS_HEATER"}], window=("OBSERVED_OPEN", 0.9), size=("LARGE", 0.9))
    _, out, _ = run_check(app, c, [tool_response(gas)], roomProfile=profile)
    a = out["json"]["assessment"]
    assert "CO-R8" in a["firedRules"] and "CO-R7" in a["firedRules"]  # profile size SMALL beats vision LARGE
    assert out["json"]["timeline"]["inputs"]["volumeM3"] == 20.0
