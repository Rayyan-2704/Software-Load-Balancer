#!/usr/bin/env python3
"""Live demo: per-second request rate per backend while a backend is killed and restarted.

    sudo python3 bench/demo.py --system py-lc          # or hap-lc, py-rr, py-dyn ...
Starts the backends and the chosen load balancer, drives load with wrk from client1, kills b2 at
t = 15 s, restarts it at t = 30 s and prints one table row per second. Use it in the presentation
together with  sudo python3 bench/infra.py stats  and Wireshark/tcpdump on the topology.
"""
import argparse
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C  # noqa: E402
import harness as H  # noqa: E402
import infra  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--system", default="py-lc", choices=sorted(C.SYSTEMS))
    ap.add_argument("--conc", type=int, default=100)
    ap.add_argument("--duration", type=int, default=45)
    ap.add_argument("--rtt", type=float, default=0, help="added RTT on the backend link (ms)")
    a = ap.parse_args()
    kind, algo = C.SYSTEMS[a.system]
    infra.stop_all()
    H.set_impairment(a.rtt, 0, 0)
    infra.start_backends()
    s = H.defaults(system=a.system, interval=1.0, fall=3, rise=2, retries=2, run=1)
    kind, url = H.start_system(s)
    H.wait_all_up(kind)
    wrk = subprocess.Popen(H.wrk_cmd(url, a.conc, a.duration, 10), stdout=subprocess.PIPE, text=True)
    names = [b["name"] for b in C.BACKENDS]
    print("%4s | " % "t" + " | ".join("%-14s" % n for n in names))
    prev = {n: 0 for n in names}
    t0 = time.time()
    killed = restored = False
    for sec in range(1, a.duration + 1):
        time.sleep(max(0, t0 + sec - time.time()))
        if sec == 15 and not killed:
            infra.fault("kill", "b2"); killed = True
            print("      >>> b2 killed")
        if sec == 30 and not restored:
            infra.restore("kill", "b2"); restored = True
            print("      >>> b2 restarted")
        st = infra.lb_stats(kind)
        cells = []
        for b in st["backends"]:
            rate = b["total"] - prev.get(b["name"], 0)
            if rate < 0:
                rate = 0
            prev[b["name"]] = b["total"]
            cells.append("%-4s %5d r/s" % (b["state"], rate))
        print("%4d | " % sec + " | ".join("%-14s" % c for c in cells), flush=True)
    out, _ = wrk.communicate()
    r = H.parse_wrk(out)
    print("wrk: %d requests, %d errors, p99 %.1f ms" % (
        r["requests"], sum(r[k] for k in r if k.startswith("err")), r["p99_us"] / 1000.0))
    infra.stop_all()
    H.set_impairment(0, 0, 0)


if __name__ == "__main__":
    main()
