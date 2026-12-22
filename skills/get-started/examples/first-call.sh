#!/bin/sh
# Send first-call.request.json to VAKYN Cloud (VAKYN_BASE_URL overrides the address).
# Needs VAKYN_API_KEY in the environment. With jq installed, prints one line per answer:
# extract shows the value and the text it was read from, estimate the value and its 80% range.
response=$(curl -sS "${VAKYN_BASE_URL:-https://api.vakyn.com}/v1/systemone" \
  -H "Authorization: Bearer $VAKYN_API_KEY" \
  -H "Content-Type: application/json" \
  --data @"$(dirname "$0")/first-call.request.json")
if command -v jq >/dev/null 2>&1 && printf '%s' "$response" | jq -e .answers >/dev/null 2>&1; then
  printf '%s' "$response" | jq -r '.answers |
    "outage : \(.outage.noul)",
    "team   : \(.team.choice) \(.team.confidence)",
    "urgency: \(.urgency.score)",
    "demo   : \(.demo_time.value) \(.demo_time.confidence) cited: \(.demo_time.citation.text)",
    "people : \(.people_affected.value) (80% range \(.people_affected.low) to \(.people_affected.high) \(.people_affected.unit))"'
else
  printf '%s\n' "$response"
fi
