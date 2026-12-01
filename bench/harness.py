#!/usr/bin/env python3
"""Experiment harness: one function, run_trial(spec), performs one measured run.

A trial
  1. (re)starts the backends and exactly one load balancer (Python LB or HAProxy),
  2. applies the network impairment on R2's backend-facing link,
  3. warms up for 3 s, then runs wrk from client1 for `duration` seconds,
  4. injects a fault (kill / freeze / blackhole of one backend) at `fault_at` and
     removes it at `restore_at` (both relative to the start of wrk),
  5. samples the LB's runtime statistics every 100 ms (per-backend counters and states),
  6. stores everything in results/raw/<trial name>.json.

Needs root and a running topology (sudo topology/topo.sh up).
"""
import json
import os
import re
import subprocess
import sys
import threading
import time

import psutil

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C  # noqa: E402
import infra  # noqa: E402

IMPAIR = os.path.join(C.ROOT, "topology", "impair.sh")
WRK_LUA = os.path.join(C.ROOT, "bench", "wrk_report.lua")
os.makedirs(C.RAW, exist_ok=True)


def trial_name(s):
    return ("{exp}__{system}__c{conc}__rtt{rtt}__loss{loss}__{fail}__i{interval}f{fall}__r{retries}__{tag}run{run}"
            .format(exp=s["exp"], system=s["system"], conc=s["conc"], rtt=s["rtt"], loss=s["loss"],
                    fail=s["fail"] or "nofault", interval=s["interval"], fall=s["fall"],
                    retries=s["retries"], tag=s.get("tag", ""), run=s["run"]))


def defaults(**kw):
    s = {"exp": "x", "system": "py-lc", "conc": 200, "duration": 60, "fault_at": 30, "restore_at": 45,
         "fail": "kill", "victim": "b2", "rtt": 0, "loss": 0, "rate": 0, "interval": 1.0, "fall": 3,
         "rise": 2, "retries": 2, "run": 1, "path": "/", "warmup": 3, "wrk_timeout": 10, "tag": "",
         "load": True}
    s.update(kw)
    return s


