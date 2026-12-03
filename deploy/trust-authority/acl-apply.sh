#!/usr/bin/env bash
# Execute from the existing deployed release directory, as its owner. No build/init.
set -euo pipefail
umask 077
[[ $# == 7 && ( "$1" == --plan || "$1" == --apply ) && ( "$2" == grant || "$2" == revoke ) ]] || { echo "Usage: bash $0 --plan|--apply grant|revoke SUB ORG DEVICE REPOSITORY EPOCH" >&2; exit 2; }
mode="$1"; action="$2"; shift 2
for value in "$@"; do [[ "$value" =~ ^[a-zA-Z0-9._-]{1,128}$ ]] || { echo 'Invalid exact identifier' >&2; exit 2; }; done
data="$HOME/.local/share/virtual-learn-trust"
acl="$data/acl.json"
[[ -f "$acl" && ! -L "$acl" && -O "$acl" && -f "$data/compose.env" && -f deploy/trust-authority/compose.yml ]] || { echo 'Unexpected deployed paths' >&2; exit 1; }
exec 9>"$data/.acl-operator.lock"
flock -x 9
if docker info </dev/null >/dev/null 2>&1; then docker=(docker); else docker=(sudo docker); fi
compose=("${docker[@]}" compose --project-name virtual-learn-trust --env-file "$data/compose.env" -f deploy/trust-authority/compose.yml)
port=$(sed -n 's/^VL_PORT=//p' "$data/compose.env")
[[ "$port" =~ ^[0-9]{4,5}$ && "$port" -ge 1024 && "$port" -le 65535 ]] || exit 1
cid=$("${compose[@]}" ps -q authority </dev/null)
[[ -n "$cid" ]] || { echo 'Authority absent; no changes' >&2; exit 1; }
source=$("${docker[@]}" inspect --format '{{range .Mounts}}{{if eq .Destination "/data/acl.json"}}{{.Source}}{{end}}{{end}}' "$cid" </dev/null)
[[ "$source" == "$(realpath "$acl")" ]] || { echo 'Unexpected ACL mount' >&2; exit 1; }
health() { curl --fail --silent --max-time 4 --cacert "$data/keys/tls.crt" "https://127.0.0.1:$port/health" >/dev/null; }
health
candidate=$(mktemp "$data/.acl-plan.XXXXXXXX");trap 'rm -f "$candidate"' EXIT
python3 - "$acl" "$candidate" "$action" "$@" <<'PY'
import json,os,re,sys,stat
from pathlib import Path
source,out,action,*values=sys.argv[1:]
p=Path(source)
st=p.lstat()
if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:raise SystemExit("Unexpected ACL permissions")
raw=p.read_bytes()
if len(raw)>65536:raise SystemExit("ACL too large")
def unique(pairs):
    d={}
    for k,v in pairs:
        if k in d:raise ValueError("duplicate member")
        d[k]=v
    return d
obj=json.loads(raw,object_pairs_hook=unique)
keys=("sub","org","device","repository","epoch")
def valid(v):return isinstance(v,str) and re.fullmatch(r"[A-Za-z0-9._-]{1,128}",v)
if type(obj) is not dict or set(obj)!={"schema","assignments"} or type(obj["schema"]) is not int or obj["schema"]!=1 or type(obj["assignments"]) is not list:raise SystemExit("Invalid ACL")
rows=set()
for row in obj["assignments"]:
    if type(row) is not dict or set(row)!=set(keys) or not all(valid(row[k]) for k in keys):raise SystemExit("Invalid assignment")
    tup=tuple(row[k] for k in keys)
    if tup in rows:raise SystemExit("Duplicate assignment")
    rows.add(tup)
before=len(rows);entry=tuple(values)
if len(entry)!=5 or not all(map(valid,entry)):raise SystemExit("Invalid target")
if action=="grant":rows.add(entry)
elif action=="revoke":rows.discard(entry)
else:raise SystemExit("Invalid action")
data=(json.dumps({"schema":1,"assignments":[dict(zip(keys,row)) for row in sorted(rows)]},sort_keys=True,separators=(",",":"))+"\n").encode()
if len(data)>65536:raise SystemExit("ACL too large")
with open(out,"wb") as f:f.write(data);f.flush();os.fsync(f.fileno())
print("ACL_PLAN",action,"assignments_before",before,"assignments_after",len(rows))
PY
[[ "$mode" == --apply ]] || exit 0
host_before=$(sha256sum "$acl" | cut -d' ' -f1)
wanted=$(sha256sum "$candidate" | cut -d' ' -f1)
container_hash() { "${compose[@]}" exec -T authority python3 -c 'import hashlib;print(hashlib.sha256(open("/data/acl.json","rb").read()).hexdigest())' </dev/null; }
if [[ "$host_before" == "$wanted" && "$(container_hash)" == "$wanted" ]]; then echo 'ST06_ACL_ACTIVE (unchanged)';exit 0;fi
backup=$(mktemp "$data/acl.json.before.XXXXXXXX")
cp -p "$acl" "$backup"
# Atomic replacement on host; force recreation is necessary for the file bind mount.
mv -f "$candidate" "$acl"
check() {
  "${compose[@]}" up -d --no-build --no-deps --force-recreate authority </dev/null || return 1
  for i in $(seq 1 30); do
    if health && [[ "$(container_hash 2>/dev/null)" == "$1" ]]; then return 0;fi
    sleep 1
  done
  return 1
}
if check "$wanted"; then printf 'ST06_ACL_ACTIVE port=%s backup=%s\n' "$port" "$(basename "$backup")";exit 0;fi
echo 'ACL activation failed; restoring previous ACL' >&2
rollback=$(mktemp "$data/.acl-rollback.XXXXXXXX")
cp -p "$backup" "$rollback";mv -f "$rollback" "$acl"
if check "$host_before"; then echo 'ACL_ROLLBACK_VERIFIED' >&2;else echo 'ACL_ROLLBACK_NOT_VERIFIED: investigate, do not reset authority' >&2;fi
exit 1
