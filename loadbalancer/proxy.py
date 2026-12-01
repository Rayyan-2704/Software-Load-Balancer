"""HTTP/1.1 reverse proxy (L7 load balancer) built on asyncio streams.

Client leg   : client --TCP--> LB (persistent connections, one request at a time)
Backend leg  : LB --TCP--> backend (pooled persistent connections, reused)

Behaviour
  * request bodies are read with Content-Length (chunked request bodies: 501)
  * responses are relayed with Content-Length, chunked, or close-delimited framing
  * X-Forwarded-For is added; hop-by-hop headers are removed
  * a request that fails *before any response byte reaches the client* is
    retried on another backend when that is safe:
        - connect failure                       -> any method (nothing was sent)
        - reset / timeout / stale kept-alive    -> GET, HEAD, OPTIONS only
  * 503 when no backend is available, 502 / 504 when every attempt failed
  * admin API (JSON) for stats, events, draining and switching algorithms
"""
import asyncio
import collections
import json
import sys
import time
from urllib.parse import parse_qs, urlsplit

from .algorithms import make_algorithm

HOP_BY_HOP = {b"connection", b"keep-alive", b"proxy-authenticate", b"proxy-authorization",
              b"proxy-connection", b"te", b"trailer", b"transfer-encoding", b"upgrade"}
SAFE_METHODS = {b"GET", b"HEAD", b"OPTIONS"}
LIMIT = 1 << 16


class UpstreamError(Exception):
    """kind: connect | stale | reset | timeout | proto | midbody"""

    def __init__(self, kind, detail="", sent_to_client=False):
        super().__init__("%s: %s" % (kind, detail))
        self.kind = kind
        self.detail = detail
        self.sent_to_client = sent_to_client


class BadRequest(Exception):
    pass


def parse_head(head):
    """head: bytes ending with CRLFCRLF -> (first_line_parts, [(lname, name, value)])"""
    lines = head[:-4].split(b"\r\n")
    parts = lines[0].split(b" ", 2)
    if len(parts) != 3:
        raise BadRequest("malformed start line")
    headers = []
    for ln in lines[1:]:
        k, sep, v = ln.partition(b":")
        if not sep:
            raise BadRequest("malformed header")
        k = k.strip()
        headers.append((k.lower(), k, v.strip()))
    return parts, headers


def simple_response(status, reason, body, keep_alive, extra=b""):
    head = (b"HTTP/1.1 %d %s\r\nContent-Type: text/plain\r\nContent-Length: %d\r\n%sConnection: %s\r\n\r\n"
            % (status, reason, len(body), extra, b"keep-alive" if keep_alive else b"close"))
    return head + body


