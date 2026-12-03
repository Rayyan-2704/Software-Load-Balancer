#!/usr/bin/env bash
# Remaining privileged setup for the native (no-container) Fedora testbed.
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "Run this script with: sudo bash setup-fedora.sh" >&2
    exit 1
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WRK_BUILT="/tmp/opencode/lb-wrk-420/wrk"

# wrk is not packaged in the enabled Fedora repositories. Use the build already
# verified during setup; rebuild from the official source only if it is absent.
if ! command -v wrk >/dev/null 2>&1; then
    build_dir=""
    if [[ ! -x "$WRK_BUILT" ]]; then
        build_dir="$(mktemp -d /tmp/lb-wrk-build.XXXXXX)"
        trap 'rm -rf -- "$build_dir"' EXIT
        git clone --depth 1 --branch 4.2.0 https://github.com/wg/wrk.git "$build_dir/wrk"
        make -C "$build_dir/wrk" -j"$(nproc)"
        WRK_BUILT="$build_dir/wrk/wrk"
    fi
    install -m 0755 "$WRK_BUILT" /usr/local/bin/wrk
fi

# Fedora ships netem in kernel-modules-extra, already installed on this host.
modprobe sch_netem

for cmd in ip iptables tc ping traceroute tcpdump tshark haproxy wrk curl taskset; do
    command -v "$cmd" >/dev/null || { echo "Missing command: $cmd" >&2; exit 1; }
done
[[ -x "$ROOT/topology/topo.sh" ]]
[[ -x "$ROOT/topology/impair.sh" ]]
[[ -x "$ROOT/topology/nfdelay" ]]
python3 -c 'import psutil, matplotlib, pandas, flask, numpy'

wrk_version="$(wrk -v 2>&1 || true)"
printf '\nSetup complete. %s\n' "${wrk_version%%$'\n'*}"
printf 'No containers are required. The project has not been started.\n'
