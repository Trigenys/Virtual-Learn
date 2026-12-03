#!/usr/bin/env bash
# Authorized host operator; private authority only. Never restarts Auth/Caddy or resets state.
set -euo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
[[ "$(id -u)" != 0 ]] || { echo "Run as non-root operator." >&2; exit 1; }
mode="${1:-}"; [[ "$mode" == --initialize || "$mode" == --update ]] || { echo "Usage: bash deploy/trust-authority/apply-private.sh --initialize|--update" >&2; exit 2; }
data="${VL_DATA:-$HOME/.local/share/virtual-learn-trust}"; envfile="$data/compose.env"
[[ "$data" == /* && "$data" != *$'\n'* && "$data" != *" "* && ! -L "$data" ]] || exit 1
uid="$(id -u)"; gid="$(id -g)"
if [[ "$mode" == --update ]]; then
  [[ -f "$envfile" && ! -L "$envfile" && -O "$envfile" && -f "$data/state/authority.sqlite" && -f "$data/keys/checkpoint.key" && -f "$data/acl.json" ]] || { echo "Existing state/configuration required; no initialization." >&2; exit 1; }
  port=$(sed -n 's/^VL_PORT=//p' "$envfile")
  [[ -z "${VL_PORT:-}" || "$VL_PORT" == "$port" ]] || { echo "Port override conflicts with installed authority." >&2; exit 1; }
  cmp -s <(printf 'VL_UID=%s\nVL_GID=%s\nVL_DATA=%s\nVL_PORT=%s\n' "$uid" "$gid" "$data" "$port") "$envfile" || { echo "Existing configuration mismatch; no changes." >&2; exit 1; }
else port="${VL_PORT:-8794}"; fi
[[ "$port" =~ ^[0-9]{4,5}$ && "$port" -ge 1024 && "$port" -le 65535 ]] || exit 1
export VL_UID="$uid" VL_GID="$gid" VL_DATA="$data" VL_PORT="$port"
command -v openssl >/dev/null; command -v flock >/dev/null
if docker info </dev/null >/dev/null 2>&1; then docker=(docker); else docker=(sudo docker); fi
"${docker[@]}" compose version </dev/null >/dev/null
available=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
(( available >= 600000 )) || { echo 'Insufficient available memory (600 MB required).' >&2; exit 1; }
free=$(df -Pk "$HOME" | awk 'NR==2{print $4}')
(( free >= 3145728 )) || { echo 'At least 3 GiB free disk required.' >&2; exit 1; }
if [[ "$mode" == --initialize ]]; then
  [[ ! -e "$data" && ! -L "$data" ]] || { echo "Existing state: refusing initialization." >&2; exit 1; }
  if ss -ltnH "sport = :$port" | grep -q .; then echo "Port in use." >&2; exit 1; fi
  mkdir -p "$data"; chmod 700 "$data"; mkdir -m 700 "$data/state" "$data/keys"
  for key in checkpoint time; do
    openssl genpkey -algorithm ED25519 -out "$data/keys/$key.key"
    openssl pkey -in "$data/keys/$key.key" -pubout -out "$data/keys/$key.pub"
  done
  openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj /CN=127.0.0.1 -addext subjectAltName=IP:127.0.0.1 -keyout "$data/keys/tls.key" -out "$data/keys/tls.crt" 2>/dev/null
  printf '%s\n' '{"schema":1,"assignments":[]}' > "$data/acl.json"
  printf 'VL_UID=%s\nVL_GID=%s\nVL_DATA=%s\nVL_PORT=%s\n' "$uid" "$gid" "$data" "$port" > "$envfile"
fi
[[ -O "$data" && ! -L "$data/.acl-operator.lock" ]] || exit 1
exec 9>"$data/.acl-operator.lock"; flock -x 9
compose=("${docker[@]}" compose --project-name virtual-learn-trust --env-file "$envfile" -f deploy/trust-authority/compose.yml)
health(){ curl --noproxy "*" --silent --fail --max-time 4 --cacert "$data/keys/tls.crt" "https://127.0.0.1:$port/health" >/dev/null; }
fingerprints(){ sha256sum "$data/keys/checkpoint.pub" "$data/keys/time.pub" "$data/keys/tls.crt" "$data/acl.json" "$envfile"; }
if [[ "$mode" == --update ]]; then
  [[ -n "$("${compose[@]}" ps -q authority </dev/null)" ]] && health || { echo "Existing authority not healthy; recovery required." >&2; exit 1; }
  before=$(fingerprints)
fi
# A build failure leaves the existing running container intact.
"${compose[@]}" build authority </dev/null
if [[ "$mode" == --initialize ]]; then "${compose[@]}" run --rm --no-deps authority --initialize </dev/null; fi
if "${compose[@]}" up -d --no-deps --no-build authority </dev/null; then
  for i in $(seq 1 30); do
    if health; then
      if [[ "$mode" == --update ]]; then
        [[ "$(fingerprints)" == "$before" ]] || break
        printf "ST06_AUTHORITY_UPDATE_VERIFIED port=%s (existing identity and ACL preserved)\n" "$port"
      fi
      printf "PRIVATE_AUTHORITY_READY port=%s (loopback only)\n" "$port"; exit 0
    fi
    sleep 1
  done
fi
# Never silently roll back to an image that might ignore new revocation state.
"${compose[@]}" stop authority </dev/null || true
echo "Health or identity verification failed; authority stopped, preserve state and investigate. No automatic downgrade/reset." >&2
"${compose[@]}" ps -a </dev/null || true
exit 1
