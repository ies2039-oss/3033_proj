#!/usr/bin/env bash
# Owner only. Rotate the invitation on every deployment.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
days=${1:-7}
[[ $days =~ ^([1-9]|[12][0-9]|30)$ ]] || { echo 'Choose 1 to 30 days.' >&2; exit 1; }
worker=(npx --yes wrangler@4)
"${worker[@]}" deploy
code=$(openssl rand -hex 32)
printf '%s' "$code" | "${worker[@]}" secret put REVIEW_CODE
"${worker[@]}" secret put GROQ_API_KEY
printf '%s' "$(( $(date +%s) + days * 86400 ))" | "${worker[@]}" secret put EXPIRES_AT
printf 'Send privately using the workers.dev URL printed above followed by #%s\n' "$code"
