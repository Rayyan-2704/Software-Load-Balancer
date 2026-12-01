#!/usr/bin/env python3
"""Start, stop and break the services of the testbed (needs root and topology/topo.sh up).

Library used by the experiment harness, and a small CLI for manual use / the live demo:

    sudo python3 bench/infra.py backends start [--impl flask]
    sudo python3 bench/infra.py pylb start --algo least_conn [--fall 3 --interval 1.0]
    sudo python3 bench/infra.py haproxy start --algo leastconn
    sudo python3 bench/infra.py stop-lb
    sudo python3 bench/infra.py fault kill b2        # also: freeze, blackhole, restore
    sudo python3 bench/infra.py stats                # one-shot per-backend table of the running LB
    sudo python3 bench/infra.py stop
"""
import argparse
import csv
import io
import json
import os
import signal
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C  # noqa: E402

os.makedirs(C.RUN, exist_ok=True)
PY = sys.executable

# 500 client connections + up to 500 pooled backend connections need more than the default 1024 FDs
try:
    import resource
    _soft, _hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(65536, _hard), _hard))
except (ImportError, ValueError, OSError):
    pass


def run(cmd, **kw):
    return subprocess.run(cmd, check=False, capture_output=True, text=True, **kw)


def ns_cmd(ns, cpu, argv):
    return ["taskset", "-c", cpu, "ip", "netns", "exec", ns] + argv


def pidfile(name):
    return os.path.join(C.RUN, name + ".pid")


def spawn(name, ns, cpu, argv, logname=None):
    log = open(os.path.join(C.RUN, (logname or name) + ".log"), "w")
    p = subprocess.Popen(ns_cmd(ns, cpu, argv), stdout=log, stderr=subprocess.STDOUT,
                         start_new_session=True)
    with open(pidfile(name), "w") as f:
        f.write(str(p.pid))
    return p


def read_pid(name):
    try:
        return int(open(pidfile(name)).read())
    except (OSError, ValueError):
        return None


def alive(pid):
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        with open("/proc/%d/stat" % pid) as f:
            return f.read().split(")")[-1].split()[0] != "Z"
    except OSError:
        return False


def kill_proc(name, sig=signal.SIGKILL):
    pid = read_pid(name)
    if pid and alive(pid):
        os.kill(pid, sig)
        if sig in (signal.SIGKILL, signal.SIGTERM):
            for _ in range(100):
                if not alive(pid):
                    break
                time.sleep(0.02)
            reap(pid)
    return pid


def reap(pid):
    try:
        os.waitpid(pid, os.WNOHANG)
    except OSError:
        pass


def wait_log(name, text, timeout=8.0):
    path = os.path.join(C.RUN, name + ".log")
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if text in open(path).read():
                return True
        except OSError:
            pass
        time.sleep(0.05)
    return False


# ---------------------------------------------------------------- backends
def backend_by_name(name):
    return next(b for b in C.BACKENDS if b["name"] == name)


def start_backend(name, impl="asyncio"):
    b = backend_by_name(name)
    argv = [PY, os.path.join(C.ROOT, "backend", "backend.py"), "--name", b["name"], "--bind", b["ip"],
            "--port", str(b["port"]), "--delay-ms", str(b["delay_ms"]), "--workers", str(b["workers"]),
            "--impl", impl]
    spawn("backend-" + name, b["name"], C.CPU_OTHER, argv)
    if not wait_log("backend-" + name, "backend on"):
        raise RuntimeError("backend %s did not start" % name)


def start_backends(impl="asyncio"):
    for b in C.BACKENDS:
        if not alive(read_pid("backend-" + b["name"])):
            start_backend(b["name"], impl)


def stop_backends():
    for b in C.BACKENDS:
        kill_proc("backend-" + b["name"])


# ---------------------------------------------------------------- Python LB
def start_pylb(algo="round_robin", interval=1.0, timeout=1.0, fall=3, rise=2, retries=2,
               extra=None, seed=None):
    stop_lb()
    sock = os.path.join(C.RUN, "pylb.sock")
    lb = C.PY_LB
    argv = [PY, "-m", "loadbalancer", "--listen", "%s:%d" % (lb["ip"], lb["port"]),
            "--admin-listen", "%s:%d" % (lb["ip"], lb["admin_port"]), "--admin-sock", sock,
            "--algo", algo, "--health-interval", str(interval), "--health-timeout", str(timeout),
            "--fall", str(fall), "--rise", str(rise), "--retries", str(retries)]
    if seed is not None:
        argv += ["--seed", str(seed)]
    for b in C.BACKENDS:
        argv += ["--backend", "%s=%s:%d" % (b["name"], b["ip"], b["port"])]
    argv += extra or []
    p = subprocess.Popen(ns_cmd("lb", C.CPU_LB, argv), stdout=open(os.path.join(C.RUN, "pylb.log"), "w"),
                         stderr=subprocess.STDOUT, cwd=C.ROOT, start_new_session=True)
    with open(pidfile("lb"), "w") as f:
        f.write(str(p.pid))
    if not wait_log("pylb", '"START"'):
        raise RuntimeError("python LB did not start, see %s/pylb.log" % C.RUN)
    return p.pid


