import collections
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from loadbalancer.algorithms import (ConsistentHash, DynamicWeight, IPHash, LeastConnections,  # noqa: E402
                                     RoundRobin, ThompsonSampling, make_algorithm)
from loadbalancer.backend import Backend  # noqa: E402


def farm(n=4):
    return [Backend("b%d" % i, "10.0.0.%d" % i, 8000) for i in range(1, n + 1)]


class AlgorithmTests(unittest.TestCase):
    def test_round_robin_cycles(self):
        bs, rr = farm(3), RoundRobin()
        seq = [rr.pick(bs, "1.1.1.1").name for _ in range(9)]
        self.assertEqual(seq, ["b1", "b2", "b3"] * 3)

    def test_round_robin_skips_missing_candidates(self):
        bs, rr = farm(3), RoundRobin()
        picks = collections.Counter(rr.pick([bs[0], bs[2]], "x").name for _ in range(10))
        self.assertEqual(picks, {"b1": 5, "b3": 5})

    def test_empty_candidates_give_none(self):
        for name in ("round_robin", "least_conn", "ip_hash", "consistent", "dynamic", "thompson"):
            self.assertIsNone(make_algorithm(name).pick([], "1.2.3.4"))

    def test_least_conn_prefers_idle_backend(self):
        bs, lc = farm(3), LeastConnections()
        bs[0].active, bs[1].active, bs[2].active = 5, 1, 3
        self.assertEqual(lc.pick(bs, "x").name, "b2")

    def test_least_conn_ties_rotate(self):
        bs, lc = farm(3), LeastConnections()
        seq = {lc.pick(bs, "x").name for _ in range(6)}
        self.assertEqual(seq, {"b1", "b2", "b3"})

    def test_ip_hash_is_sticky_and_spread(self):
        bs, ih = farm(4), IPHash()
        ips = ["10.10.1.%d" % i for i in range(1, 201)]
        first = {ip: ih.pick(bs, ip).name for ip in ips}
        again = {ip: ih.pick(bs, ip).name for ip in ips}
        self.assertEqual(first, again)
        counts = collections.Counter(first.values())
        self.assertEqual(len(counts), 4)
        self.assertGreater(min(counts.values()), 25)

    def test_consistent_hash_moves_only_clients_of_failed_backend(self):
        bs = farm(4)
        ips = ["10.10.1.%d" % i for i in range(1, 201)]
        ch = ConsistentHash()
        before = {ip: ch.pick(bs, ip).name for ip in ips}
        alive = [b for b in bs if b.name != "b2"]
        after = {ip: ch.pick(alive, ip).name for ip in ips}
        moved_alive = [ip for ip in ips if before[ip] != "b2" and after[ip] != before[ip]]
        self.assertEqual(moved_alive, [])
        self.assertTrue(all(after[ip] != "b2" for ip in ips))
        # and they come back when b2 returns
        back = {ip: ch.pick(bs, ip).name for ip in ips}
        self.assertEqual(back, before)

    def test_modulo_ip_hash_remaps_healthy_clients(self):
        """The weakness consistent hashing fixes: plain modulo hashing reshuffles most clients."""
        bs = farm(4)
        ips = ["10.10.1.%d" % i for i in range(1, 201)]
        ih = IPHash()
        before = {ip: ih.pick(bs, ip).name for ip in ips}
        alive = [b for b in bs if b.name != "b2"]
        after = {ip: ih.pick(alive, ip).name for ip in ips}
        moved = sum(1 for ip in ips if before[ip] != "b2" and after[ip] != before[ip])
        self.assertGreater(moved, 30)

    def test_dynamic_weights_follow_latency(self):
        bs, dw = farm(4), DynamicWeight()
        for b, lat in zip(bs, (5.0, 10.0, 20.0, 40.0)):
            b.ewma_ms = lat
        picks = collections.Counter(dw.pick(bs, "x").name for _ in range(1500))
        # expected shares 8:4:2:1  ->  53%, 27%, 13%, 7%
        self.assertAlmostEqual(picks["b1"] / 1500, 8 / 15, delta=0.03)
        self.assertAlmostEqual(picks["b4"] / 1500, 1 / 15, delta=0.03)

    def test_dynamic_without_samples_is_even(self):
        bs, dw = farm(4), DynamicWeight()
        picks = collections.Counter(dw.pick(bs, "x").name for _ in range(400))
        self.assertTrue(all(v == 100 for v in picks.values()))

    def test_dynamic_reacts_when_a_backend_slows_down(self):
        bs, dw = farm(2), DynamicWeight()
        bs[0].ewma_ms = bs[1].ewma_ms = 10.0
        before = collections.Counter(dw.pick(bs, "x").name for _ in range(200))
        bs[0].ewma_ms = 100.0
        after = collections.Counter(dw.pick(bs, "x").name for _ in range(200))
        self.assertEqual(before["b1"], 100)
        self.assertLess(after["b1"], 40)

    def test_ewma_update(self):
        b = Backend("b", "h", 1)
        b.record_latency(10.0)
        self.assertEqual(b.ewma_ms, 10.0)
        b.record_latency(20.0, alpha=0.5)
        self.assertAlmostEqual(b.ewma_ms, 15.0)

    def test_thompson_falls_back_then_prefers_fast_backend(self):
        bs = farm(3)
        ts = ThompsonSampling(seed=1)
        ts.pick(bs, "x")
        self.assertEqual(ts.fallbacks, 1)             # no data yet -> least connections
        import random
        rng = random.Random(2)
        for _ in range(60):
            for b, mean in zip(bs, (5.0, 20.0, 40.0)):
                ts.on_response(b, rng.gauss(mean, 1.0), True)
        picks = collections.Counter(ts.pick(bs, "x").name for _ in range(300))
        self.assertGreater(picks["b1"], 270)
        self.assertGreater(ts.bandit_picks, 0)

    def test_unknown_algorithm(self):
        with self.assertRaises(ValueError):
            make_algorithm("nope")


if __name__ == "__main__":
    unittest.main()
