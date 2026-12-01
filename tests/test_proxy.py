"""Integration tests: the real proxy and health checker against in-process fake backends on loopback."""
import asyncio
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from loadbalancer.backend import Backend  # noqa: E402
from loadbalancer.health import HealthChecker  # noqa: E402
from loadbalancer.proxy import LoadBalancer  # noqa: E402


class FakeBackend:
    """Tiny HTTP server whose behaviour can be switched. modes:
    normal | chunked | close_delimited | hang | reset (reads the request, then drops the connection) | big"""

    def __init__(self, name, mode="normal", delay=0.0):
        self.name, self.mode, self.delay = name, mode, delay
        self.server = None
        self.port = 0
        self.writers = set()
        self.requests = []       # (method, path, headers)
        self.connections = 0

    async def start(self, port=0):
        self.server = await asyncio.start_server(self.handle, "127.0.0.1", port)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def kill(self):
        self.server.close()
        for w in list(self.writers):
            w.close()
        self.writers.clear()
        await asyncio.sleep(0.02)

    async def handle(self, reader, writer):
        self.writers.add(writer)
        self.connections += 1
        try:
            while True:
                head = await reader.readuntil(b"\r\n\r\n")
                lines = head.decode().split("\r\n")
                method, path, _ = lines[0].split(" ")
                hdrs = {l.split(":", 1)[0].lower(): l.split(":", 1)[1].strip() for l in lines[1:] if ":" in l}
                n = int(hdrs.get("content-length", 0))
                if n:
                    await reader.readexactly(n)
                if path == "/health":
                    writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nOK")
                    await writer.drain()
                    break
                self.requests.append((method, path, hdrs))
                if self.mode == "reset":
                    break
                if self.mode == "hang":
                    await asyncio.sleep(30)
                    break
                if self.delay:
                    await asyncio.sleep(self.delay)
                if self.mode == "chunked":
                    writer.write(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nX-Backend: %s\r\n\r\n"
                                 b"5\r\nhello\r\n6\r\n world\r\n0\r\n\r\n" % self.name.encode())
                elif self.mode == "close_delimited":
                    writer.write(b"HTTP/1.1 200 OK\r\nX-Backend: %s\r\nConnection: close\r\n\r\nuntil-close"
                                 % self.name.encode())
                    await writer.drain()
                    break
                elif self.mode == "big":
                    body = b"z" * 300000
                    writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\nX-Backend: %s\r\n\r\n"
                                 % (len(body), self.name.encode()) + body)
                else:
                    body = ("hello from %s" % self.name).encode()
                    writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\nX-Backend: %s\r\n\r\n"
                                 % (len(body), self.name.encode()) + body)
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            self.writers.discard(writer)
            writer.close()


async def request(reader, writer, method="GET", path="/", headers=None, body=b""):
    h = {"Host": "test"}
    h.update(headers or {})
    if body:
        h["Content-Length"] = str(len(body))
    raw = ("%s %s HTTP/1.1\r\n" % (method, path) + "".join("%s: %s\r\n" % kv for kv in h.items()) + "\r\n").encode() + body
    writer.write(raw)
    await writer.drain()
    head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
    lines = head.decode().split("\r\n")
    status = int(lines[0].split(" ")[1])
    rh = {l.split(":", 1)[0].lower(): l.split(":", 1)[1].strip() for l in lines[1:] if ":" in l}
    if rh.get("transfer-encoding") == "chunked":
        data = b""
        while True:
            size = int((await reader.readline()).strip(), 16)
            if size == 0:
                await reader.readline()
                break
            data += await reader.readexactly(size)
            await reader.readline()
    elif "content-length" in rh:
        data = await reader.readexactly(int(rh["content-length"]))
    else:
        data = await reader.read()
    return status, rh, data


class ProxyCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.backs = []
        self.lb = None
        self.server = None

    async def asyncTearDown(self):
        if self.lb and self.lb.health:
            self.lb.health.stop()
        if self.server:
            self.server.close()
        for b in self.backs:
            if b.server and b.server.is_serving():
                await b.kill()

    async def make(self, modes=("normal", "normal", "normal"), algo="round_robin", health=False,
                   interval=0.1, fall=3, rise=2, **lbkw):
        self.backs = [await FakeBackend("b%d" % (i + 1), m).start() for i, m in enumerate(modes)]
        backends = [Backend(b.name, "127.0.0.1", b.port) for b in self.backs]
        self.lb = LoadBalancer(backends, algorithm=algo, **lbkw)
        self.lb.event = lambda kind, backend=None, **f: self.events.append((time.time(), kind, backend)) \
            or None
        self.events = []
        if health:
            self.lb.health = HealthChecker(backends, self.lb.event, interval=interval, timeout=0.5,
                                           fall=fall, rise=rise, seed=1)
            self.lb.health.start()
        self.server = await asyncio.start_server(self.lb.handle_client, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self.lb

    async def conn(self):
        return await asyncio.open_connection("127.0.0.1", self.port)

    # ------------------------------------------------------------------
    async def test_round_robin_and_keepalive_reuse(self):
        lb = await self.make()
        r, w = await self.conn()
        seen = []
        for _ in range(30):
            st, h, body = await request(r, w)
            self.assertEqual(st, 200)
            seen.append(h["x-backend"])
        self.assertEqual(seen, ["b1", "b2", "b3"] * 10)
        opened = sum(b.conns_opened for b in lb.backends)
        reused = sum(b.conns_reused for b in lb.backends)
        self.assertLessEqual(opened, 3)               # one connection per backend, then reused
        self.assertEqual(reused, 27)
        self.assertEqual(lb.stats["client_conns"], 1)
        w.close()

    async def test_x_forwarded_for_added_and_hop_by_hop_removed(self):
        await self.make(modes=("normal",))
        r, w = await self.conn()
        await request(r, w, headers={"X-Forwarded-For": "9.9.9.9", "Keep-Alive": "timeout=5"})
        _, _, hdrs = self.backs[0].requests[0]
        self.assertEqual(hdrs["x-forwarded-for"], "9.9.9.9, 127.0.0.1")
        self.assertNotIn("keep-alive", hdrs)
        w.close()

    async def test_failover_without_errors_through_retries(self):
        lb = await self.make()
        r, w = await self.conn()
        for _ in range(3):
            await request(r, w)
        await self.backs[1].kill()                   # no health checking: the proxy must retry by itself
        statuses = [(await request(r, w))[0] for _ in range(30)]
        self.assertEqual(set(statuses), {200})
        self.assertGreater(lb.stats["retries"], 0)
        self.assertGreater(lb.backends[1].errors, 0)
        w.close()

    async def test_retries_disabled_surfaces_the_error(self):
        await self.make(retries=0)
        r, w = await self.conn()
        await request(r, w)
        await self.backs[1].kill()
        statuses = []
        for _ in range(6):
            r, w = await self.conn()
            statuses.append((await request(r, w))[0])
            w.close()
        self.assertIn(502, statuses)

    async def test_health_check_removes_and_readmits_backend(self):
        lb = await self.make(health=True, interval=0.1, fall=3, rise=2)
        await asyncio.sleep(0.35)
        self.assertTrue(all(b.healthy for b in lb.backends))
        port = self.backs[1].port
        t_kill = time.time()
        await self.backs[1].kill()
        down = None
        while time.time() - t_kill < 3:
            if not lb.backends[1].healthy:
                down = time.time() - t_kill
                break
            await asyncio.sleep(0.01)
        self.assertIsNotNone(down)
        self.assertGreater(down, 0.15)               # at least 2 more probe intervals after the first failure
        self.assertLess(down, 0.5)                   # first failure within 0.1 s + 2 * 0.1 s + slack
        r, w = await self.conn()
        seen = {(await request(r, w))[1]["x-backend"] for _ in range(20)}
        self.assertEqual(seen, {"b1", "b3"})
        # restart on the same port
        self.backs[1] = await FakeBackend("b2").start(port)
        t_up = time.time()
        while time.time() - t_up < 3 and not lb.backends[1].healthy:
            await asyncio.sleep(0.01)
        self.assertTrue(lb.backends[1].healthy)
        seen = {(await request(r, w))[1]["x-backend"] for _ in range(9)}
        self.assertEqual(seen, {"b1", "b2", "b3"})
        kinds = [(k, b) for _, k, b in self.events if k in ("DOWN", "UP")]
        self.assertEqual(kinds, [("DOWN", "b2"), ("UP", "b2")])
        w.close()

    async def test_all_backends_down_gives_503(self):
        lb = await self.make(health=True, interval=0.05, fall=2)
        for b in self.backs:
            await b.kill()
        await asyncio.sleep(0.5)
        r, w = await self.conn()
        st, _, _ = await request(r, w)
        self.assertEqual(st, 503)
        self.assertEqual(lb.stats["resp_503"], 1)
        w.close()

    async def test_post_is_not_retried_after_the_request_was_sent(self):
        await self.make(modes=("reset", "normal"))
        r, w = await self.conn()
        st, h, _ = await request(r, w, "POST", "/p", body=b"data")        # round robin: b1 first
        self.assertEqual(st, 502)
        self.assertEqual(len(self.backs[1].requests), 0)                    # b2 never saw the POST
        r2, w2 = await self.conn()
        st, h, _ = await request(r2, w2, "GET", "/g")                       # GET: retried on b2
        self.assertEqual(st, 200)
        self.assertEqual(h["x-backend"], "b2")
        w.close()
        w2.close()

    async def test_response_timeout_returns_504_for_post_and_retries_get(self):
        await self.make(modes=("hang", "normal"), response_timeout=0.3)
        r, w = await self.conn()
        st, _, _ = await request(r, w, "POST", "/p", body=b"x")
        self.assertEqual(st, 504)
        r2, w2 = await self.conn()
        st, h, _ = await request(r2, w2, "GET", "/g")
        self.assertEqual(st, 200)
        self.assertEqual(h["x-backend"], "b2")
        w.close()
        w2.close()

    async def test_draining_stops_new_requests_and_finishes_old_ones(self):
        lb = await self.make(modes=("normal", "normal"))
        self.backs[0].delay = 0.3
        r, w = await self.conn()
        slow = asyncio.ensure_future(request(r, w))                  # goes to b1 and takes 0.3 s
        await asyncio.sleep(0.05)
        self.assertEqual(lb.backends[0].active, 1)
        lb.drain("b1")
        self.assertEqual(lb.backends[0].state, "draining")
        r2, w2 = await self.conn()
        seen = {(await request(r2, w2))[1]["x-backend"] for _ in range(6)}
        self.assertEqual(seen, {"b2"})
        st, h, _ = await slow                                         # in-flight request was not cut
        self.assertEqual((st, h["x-backend"]), (200, "b1"))
        await asyncio.sleep(0.1)
        self.assertEqual(lb.backends[0].state, "drained")
        self.assertIn("DRAINED", [k for _, k, _ in self.events])
        lb.drain("b1", False)
        self.assertEqual(lb.backends[0].state, "up")
        w.close()
        w2.close()

    async def test_chunked_and_close_delimited_and_large_bodies(self):
        await self.make(modes=("chunked",))
        r, w = await self.conn()
        st, h, data = await request(r, w)
        self.assertEqual((st, data), (200, b"hello world"))
        st, h, data = await request(r, w)                                 # connection stays usable
        self.assertEqual(data, b"hello world")
        w.close()
        await self.backs[0].kill()
        await self.make(modes=("close_delimited",))
        r, w = await self.conn()
        st, h, data = await request(r, w)
        self.assertEqual(data, b"until-close")
        self.assertEqual(h["connection"], "close")
        w.close()
        await self.backs[0].kill()
        await self.make(modes=("big",))
        r, w = await self.conn()
        st, h, data = await request(r, w)
        self.assertEqual((st, len(data)), (200, 300000))
        st, h, data = await request(r, w)
        self.assertEqual(len(data), 300000)
        w.close()

    async def test_ip_hash_through_the_proxy_is_sticky(self):
        await self.make(algo="ip_hash")
        seen = set()
        for _ in range(8):
            r, w = await self.conn()
            seen.add((await request(r, w))[1]["x-backend"])
            w.close()
        self.assertEqual(len(seen), 1)               # one client IP -> one backend

    async def test_chunked_request_body_is_rejected(self):
        await self.make(modes=("normal",))
        r, w = await self.conn()
        w.write(b"POST / HTTP/1.1\r\nHost: t\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n")
        await w.drain()
        head = await r.readuntil(b"\r\n\r\n")
        self.assertIn(b"501", head.split(b"\r\n")[0])
        w.close()

    async def test_admin_snapshot_and_algorithm_switch(self):
        lb = await self.make()
        r, w = await self.conn()
        await request(r, w)
        snap = lb.snapshot()
        self.assertEqual(snap["algorithm"]["name"], "round_robin")
        self.assertEqual(sum(b["total"] for b in snap["backends"]), 1)
        # switch through the admin handler
        srv = await asyncio.start_server(lb.handle_admin, "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        ar, aw = await asyncio.open_connection("127.0.0.1", port)
        aw.write(b"POST /admin/algo?name=least_conn HTTP/1.1\r\nHost: x\r\n\r\n")
        await aw.drain()
        self.assertIn(b'"least_conn"', await ar.read())
        self.assertEqual(lb.algo.name, "least_conn")
        srv.close()
        w.close()


if __name__ == "__main__":
    unittest.main()
