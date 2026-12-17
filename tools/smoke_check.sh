#!/usr/bin/env bash
# Smoke check for the room-check pipeline on bk-dev (build plan 4.3, 5.4).
#
#   tools/smoke_check.sh PRESET_ID [PHOTO.jpg]
#
# PRESET_ID is a preset of bk/presets/demo-presets.2026-12-17.1.json (blueprint 12.12.1: PRE_ANGITHI_ROOM,
# PRE_GEYSER_BATHROOM, PRE_ROOM_HEATER); room profile and declared sources are read from that file. The photo
# defaults to frontend/public/demo/PRESET_ID.jpg. The script creates a check, uploads the photo with the
# presigned POST, calls analyze, prints the result and confirms that the S3 object is gone.
#
# Nothing secret or environment specific lives in this file. Provide, as environment variables:
#   BK_ENV            must be "dev"; anything else (or unset) is refused
#   SMOKE_USERNAME    sign-in name (the email) of the test user, normally owner1
#   SMOKE_PASSWORD    its password (from the team password manager)
#   AWS_PROFILE / AWS_REGION as usual for the aws CLI (credentials for the dev account)
# The API address, user pool, app client and bucket are read from the outputs of the bk-dev stack, so the
# script cannot be pointed at another address by accident. Needs: bash, curl, jq, aws.
#
# Exit codes: 0 all checks passed, 1 a check failed, 2 usage or setup problem.
set -euo pipefail

STACK="bk-dev"
die() { echo "smoke_check: $*" >&2; exit 2; }
fail=0
check() { # check "description" condition-result(0|1)
  if [ "$2" = 0 ]; then echo "  ok    $1"; else echo "  FAIL  $1"; fail=1; fi
}

[ "${BK_ENV:-}" = "dev" ] || die "refusing to run: BK_ENV must be set to dev (got '${BK_ENV:-unset}')"
for tool in curl jq aws; do command -v "$tool" >/dev/null || die "$tool is required"; done
[ -n "${SMOKE_USERNAME:-}" ] && [ -n "${SMOKE_PASSWORD:-}" ] || die "set SMOKE_USERNAME and SMOKE_PASSWORD"

PRESET="${1:-}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PRESETS="$ROOT/backend/layers/shared/python/bk/presets/demo-presets.2026-12-17.1.json"
[ -f "$PRESETS" ] || die "presets file not found: $PRESETS"
ITEM=$(jq -c --arg id "$PRESET" '.items[] | select(.presetId == $id)' "$PRESETS")
[ -n "$ITEM" ] || die "usage: smoke_check.sh PRESET_ID [photo.jpg]; known presets: $(jq -r '[.items[].presetId] | join(", ")' "$PRESETS")"
PROFILE=$(jq -c .roomProfile <<<"$ITEM"); DECLARED=$(jq -c .declaredSources <<<"$ITEM"); USE=$(jq -r .roomProfile.roomUse <<<"$ITEM")
# Only the angithi preset has a fixed expectation (build plan 5.4); for the others the result is whatever the pipeline returns (12.12.1).
EXPECT_LEVEL=""; [ "$PRESET" = PRE_ANGITHI_ROOM ] && EXPECT_LEVEL=CRITICAL

PHOTO="${2:-$ROOT/frontend/public/demo/$PRESET.jpg}"
[ -f "$PHOTO" ] || die "photo not found: $PHOTO"
[ "$(head -c 3 "$PHOTO" | od -An -tx1 | tr -d ' \n')" = "ffd8ff" ] || die "the photo is not a JPEG"
SIZE=$(wc -c <"$PHOTO"); [ "$SIZE" -le 3145728 ] || die "the photo is over 3 MB"

