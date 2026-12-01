"""Shared constants: addresses, backend capacities and the systems under test."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN = "/tmp/lbproj"           # pid files, logs, sockets of the running services
RAW = os.path.join(ROOT, "results", "raw")
PCAP = os.path.join(ROOT, "results", "pcap")

# Deliberately unequal backends. Capacity ~= workers / delay (requests per second).
BACKENDS = [
    {"name": "b1", "ip": "10.10.3.11", "port": 8000, "delay_ms": 5,  "workers": 64},  # fast, ~12800 req/s
    {"name": "b2", "ip": "10.10.3.12", "port": 8000, "delay_ms": 10, "workers": 32},  # ~3200 req/s
    {"name": "b3", "ip": "10.10.3.13", "port": 8000, "delay_ms": 20, "workers": 16},  # ~800 req/s
    {"name": "b4", "ip": "10.10.3.14", "port": 8000, "delay_ms": 40, "workers": 8},   # slow, ~200 req/s
]
for _b in BACKENDS:
    _b["capacity"] = _b["workers"] / (_b["delay_ms"] / 1000.0)

PY_LB = {"ip": "10.10.2.10", "port": 8080, "admin_port": 9090, "ns": "lb"}
HAP = {"ip": "10.10.2.20", "port": 8081, "stats_port": 8404, "ns": "hap"}

# CPU layout on the 2-core laptop/sandbox: the system under test gets one core to itself,
# backends and the load generator share the other one.
CPU_LB = "0"
CPU_OTHER = "1"

# name -> (kind, algorithm)
SYSTEMS = {
    "py-rr":  ("py", "round_robin"),
    "py-lc":  ("py", "least_conn"),
    "py-ip":  ("py", "ip_hash"),
    "py-ch":  ("py", "consistent"),
    "py-dyn": ("py", "dynamic"),
    "py-ts":  ("py", "thompson"),
    "hap-rr":  ("hap", "roundrobin"),
    "hap-lc":  ("hap", "leastconn"),
    "hap-src": ("hap", "source"),
    "hap-srcc": ("hap", "source_consistent"),
}
