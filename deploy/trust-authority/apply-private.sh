#!/usr/bin/env bash
# Explicitly launched by an authorized host operator. Private staging only, never touches Auth/Caddy.
set -euo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
[[ "$(id -u)" != 0 ]] || { echo 'Run as non-root operator.' >&2; exit 1; }
mode="${1:-}"; [[ "$mode" == --initialize || "$mode" == --update ]] || { echo 'Usage: bash deploy/trust-authority/apply-private.sh --initialize|--update' >&2; exit 1; }
data="${VL_DATA:-$HOME/.local/share/virtual-learn-trust}"
port="${VL_PORT:-8794}"
[[ "$data" == /* && "$data" != *$'\n'* && "$data" != *' '* && "$port" =~ ^[0-9]+$ && "$port" -ge 1024 && "$port" -le 65535 ]] || exit 1
command -v openssl >/dev/null
if docker info >/dev/null 2>&1; then docker=(docker); else docker=(sudo docker); fi
"${docker[@]}" compose version >/dev/null
available=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
(( available >= 600000 )) || { echo 'Insufficient available memory (600 MB required).' >&2; exit 1; }
space=$(df -Pk "$HOME" | awk 'NR==2{print $4}')
(( space >= 3145728 )) || { echo 'At least 3 GiB free disk required.' >&2; exit 1; }
if [[ "$mode" == --initialize ]]; then
  [[ ! -e "$data" && ! -L "$data" ]] || { echo 'Existing state: refusing initialization.' >&2; exit 1; }
  if ss -ltnH "sport = :$port" | grep -q .; then echo 'Port in use.' >&2; exit 1; fi
  mkdir -p "$data"; chmod 700 "$data"
  mkdir -m 700 "$data/state" "$data/keys"
  for key in checkpoint time; do
    openssl genpkey -algorithm ED25519 -out "$data/keys/$key.key"
    openssl pkey -in "$data/keys/$key.key" -pubout -out "$data/keys/$key.pub"
  done
  openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj /CN=127.0.0.1 -addext subjectAltName=IP:127.0.0.1 -keyout "$data/keys/tls.key" -out "$data/keys/tls.crt" 2>/dev/null
  printf '%s\n' '{"schema":1,"assignments":[]}' > "$data/acl.json"
else
  [[ -f "$data/state/authority.sqlite" && -f "$data/keys/checkpoint.key" && -f "$data/acl.json" ]] || { echo 'State/keys absent: recovery required.' >&2; exit 1; }
fi
envfile="$data/compose.env"
printf 'VL_UID=%s\nVL_GID=%s\nVL_DATA=%s\nVL_PORT=%s\n' "$(id -u)" "$(id -g)" "$data" "$port" > "$envfile"
compose=("${docker[@]}" compose --project-name virtual-learn-trust --env-file "$envfile" -f deploy/trust-authority/compose.yml)
"${compose[@]}" build
if [[ "$mode" == --initialize ]]; then "${compose[@]}" run --rm --no-deps authority --initialize; fi
"${compose[@]}" up -d --no-deps authority
for i in $(seq 1 30); do
  if curl --silent --fail --cacert "$data/keys/tls.crt" "https://127.0.0.1:$port/health" >/dev/null; then
    printf 'PRIVATE_AUTHORITY_READY port=%s (loopback only; no operator grants)\n' "$port"; exit 0
  fi
  sleep 1
done
echo 'Health failed; inspect container status. Do not reset state.' >&2
"${compose[@]}" ps
exit 1
