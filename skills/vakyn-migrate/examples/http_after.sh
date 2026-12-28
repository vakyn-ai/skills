#!/usr/bin/env sh
# AFTER: the same call to VAKYN Cloud. Base URL, key and model come from the environment, so
# switching back to the old service is a config change:
#   VAKYN_API_KEY=vk_...                  (from vakyn.com/console/keys; never in the script)
#   VAKYN_BASE_URL=https://api.vakyn.com  (optional; root, no /v1)
#   VAKYN_MODEL=                          (optional; vakyn-2 pins the version; left out,
#                                          vakyn-latest answers)
# Usage: sh http_after.sh [request.json]   (default: bike-desk.request.json next to this script)
set -eu
BASE="${VAKYN_BASE_URL:-https://api.vakyn.com}"
MODEL="${VAKYN_MODEL:-}"
BODY="${1:-$(dirname "$0")/bike-desk.request.json}"
: "${VAKYN_API_KEY:?set VAKYN_API_KEY}"

# Put the configured model into the body when one is set, then send. -D keeps the response
# headers so the x-vakyn-request-id can be logged.
python3 -c 'import json,sys; b=json.load(open(sys.argv[1])); b.update({"model": sys.argv[2]} if sys.argv[2] else {}); print(json.dumps(b))' "$BODY" "$MODEL" |
  curl -sS --fail-with-body -D /dev/stderr "$BASE/v1/systemone" \
    -H "Authorization: Bearer $VAKYN_API_KEY" \
    -H "Content-Type: application/json" \
    --data-binary @-
echo
