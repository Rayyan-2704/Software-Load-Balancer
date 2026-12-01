"""State kept by the load balancer for each backend server."""
import collections
import time


class Backend:
    def __init__(self, name, host, port):
        self.name = name
        self.host = host
        self.port = port

        # health (written by the health checker)
        self.healthy = True
        self.consec_fail = 0
        self.consec_ok = 0
        self.probes = 0
        self.probe_failures = 0
        self.last_probe_rtt_ms = None
        self.last_probe_error = None

        # administration (written by the admin API)
        self.draining = False

        # load
        self.active = 0          # requests currently being served by this backend
        self.total = 0           # responses relayed to clients
        self.errors = 0          # failed attempts (connect error, reset, timeout, ...)
        self.ewma_ms = None      # exponentially weighted moving average of response time

        # persistent connections to this backend: deque of (reader, writer, last_used)
        self.idle = collections.deque()
        self.conns_opened = 0
        self.conns_reused = 0

    # ------------------------------------------------------------------
    @property
    def eligible(self):
        """May this backend receive new requests?"""
        return self.healthy and not self.draining

    @property
    def state(self):
        if self.draining:
            return "drained" if self.active == 0 else "draining"
        return "up" if self.healthy else "down"

    def record_latency(self, ms, alpha=0.2):
        if self.ewma_ms is None:
            self.ewma_ms = ms
        else:
            self.ewma_ms = alpha * ms + (1.0 - alpha) * self.ewma_ms

    def close_idle(self):
        while self.idle:
            _, w, _ = self.idle.pop()
            try:
                w.close()
            except Exception:
                pass

    def snapshot(self):
        return {
            "name": self.name,
            "address": "%s:%d" % (self.host, self.port),
            "state": self.state,
            "healthy": self.healthy,
            "draining": self.draining,
            "active": self.active,
            "total": self.total,
            "errors": self.errors,
            "ewma_ms": None if self.ewma_ms is None else round(self.ewma_ms, 3),
            "consec_fail": self.consec_fail,
            "probes": self.probes,
            "probe_failures": self.probe_failures,
            "last_probe_rtt_ms": self.last_probe_rtt_ms,
            "conns_opened": self.conns_opened,
            "conns_reused": self.conns_reused,
            "idle_conns": len(self.idle),
        }

    def __repr__(self):
        return "<Backend %s %s:%d %s>" % (self.name, self.host, self.port, self.state)


def now():
    return time.time()
