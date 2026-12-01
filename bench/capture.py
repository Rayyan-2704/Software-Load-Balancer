#!/usr/bin/env python3
"""Record the packet-capture evidence (.pcapng) for every key protocol exchange.

Needs root, the topology (topology/topo.sh up) and dumpcap (package tshark).
Output: results/pcap/*.pcapng

  01_tcp_http_exchange_pylb.pcapng   client<->LB and LB<->backend legs, keep-alive reuse, X-Forwarded-For
  02_health_probes_pylb.pcapng       the LB's GET /health probes to the four backends (no client traffic)
  03_routed_leg_r2_eth1.pcapng       the same probes seen on R2's backend-facing interface (TTL 64 -> 63)
  04_routing_icmp_traceroute.pcapng  ping + traceroute client1 -> backend 1 seen on R1 and R2
  05_failure_kill_pylb.pcapng        backend b2 killed under load: last responses, SYN->RST, probes, recovery
  06_failure_kill_haproxy.pcapng     same with HAProxy as the load balancer
  07_delay_100ms_handshake.pcapng    TCP handshake on the backend leg with 100 ms added RTT
"""
import os
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C  # noqa: E402
import infra  # noqa: E402
import harness  # noqa: E402

os.makedirs(C.PCAP, exist_ok=True)


class Cap:
    def __init__(self, ns, iface, bpf, name):
        self.path = os.path.join(C.PCAP, name)
        argv = ["ip", "netns", "exec", ns, "dumpcap", "-q", "-i", iface, "-f", bpf,
                "-w", self.path]
        self.p = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.8)

    def stop(self):
        time.sleep(0.5)
        self.p.send_signal(signal.SIGINT)
        try:
            self.p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.p.kill()
        return self.path


def ns_run(ns, argv, **kw):
    return subprocess.run(["ip", "netns", "exec", ns] + argv, capture_output=True, text=True, **kw)


def fresh(kind="py", algo="round_robin", **kw):
    infra.stop_all()
    subprocess.run([harness.IMPAIR, "clear"], capture_output=True)
    infra.start_backends()
    if kind == "py":
        infra.start_pylb(algo, seed=1, **kw)
    else:
        infra.start_haproxy(algo, **kw)
    harness.wait_all_up(kind)


def main():
    # 01 - TCP / HTTP exchange on both legs
    fresh("py", "round_robin")
    cap = Cap("lb", "eth0", "tcp port 8080 or tcp port 8000 and not host 10.10.2.20", "01_tcp_http_exchange_pylb.pcapng")
    # one curl process, three requests on ONE client connection (keep-alive) -> LB reuses backend connections
    ns_run("client1", ["curl", "-s", "-o", "/dev/null", "-o", "/dev/null", "-o", "/dev/null",
                       "http://10.10.2.10:8080/a", "http://10.10.2.10:8080/b", "http://10.10.2.10:8080/c"])
    time.sleep(0.5)
    ns_run("client2", ["curl", "-s", "-o", "/dev/null", "-H", "Connection: close", "http://10.10.2.10:8080/d"])
    print("saved", cap.stop())

    # 02 + 03 - health probes (no client traffic) on the LB side and on R2
    fresh("py", "round_robin")
    c2 = Cap("lb", "eth0", "tcp port 8000", "02_health_probes_pylb.pcapng")
    c3 = Cap("r2", "eth1", "tcp port 8000", "03_routed_leg_r2_eth1.pcapng")
    time.sleep(5.5)
    print("saved", c2.stop())
    print("saved", c3.stop())

    # 04 - ICMP / traceroute across the two routers
    c4a = Cap("r1", "eth0", "icmp", "04_routing_icmp_traceroute_r1_eth0.pcapng")
    c4b = Cap("r2", "eth0", "icmp", "04_routing_icmp_traceroute_r2_eth0.pcapng")
    ns_run("client1", ["ping", "-c", "3", "-q", "10.10.3.11"])
    ns_run("client1", ["traceroute", "-n", "-I", "-w", "1", "-q", "1", "10.10.3.11"])
    print("saved", c4a.stop())
    print("saved", c4b.stop())

    # 05 / 06 - backend failure under load, Python LB and HAProxy
    for kind, algo, name in (("py", "round_robin", "05_failure_kill_pylb.pcapng"),
                             ("hap", "roundrobin", "06_failure_kill_haproxy.pcapng")):
        fresh(kind, algo)
        ns = "lb" if kind == "py" else "hap"
        url = "http://10.10.2.%d:%d/" % ((10, 8080) if kind == "py" else (20, 8081))
        cap = Cap(ns, "eth0", "host 10.10.3.12", name)
        wrk = subprocess.Popen(harness.wrk_cmd(url, 20, 22, 10), stdout=subprocess.PIPE, text=True)
        time.sleep(8)
        t_kill = infra.fault("kill", "b2")
        time.sleep(6)
        infra.restore("kill", "b2")
        wrk.communicate()
        with open(os.path.join(C.PCAP, name + ".txt"), "w") as f:
            f.write("backend b2 (10.10.3.12) killed with SIGKILL at unix time %.6f\n" % t_kill)
        print("saved", cap.stop(), "kill at %.6f" % t_kill)

    # 07 - handshake with 100 ms added RTT on the backend link
    fresh("py", "round_robin")
    harness.set_impairment(100, 0, 0)
    cap = Cap("lb", "eth0", "tcp port 8000 and host 10.10.3.11", "07_delay_100ms_handshake.pcapng")
    ns_run("client1", ["curl", "-s", "-o", "/dev/null", "-w", "total %{time_total}s\n", "http://10.10.2.10:8080/"])
    time.sleep(0.5)
    print("saved", cap.stop())
    harness.set_impairment(0, 0, 0)
    infra.stop_all()


if __name__ == "__main__":
    main()