def uds_http(path, request):
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(3)
    s.connect(path)
    s.sendall(request)
    data = b""
    while True:
        chunk = s.recv(65536)
        if not chunk:
            break
        data += chunk
    s.close()
    return data


def pylb_stats():
    raw = uds_http(os.path.join(C.RUN, "pylb.sock"), b"GET /admin/stats HTTP/1.1\r\nHost: x\r\n\r\n")
    return json.loads(raw.split(b"\r\n\r\n", 1)[1])


def pylb_events():
    raw = uds_http(os.path.join(C.RUN, "pylb.sock"), b"GET /admin/events HTTP/1.1\r\nHost: x\r\n\r\n")
    return json.loads(raw.split(b"\r\n\r\n", 1)[1])


# ------------------------------------------------------------------ HAProxy
def start_haproxy(algo="roundrobin", interval=1.0, fall=3, rise=2, retries=3):
    stop_lb()
    sock = os.path.join(C.RUN, "haproxy.sock")
    tpl = open(os.path.join(C.ROOT, "bench", "haproxy.cfg.tpl")).read()
    hash_type = ""
    if algo == "source_consistent":
        algo, hash_type = "source", "hash-type consistent"
    cfg = (tpl.replace("{SOCK}", sock).replace("{RETRIES}", str(retries)).replace("{ALGO}", algo)
           .replace("{HASHTYPE}", hash_type).replace("{INTER}", str(int(interval * 1000)))
           .replace("{FALL}", str(fall)).replace("{RISE}", str(rise)))
    path = os.path.join(C.RUN, "haproxy.cfg")
    open(path, "w").write(cfg)
    chk = run(["haproxy", "-c", "-f", path])
    if chk.returncode != 0:
        raise RuntimeError("haproxy config invalid:\n" + chk.stdout + chk.stderr)
    p = subprocess.Popen(ns_cmd("hap", C.CPU_LB, ["haproxy", "-db", "-f", path]),
                         stdout=open(os.path.join(C.RUN, "haproxy.log"), "w"), stderr=subprocess.STDOUT,
                         start_new_session=True)
    with open(pidfile("lb"), "w") as f:
        f.write(str(p.pid))
    for _ in range(100):
        if os.path.exists(sock):
            try:
                haproxy_stats()
                return p.pid
            except Exception:
                pass
        time.sleep(0.05)
    raise RuntimeError("haproxy did not start, see %s/haproxy.log" % C.RUN)


def haproxy_stats():
    """Return dict like pylb_stats(): per-backend state / totals from HAProxy's runtime socket."""
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(3)
    s.connect(os.path.join(C.RUN, "haproxy.sock"))
    s.sendall(b"show stat\n")
    data = b""
    while True:
        chunk = s.recv(65536)
        if not chunk:
            break
        data += chunk
    s.close()
    text = data.decode().lstrip("# ")
    rows = list(csv.DictReader(io.StringIO(text)))
    out = {"now": time.time(), "backends": []}
    for r in rows:
        if r.get("pxname") == "farm" and r.get("svname", "").startswith("b"):
            status = (r.get("status") or "").split(" ")[0]
            out["backends"].append({
                "name": r["svname"],
                "state": "up" if status == "UP" else ("down" if status == "DOWN" else status.lower()),
                "total": int(r["stot"] or 0),
                "active": int(r["scur"] or 0),
                "errors": int(r["eresp"] or 0) + int(r["econ"] or 0),
                "retries": int(r["wretr"] or 0),
                "redispatches": int(r["wredis"] or 0),
            })
        elif r.get("pxname") == "farm" and r.get("svname") == "BACKEND":
            out["backend_row"] = {"retries": int(r["wretr"] or 0), "redispatches": int(r["wredis"] or 0),
                                  "econ": int(r["econ"] or 0), "eresp": int(r["eresp"] or 0)}
        elif r.get("pxname") == "fe_http" and r.get("svname") == "FRONTEND":
            out["frontend_row"] = {"hrsp_5xx": int(r["hrsp_5xx"] or 0), "hrsp_2xx": int(r["hrsp_2xx"] or 0),
                                   "stot": int(r["stot"] or 0)}
    return out


def lb_stats(kind):
    return pylb_stats() if kind == "py" else haproxy_stats()