def set_impairment(rtt, loss, rate):
    if rtt == 0 and loss == 0 and rate == 0:
        subprocess.run([IMPAIR, "clear"], capture_output=True)
    else:
        r = subprocess.run([IMPAIR, "set", str(rtt), str(loss), str(rate)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("impair.sh failed: " + r.stdout + r.stderr)


def start_system(s):
    kind, algo = C.SYSTEMS[s["system"]]
    # LB retries: python = additional attempts, HAProxy = "retries N" (same meaning)
    if kind == "py":
        infra.start_pylb(algo, interval=s["interval"], fall=s["fall"], rise=s["rise"],
                         retries=s["retries"], seed=s["run"])
        url = "http://%s:%d%s" % (C.PY_LB["ip"], C.PY_LB["port"], s["path"])
    else:
        infra.start_haproxy(algo, interval=s["interval"], fall=s["fall"], rise=s["rise"],
                            retries=s["retries"])
        url = "http://%s:%d%s" % (C.HAP["ip"], C.HAP["port"], s["path"])
    return kind, url


def wait_all_up(kind, timeout=10.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            st = infra.lb_stats(kind)
            if all(b["state"] == "up" for b in st["backends"]):
                return True
        except Exception:
            pass
        time.sleep(0.1)
    return False


def wrk_cmd(url, conc, duration, timeout):
    return ["taskset", "-c", C.CPU_OTHER, "ip", "netns", "exec", "client1", "wrk", "-t1", "-c%d" % conc,
            "-d%ds" % duration, "--timeout", "%ds" % timeout, "-s", WRK_LUA, url]


def parse_wrk(out):
    m = re.search(r"^RESULT (\{.*\})$", out, re.M)
    if not m:
        raise RuntimeError("wrk produced no result:\n" + out[-800:])
    return json.loads(m.group(1))


class Sampler(threading.Thread):
    """Polls the LB every `period` seconds."""

    def __init__(self, kind, period=0.1):
        super().__init__(daemon=True)
        self.kind = kind
        self.period = period
        self.stop_flag = threading.Event()
        self.samples = []

    def run(self):
        nxt = time.time()
        while not self.stop_flag.is_set():
            try:
                st = infra.lb_stats(self.kind)
                t = time.time()
                self.samples.append({
                    "t": t,
                    "b": {b["name"]: [b["state"], b["total"], b.get("active", 0)] for b in st["backends"]},
                })
            except Exception:
                pass
            nxt += self.period
            d = nxt - time.time()
            if d > 0:
                time.sleep(d)
            else:
                nxt = time.time()

    def stop(self):
        self.stop_flag.set()
        self.join(timeout=2)


def counts_at(samples, t):
    """per-backend totals from the last sample at or before t."""
    last = None
    for smp in samples:
        if smp["t"] <= t:
            last = smp
        else:
            break
    return {n: v[1] for n, v in last["b"].items()} if last else None


def first_state_change(samples, victim, state, after_t):
    for smp in samples:
        if smp["t"] >= after_t and smp["b"].get(victim, ["?"])[0] == state:
            return smp["t"]
    return None


def run_trial(spec, force=False, verbose=True):
    s = defaults(**spec)
    name = trial_name(s)
    path = os.path.join(C.RAW, name + ".json")
    if os.path.exists(path) and not force:
        return json.load(open(path))
    t_begin = time.time()

    infra.clear_faults()
    infra.stop_lb()
    infra.stop_backends()
    time.sleep(0.2)
    set_impairment(s["rtt"], s["loss"], s["rate"])
    infra.start_backends()
    kind, url = start_system(s)
    if not wait_all_up(kind):
        raise RuntimeError("backends did not become UP for " + name)

    rec = {"spec": s, "name": name, "kind": kind, "url": url}
    if s["load"] and s["warmup"]:
        subprocess.run(wrk_cmd(url, min(s["conc"], 50), s["warmup"], s["wrk_timeout"]),
                       capture_output=True, text=True)
        time.sleep(0.3)

    lb_pid = infra.lb_pid()
    proc = psutil.Process(lb_pid)
    s0 = infra.lb_stats(kind)
    cpu0, w0 = proc.cpu_times(), time.time()
    sampler = Sampler(kind)
    sampler.start()
    time.sleep(0.15)

    t_fault = t_restore = None
    wrk = None
    t0 = time.time()
    if s["load"]:
        wrk = subprocess.Popen(wrk_cmd(url, s["conc"], s["duration"], s["wrk_timeout"]),
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if s["fail"]:
        time.sleep(max(0, t0 + s["fault_at"] - time.time()))
        t_fault = infra.fault(s["fail"], s["victim"])
        time.sleep(max(0, t0 + s["restore_at"] - time.time()))
        t_restore = infra.restore(s["fail"], s["victim"])
    if wrk:
        out, err = wrk.communicate()
        t_end = time.time()
        rec["wrk"] = parse_wrk(out)
    else:
        time.sleep(max(0, t0 + s["duration"] - time.time()))
        t_end = time.time()
    cpu1, w1 = proc.cpu_times(), time.time()
    s1 = infra.lb_stats(kind)
    # let the re-admission complete before we stop sampling (up to 8 s)
    if s["fail"]:
        for _ in range(80):
            smp = sampler.samples[-1] if sampler.samples else None
            if smp and smp["b"].get(s["victim"], ["?"])[0] == "up" and smp["t"] > t_restore:
                break
            time.sleep(0.1)
    sampler.stop()
    events = infra.pylb_events() if kind == "py" else []
    infra.clear_faults()

    wall = w1 - w0
    rec["cpu_pct"] = 100.0 * ((cpu1.user + cpu1.system) - (cpu0.user + cpu0.system)) / wall
    rec["t0"], rec["t_end"], rec["t_fault"], rec["t_restore"] = t0, t_end, t_fault, t_restore
    rec["totals"] = {b["name"]: b["total"] - next(x["total"] for x in s0["backends"] if x["name"] == b["name"])
                     for b in s1["backends"]}
    rec["final"] = s1
    if kind == "py":
        rec["counters"] = s1["counters"]
        rec["probe_failures"] = {b["name"]: b["probe_failures"] for b in s1["backends"]}
        rec["events"] = [e for e in events if e["event"] in ("DOWN", "UP") and e["t"] >= w0]
    else:
        rec["counters"] = {"retries": s1.get("backend_row", {}).get("retries", 0)
                           - s0.get("backend_row", {}).get("retries", 0),
                           "redispatches": s1.get("backend_row", {}).get("redispatches", 0)
                           - s0.get("backend_row", {}).get("redispatches", 0),
                           "resp_5xx": s1.get("frontend_row", {}).get("hrsp_5xx", 0)
                           - s0.get("frontend_row", {}).get("hrsp_5xx", 0)}

    sm = sampler.samples
    if s["fail"]:
        v = s["victim"]
        t_down = first_state_change(sm, v, "down", t_fault)
        t_up = first_state_change(sm, v, "up", t_restore) if t_down else None
        if kind == "py":   # exact timestamps from the LB's own event log
            ev_down = [e["t"] for e in rec["events"] if e["event"] == "DOWN" and e["backend"] == v and e["t"] >= t_fault - 0.5]
            ev_up = [e["t"] for e in rec["events"] if e["event"] == "UP" and e["backend"] == v and e["t"] >= t_restore - 0.5]
            if ev_down:
                t_down = ev_down[0]
            if ev_up and t_down:
                t_up = ev_up[0]
        rec["detect_s"] = None if t_down is None else t_down - t_fault
        rec["readmit_s"] = None if t_up is None else t_up - t_restore
        rec["phase_counts"] = {
            "pre": _diff(counts_at(sm, t_fault), counts_at(sm, t0 + 0.3)),
            "outage": _diff(counts_at(sm, t_restore), counts_at(sm, t_fault)),
            "post": _diff(counts_at(sm, t_end), counts_at(sm, t_restore)),
            "after_detect": _diff(counts_at(sm, t_restore), counts_at(sm, t_down)) if t_down else None,
        }
    # compact timeline: (t - t0, states, totals)
    rec["timeline"] = [{"t": round(x["t"] - t0, 3), "b": x["b"]} for x in sm]
    rec["elapsed"] = time.time() - t_begin
    json.dump(rec, open(path, "w"))
    infra.stop_lb()
    if verbose:
        w = rec.get("wrk", {})
        print("%-95s rps=%7.0f p99=%7.1fms cpu=%5.1f%% err=%d det=%s" % (
            name, w.get("requests", 0) / (w.get("duration_us", 1) / 1e6), w.get("p99_us", 0) / 1000.0,
            rec["cpu_pct"], sum(w.get(k, 0) for k in ("err_connect", "err_read", "err_write", "err_status", "err_timeout")),
            None if rec.get("detect_s") is None else round(rec["detect_s"], 2)), flush=True)
    return rec


def _diff(a, b):
    if a is None or b is None:
        return None
    return {k: a[k] - b.get(k, 0) for k in a}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--system", default="py-lc")
    ap.add_argument("--conc", type=int, default=50)
    ap.add_argument("--duration", type=int, default=20)
    ap.add_argument("--fault-at", type=int, default=8)
    ap.add_argument("--restore-at", type=int, default=14)
    ap.add_argument("--fail", default="kill")
    ap.add_argument("--rtt", type=float, default=0)
    ap.add_argument("--exp", default="smoke")
    a = ap.parse_args()
    r = run_trial(defaults(exp=a.exp, system=a.system, conc=a.conc, duration=a.duration, fault_at=a.fault_at,
                           restore_at=a.restore_at, fail=None if a.fail == "none" else a.fail, rtt=a.rtt), force=True)
    print(json.dumps({k: r.get(k) for k in ("detect_s", "readmit_s", "cpu_pct", "totals", "counters", "phase_counts")}, indent=1))
