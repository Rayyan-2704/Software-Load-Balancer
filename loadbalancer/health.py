"""Active health checker.

Every `interval` seconds, for every backend, open a fresh TCP connection and
send  GET /health  (HTTP/1.1, Connection: close). The probe succeeds when a
status line 2xx/3xx comes back within `timeout` seconds.

  * `fall` consecutive failures -> backend marked DOWN (removed from rotation)
  * `rise` consecutive successes while DOWN -> backend marked UP again

Probe loops of different backends start at random phases inside one interval
(like HAProxy). The time between a failure and its detection therefore is
    (fall - 1) * interval + (time until the next probe, 0..interval) [+ timeouts]
"""
import asyncio
import random
import time


class HealthChecker:
    def __init__(self, backends, events, interval=1.0, timeout=1.0, fall=3, rise=2,
                 path="/health", seed=None):
        self.backends = backends
        self.events = events          # callable(kind, backend_name, **fields)
        self.interval = interval
        self.timeout = timeout
        self.fall = fall
        self.rise = rise
        self.path = path
        self.rng = random.Random(seed)
        self.tasks = []

    def start(self):
        for b in self.backends:
            phase = self.rng.uniform(0, self.interval)
            self.tasks.append(asyncio.ensure_future(self._loop(b, phase)))

    def stop(self):
        for t in self.tasks:
            t.cancel()

    # ------------------------------------------------------------------
    async def probe(self, b):
        """Return (ok, rtt_ms, error)."""
        t0 = time.monotonic()
        writer = None
        try:
            async with asyncio.timeout(self.timeout):
                reader, writer = await asyncio.open_connection(b.host, b.port)
                req = ("GET %s HTTP/1.1\r\nHost: %s:%d\r\nUser-Agent: pylb-health/1.0\r\n"
                       "Connection: close\r\n\r\n" % (self.path, b.host, b.port))
                writer.write(req.encode())
                await writer.drain()
                line = await reader.readline()
            parts = line.split(b" ", 2)
            if len(parts) < 2 or not parts[1].isdigit():
                return False, None, "bad status line"
            status = int(parts[1])
            rtt = (time.monotonic() - t0) * 1000.0
            if 200 <= status < 400:
                return True, rtt, None
            return False, rtt, "status %d" % status
        except TimeoutError:
            return False, None, "timeout"
        except ConnectionRefusedError:
            return False, None, "connection refused"
        except OSError as e:
            return False, None, "%s" % (e.strerror or type(e).__name__)
        finally:
            if writer is not None:
                try:
                    writer.close()
                except Exception:
                    pass

    def record(self, b, ok, rtt, err):
        b.probes += 1
        b.last_probe_rtt_ms = None if rtt is None else round(rtt, 3)
        if ok:
            b.last_probe_error = None
            b.consec_fail = 0
            b.consec_ok += 1
            if not b.healthy and b.consec_ok >= self.rise:
                b.healthy = True
                self.events("UP", b.name, reason="%d consecutive successful probes" % b.consec_ok)
        else:
            b.probe_failures += 1
            b.last_probe_error = err
            b.consec_ok = 0
            b.consec_fail += 1
            if b.healthy and b.consec_fail >= self.fall:
                b.healthy = False
                b.close_idle()
                self.events("DOWN", b.name, reason="%d consecutive failed probes (%s)" % (b.consec_fail, err))

    async def _loop(self, b, phase):
        await asyncio.sleep(phase)
        loop = asyncio.get_running_loop()
        nxt = loop.time()
        while True:
            ok, rtt, err = await self.probe(b)
            self.record(b, ok, rtt, err)
            nxt += self.interval
            delay = nxt - loop.time()
            if delay < 0:          # probe took longer than the interval: do not pile up
                nxt = loop.time()
                delay = 0
            await asyncio.sleep(delay)