out() { aws cloudformation describe-stacks --stack-name "$STACK" \
  --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue | [0]" --output text; }
API=$(out ApiBaseUrl); POOL=$(out UserPoolId); CLIENT=$(out UserPoolClientId); BUCKET=$(out PhotosBucketName)
for v in "$API" "$POOL" "$CLIENT" "$BUCKET"; do [ -n "$v" ] && [ "$v" != None ] || die "stack $STACK outputs are missing"; done

# Sign in. The dev app client allows ADMIN_USER_PASSWORD_AUTH (template, dev only); no token is printed.
TOKEN=$(aws cognito-idp admin-initiate-auth --user-pool-id "$POOL" --client-id "$CLIENT" \
  --auth-flow ADMIN_USER_PASSWORD_AUTH \
  --auth-parameters "USERNAME=$SMOKE_USERNAME,PASSWORD=$SMOKE_PASSWORD" \
  --query 'AuthenticationResult.IdToken' --output text) || die "sign-in failed"
[ -n "$TOKEN" ] && [ "$TOKEN" != None ] || die "sign-in did not return a token"
PAYLOAD=$(printf '%s' "$TOKEN" | cut -d. -f2 | tr '_-' '/+')
while [ $(( ${#PAYLOAD} % 4 )) -ne 0 ]; do PAYLOAD="$PAYLOAD="; done
SUB=$(printf '%s' "$PAYLOAD" | base64 -d | jq -r .sub)

api() { # api METHOD PATH [BODY]; prints the body, fails on HTTP >= 400 after printing the error code
  local method=$1 path=$2 body=${3:-} resp status
  resp=$(curl -sS -w '\n%{http_code}' -X "$method" "$API$path" -H "Authorization: Bearer $TOKEN" \
    -H "Idempotency-Key: $(cat /proc/sys/kernel/random/uuid)" -H 'Content-Type: application/json' \
    ${body:+--data "$body"})
  status=${resp##*$'\n'}; resp=${resp%$'\n'*}
  if [ "$status" -ge 400 ]; then echo "smoke_check: $method $path -> HTTP $status $(jq -rc '.error.code // "?"' <<<"$resp")" >&2; exit 1; fi
  printf '%s' "$resp"
}

echo "preset $PRESET, photo $(basename "$PHOTO") ($SIZE bytes)"
CREATED=$(api POST /v1/checks "$(jq -nc --arg use "$USE" --argjson d "$DECLARED" --argjson p "$PROFILE" \
  '{roomUse:$use, declaredSources:$d, roomProfile:$p}')")
CHECK_ID=$(jq -r .checkId <<<"$CREATED")
URL=$(jq -r .upload.url <<<"$CREATED")
mapfile -t FIELDS < <(jq -r '.upload.fields | to_entries[] | "-F\n\(.key)=\(.value)"' <<<"$CREATED")
UP=$(curl -sS -o /dev/null -w '%{http_code}' "$URL" "${FIELDS[@]}" -F "file=@$PHOTO;type=image/jpeg")
[ "$UP" = 204 ] || [ "$UP" = 200 ] || { echo "smoke_check: upload returned HTTP $UP" >&2; exit 1; }

START=$(date +%s%3N)
VIEW=$(api POST "/v1/checks/$CHECK_ID/analyze" '{}')
MS=$(( $(date +%s%3N) - START ))

echo "check $CHECK_ID  status $(jq -r .status <<<"$VIEW")  analyze ${MS} ms"
if [ "$(jq -r .status <<<"$VIEW")" = FAILED ]; then echo "failureReason $(jq -r .failureReason <<<"$VIEW")"; fi
echo "coLevel        $(jq -r '.assessment.coLevel // "none"' <<<"$VIEW")  provisional $(jq -r '.assessment.provisional // "-"' <<<"$VIEW")"
echo "firedRules     $(jq -r '(.assessment.firedRules // []) | join(" ")' <<<"$VIEW")"
echo "actionIds      $(jq -r '(.assessment.actionIds // []) | join(" ")' <<<"$VIEW")"
echo "disclaimerIds  $(jq -r '(.assessment.disclaimerIds // []) | join(" ")' <<<"$VIEW")"
echo "questions      $(jq -r '(.assessment.questions // []) | map(.questionId + ":" + (.sourceRef // "-")) | join(" ")' <<<"$VIEW")"
echo "timeline       marker $(jq -r '.timeline.marker.clockLocal // "none"' <<<"$VIEW")  start $(jq -r '.timeline.inputs.startLocal // "none"' <<<"$VIEW")"
echo "photoDeletedAt $(jq -r '.photoDeletedAt // "null"' <<<"$VIEW")"
echo "checks"

STATUS=$(jq -r .status <<<"$VIEW")
check "analyze finished (COMPLETE or NEEDS_CLARIFICATION)" "$([ "$STATUS" = COMPLETE ] || [ "$STATUS" = NEEDS_CLARIFICATION ]; echo $?)"
check "photoDeletedAt is set" "$(jq -e '.photoDeletedAt != null' <<<"$VIEW" >/dev/null; echo $?)"
HEAD=$(aws s3api head-object --bucket "$BUCKET" --key "u/$SUB/$CHECK_ID.jpg" 2>&1 >/dev/null) && gone=1 || gone=1
case "$HEAD" in *"404"*|*"Not Found"*) gone=0 ;; esac  # only a clear "not found" counts; a permission error does not
check "the S3 object no longer exists" "$gone"
check "four disclaimer ids" "$(jq -e '(.assessment.disclaimerIds // []) | length == 4' <<<"$VIEW" >/dev/null; echo $?)"
if [ -n "$EXPECT_LEVEL" ]; then
  check "coLevel is $EXPECT_LEVEL" "$(jq -e --arg l "$EXPECT_LEVEL" '.assessment.coLevel == $l' <<<"$VIEW" >/dev/null; echo $?)"
  check "timeline has a 02:00 marker" "$(jq -e '.timeline.marker.clockLocal == "02:00"' <<<"$VIEW" >/dev/null; echo $?)"
else
  echo "  note  no fixed expectation for $PRESET: the result above is whatever the pipeline returned (12.12.1)"
fi
check "analyze under 8000 ms (NFR-01, one sample; the p50 needs several runs)" "$([ "$MS" -lt 8000 ]; echo $?)"
exit "$fail"
