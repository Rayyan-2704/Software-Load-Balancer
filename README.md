# Software Load Balancer with Health Checks and Dynamic Traffic Distribution

CS-3001 Computer Networks, Fall 2026 - Project 5: *Design, Benchmarking against HAProxy, and Failure Behavior in a Routed Topology.*

Everything the proposal promises is implemented and was run end to end (see `docs/REPORT.docx` for the measured results):

| Proposal item | Where |
|---|---|
| L7 reverse proxy in Python asyncio, TCP on both legs, persistent connections | `loadbalancer/proxy.py` |
| Round robin, least connections, IP hash | `loadbalancer/algorithms.py` |
| Extras: consistent hashing, dynamic weights (EWMA of response time), Thompson-sampling ML mode | `loadbalancer/algorithms.py` |
| Active health checks (1 s interval, DOWN after 3 failures, re-admission after 2 successes) | `loadbalancer/health.py` |
| Retries on another backend when safe, 502/503/504 handling, connection draining, admin API | `loadbalancer/proxy.py` |
| 4 backends with different capacity (delay + worker limit), asyncio and Flask versions | `backend/backend.py` |
| Routed topology: 2 routers, 3 subnets, static routes, Linux bridges | `topology/topo.sh` |
| `tc netem` delay/loss and `tc tbf` rate limit on R2's backend-facing link | `topology/impair.sh` |
| HAProxy reference with equivalent settings | `bench/haproxy.cfg.tpl`, `bench/infra.py` |
| wrk load tests, failure injection (kill / freeze / blackhole), restart + re-admission | `bench/harness.py`, `bench/run_all.py` |
| Packet captures (.pcapng) of every key exchange | `bench/capture.py`, `results/pcap/` |
| Tables, plots, report | `bench/analyze.py`, `bench/make_diagrams.py`, `docs/` |

## 1. Requirements

Linux with root access (network namespaces). Tested on a 2-vCPU machine, Linux 6.x, Python 3.13.

```bash
sudo apt-get install -y iproute2 iptables tcpdump tshark haproxy wrk traceroute iputils-ping \
                        libnetfilter-queue-dev python3-psutil python3-matplotlib python3-pandas python3-flask
# only needed for the python-docx report generator:  pip install python-docx
gcc -O2 -o topology/nfdelay topology/nfdelay.c -lnetfilter_queue -lnfnetlink     # only used when tc netem is missing
ulimit -n 65536        # 500 connections need more than the default 1024 file descriptors
```

The load balancer itself uses only the Python standard library (Python 3.11+, because of `asyncio.timeout`).

## 2. Quick start

```bash
sudo topology/topo.sh up          # build the routed topology (namespaces + bridges)
sudo topology/topo.sh ping        # all pairs must say "ok"
sudo topology/topo.sh trace       # client -> backend goes through R1 (10.10.1.1) and R2 (10.10.2.2)

sudo python3 bench/infra.py backends start                 # 4 backends in their namespaces
sudo python3 bench/infra.py pylb start --algo least_conn   # Python LB on 10.10.2.10:8080
#   (or)  sudo python3 bench/infra.py haproxy start --algo leastconn      # HAProxy on 10.10.2.20:8081
sudo topology/topo.sh exec client1 curl -i http://10.10.2.10:8080/
sudo topology/topo.sh exec client1 wrk -t1 -c200 -d20s --latency http://10.10.2.10:8080/

sudo python3 bench/infra.py stats                          # per-backend state / requests
sudo python3 bench/infra.py fault kill b2                  # failure injection: kill | freeze | blackhole
sudo python3 bench/infra.py fault restore b2
sudo topology/impair.sh set 100 0 0                        # +100 ms RTT, 0 % loss, no rate limit on R2 <-> subnet C
sudo topology/impair.sh clear
sudo python3 bench/infra.py stop ; sudo topology/topo.sh down
```

Live demo (prints requests/s per backend every second, kills b2 at 15 s, restarts at 30 s):

```bash
sudo python3 bench/demo.py --system py-lc       # or hap-lc, py-rr, py-dyn, py-ts ...
```

Run the Python load balancer by hand (outside the harness):

```bash
python3 -m loadbalancer --listen 0.0.0.0:8080 --admin-listen 127.0.0.1:9090 --algo dynamic \
    --backend b1=10.10.3.11:8000 --backend b2=10.10.3.12:8000 \
    --health-interval 1 --fall 3 --rise 2 --retries 2
curl -s localhost:9090/admin/stats | python3 -m json.tool       # live state
curl -s -X POST 'localhost:9090/admin/drain?backend=b2'        # graceful removal
curl -s -X POST 'localhost:9090/admin/enable?backend=b2'
curl -s -X POST 'localhost:9090/admin/algo?name=round_robin'   # switch algorithm at runtime
```

Algorithms: `round_robin`, `least_conn`, `ip_hash`, `consistent`, `dynamic`, `thompson`.

## 3. Tests

```bash
python3 -W ignore -m unittest discover -s tests -v      # no root needed, uses loopback
```

27 tests: algorithm behaviour (stickiness, remapping on failure, weight ratios, bandit), and the real proxy
and health checker against fake backends (keep-alive reuse, X-Forwarded-For, failover through retries,
detection and re-admission timing, 503, POST not retried, timeouts, draining, chunked / large /
close-delimited bodies, admin API).

## 4. Reproducing the experiments

