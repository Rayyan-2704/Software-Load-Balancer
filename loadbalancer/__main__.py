"""Entry point:  python3 -m loadbalancer --listen 10.10.2.10:8080 --backend b1=10.10.3.11:8000 ..."""
import argparse
import asyncio
import os
import signal
import sys

from .algorithms import ALGORITHMS
from .backend import Backend
from .health import HealthChecker
from .proxy import LoadBalancer


def hostport(s):
    host, _, port = s.rpartition(":")
    return host or "0.0.0.0", int(port)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(prog="loadbalancer", description="Python asyncio HTTP/1.1 load balancer")
    ap.add_argument("--listen", default="0.0.0.0:8080", help="service address (default %(default)s)")
    ap.add_argument("--backend", action="append", required=True, metavar="NAME=HOST:PORT",
                    help="backend server, repeat for each one")
    ap.add_argument("--algo", default="round_robin", choices=sorted(set(ALGORITHMS)))
    ap.add_argument("--health-interval", type=float, default=1.0, help="seconds between probes (default 1)")
    ap.add_argument("--health-timeout", type=float, default=1.0, help="probe timeout in seconds (default 1)")
    ap.add_argument("--fall", type=int, default=3, help="failed probes before DOWN (default 3)")
    ap.add_argument("--rise", type=int, default=2, help="successful probes before UP again (default 2)")
    ap.add_argument("--health-path", default="/health")
    ap.add_argument("--connect-timeout", type=float, default=1.0)
    ap.add_argument("--response-timeout", type=float, default=5.0)
    ap.add_argument("--retries", type=int, default=2, help="extra attempts for a failed request (default 2)")
    ap.add_argument("--idle-timeout", type=float, default=30.0, help="drop pooled backend connections idle this long")
    ap.add_argument("--no-health", action="store_true", help="disable active health checks")
    ap.add_argument("--initial-state", choices=["up", "down"], default="up")
    ap.add_argument("--admin-listen", default=None, help="TCP address of the admin API, e.g. 10.10.2.10:9090")
    ap.add_argument("--admin-sock", default=None, help="unix socket path of the admin API")
    ap.add_argument("--access-log", action="store_true")
    ap.add_argument("--uvloop", action="store_true", help="use uvloop if installed (default: plain asyncio)")
    ap.add_argument("--seed", type=int, default=None, help="seed for health-check phases")
    return ap.parse_args(argv)


async def amain(args):
    backends = []
    for spec in args.backend:
        name, _, addr = spec.partition("=")
        host, port = hostport(addr)
        b = Backend(name, host, port)
        if args.initial_state == "down":
            b.healthy = False
        backends.append(b)

    lb = LoadBalancer(backends, algorithm=args.algo, connect_timeout=args.connect_timeout,
                      response_timeout=args.response_timeout, retries=args.retries,
                      idle_timeout=args.idle_timeout, access_log=args.access_log)
    if not args.no_health:
        lb.health = HealthChecker(backends, lb.event, interval=args.health_interval,
                                  timeout=args.health_timeout, fall=args.fall, rise=args.rise,
                                  path=args.health_path, seed=args.seed)
        lb.health.start()

    host, port = hostport(args.listen)
    servers = [await asyncio.start_server(lb.handle_client, host, port, backlog=4096)]
    if args.admin_listen:
        h, p = hostport(args.admin_listen)
        servers.append(await asyncio.start_server(lb.handle_admin, h, p))
    if args.admin_sock:
        if os.path.exists(args.admin_sock):
            os.unlink(args.admin_sock)
        servers.append(await asyncio.start_unix_server(lb.handle_admin, args.admin_sock))
        os.chmod(args.admin_sock, 0o666)

    lb.event("START", None, listen=args.listen, algorithm=lb.algo.name,
             backends=[b.name for b in backends], fall=args.fall, rise=args.rise,
             interval=args.health_interval, retries=args.retries, pid=os.getpid())

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    await stop.wait()
    lb.event("STOP", None)
    if lb.health:
        lb.health.stop()
    for s in servers:
        s.close()


def main(argv=None):
    args = parse_args(argv)
    if args.uvloop:
        try:
            import uvloop
            uvloop.install()
        except ImportError:
            print("uvloop not installed, using plain asyncio", file=sys.stderr)
    asyncio.run(amain(args))


if __name__ == "__main__":
    main()
