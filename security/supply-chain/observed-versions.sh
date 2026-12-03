#!/usr/bin/env bash
# Prints the installed versions of declared components as id=version pairs,
# for `component-watch.mjs verify`. Ids match security/supply-chain/components.json.
#   observed-versions.sh host          CI runner (Ubuntu 24.04 or Windows)
#   observed-versions.sh image IMAGE   trust-authority image
set -euo pipefail

fail() { echo "observed-versions: $*" >&2; exit 1; }

case "${1:-}" in
  host)
    py="${PYTHON:-python}"
    case "$(uname -s)" in
      MINGW*|MSYS*|CYGWIN*) host_os=windows ;;
      Linux) host_os=linux ;;
      *) fail "unsupported host $(uname -s)" ;;
    esac
    out=("nodejs=$(node -p process.versions.node)" "cpython-ci-$host_os=$("$py" -c 'import platform; print(platform.python_version())')")
    py_sqlite="$("$py" -c 'import sqlite3; print(sqlite3.sqlite_version)')"
    case "$host_os" in
      windows)
        out+=("sqlite-cpython-windows=$py_sqlite") ;;
      linux)
        # shellcheck disable=SC1091
        . /etc/os-release
        # The declared Ubuntu release is the OSV ecosystem of the inventory's ubuntu-sqlite3 entry.
        declared="$(node -p "require(process.argv[1]).components.find(c => c.id === 'ubuntu-sqlite3').osv.ecosystem.split(':')[1]" "$(cd "$(dirname "$0")" && pwd)/components.json")"
        [ "$ID:$VERSION_ID" = "ubuntu:$declared" ] || fail "runner is $ID $VERSION_ID; the inventory declares Ubuntu $declared packages"
        # Not installed is an empty answer, not a failure (swtpm and tpm2-tools are optional).
        deb() { { dpkg-query -W -f='${Status}|${Version}' "$1" 2>/dev/null || true; } | sed -n 's/^install ok installed|//p'; }
        sqlite="$(deb libsqlite3-0)"
        [ -n "$sqlite" ] || fail "libsqlite3-0 is not installed"
        # setup-python links the system library on Linux: the declared package is what Python runs.
        [ "${sqlite%%-*}" = "$py_sqlite" ] || fail "Python uses SQLite $py_sqlite, not the system libsqlite3-0 $sqlite"
        out+=("ubuntu-sqlite3=$sqlite")
        for pkg in swtpm tpm2-tools; do
          v="$(deb "$pkg")"
          if [ -n "$v" ]; then out+=("ubuntu-$pkg=$v"); fi
        done ;;
    esac ;;
  image)
    image="${2:?image reference required}"
    out=("nodejs=$(docker run --rm --entrypoint node "$image" -p process.versions.node)")
    while IFS='=' read -r pkg version; do
      case "$pkg" in
        python3.13) out+=("debian-python3.13=$version") ;;
        libsqlite3-0) out+=("debian-sqlite3=$version") ;;
        openssl) out+=("debian-openssl=$version") ;;
        tpm2-tools) out+=("debian-tpm2-tools=$version") ;;
        libtss2-esys-3.0.2-0t64) out+=("debian-tpm2-tss=$version") ;;
      esac
    done < <(docker run --rm --entrypoint dpkg-query "$image" -W -f='${Package}=${Version}\n' python3.13 libsqlite3-0 openssl tpm2-tools libtss2-esys-3.0.2-0t64)
    [ "${#out[@]}" -eq 6 ] || fail "expected 6 image components, observed ${#out[@]}" ;;
  *) fail "usage: observed-versions.sh host | image IMAGE" ;;
esac
printf '%s\n' "${out[@]}"
