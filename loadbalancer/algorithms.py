"""Backend selection algorithms.

Every algorithm implements
    pick(candidates, client_ip) -> Backend or None
where `candidates` is the list of backends that are currently allowed to
receive traffic (healthy, not draining, not already tried for this request).
`on_response(backend, latency_ms, ok)` lets adaptive algorithms learn.

Algorithms
  round_robin   rotate through the candidates
  least_conn    fewest active requests; ties rotate
  ip_hash       crc32(client ip) modulo number of candidates (sticky, but
                remaps many clients whenever the candidate set changes)
  consistent    hash ring with virtual nodes (sticky, and only the clients of a
                failed backend move)
  dynamic       smooth weighted round robin; weight = 1 / EWMA response time
  thompson      optional ML mode: Thompson sampling over per-backend latency,
                falls back to least_conn while it is uncertain
"""
import bisect
import math
import random
import zlib


class Algorithm:
    name = "base"

    def pick(self, candidates, client_ip):
        raise NotImplementedError

    def on_response(self, backend, latency_ms, ok):
        pass

    def describe(self):
        return {"name": self.name}


class RoundRobin(Algorithm):
    name = "round_robin"

    def __init__(self):
        self._i = 0

    def pick(self, candidates, client_ip):
        if not candidates:
            return None
        b = candidates[self._i % len(candidates)]
        self._i += 1
        return b


class LeastConnections(Algorithm):
    name = "least_conn"

    def __init__(self):
        self._i = 0

    def pick(self, candidates, client_ip):
        n = len(candidates)
        if n == 0:
            return None
        start = self._i % n
        self._i += 1
        best = None
        for k in range(n):
            b = candidates[(start + k) % n]
            if best is None or b.active < best.active:
                best = b
        return best


class IPHash(Algorithm):
    name = "ip_hash"

    def pick(self, candidates, client_ip):
        if not candidates:
            return None
        h = zlib.crc32(client_ip.encode())
        return candidates[h % len(candidates)]


class ConsistentHash(Algorithm):
    """Hash ring. Each backend owns `vnodes` points on the ring; a client maps
    to the first point clockwise from its hash. Unavailable backends are
    skipped, so only the clients of a failed backend move."""
    name = "consistent"

    def __init__(self, vnodes=100):
        self.vnodes = vnodes
        self._names = None
        self._points = []
        self._owners = []

    def _build(self, names):
        pts = []
        for n in names:
            for v in range(self.vnodes):
                pts.append((zlib.crc32(("%s#%d" % (n, v)).encode()), n))
        pts.sort()
        self._points = [p for p, _ in pts]
        self._owners = [o for _, o in pts]
        self._names = tuple(names)

    def pick(self, candidates, client_ip):
        if not candidates:
            return None
        # The ring is built from all backends ever seen, not just the candidates,
        # so that the position of a client does not depend on who is healthy.
        names = tuple(sorted(set(self._names or ()) | {b.name for b in candidates}))
        if names != self._names:
            self._build(names)
        by_name = {b.name: b for b in candidates}
        h = zlib.crc32(client_ip.encode())
        i = bisect.bisect(self._points, h) % len(self._points)
        for k in range(len(self._points)):
            owner = self._owners[(i + k) % len(self._points)]
            if owner in by_name:
                return by_name[owner]
        return None


class DynamicWeight(Algorithm):
    """Smooth weighted round robin whose weights follow measured latency.

    weight(b) = 1 / EWMA(response time of b)    (a backend that answers twice
    as fast receives twice the share). A backend with no samples yet gets the
    average weight. A small floor keeps every backend sampled so its EWMA stays
    fresh."""
    name = "dynamic"

    def __init__(self, floor=0.02, power=1.0):
        self.floor = floor
        self.power = power
        self._current = {}

    def weights(self, candidates):
        known = [b.ewma_ms for b in candidates if b.ewma_ms]
        default = (sum(known) / len(known)) if known else 1.0
        raw = {}
        for b in candidates:
            lat = max(b.ewma_ms or default, 0.2)
            raw[b.name] = 1.0 / (lat ** self.power)
        top = max(raw.values())
        return {n: max(w / top, self.floor) for n, w in raw.items()}

    def pick(self, candidates, client_ip):
        if not candidates:
            return None
        w = self.weights(candidates)
        total = sum(w.values())
        best = None
        best_cur = -math.inf
        for b in candidates:
            cur = self._current.get(b.name, 0.0) + w[b.name]
            self._current[b.name] = cur
            if cur > best_cur:
                best, best_cur = b, cur
        self._current[best.name] -= total
        return best

    def describe(self):
        return {"name": self.name, "power": self.power, "floor": self.floor}


class ThompsonSampling(Algorithm):
    """Optional ML-assisted mode (NumPy-free, no external service).

    Each backend is an arm of a multi-armed bandit whose cost is response time.
    We keep an exponentially discounted mean and variance of latency per arm
    (discounting handles drifting load), draw one sample from
    Normal(mean, var / n_eff) for each arm and send the request to the arm with
    the smallest sample. While any arm has fewer than `min_samples` effective
    observations the algorithm falls back to least connections."""
    name = "thompson"

    def __init__(self, discount=0.98, min_samples=8, seed=None):
        self.discount = discount
        self.min_samples = min_samples
        self.rng = random.Random(seed)
        self.stats = {}  # name -> [n_eff, mean, m2]
        self._fallback = LeastConnections()
        self.fallbacks = 0
        self.bandit_picks = 0

    def on_response(self, backend, latency_ms, ok):
        if not ok:
            return
        s = self.stats.setdefault(backend.name, [0.0, 0.0, 0.0])
        d = self.discount
        s[0] = s[0] * d + 1.0          # effective number of observations
        a = 1.0 / s[0]
        delta = latency_ms - s[1]
        s[1] += a * delta              # exponentially weighted mean
        s[2] = (1.0 - a) * (s[2] + a * delta * delta)  # exponentially weighted variance

    def pick(self, candidates, client_ip):
        if not candidates:
            return None
        for b in candidates:
            s = self.stats.get(b.name)
            if s is None or s[0] < self.min_samples:
                self.fallbacks += 1
                return self._fallback.pick(candidates, client_ip)
        best, best_sample = None, math.inf
        for b in candidates:
            n, mean, m2 = self.stats[b.name]
            var = max(m2, 1e-6)
            sample = self.rng.gauss(mean, math.sqrt(var / n))
            # account for work already queued at this backend
            sample *= (1.0 + 0.05 * b.active)
            if sample < best_sample:
                best, best_sample = b, sample
        self.bandit_picks += 1
        return best

    def describe(self):
        return {"name": self.name, "bandit_picks": self.bandit_picks, "fallbacks": self.fallbacks}


ALGORITHMS = {
    "round_robin": RoundRobin,
    "rr": RoundRobin,
    "least_conn": LeastConnections,
    "lc": LeastConnections,
    "ip_hash": IPHash,
    "iphash": IPHash,
    "consistent": ConsistentHash,
    "dynamic": DynamicWeight,
    "thompson": ThompsonSampling,
}


def make_algorithm(name):
    try:
        return ALGORITHMS[name]()
    except KeyError:
        raise ValueError("unknown algorithm %r (choose from %s)" % (name, ", ".join(sorted(set(ALGORITHMS)))))
