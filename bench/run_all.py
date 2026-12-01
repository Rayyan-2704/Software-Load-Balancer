#!/usr/bin/env python3
"""Runs the whole experiment matrix. Resumable: finished trials (results/raw/*.json) are skipped.

    sudo python3 bench/run_all.py                  # everything (about 2 hours)
    sudo python3 bench/run_all.py --only main      # one experiment group
    sudo python3 bench/run_all.py --list           # show the plan and how long it takes
    sudo python3 bench/run_all.py --quick          # 3 short runs per group, to check the setup (~10 min)

Groups, in the order they run:
  failmodes  kill / freeze / blackhole one backend, Python LB vs HAProxy       (failure behaviour)
  noretry    the same kill with retries disabled                               (what retries buy)
  main       50 / 200 / 500 connections, 40 s, backend b2 killed at 20 s       (core benchmark)
  impair     added RTT 0 / 20 / 100 ms on the backend link at 200 connections  (impairment conditions)
  satur      backends with zero delay: pure load-balancer capacity             (proxy overhead)
  hcparams   health-check interval / fall sweep, Python LB                      (detection time vs parameters)
  falsealarm health checks only, 5 % loss per direction, fall = 1 / 2 / 3       (false alarms)
  rate       tc tbf bandwidth limit 50 / 10 Mbit on the backend link             (bandwidth condition)
  loss       0 / 1 / 2 % loss per direction at 200 connections                  (loss condition)
"""
import argparse
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H  # noqa: E402

RUNS = 3
DUR = 40          # seconds per main run (the project text suggests 60; shortened to fit the time available)
PRIORITY = ['main', 'failmodes', 'noretry', 'impair', 'hcparams', 'satur', 'falsealarm', 'rate', 'loss']
DEFAULT_GROUPS = PRIORITY[:-2]   # 'rate' and 'loss' are extra conditions: run them with --only rate,loss


def plan(quick=False):
    runs = 1 if quick else RUNS
    scale = 0.5 if quick else 1.0
    P = []

    def add(group, **kw):
        for r in range(1, runs + 1):
            P.append((group, H.defaults(exp=group, run=r, **kw)))

    # ---- failure behaviour (light load so that waiting on a failing backend is visible)
    for system in ("py-lc", "hap-lc"):
        for mode in ("kill", "freeze", "blackhole"):
            add("failmodes", system=system, conc=100, duration=36, fault_at=10, restore_at=22, fail=mode)
    for system in ("py-lc", "hap-lc"):
        add("noretry", system=system, conc=100, duration=36, fault_at=10, restore_at=22, fail="kill", retries=0)

    # ---- main benchmark: concurrency 50 / 200 / 500, 60 s, kill b2 at 30 s, restart at 45 s
    for conc in (200, 50, 500):
        for system in ("py-rr", "py-lc", "py-dyn", "hap-lc"):
            add("main", system=system, conc=conc, duration=DUR, fault_at=DUR // 2, restore_at=DUR * 3 // 4 + 2, fail="kill")
        if conc == 200:
            for system in ("py-ip", "hap-rr", "hap-src", "py-ts"):
                add("main", system=system, conc=conc, duration=DUR, fault_at=DUR // 2, restore_at=DUR * 3 // 4 + 2, fail="kill")

    # ---- impairment on the backend link (R2 <-> subnet C): added RTT 20 and 100 ms (0 ms is in "main")
    for rtt in (20, 100):
        for system in ("py-lc", "hap-lc"):
            add("impair", system=system, conc=200, duration=DUR, fault_at=DUR // 2, restore_at=DUR * 3 // 4 + 2, fail="kill", rtt=rtt)

    # ---- load balancer capacity: zero artificial backend delay
    for conc in (50, 200, 500):
        for system in ("py-lc", "hap-lc"):
            add("satur", system=system, conc=conc, duration=12, fail=None, path="/?delay=0", warmup=3)

    # ---- health-check parameters (kill mode, Python LB)
    for interval, fall in ((0.5, 3), (2.0, 3), (1.0, 2)):
        add("hcparams", system="py-lc", conc=100, duration=36, fault_at=10, restore_at=22, fail="kill",
            interval=interval, fall=fall)

    # ---- false alarms: healthy backends, lossy link, only health checks running
    for fall in (1, 2, 3):
        add("falsealarm", system="py-lc", conc=1, duration=30, fail=None, load=False, rtt=0, loss=5, fall=fall)

    # ---- bandwidth limit (tc tbf) on the backend link, applied in both directions
    for rate in (0, 50, 10):          # 0 = baseline without impairment, same 20 s no-fault configuration
        for system in ("py-lc", "hap-lc"):
            add("rate", system=system, conc=200, duration=20, fail=None, rate=rate, tag="rate%d" % rate)

    # ---- optional loss condition
    for loss in (1, 2):
        for system in ("py-lc", "hap-lc"):
            add("loss", system=system, conc=200, duration=30, fail=None, loss=loss)

    P.sort(key=lambda gs: PRIORITY.index(gs[0]))   # stable: keeps order inside a group
    if quick:
        seen, out = set(), []
        for g, s in P:
            if g not in seen or g == "main":
                if g == "main" and sum(1 for x in out if x[0] == "main") >= 3:
                    continue
                seen.add(g)
                out.append((g, dict(s, duration=max(10, int(s["duration"] * scale)),
                                    fault_at=int(s["fault_at"] * scale), restore_at=int(s["restore_at"] * scale))))
        return out
    return P


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", default=None, help="comma separated group names")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    P = plan(a.quick)
    keep = set(a.only.split(",")) if a.only else set(DEFAULT_GROUPS)
    P = [(g, s) for g, s in P if g in keep]
    est = sum(s["duration"] + 10 for _, s in P if not os.path.exists(os.path.join(H.C.RAW, H.trial_name(s) + ".json")))
    if a.list:
        for g, s in P:
            print(g, H.trial_name(s))
        print("%d trials, about %.0f minutes still to run" % (len(P), est / 60.0))
        return
    print("%d trials planned, about %.0f minutes still to run" % (len(P), est / 60.0), flush=True)
    t0 = time.time()
    for i, (g, s) in enumerate(P, 1):
        for attempt in (1, 2):
            try:
                H.run_trial(s)
                break
            except Exception:
                print("trial failed (attempt %d): %s" % (attempt, H.trial_name(s)), flush=True)
                traceback.print_exc()
                H.infra.stop_all()
                time.sleep(2)
        if i % 10 == 0:
            print("--- %d/%d done, %.1f min elapsed" % (i, len(P), (time.time() - t0) / 60), flush=True)
    H.infra.stop_all()
    H.set_impairment(0, 0, 0)
    print("all done in %.1f min" % ((time.time() - t0) / 60), flush=True)


if __name__ == "__main__":
    main()
