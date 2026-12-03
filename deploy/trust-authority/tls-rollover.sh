#!/usr/bin/env bash
set -euo pipefail
umask 077
data="${VL_DATA:-$HOME/.local/share/virtual-learn-trust}"
mode="${1:-}"
[[ "$mode" == --stage || "$mode" == --apply ]] || { echo 'Usage: --stage OR --apply SHA256_NEW_CERT' >&2;exit 2; }
[[ "$data" == /* && -d "$data/keys" && -O "$data" && -f "$data/compose.env" && -f deploy/trust-authority/compose.yml ]] || exit 1
exec 9>"$data/.acl-operator.lock";flock -x 9
keys="$data/keys";stage="$data/tls-rollover"
fp(){ openssl x509 -in "$1" -outform DER | sha256sum | cut -d' ' -f1; }
pair(){ [[ "$(openssl x509 -in "$1" -pubkey -noout)" == "$(openssl pkey -in "$2" -pubout)" ]]; }
port=$(sed -n 's/^VL_PORT=//p' "$data/compose.env");[[ "$port" =~ ^[0-9]{4,5}$ && "$port" -ge 1024 && "$port" -le 65535 ]] || exit 1
health(){ curl --noproxy '*' --silent --fail --max-time 4 --cacert "$1" "https://127.0.0.1:$port/health" >/dev/null; }
pair "$keys/tls.crt" "$keys/tls.key";health "$keys/tls.crt"
if [[ "$mode" == --stage ]]; then
  [[ $# == 1 && ! -e "$stage" && ! -L "$stage" ]] || { echo 'Staging already exists' >&2;exit 1; }
  mkdir -m 700 "$stage";cp "$keys/tls.crt" "$stage/old.crt"
  openssl req -x509 -newkey rsa:2048 -nodes -days 90 -subj /CN=127.0.0.1 -addext subjectAltName=IP:127.0.0.1 -addext 'basicConstraints=critical,CA:FALSE' -addext 'extendedKeyUsage=serverAuth' -keyout "$stage/new.key" -out "$stage/new.crt" 2>/dev/null
  chmod 600 "$stage/new.key";pair "$stage/new.crt" "$stage/new.key"
  openssl verify -CAfile "$stage/new.crt" -verify_ip 127.0.0.1 "$stage/new.crt" >/dev/null
  openssl x509 -in "$stage/new.crt" -checkend 2592000 -noout >/dev/null
  cat "$stage/old.crt" "$stage/new.crt" > "$stage/overlap.pem"
  printf 'ST06_TLS_STAGED old=%s new=%s bundle=%s\n' "$(fp "$stage/old.crt")" "$(fp "$stage/new.crt")" "$stage/overlap.pem"
  exit 0
fi
[[ $# == 2 && "$2" =~ ^[0-9a-f]{64}$ && -d "$stage" && -O "$stage" && ! -L "$stage" ]] || exit 1
[[ "$(fp "$stage/old.crt")" == "$(fp "$keys/tls.crt")" && "$(fp "$stage/new.crt")" == "$2" && "$2" != "$(fp "$keys/tls.crt")" ]] || { echo 'Approval mismatch' >&2;exit 1; }
pair "$stage/new.crt" "$stage/new.key"
openssl verify -CAfile "$stage/new.crt" -verify_ip 127.0.0.1 "$stage/new.crt" >/dev/null
openssl x509 -in "$stage/new.crt" -checkend 604800 -noout >/dev/null
if docker info </dev/null >/dev/null 2>&1; then docker=(docker);else docker=(sudo docker);fi
compose=("${docker[@]}" compose --project-name virtual-learn-trust --env-file "$data/compose.env" -f deploy/trust-authority/compose.yml)
backup=$(mktemp -d "$data/tls-before.XXXXXXXX")
cp -p "$keys/tls.crt" "$keys/tls.key" "$backup/"
replace(){ local tmp;tmp=$(mktemp "$keys/.tls-switch.XXXXXXXX");install -m 600 "$1" "$tmp" && mv -f "$tmp" "$2"; }
wait_health(){ for i in $(seq 1 30);do health "$1" && return 0;sleep 1;done;return 1; }
restore(){
  "${compose[@]}" stop authority </dev/null && replace "$backup/tls.key" "$keys/tls.key" && replace "$backup/tls.crt" "$keys/tls.crt" && "${compose[@]}" start authority </dev/null && wait_health "$backup/tls.crt"
}
# Explicit apply confirms clients have received overlap trust.
if "${compose[@]}" stop authority </dev/null && replace "$stage/new.key" "$keys/tls.key" && replace "$stage/new.crt" "$keys/tls.crt" && "${compose[@]}" start authority </dev/null && wait_health "$stage/overlap.pem" && health "$stage/new.crt" && ! health "$stage/old.crt"; then
  echo "ST06_TLS_ROLLOVER_OK port=$port fingerprint=$2 rollback=$backup"
else
  if restore;then echo ST06_TLS_ROLLBACK_OK >&2;else echo ST06_TLS_ROLLBACK_FAILED >&2;fi
  exit 1
fi