def stop_lb():
    kill_proc("lb", signal.SIGTERM)
    time.sleep(0.1)
    pid = read_pid("lb")
    if pid and alive(pid):
        kill_proc("lb", signal.SIGKILL)


def lb_pid():
    return read_pid("lb")


# ------------------------------------------------------------- fault injection
def fault(mode, name):
    """kill | freeze | blackhole on backend `name`; returns time.time() of the injection."""
    b = backend_by_name(name)
    if mode == "kill":
        t = time.time()
        kill_proc("backend-" + name, signal.SIGKILL)
    elif mode == "freeze":
        t = time.time()
        os.kill(read_pid("backend-" + name), signal.SIGSTOP)
    elif mode == "blackhole":
        t = time.time()
        for flag in ("-d", "-s"):
            run(["ip", "netns", "exec", "r2", "iptables", "-A", "FAULT", flag, b["ip"], "-j", "DROP"])
    else:
        raise ValueError(mode)
    return t


def restore(mode, name, impl="asyncio"):
    b = backend_by_name(name)
    if mode == "kill":
        t = time.time()
        start_backend(name, impl)
    elif mode == "freeze":
        t = time.time()
        os.kill(read_pid("backend-" + name), signal.SIGCONT)
    elif mode == "blackhole":
        t = time.time()
        run(["ip", "netns", "exec", "r2", "iptables", "-F", "FAULT"])
    else:
        raise ValueError(mode)
    return t


def clear_faults():
    run(["ip", "netns", "exec", "r2", "iptables", "-F", "FAULT"])
    for b in C.BACKENDS:
        pid = read_pid("backend-" + b["name"])
        if alive(pid):
            try:
                os.kill(pid, signal.SIGCONT)
            except OSError:
                pass


def stop_all():
    stop_lb()
    stop_backends()
    clear_faults()


# ------------------------------------------------------------------------ CLI
def print_stats(kind):
    d = lb_stats(kind)
    print("%-4s %-9s %8s %8s %8s" % ("name", "state", "active", "total", "errors"))
    for b in d["backends"]:
        print("%-4s %-9s %8s %8s %8s" % (b["name"], b["state"], b.get("active"), b.get("total"), b.get("errors")))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("backends"); p.add_argument("action", choices=["start", "stop"])
    p.add_argument("--impl", default="asyncio", choices=["asyncio", "flask"])
    p = sub.add_parser("pylb"); p.add_argument("action", choices=["start"])
    p.add_argument("--algo", default="round_robin"); p.add_argument("--interval", type=float, default=1.0)
    p.add_argument("--fall", type=int, default=3); p.add_argument("--rise", type=int, default=2)
    p.add_argument("--retries", type=int, default=2)
    p = sub.add_parser("haproxy"); p.add_argument("action", choices=["start"])
    p.add_argument("--algo", default="roundrobin"); p.add_argument("--interval", type=float, default=1.0)
    p.add_argument("--fall", type=int, default=3); p.add_argument("--rise", type=int, default=2)
    p.add_argument("--retries", type=int, default=3)
    sub.add_parser("stop-lb")
    p = sub.add_parser("fault"); p.add_argument("mode", choices=["kill", "freeze", "blackhole", "restore", "restore-freeze", "restore-blackhole"])
    p.add_argument("backend")
    p = sub.add_parser("stats"); p.add_argument("--kind", choices=["py", "hap"], default=None)
    sub.add_parser("stop")
    a = ap.parse_args()

    if a.cmd == "backends":
        start_backends(a.impl) if a.action == "start" else stop_backends()
    elif a.cmd == "pylb":
        print("python LB pid", start_pylb(a.algo, a.interval, 1.0, a.fall, a.rise, a.retries))
    elif a.cmd == "haproxy":
        print("haproxy pid", start_haproxy(a.algo, a.interval, a.fall, a.rise, a.retries))
    elif a.cmd == "stop-lb":
        stop_lb()
    elif a.cmd == "fault":
        if a.mode == "restore":
            if not alive(read_pid("backend-" + a.backend)):
                restore("kill", a.backend)
            clear_faults()
        elif a.mode == "restore-freeze":
            restore("freeze", a.backend)
        elif a.mode == "restore-blackhole":
            restore("blackhole", a.backend)
        else:
            print("injected at %.3f" % fault(a.mode, a.backend))
    elif a.cmd == "stats":
        kind = a.kind
        if kind is None:
            cmdline = open("/proc/%s/cmdline" % lb_pid()).read()
            kind = "hap" if "haproxy" in cmdline else "py"
        print_stats(kind)
    elif a.cmd == "stop":
        stop_all()


if __name__ == "__main__":
    main()
