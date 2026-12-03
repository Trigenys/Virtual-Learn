#!/usr/bin/env bash
# Fails when installed versions differ from security/supply-chain/components.json.
#   verify-installed.sh ENGINE_DIR host
#   verify-installed.sh ENGINE_DIR image IMAGE
# ENGINE_DIR is a reviewed AppFactory checkout providing security-assurance/component-watch.mjs.
set -euo pipefail
engine="${1:?reviewed AppFactory checkout required}"; shift
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
observed="$(bash "$here/observed-versions.sh" "$@")"
mapfile -t pairs <<<"$observed"
exec node "$engine/security-assurance/component-watch.mjs" verify "$here/components.json" "${pairs[@]}"
