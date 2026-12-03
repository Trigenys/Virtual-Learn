#!/usr/bin/env bash
# Existing Linux host only. Default audit is read-only. No global restart, build, prune or secret creation.
set -euo pipefail
umask 077
mode="${1:---audit}"
shift || true
data="${VL_DATA:-$HOME/.local/share/virtual-learn-trust}"
[[ "$data" == "$HOME/.local/share/virtual-learn-trust" ]] || { echo 'Unexpected state path; refusing' >&2;exit 1; }
if docker info </dev/null >/dev/null 2>&1; then d=(docker); elif sudo -n docker info </dev/null >/dev/null 2>&1;then d=(sudo -n docker);else echo 'No authorized Docker access' >&2;exit 1;fi
dkr(){ "${d[@]}" "$@" </dev/null; }
audit(){
  printf '\n=== RESOURCE / OOM AUDIT (read-only) ===\n'
  date -u; uptime; free -m; df -h "$data" /var/lib/docker 2>/dev/null || df -h "$HOME"
  printf '\n=== Pressure (if supported) ===\n'
  for x in cpu memory io;do if [[ -r /proc/pressure/$x ]];then printf '%s\n' "$x";cat "/proc/pressure/$x";fi;done
  printf '\n=== Current containers / memory ===\n'
  dkr ps -a --format '{{.Names}}  {{.Status}}  {{.Image}}'
  timeout 15 "${d[@]}" stats --no-stream --format '{{.Name}}  {{.MemUsage}}  {{.MemPerc}}  {{.CPUPerc}}' </dev/null || echo 'Docker stats unavailable'
  while IFS= read -r cid;do
    [[ -n "$cid" ]] || continue
    dkr inspect --format '{{.Name}} oom={{.State.OOMKilled}} exit={{.State.ExitCode}} restarts={{.RestartCount}} limit_bytes={{.HostConfig.Memory}} cpu_nano={{.HostConfig.NanoCpus}}' "$cid"
  done < <(dkr ps -aq)
  printf '\n=== Kernel OOM evidence: current + preceding boot ===\n'
  for boot in 0 -1;do
    printf 'boot %s\n' "$boot"
    if sudo -n journalctl -k -b "$boot" --no-pager -o short-iso -n 4000 >/dev/null 2>&1;then
      sudo -n journalctl -k -b "$boot" --no-pager -o short-iso -n 4000 | grep -Ei 'oom-kill|out of memory|killed process|memory cgroup out of memory|oom_reaper' || true
    elif journalctl -k -b "$boot" --no-pager -o short-iso -n 4000 >/dev/null 2>&1;then
      journalctl -k -b "$boot" --no-pager -o short-iso -n 4000 | grep -Ei 'oom-kill|out of memory|killed process|memory cgroup out of memory|oom_reaper' || true
    else echo 'Journal unavailable (permissions or retention)';fi
  done
  printf '\n=== Recent Docker OOM events (bounded, may not survive reboot) ===\n'
  timeout 12 "${d[@]}" events --since 48h --until "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --filter type=container --filter event=oom --format '{{.Time}} {{.Actor.ID}} {{index .Actor.Attributes "name"}}' </dev/null || true
  echo 'AUDIT_COMPLETE: evidence only; absence of a log is not proof that OOM did not occur.'
}
if [[ "$mode" == --audit ]];then [[ $# == 0 ]] || exit 2;audit;exit 0;fi
[[ "$mode" == --plan || "$mode" == --apply ]] || { echo 'Usage: vps-ops.sh --audit | --plan BUNDLE | --apply BUNDLE INCIDENT_ID' >&2;exit 2; }
[[ "$(id -u)" != 0 ]] || { echo 'Run as existing non-root fleet operator' >&2;exit 1; }
[[ ( "$mode" == --plan && $# == 1 ) || ( "$mode" == --apply && $# == 2 ) ]] || exit 2
bundle=$(realpath "$1");[[ -d "$bundle" ]] || exit 1
incident="${2:-}"
envfile="$data/compose.env"
[[ -d "$data" && -O "$data" && ! -L "$data" && -f "$envfile" && ! -L "$envfile" && -f "$data/state/authority.sqlite" && -f "$data/keys/checkpoint.key" && -f "$data/keys/tls.crt" && -f "$data/acl.json" ]] || { echo 'Existing authority state required; no initialization' >&2;exit 1; }
port=$(sed -n 's/^VL_PORT=//p' "$envfile")
[[ "$port" == 8797 ]] || { echo 'Unexpected installed host port; refusing drift' >&2;exit 1; }
cmp -s <(printf 'VL_UID=%s\nVL_GID=%s\nVL_DATA=%s\nVL_PORT=%s\n' "$(id -u)" "$(id -g)" "$data" "$port") "$envfile" || { echo 'Installed environment mismatch' >&2;exit 1; }
export VL_UID="$(id -u)" VL_GID="$(id -g)" VL_DATA="$data" VL_PORT="$port"
# Verify all bundled bytes against the manifest from the authenticated, successful CI run.
# The operator retrieves the bundle with gh run download; a checksum alone is not a trust root.
mapfile -t release < <(python3 - "$bundle" <<'PY'
import hashlib,json,re,sys,pathlib,stat
p=pathlib.Path(sys.argv[1])
def req(x):
    if not x:raise SystemExit("Invalid release bundle")
def digest(f):
    h=hashlib.sha256()
    with f.open("rb") as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()
req((p/"release.json").stat().st_size<=8192 and not (p/"release.json").is_symlink())
m=json.loads((p/"release.json").read_text())
req(set(m)=={"schema","revision","run_id","image","image_id","bytes_unpacked","files"} and m["schema"]==1)
rev=m["revision"];req(re.fullmatch(r"[0-9a-f]{40}",rev))
req(type(m["run_id"]) is str and m["run_id"].isdigit())
req(m["image"]=="virtual-learn-trust-authority:git-"+rev and re.fullmatch(r"sha256:[0-9a-f]{64}",m["image_id"]))
req(type(m["bytes_unpacked"]) is int and 0<m["bytes_unpacked"]<=2*1024**3)
req(set(m["files"])=={"authority.tar.gz","compose.prebuilt.yml","vps-ops.sh","authority_backup.py","virtual-learn-trust-backup.service","virtual-learn-trust-backup.timer","tls-rollover.sh"})
for name,expected in m["files"].items():
    f=p/name;req(stat.S_ISREG(f.lstat().st_mode) and re.fullmatch(r"[0-9a-f]{64}",expected) and digest(f)==expected)
print(rev);print(m["image"]);print(m["image_id"]);print(m["bytes_unpacked"]);print(m["run_id"])
PY
)
[[ "${#release[@]}" == 5 ]] || exit 1
revision="${release[0]}";export VL_IMAGE="${release[1]}";image_id="${release[2]}";unpacked="${release[3]}"
# Compose interpolation must not depend on exported variables surviving sudo.
compose_env=$(mktemp /tmp/vl-compose-env.XXXXXXXX)
trap 'rm -f -- "$compose_env"' EXIT
cat "$envfile" > "$compose_env"
printf 'VL_IMAGE=%s\n' "$VL_IMAGE" >> "$compose_env"
compose=("${d[@]}" compose --project-name virtual-learn-trust --env-file "$compose_env" -f "$bundle/compose.prebuilt.yml")
health(){ curl --noproxy '*' --fail --silent --max-time 4 --cacert "$data/keys/tls.crt" "https://127.0.0.1:$port/health" >/dev/null; }
fingerprints(){ sha256sum "$data/keys/checkpoint.pub" "$data/keys/time.pub" "$data/keys/tls.crt" "$data/acl.json" "$envfile"; }
cid=$("${compose[@]}" ps -q authority </dev/null)
[[ -n "$cid" && "$(dkr inspect --format '{{.State.Running}}' "$cid")" == true ]] && health || { echo 'Existing authority must be healthy' >&2;exit 1; }
# Check the actual live container, not just the desired file. No accidental port or mount migration.
dkr inspect --format '{{json .HostConfig}}' "$cid" | python3 -c 'import json,sys;x=json.load(sys.stdin);assert x["Memory"]==384*1024*1024 and x["NanoCpus"]==750000000 and x["PidsLimit"]==64 and x["ReadonlyRootfs"] and "ALL" in x["CapDrop"] and x["PortBindings"]=={"8794/tcp":[{"HostIp":"127.0.0.1","HostPort":"8797"}]}, "live security/resource drift"'
dkr inspect --format '{{json .Mounts}}' "$cid" | python3 -c 'import json,sys,pathlib;d=pathlib.Path(sys.argv[1]);m={x["Destination"]:(x["Source"],x["RW"]) for x in json.load(sys.stdin)};assert all(m.get(k)==v for k,v in {"/data/state":(str(d/"state"),True),"/data/keys":(str(d/"keys"),False),"/data/acl.json":(str(d/"acl.json"),False)}.items()),"live mount drift"' "$data"
old_id=$(dkr inspect --format '{{.Image}}' "$cid")
printf 'PLAN revision=%s CI_run=%s current=%s target=%s port=%s\n' "$revision" "${release[4]}" "$old_id" "$image_id" "$port"
resources(){
  local mem root freeb need
  mem=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
  [[ "$mem" =~ ^[0-9]+$ ]] && ((mem>=600000)) || { echo 'BLOCKED: less than 600 MB available RAM' >&2;return 1; }
  root=$(dkr info --format '{{.DockerRootDir}}')
  freeb=$(df -PB1 "$root" | awk 'NR==2{print $4}')
  need=$((unpacked*2+3*1024*1024*1024))
  [[ "$freeb" =~ ^[0-9]+$ ]] && ((freeb>=need)) || { echo "BLOCKED: Docker disk needs $need bytes free" >&2;return 1; }
  # A recent active restart is a reason to inspect, not to modify other containers.
  echo "RESOURCE_GATE_OK memory_kib=$mem disk_free_bytes=$freeb"
}
resources
if [[ "$mode" == --plan ]];then echo 'PLAN_OK (no changes); apply requires reviewed OOM incident and existing backup configuration';exit 0;fi
[[ "$incident" =~ ^[A-Za-z0-9._-]{1,128}$ ]] || { echo 'Reviewed OOM incident identifier required' >&2;exit 1; }
# Back up using the existing approved public GPG key and external remote. Never source config as shell.
cfg="$HOME/.config/virtual-learn-trust/backup.env"
[[ -f "$cfg" && ! -L "$cfg" && -O "$cfg" ]] || { echo 'BLOCKED: existing approved offsite backup configuration required' >&2;exit 1; }
[[ "$(stat -c %a "$cfg")" == 600 ]] || { echo 'Backup config must be 0600' >&2;exit 1; }
python3 - "$cfg" "$bundle/authority_backup.py" "$data" <<'PY'
import pathlib,sys,subprocess
path,script,data=sys.argv[1:]
keys={"VL_DATA":"--data","VL_BACKUP_OUTPUT":"--output","VL_GPG_HOME":"--gnupg-home","VL_GPG_RECIPIENT":"--recipient","VL_RCLONE_CONFIG":"--rclone-config","VL_BACKUP_REMOTE":"--remote"}
cfg={}
for line in pathlib.Path(path).read_text().splitlines():
    if not line or line.startswith("#"):continue
    k,sep,v=line.partition("=")
    if not sep or k not in keys or k in cfg or not v or v.strip()!=v or any(c in v for c in "'\"\r\n"):raise SystemExit("Invalid literal backup configuration")
    cfg[k]=v
if set(cfg)!=set(keys) or cfg["VL_DATA"]!=data:raise SystemExit("Backup scope mismatch")
args=[sys.executable,script]
for k,flag in keys.items():args.extend([flag,cfg[k]])
subprocess.run(args,check=True,stdin=subprocess.DEVNULL,timeout=600)
PY
# Backup script takes same lock; acquire only after backup, and recheck preconditions.
[[ ! -L "$data/.acl-operator.lock" ]] || exit 1
exec 9>"$data/.acl-operator.lock";flock -n 9
health;resources
[[ "$cid" == "$("${compose[@]}" ps -q authority </dev/null)" && "$old_id" == "$(dkr inspect --format '{{.Image}}' "$cid")" ]] || { echo 'Container changed since plan; retry audit' >&2;exit 1; }
before=$(fingerprints)
if [[ "$old_id" == "$image_id" ]];then echo 'ST06_PREBUILT_ALREADY_ACTIVE';exit 0;fi
# No build, registry pull or additional running container; load the tested archive at low I/O priority.
if command -v ionice >/dev/null;then gzip -dc "$bundle/authority.tar.gz" | ionice -c3 nice -n 10 "${d[@]}" load;else gzip -dc "$bundle/authority.tar.gz" | nice -n 10 "${d[@]}" load;fi
[[ "$(dkr image inspect --format '{{.Id}}' "$VL_IMAGE")" == "$image_id" ]] || { echo 'Image ID mismatch; no replacement' >&2;exit 1; }
resources
# Existing identity and mounts are preserved. New image is never rebuilt or pulled.
if "${compose[@]}" up -d --no-deps --no-build --pull never authority </dev/null;then
  for i in $(seq 1 30);do
    if health && [[ "$(fingerprints)" == "$before" ]] && [[ "$(dkr inspect --format '{{.Image}}' "$("${compose[@]}" ps -q authority </dev/null)")" == "$image_id" ]];then
      echo "ST06_PREBUILT_UPDATE_VERIFIED revision=$revision port=$port incident=$incident"
      exit 0
    fi
    sleep 1
  done
fi
# Never downgrade a registry that may have new revocation state. Only this service is stopped.
"${compose[@]}" stop authority </dev/null || true
echo 'UPDATE_NOT_VERIFIED: authority stopped; preserve DB, keys, old image and backup; no global restart or automatic rollback' >&2
exit 1
