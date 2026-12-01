#!/usr/bin/env python3
"""Backend web server with a configurable artificial delay and worker limit.

Capacity of one backend is roughly  workers / delay  requests per second.
Giving each backend a different (delay, workers) pair makes the farm
deliberately unequal, so load-balancing algorithms behave differently.

Endpoints
  GET /health             always fast, 200 "OK" (503 if toggled sick)
  GET /<anything>         waits for a free worker, sleeps `delay`, returns a body
                          optional query:  ?delay=<ms>  overrides the delay
  GET /stats              JSON with how many requests this backend served
  GET /control/health?status=503   make /health fail (but keep serving traffic)
  GET /control/health?status=200   make /health succeed again

Two implementations:
  --impl asyncio  (default) light HTTP/1.1 server, very low CPU per request,
                  so the benchmark measures the load balancer and not Flask.
  --impl flask    Flask + threaded Werkzeug server (the stack named in the
                  proposal). Same endpoints and the same delay/worker model.
"""
import argparse
import asyncio
import json
import sys
import time
from urllib.parse import parse_qs, urlsplit


class State:
    def __init__(self, name, delay_ms, workers, size):
        self.name = name
        self.delay_ms = delay_ms
        self.workers = workers
        self.size = size
        self.served = 0
        self.health_status = 200
        self.started = time.time()

    def body(self):
        head = "backend=%s delay_ms=%s workers=%s\n" % (self.name, self.delay_ms, self.workers)
        pad = max(0, self.size - len(head))
        return (head + "x" * pad).encode()

    def stats(self):
        return {
            "name": self.name,
            "served": self.served,
            "delay_ms": self.delay_ms,
            "workers": self.workers,
            "uptime_s": round(time.time() - self.started, 2),
        }


def http_response(status, reason, body, name, keep_alive=True):
    head = (
        "HTTP/1.1 %d %s\r\n"
        "Content-Type: text/plain\r\n"
        "Content-Length: %d\r\n"
        "X-Backend: %s\r\n"
        "Connection: %s\r\n\r\n"
    ) % (status, reason, len(body), name, "keep-alive" if keep_alive else "close")
    return head.encode() + body


# --------------------------------------------------------------------------
# asyncio implementation
# --------------------------------------------------------------------------
async def run_asyncio(args, st):
    sem = asyncio.Semaphore(st.workers)

    async def handle(reader, writer):
        try:
            while True:
                try:
                    head = await reader.readuntil(b"\r\n\r\n")
                except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError):
                    break
                first, _, rest = head.partition(b"\r\n")
                parts = first.split(b" ")
                if len(parts) < 3:
                    break
                target = parts[1].decode("latin-1")
                lower = rest.lower()
                keep = parts[2] == b"HTTP/1.1" and b"connection: close" not in lower
                idx = lower.find(b"content-length:")
                if idx >= 0:
                    end = lower.find(b"\r\n", idx)
                    n = int(lower[idx + 15:end if end >= 0 else None].strip() or 0)
                    if n:
                        await reader.readexactly(n)

                url = urlsplit(target)
                path = url.path
                if path == "/health":
                    if st.health_status == 200:
                        resp = http_response(200, "OK", b"OK\n", st.name, keep)
                    else:
                        resp = http_response(st.health_status, "Unhealthy", b"sick\n", st.name, keep)
                elif path == "/stats":
                    resp = http_response(200, "OK", json.dumps(st.stats()).encode(), st.name, keep)
                elif path == "/control/health":
                    q = parse_qs(url.query)
                    st.health_status = int(q.get("status", ["200"])[0])
                    resp = http_response(200, "OK", b"ok\n", st.name, keep)
                else:
                    delay = st.delay_ms
                    if url.query:
                        q = parse_qs(url.query)
                        if "delay" in q:
                            try:
                                delay = float(q["delay"][0])
                            except ValueError:
                                pass
                    async with sem:
                        await asyncio.sleep(delay / 1000.0)
                    st.served += 1
                    resp = http_response(200, "OK", st.body(), st.name, keep)
                writer.write(resp)
                await writer.drain()
                if not keep:
                    break
        except (ConnectionError, asyncio.CancelledError):
            pass
        finally:
            try:
                writer.close()
            except Exception:
                pass

    server = await asyncio.start_server(handle, args.bind, args.port, backlog=2048)
    print("[%s] asyncio backend on %s:%d delay=%sms workers=%d"
          % (st.name, args.bind, args.port, st.delay_ms, st.workers), flush=True)
    async with server:
        await server.serve_forever()


# --------------------------------------------------------------------------
# Flask implementation
# --------------------------------------------------------------------------
def run_flask(args, st):
    import threading
    from flask import Flask, Response, request
    from werkzeug.serving import WSGIRequestHandler

    WSGIRequestHandler.protocol_version = "HTTP/1.1"  # keep-alive
    app = Flask(st.name)
    sem = threading.BoundedSemaphore(st.workers)
    lock = threading.Lock()

    def reply(status, body):
        r = Response(body, status=status, mimetype="text/plain")
        r.headers["X-Backend"] = st.name
        return r

    @app.route("/health")
    def health():
        return reply(st.health_status, b"OK\n" if st.health_status == 200 else b"sick\n")

    @app.route("/stats")
    def stats():
        return reply(200, json.dumps(st.stats()).encode())

    @app.route("/control/health")
    def control():
        st.health_status = int(request.args.get("status", "200"))
        return reply(200, b"ok\n")

    @app.route("/", defaults={"p": ""})
    @app.route("/<path:p>")
    def index(p):
        delay = float(request.args.get("delay", st.delay_ms))
        with sem:
            time.sleep(delay / 1000.0)
        with lock:
            st.served += 1
        return reply(200, st.body())

    print("[%s] flask backend on %s:%d delay=%sms workers=%d"
          % (st.name, args.bind, args.port, st.delay_ms, st.workers), flush=True)
    # threads = workers + a few for /health and /stats
    app.run(host=args.bind, port=args.port, threaded=True, debug=False)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True)
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--delay-ms", type=float, default=10.0, help="artificial service time per request")
    ap.add_argument("--workers", type=int, default=16, help="max requests being served at once")
    ap.add_argument("--size", type=int, default=512, help="response body size in bytes")
    ap.add_argument("--impl", choices=["asyncio", "flask"], default="asyncio")
    args = ap.parse_args()

    st = State(args.name, args.delay_ms, args.workers, args.size)
    if args.impl == "flask":
        run_flask(args, st)
    else:
        try:
            asyncio.run(run_asyncio(args, st))
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    sys.exit(main())
