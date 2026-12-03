#!/usr/bin/env bash
# Install all native Ubuntu dependencies without starting the project.
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "Run: sudo bash setup-ubuntu.sh" >&2
    exit 1
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export DEBIAN_FRONTEND=noninteractive

apt-get update
apt-get install -y \
    iproute2 iptables iputils-ping traceroute tcpdump tshark \
    haproxy wrk curl procps util-linux kmod \
    gcc make libnetfilter-queue-dev libnfnetlink-dev \
    python3 python3-psutil python3-numpy python3-matplotlib \
    python3-pandas python3-flask python3-docx

chmod +x "$ROOT/topology/topo.sh" "$ROOT/topology/impair.sh"
gcc -O2 -o "$ROOT/topology/nfdelay" "$ROOT/topology/nfdelay.c" \
    -lnetfilter_queue -lnfnetlink

# The delay shim compiled above is used automatically if netem is unavailable.
modprobe sch_netem >/dev/null 2>&1 || true

python3 - <<'PY'
import sys
if sys.version_info < (3, 11):
    raise SystemExit("Python 3.11 or newer is required")
import docx
import flask
import matplotlib
import numpy
import pandas
import psutil
print("Python", sys.version.split()[0], "and all Python dependencies are ready")
PY

for cmd in ip iptables tc ping traceroute tcpdump tshark haproxy wrk curl taskset; do
    command -v "$cmd" >/dev/null || { echo "Missing command: $cmd" >&2; exit 1; }
done

printf '\nUbuntu setup complete; the project has not been started.\n'
printf 'Before running it, enter: ulimit -n 65536\n'
