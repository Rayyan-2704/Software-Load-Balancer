#!/usr/bin/env python3
"""Graceful draining versus a hard kill, under load (Python LB, least connections).

Run 1: POST /admin/drain?backend=b2 at t = 8 s  -> no new requests reach b2, in-flight ones finish.
Run 2: kill b2 at t = 8 s with health checks and retries on  (for comparison).
Reports client-visible errors, requests that had to be retried, and the time b2 needed to become idle.
Output: results/drain.json   (needs root + topology)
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


def post(path):
    return infra.uds_http(os.path.join(C.RUN, "pylb.sock"),
                          ("POST %s HTTP/1.1\r\nHost: x\r\n\r\n" % path).encode())


def one(mode):
    infra.stop_all()
    H.set_impairment(0, 0, 0)
    infra.start_backends()
    infra.start_pylb("least_conn", seed=1)
    H.wait_all_up("py")
    url = "http://%s:%d/" % (C.PY_LB["ip"], C.PY_LB["port"])
    wrk = subprocess.Popen(H.wrk_cmd(url, 100, 20, 10), stdout=subprocess.PIPE, text=True)
    t0 = time.time()
    time.sleep(8)
    before = infra.pylb_stats()
    t_action = time.time()
    if mode == "drain":
        post("/admin/drain?backend=b2")
    else:
        infra.fault("kill", "b2")
    time.sleep(8)
    mid = infra.pylb_stats()
    out, _ = wrk.communicate()
    wr = H.parse_wrk(out)
    final = infra.pylb_stats()
    ev = [e for e in infra.pylb_events() if e["event"] in ("DRAIN_START", "DRAINED", "DOWN") and e["t"] >= t_action - 1]
    b2 = lambda st: next(b for b in st["backends"] if b["name"] == "b2")
    res = {
        "mode": mode,
        "client_errors": sum(wr[k] for k in ("err_connect", "err_read", "err_write", "err_status", "err_timeout")),
        "requests": wr["requests"],
        "retried_attempts": final["counters"].get("retries", 0),
        "failed_attempts_on_b2": b2(final)["errors"],
        "b2_requests_before_action": b2(before)["total"],
        "b2_requests_after_action": b2(final)["total"] - b2(before)["total"],
        "events": [dict(e, t_rel=round(e["t"] - t_action, 3)) for e in ev],
        "b2_state_8s_after": b2(mid)["state"],
    }
    print(json.dumps(res), flush=True)
    return res


def main():
    res = [one("drain"), one("kill")]
    infra.stop_all()
    json.dump(res, open(os.path.join(C.ROOT, "results", "drain.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
