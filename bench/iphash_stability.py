#!/usr/bin/env python3
"""IP-hash stickiness and what happens to it when a backend fails.

For each hash-based system: 64 client source addresses (aliases on client1) each send 5 requests.
  1. stickiness  - does every source always reach the same backend?
  2. kill b2, wait until the load balancer marks it DOWN, map the sources again
  3. restart b2, wait until it is UP, map the sources again
Reported: share of clients that moved although their backend was healthy (should be 0 for a good
scheme), and whether the clients return to their original backend after recovery.
Output: results/iphash_stability.json    (needs root + topology)
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C  # noqa: E402
import harness as H  # noqa: E402
import infra  # noqa: E402

SOURCES = ["10.10.1.%d" % (100 + i) for i in range(1, 65)]


def mapping(kind):
    url_host, url_port = ((C.PY_LB["ip"], C.PY_LB["port"]) if kind == "py" else (C.HAP["ip"], C.HAP["port"]))
    out = subprocess.run(["ip", "netns", "exec", "client1", sys.executable,
                          os.path.join(C.ROOT, "bench", "src_client.py"), url_host, str(url_port), "5"] + SOURCES,
                         capture_output=True, text=True, timeout=120)
    return json.loads(out.stdout)


def wait_state(kind, backend, state, timeout=15):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = infra.lb_stats(kind)
        if next(b for b in st["backends"] if b["name"] == backend)["state"] == state:
            return True
        time.sleep(0.1)
    return False


def main():
    results = {}
    for system in ("py-ip", "py-ch", "hap-src", "hap-srcc"):
        kind, algo = C.SYSTEMS[system]
        infra.stop_all()
        H.set_impairment(0, 0, 0)
        infra.start_backends()
        if kind == "py":
            infra.start_pylb(algo, interval=0.5, fall=3, rise=2, seed=1)
        else:
            infra.start_haproxy(algo, interval=0.5, fall=3, rise=2)
        H.wait_all_up(kind)
        m0 = mapping(kind)
        sticky = sum(1 for v in m0.values() if len(v) == 1)
        first = {ip: next(iter(v)) for ip, v in m0.items() if len(v) == 1}
        infra.fault("kill", "b2")
        down = wait_state(kind, "b2", "down")
        m1 = mapping(kind)
        second = {ip: next(iter(v)) for ip, v in m1.items() if len(v) == 1}
        on_b2 = [ip for ip, b in first.items() if b == "b2"]
        others = [ip for ip, b in first.items() if b != "b2"]
        moved_healthy = sum(1 for ip in others if second.get(ip) != first[ip])
        infra.restore("kill", "b2")
        up = wait_state(kind, "b2", "up")
        m2 = mapping(kind)
        third = {ip: next(iter(v)) for ip, v in m2.items() if len(v) == 1}
        returned = sum(1 for ip in first if third.get(ip) == first[ip])
        dist = {b: sum(1 for x in first.values() if x == b) for b in ("b1", "b2", "b3", "b4")}
        results[system] = {
            "sources": len(SOURCES), "sticky_sources": sticky, "distribution": dist,
            "clients_on_b2": len(on_b2), "clients_not_on_b2": len(others),
            "moved_although_backend_healthy": moved_healthy,
            "b2_marked_down": down, "b2_marked_up": up,
            "b2_clients_all_moved": all(second.get(ip) not in (None, "b2") for ip in on_b2),
            "returned_to_original_after_recovery": returned,
        }
        print(system, json.dumps(results[system]), flush=True)
    infra.stop_all()
    json.dump(results, open(os.path.join(C.ROOT, "results", "iphash_stability.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