```bash
sudo topology/topo.sh up
sudo python3 bench/capture.py              # about 1.5 min  -> results/pcap/*.pcapng
sudo python3 bench/run_all.py --list       # shows the plan and the time it needs
sudo python3 bench/run_all.py              # 120 trials, about 85 min, resumable (skips finished trials)
sudo python3 bench/run_all.py --only rate,loss   # bandwidth (tbf) and loss conditions, 36 trials, about 15 min
sudo python3 bench/iphash_stability.py     # IP-hash / consistent hash behaviour when a backend fails
sudo python3 bench/drain_demo.py           # graceful draining versus a hard kill
python3 bench/analyze.py                   # tables -> results/tables, figures -> docs/figures
python3 bench/make_diagrams.py             # topology figure + annotated packet figures
python3 docs/build_report.py               # docs/REPORT.docx
```

Backend farm (deliberately unequal; capacity = workers / delay):

| backend | address | delay | workers | capacity |
|---|---|---|---|---|
| b1 | 10.10.3.11 | 5 ms | 64 | about 12 800 req/s |
| b2 | 10.10.3.12 | 10 ms | 32 | about 3 200 req/s |
| b3 | 10.10.3.13 | 20 ms | 16 | about 800 req/s |
| b4 | 10.10.3.14 | 40 ms | 8 | about 200 req/s |

The reported results are in `results/` (150 trials, `results/tables/*.md|csv`, `results/summary.json`). Main runs last 40 s (kill at 20 s, restart at 32 s); change `DUR` in `bench/run_all.py` for 60 s runs.
Every trial writes `results/raw/<name>.json` (wrk result, per-backend counters sampled every 100 ms,
LB CPU, detection and re-admission time, LB event log). `analyze.py` is the only thing that turns those into the report numbers.

## 5. Packet captures

`bench/capture.py` records seven scenarios as `.pcapng` in `results/pcap/`. Open them in Wireshark and take
the screenshots for the report with these display filters:

| File | What to show | Filter |
|---|---|---|
| `01_tcp_http_exchange_pylb.pcapng` | handshakes on both legs, keep-alive reuse, `X-Forwarded-For` | `http.request.uri != "/health"` then Follow TCP Stream |
| `02_health_probes_pylb.pcapng` | a new TCP connection and `GET /health` per probe | `http.request` |
| `03_routed_leg_r2_eth1.pcapng` | same probes on R2's backend-facing interface, IP TTL 63 | `tcp.flags.syn==1 && tcp.flags.ack==0` (compare TTL with file 02) |
| `04_routing_icmp_traceroute_r1_eth0 / r2_eth0` | ICMP time-exceeded from 10.10.1.1 and 10.10.2.2 | `icmp.type==11` |
| `05_failure_kill_pylb.pcapng` | b2 killed: last responses, SYN answered by RST, probes failing, recovery (kill time in the `.txt` next to it) | `ip.addr==10.10.3.12 && (tcp.flags.reset==1 \|\| tcp.flags.syn==1)` |
| `06_failure_kill_haproxy.pcapng` | same with HAProxy | same |
| `07_delay_100ms_handshake.pcapng` | 100 ms between SYN and SYN-ACK with +100 ms RTT | `tcp.flags.syn==1` |

`bench/make_diagrams.py` also renders annotated packet tables from these files (`docs/figures/fig_pcap_*.png`).

## 6. Design notes and limitations (read before presenting)

* **Namespaces instead of Docker.** The proposal allows either. Every "container" is a Linux network namespace with its
  own interface, address and routing table; routers are namespaces with `ip_forward=1`; switches are Linux bridges.
* **`tc netem` fallback.** The cloud sandbox this was developed in has a kernel without `sch_netem`. `topology/impair.sh`
  detects that: on a normal kernel it uses `tc netem` (delay, loss) and `tc tbf` (rate) exactly as in the proposal;
  without netem it uses `tc tbf` for the rate, `iptables -m statistic` for random loss and the NFQUEUE delay shim
  `topology/nfdelay` for the delay. **The numbers in the report were produced with the shim** (`impair.sh mode` prints which
  mechanism is active). Re-running on your laptop uses real netem; expect the same trends, not identical digits.
* **Backend implementation.** `backend/backend.py` defaults to a lightweight asyncio server because Flask's dev server
  would use more CPU than the load balancer and hide the thing being measured. `--impl flask` runs the Flask/Werkzeug version
  (same endpoints, same delay/worker model).
* **2 CPU cores.** Everything runs on one small machine: the system under test is pinned to core 0, backends and wrk to core 1,
  HAProxy runs with `nbthread 1`. Absolute numbers depend on the machine; relative comparisons are the point.
* **Closed-loop load.** wrk keeps a fixed number of connections busy, so latency under saturation is subject to coordinated omission.
  Throughput is bounded by `connections / latency`, which is why the zero-delay "saturation" experiment exists.
* **Detection time model.** With interval *i* and fall *f*, a failure that is refused immediately is detected after
  `(f-1)*i + U(0,i)` seconds (the first failing probe comes 0..i after the failure). Failures that need timeouts take longer.
* **Not implemented:** chunked *request* bodies (answered with 501), HTTP/2, TLS, WebSocket upgrade, UDP/TCP (L4) mode.

## 7. AI assistance disclosure

The logic is build and developed the members. However, this implementation, the experiment harness, the analysis scripts and the first draft of the report were produced with
the help of Claude (Anthropic) from the team's proposal and the course project description. The team must read and
understand the code, re-run the experiments on its own machine, and replace the draft text/figures wherever its own
measurements differ. Follow the course's AI-use policy when submitting.