class LoadBalancer:
    def __init__(self, backends, algorithm="round_robin", connect_timeout=1.0, response_timeout=5.0,
                 retries=2, idle_timeout=30.0, pool_size=1024, client_idle_timeout=60.0,
                 access_log=False):
        self.backends = backends
        self.algo = make_algorithm(algorithm) if isinstance(algorithm, str) else algorithm
        self.connect_timeout = connect_timeout
        self.response_timeout = response_timeout
        self.retries = retries
        self.idle_timeout = idle_timeout
        self.pool_size = pool_size
        self.client_idle_timeout = client_idle_timeout
        self.access_log = access_log
        self.event_log = collections.deque(maxlen=2000)
        self.started = time.time()
        self.stats = collections.Counter()
        self.client_active = 0
        self.health = None

    # ------------------------------------------------------------------ events
    def event(self, kind, backend=None, **fields):
        evt = {"t": round(time.time(), 6), "event": kind, "backend": backend}
        evt.update(fields)
        self.event_log.append(evt)
        print(json.dumps(evt), flush=True)

    # --------------------------------------------------------------- client side
    async def handle_client(self, reader, writer):
        peer = writer.get_extra_info("peername")
        client_ip = peer[0] if peer else "0.0.0.0"
        self.stats["client_conns"] += 1
        self.client_active += 1
        try:
            while True:
                try:
                    async with asyncio.timeout(self.client_idle_timeout):
                        head = await reader.readuntil(b"\r\n\r\n")
                except (asyncio.IncompleteReadError, asyncio.LimitOverrunError,
                        TimeoutError, ConnectionError):
                    break
                try:
                    (method, target, version), headers = parse_head(head)
                except BadRequest:
                    writer.write(simple_response(400, b"Bad Request", b"bad request\n", False))
                    break

                conn_tokens = b",".join(v.lower() for ln, _, v in headers if ln == b"connection")
                if version == b"HTTP/1.1":
                    keep = b"close" not in conn_tokens
                else:
                    keep = b"keep-alive" in conn_tokens

                clen = 0
                chunked_req = False
                for ln, _, v in headers:
                    if ln == b"content-length":
                        try:
                            clen = int(v)
                        except ValueError:
                            clen = -1
                    elif ln == b"transfer-encoding":
                        chunked_req = True
                if clen < 0 or chunked_req:
                    writer.write(simple_response(501, b"Not Implemented",
                                                 b"chunked request bodies are not supported\n", False))
                    break
                body = b""
                if clen:
                    try:
                        body = await reader.readexactly(clen)
                    except (asyncio.IncompleteReadError, ConnectionError):
                        break

                req = self._build_upstream_request(method, target, headers, client_ip, body)
                self.stats["requests"] += 1
                ok = await self._serve(writer, client_ip, method, target, req, keep)
                try:
                    await writer.drain()
                except ConnectionError:
                    break
                if not (ok and keep):
                    break
        except (ConnectionError, asyncio.CancelledError):
            pass
        finally:
            self.client_active -= 1
            try:
                writer.close()
            except Exception:
                pass

    @staticmethod
    def _build_upstream_request(method, target, headers, client_ip, body):
        out = [b"%s %s HTTP/1.1" % (method, target)]
        xff = None
        for ln, name, value in headers:
            if ln in HOP_BY_HOP:
                continue
            if ln == b"x-forwarded-for":
                xff = value
                continue
            out.append(name + b": " + value)
        ip = client_ip.encode()
        out.append(b"X-Forwarded-For: " + ((xff + b", " + ip) if xff else ip))
        out.append(b"Connection: keep-alive")
        return b"\r\n".join(out) + b"\r\n\r\n" + body

    # -------------------------------------------------------------- dispatching
    async def _serve(self, cw, client_ip, method, target, req, keep):
        """Pick a backend, forward, retry when safe. Returns True when the client
        connection may be reused."""
        safe = method in SAFE_METHODS
        tried = set()
        failures = 0
        stale_retried = False
        last = None
        while True:
            cands = [b for b in self.backends if b.eligible and b.name not in tried]
            b = self.algo.pick(cands, client_ip)
            if b is None:
                any_eligible = any(x.eligible for x in self.backends)
                if not any_eligible:
                    self.stats["resp_503"] += 1
                    cw.write(simple_response(503, b"Service Unavailable", b"no healthy backend\n", keep))
                else:
                    code = 504 if (last and last.kind == "timeout") else 502
                    self.stats["resp_%d" % code] += 1
                    reason = b"Gateway Timeout" if code == 504 else b"Bad Gateway"
                    cw.write(simple_response(code, reason, b"all attempts failed\n", keep))
                return True
            b.active += 1
            t0 = time.monotonic()
            try:
                keep_client, status = await self._attempt(b, cw, method, req, keep)
                ms = (time.monotonic() - t0) * 1000.0
                b.total += 1
                b.record_latency(ms)
                self.algo.on_response(b, ms, True)
                self.stats["resp_%dxx" % (status // 100)] += 1
                if self.access_log:
                    print("%s %s %s -> %s %d %.1fms" % (client_ip, method.decode(), target.decode("latin-1"),
                                                         b.name, status, ms), flush=True)
                return keep_client
            except UpstreamError as e:
                b.errors += 1
                last = e
                self.algo.on_response(b, (time.monotonic() - t0) * 1000.0, False)
                if e.sent_to_client:
                    self.stats["abort_midbody"] += 1
                    return False        # headers already went out: cannot retry or answer
                if e.kind == "stale" and not stale_retried and self.retries > 0:
                    stale_retried = True   # kept-alive connection had been closed by the peer
                    self.stats["retries"] += 1
                    continue
                failures += 1
                tried.add(b.name)
                retryable = e.kind == "connect" or (safe and e.kind in ("stale", "reset", "timeout"))
                if retryable and failures <= self.retries:
                    self.stats["retries"] += 1
                    continue
                code = 504 if e.kind == "timeout" else 502
                self.stats["resp_%d" % code] += 1
                reason = b"Gateway Timeout" if code == 504 else b"Bad Gateway"
                cw.write(simple_response(code, reason, ("upstream %s\n" % e.kind).encode(), keep))
                return True
            finally:
                b.active -= 1

    # ----------------------------------------------------------- backend side
    async def _get_conn(self, b):
        now = time.monotonic()
        while b.idle:
            r, w, ts = b.idle.pop()
            if now - ts > self.idle_timeout or w.is_closing() or r.at_eof():
                w.close()
                continue
            b.conns_reused += 1
            return r, w, True
        try:
            async with asyncio.timeout(self.connect_timeout):
                r, w = await asyncio.open_connection(b.host, b.port, limit=LIMIT)
        except (OSError, TimeoutError) as e:
            raise UpstreamError("connect", type(e).__name__)
        b.conns_opened += 1
        return r, w, False

    async def _attempt(self, b, cw, method, req, keep):
        """One try on backend b. Returns (client_keepalive, status)."""
        r, w, reused = await self._get_conn(b)
        reuse_ok = False
        try:
            w.write(req)
            try:
                await w.drain()
                async with asyncio.timeout(self.response_timeout):
                    head = await r.readuntil(b"\r\n\r\n")
            except asyncio.IncompleteReadError as e:
                raise UpstreamError("stale" if (reused and not e.partial) else "reset", "eof before response")
            except TimeoutError:
                raise UpstreamError("timeout", "no response head")
            except asyncio.LimitOverrunError:
                raise UpstreamError("proto", "response head too large")
            except OSError as e:
                raise UpstreamError("stale" if reused else "reset", type(e).__name__)

            try:
                (version, status_b, reason), headers = parse_head(head)
                status = int(status_b)
            except (BadRequest, ValueError):
                raise UpstreamError("proto", "bad response head")

            no_body = method == b"HEAD" or status in (204, 304) or 100 <= status < 200
            clen = None
            chunked = False
            up_close = version != b"HTTP/1.1"
            out = [b"HTTP/1.1 %d %s" % (status, reason)]
            for ln, name, value in headers:
                if ln == b"content-length":
                    try:
                        clen = int(value)
                    except ValueError:
                        raise UpstreamError("proto", "bad content-length")
                elif ln == b"transfer-encoding" and b"chunked" in value.lower():
                    chunked = True
                elif ln == b"connection" and b"close" in value.lower():
                    up_close = True
                if ln in HOP_BY_HOP and ln != b"transfer-encoding":
                    continue
                out.append(name + b": " + value)
            framed = no_body or chunked or clen is not None
            client_keep = keep and framed
            out.append(b"Connection: keep-alive" if client_keep else b"Connection: close")
            head_out = b"\r\n".join(out) + b"\r\n\r\n"

            if no_body:
                cw.write(head_out)
                reuse_ok = not up_close
            elif clen is not None and clen <= LIMIT:
                # small body: read it completely first, so that a failure here can still be retried
                try:
                    async with asyncio.timeout(self.response_timeout):
                        body = await r.readexactly(clen)
                except asyncio.IncompleteReadError:
                    raise UpstreamError("reset", "eof inside body")
                except TimeoutError:
                    raise UpstreamError("timeout", "body")
                except OSError as e:
                    raise UpstreamError("reset", type(e).__name__)
                cw.write(head_out + body)
                reuse_ok = not up_close
            else:
                # large / chunked / close-delimited: stream; after this point no retry is possible
                cw.write(head_out)
                try:
                    if chunked:
                        await self._relay_chunked(r, cw)
                        reuse_ok = not up_close
                    elif clen is not None:
                        remaining = clen
                        while remaining:
                            data = await r.read(min(remaining, LIMIT))
                            if not data:
                                raise UpstreamError("midbody", "eof", sent_to_client=True)
                            cw.write(data)
                            remaining -= len(data)
                            await cw.drain()
                        reuse_ok = not up_close
                    else:
                        while True:
                            data = await r.read(LIMIT)
                            if not data:
                                break
                            cw.write(data)
                            await cw.drain()
                        reuse_ok = False
                except UpstreamError:
                    raise
                except (asyncio.IncompleteReadError, OSError) as e:
                    raise UpstreamError("midbody", type(e).__name__, sent_to_client=True)
            return client_keep, status
        except BaseException:
            reuse_ok = False
            raise
        finally:
            if reuse_ok and len(b.idle) < self.pool_size and b.healthy:
                b.idle.append((r, w, time.monotonic()))
            else:
                w.close()

    @staticmethod
    async def _relay_chunked(r, cw):
        while True:
            line = await r.readline()
            cw.write(line)
            size = int(line.split(b";")[0].strip(), 16)
            if size == 0:
                while True:
                    t = await r.readline()
                    cw.write(t)
                    if t in (b"\r\n", b"\n", b""):
                        return
            cw.write(await r.readexactly(size + 2))
            await cw.drain()

    # --------------------------------------------------------------------- admin
    def snapshot(self):
        return {
            "algorithm": self.algo.describe(),
            "uptime_s": round(time.time() - self.started, 3),
            "now": round(time.time(), 6),
            "client_active": self.client_active,
            "counters": dict(self.stats),
            "backends": [b.snapshot() for b in self.backends],
        }

    def drain(self, name, on=True):
        for b in self.backends:
            if b.name == name:
                b.draining = on
                self.event("DRAIN_START" if on else "DRAIN_CANCEL", name, active=b.active)
                if on:
                    asyncio.ensure_future(self._wait_drained(b))
                return True
        return False

    async def _wait_drained(self, b):
        t0 = time.monotonic()
        while b.draining and b.active > 0:
            await asyncio.sleep(0.05)
        if b.draining:
            self.event("DRAINED", b.name, waited_s=round(time.monotonic() - t0, 3))

    async def handle_admin(self, reader, writer):
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
            (method, target, _), _h = parse_head(head)
            url = urlsplit(target.decode("latin-1"))
            q = parse_qs(url.query)
            status, payload = 200, None
            if url.path == "/admin/stats":
                payload = self.snapshot()
            elif url.path == "/admin/events":
                payload = list(self.event_log)
            elif url.path == "/admin/drain" and method == b"POST":
                ok = self.drain(q.get("backend", [""])[0], True)
                status, payload = (200, {"ok": True}) if ok else (404, {"error": "unknown backend"})
            elif url.path == "/admin/enable" and method == b"POST":
                ok = self.drain(q.get("backend", [""])[0], False)
                status, payload = (200, {"ok": True}) if ok else (404, {"error": "unknown backend"})
            elif url.path == "/admin/algo" and method == b"POST":
                try:
                    self.algo = make_algorithm(q.get("name", [""])[0])
                    self.event("ALGO", None, algorithm=self.algo.name)
                    payload = {"ok": True, "algorithm": self.algo.name}
                except ValueError as e:
                    status, payload = 400, {"error": str(e)}
            else:
                status, payload = 404, {"error": "not found"}
            body = json.dumps(payload).encode()
            writer.write(b"HTTP/1.1 %d OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\n"
                         b"Connection: close\r\n\r\n%s" % (status, len(body), body))
            await writer.drain()
        except Exception:
            pass
        finally:
            writer.close()
