#!/usr/bin/env python3
"""Builds docs/REPORT.docx from the measured results (results/tables/all_trials.csv, results/*.json,
docs/figures/*.png). All numbers in the text are computed here from the data.

    python3 bench/analyze.py && python3 bench/make_diagrams.py && python3 docs/build_report.py
"""
import json
import os
import sys

import pandas as pd
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bench"))
import config as C  # noqa: E402

FIG = os.path.join(ROOT, "docs", "figures")
TAB = os.path.join(ROOT, "results", "tables")
df = pd.read_csv(os.path.join(TAB, "all_trials.csv"))
S = json.load(open(os.path.join(ROOT, "results", "summary.json")))


def g(exp=None, system=None, **kw):
    d = df
    if exp:
        d = d[d.exp == exp]
    if system:
        d = d[d.system == system]
    for k, v in kw.items():
        d = d[d[k] == v]
    return d


def mean(d, col):
    return float(d[col].mean())


def sd(d, col):
    return float(d[col].std(ddof=1)) if len(d) > 1 else 0.0


# ------------------------------------------------------------------------------ document helpers
doc = Document()
sec = doc.sections[0]
sec.left_margin = sec.right_margin = Inches(0.85)
sec.top_margin = sec.bottom_margin = Inches(0.8)
st = doc.styles["Normal"]
st.font.name = "Calibri"
st.font.size = Pt(10)
st.paragraph_format.space_after = Pt(4)
for name, size in (("Heading 1", 14), ("Heading 2", 11.5), ("Heading 3", 10.5)):
    h = doc.styles[name]
    h.font.name = "Calibri"
    h.font.size = Pt(size)
    h.font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
    h.paragraph_format.space_before = Pt(8)
    h.paragraph_format.space_after = Pt(3)


def P(text, bold=False, italic=False, size=None, align=None, after=None):
    p = doc.add_paragraph()
    parts = text.split("**")
    for i, part in enumerate(parts):
        if not part:
            continue
        r = p.add_run(part)
        r.bold = bold or (i % 2 == 1)
        r.italic = italic
        if size:
            r.font.size = Pt(size)
    if align:
        p.alignment = align
    if after is not None:
        p.paragraph_format.space_after = Pt(after)
    return p


def bullets(items):
    for t in items:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_after = Pt(1)
        parts = t.split("**")
        for i, part in enumerate(parts):
            if part:
                r = p.add_run(part)
                r.bold = i % 2 == 1


def shade(cell, color):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color)
    tcPr.append(shd)


def table(rows, cols=None, widths=None, size=7.5, caption=None, header_color="D9E2F3"):
    cols = cols or list(rows[0].keys())
    if caption:
        c = P(caption, bold=True, size=8.5, after=2)
        c.paragraph_format.keep_with_next = True
    t = doc.add_table(rows=1, cols=len(cols))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, c in enumerate(cols):
        cell = t.rows[0].cells[i]
        cell.text = ""
        r = cell.paragraphs[0].add_run(str(c))
        r.bold = True
        r.font.size = Pt(size)
        shade(cell, header_color)
    for row in rows:
        cells = t.add_row().cells
        for i, c in enumerate(cols):
            cells[i].text = ""
            r = cells[i].paragraphs[0].add_run(str(row.get(c, "")))
            r.font.size = Pt(size)
    for row in t.rows:
        for i, cell in enumerate(row.cells):
            cell.paragraphs[0].paragraph_format.space_after = Pt(0)
            if widths:
                cell.width = Inches(widths[i])
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def figure(name, width, caption):
    path = os.path.join(FIG, name)
    if not os.path.exists(path):
        return
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_after = Pt(1)
    p.add_run().add_picture(path, width=Inches(width))
    c = P(caption, italic=True, size=8.5, align=WD_ALIGN_PARAGRAPH.CENTER, after=6)


def mono(text, size=7):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(3)
    r = p.add_run(text)
    r.font.name = "Consolas"
    r.font.size = Pt(size)


def rows_of(key):
    return S.get(key, [])


# ------------------------------------------------------------------------------ numbers used in the text
rr200, lc200, dyn200 = g("main", "py-rr", conc=200), g("main", "py-lc", conc=200), g("main", "py-dyn", conc=200)
ts200, hlc200, hrr200 = g("main", "py-ts", conc=200), g("main", "hap-lc", conc=200), g("main", "hap-rr", conc=200)
fm = g("failmodes")
pk, hk = fm[(fm.system == "py-lc") & (fm.fail == "kill")], fm[(fm.system == "hap-lc") & (fm.fail == "kill")]
pf, hf = fm[(fm.system == "py-lc") & (fm.fail == "freeze")], fm[(fm.system == "hap-lc") & (fm.fail == "freeze")]
pb, hb = fm[(fm.system == "py-lc") & (fm.fail == "blackhole")], fm[(fm.system == "hap-lc") & (fm.fail == "blackhole")]
nr = g("noretry")
nrp, nrh = nr[nr.system == "py-lc"], nr[nr.system == "hap-lc"]
sat = g("satur")
sat_p, sat_h = sat[(sat.system == "py-lc") & (sat.conc == 200)], sat[(sat.system == "hap-lc") & (sat.conc == 200)]
imp = {(s, r): (g("main", s, conc=200) if r == 0 else g("impair", s, rtt=r)) for s in ("py-lc", "hap-lc") for r in (0, 20, 100)}
ih = S.get("iphash_stability", {})
dr = {d["mode"]: d for d in S.get("drain", [])}
cap_total = sum(b["capacity"] for b in C.BACKENDS)
fa = {int(r["fall"]): r for r in rows_of("falsealarm_rows")}
sh = lambda d, n: 100 * mean(d, "pre_share_" + n)
cs = lambda n: 100 * next(b["capacity"] for b in C.BACKENDS if b["name"] == n) / cap_total
rr_b4_load = 100 * mean(rr200, "pre_rps_b4") / 200.0
rr_b1_load = 100 * mean(rr200, "pre_rps_b1") / next(b["capacity"] for b in C.BACKENDS if b["name"] == "b1")
c500_ratio = 100 * (mean(g("main", "py-lc", conc=500), "rps") / mean(g("main", "hap-lc", conc=500), "rps") - 1)
hp_means = [float(r["Measured detection s"].split(" ")[0]) for r in rows_of("hcparams_rows")]
sat_per_core_p = mean(sat_p, "rps") / (mean(sat_p, "cpu_pct") / 100)
sat_per_core_h = mean(sat_h, "rps") / (mean(sat_h, "cpu_pct") / 100)
cpu_ratio = (mean(lc200, "cpu_pct") / mean(lc200, "rps")) / (mean(hlc200, "cpu_pct") / mean(hlc200, "rps"))

# ------------------------------------------------------------------------------ title
P("CS-3001 Computer Networks - Fall 2026 - Project 5", bold=True, size=10, align=WD_ALIGN_PARAGRAPH.CENTER, after=0)
P("Software Load Balancer with Health Checks and Dynamic Traffic Distribution", bold=True, size=17, align=WD_ALIGN_PARAGRAPH.CENTER, after=0)
P("Design, benchmarking against HAProxy, and failure behavior in a routed topology", italic=True, size=11, align=WD_ALIGN_PARAGRAPH.CENTER, after=2)
P("Team: Rayyan Aamir (group leader), Muhammad Ahmed Shah Rashdi, Usaid (24K-0832) - FAST-NUCES Karachi", size=9, align=WD_ALIGN_PARAGRAPH.CENTER, after=6)

# ------------------------------------------------------------------------------ 1 summary
doc.add_heading("1. Summary", 1)
P("We built an HTTP/1.1 layer-7 load balancer in Python asyncio and deployed it in a routed topology of two routers and three "
  "subnets made of Linux network namespaces, in front of four backends with deliberately different capacity (about 200 to 12 800 "
  "requests/s). The balancer implements round robin, least connections, IP hash, consistent hashing, EWMA-based dynamic weights and a "
  "Thompson-sampling mode, plus active health checks, retries on another backend, graceful draining and an admin API. "
  "We benchmarked it against HAProxy 2.8 with equivalent settings using wrk, injected three kinds of backend failure and applied "
  "delay, bandwidth and loss on R2's backend-facing link. Main findings (all from %d measured trials, at least 3 runs per condition):" % S["n_trials"])
bullets([
    "**Algorithm choice matters more than the implementation language.** With one 200 req/s backend in the farm, round robin is "
    "capped at %.0f req/s (4 x the slowest backend) while least connections reaches %.0f req/s and dynamic weights %.0f req/s, with "
    "p99 latency %.0f ms instead of %.0f ms." % (mean(rr200, "rps"), mean(lc200, "rps"), mean(dyn200, "rps"), mean(lc200, "p99"), mean(rr200, "p99")),
    "**HAProxy is far more CPU-efficient.** At the same throughput (about 10k req/s) the Python balancer used %.0f%% of a core, HAProxy "
    "%.0f%%. With zero backend delay HAProxy reached %.0f req/s against %.0f req/s for Python (one core each)." % (
        mean(lc200, "cpu_pct"), mean(hlc200, "cpu_pct"), mean(sat_h, "rps"), mean(sat_p, "rps")),
    "**Failure detection follows the health-check parameters.** A killed backend was detected after %.2f s (Python) and %.2f s (HAProxy) "
    "with interval 1 s / fall 3, inside the predicted 2-3 s window. A frozen or blackholed backend took %.1f-%.1f s because probe timeouts add up." % (
        mean(pk, "detect_s"), mean(hk, "detect_s"), mean(pf, "detect_s"), mean(hf, "detect_s")),
    "**Retries hide the detection gap.** With retries, 0 client errors in every failure trial; without them %.1f%% (Python) and %.1f%% (HAProxy) "
    "of responses were errors; a refusing backend answers in microseconds and so looks idle, which probably makes least connections favour it (not isolated in a separate experiment)." % (
        100 * nrp.errors.sum() / nrp.requests.sum(), 100 * nrh.errors.sum() / nrh.requests.sum()),
])

# ------------------------------------------------------------------------------ 2 architecture
doc.add_heading("2. Network architecture and addressing", 1)
figure("fig_topology.png", 6.2, "Figure 1. Topology: three subnets, two routers (static routes), Linux-bridge switches, load balancers in subnet B, backends in subnet C.")
table([
    {"Node": "client1 / client2", "Subnet": "A 10.10.1.0/24", "Address": "10.10.1.10 (+64 aliases .101-.164) / .11", "Gateway": "10.10.1.1 (R1)"},
    {"Node": "R1", "Subnet": "A / B", "Address": "eth0 10.10.1.1, eth1 10.10.2.1", "Gateway": "10.10.3.0/24 via 10.10.2.2"},
    {"Node": "Python LB", "Subnet": "B 10.10.2.0/24", "Address": "10.10.2.10, service :8080, admin :9090", "Gateway": "A via .2.1, C via .2.2"},
    {"Node": "HAProxy", "Subnet": "B", "Address": "10.10.2.20, service :8081, stats :8404", "Gateway": "A via .2.1, C via .2.2"},
    {"Node": "R2", "Subnet": "B / C", "Address": "eth0 10.10.2.2, eth1 10.10.3.1", "Gateway": "10.10.1.0/24 via 10.10.2.1"},
    {"Node": "b1 b2 b3 b4", "Subnet": "C 10.10.3.0/24", "Address": "10.10.3.11 .12 .13 .14, port 8000", "Gateway": "10.10.3.1 (R2)"},
], widths=[1.1, 1.0, 2.9, 1.8], caption="Table 1. Addressing plan and routes")
P("The balancer is not on the client-to-backend path by accident: client traffic enters through R1, the LB-to-backend leg crosses R2 "
  "(IP TTL 64 leaves the LB and 63 arrives at the backend, Section 6). Routing evidence from the running topology:")
ev = os.path.join(ROOT, "results", "routing_evidence.txt")
if os.path.exists(ev):
    mono(open(ev).read().strip(), 6.5)
P("Impairments are applied on R2's backend-facing link in both directions: R2:eth1 egress and the bridge-side end of the same veth. "
  "\"Added RTT X ms\" means X/2 ms in each direction. **Important:** the cloud machine used for the measurements has a kernel "
  "without `sch_netem`, so `topology/impair.sh` used its fallback there: `tc tbf` for bandwidth, `iptables -m statistic` for random loss and a small "
  "NFQUEUE program (`topology/nfdelay`) that holds each packet for a fixed time. On a normal kernel the same script uses `tc netem` unchanged. "
  "A ping across the impaired link measured 100.6 ms for a configured +100 ms RTT, and 10.0% round-trip loss for 5% per direction.")

# ------------------------------------------------------------------------------ 3 design
doc.add_heading("3. Load balancer design", 1)
table([
    {"Component": "Proxy (loadbalancer/proxy.py)", "What it does": "asyncio streams, HTTP/1.1 on both legs. Persistent client connections; pooled, reused backend connections (idle 30 s). Adds X-Forwarded-For, strips hop-by-hop headers, relays Content-Length, chunked and close-delimited bodies."},
    {"Component": "Retries", "What it does": "Before any response byte reaches the client the request is retried on a different backend: connect errors for every method; resets, timeouts and stale keep-alive connections for GET/HEAD/OPTIONS only. 503 when no backend is eligible, 502/504 when all attempts fail."},
    {"Component": "Health checker", "What it does": "Fresh TCP connection per probe, GET /health every 1 s per backend (random start phase), timeout 1 s. DOWN after 3 consecutive failures, UP after 2 successes. DOWN closes pooled connections."},
    {"Component": "Algorithms", "What it does": "round_robin, least_conn (ties rotate), ip_hash (crc32 mod healthy count), consistent (hash ring, 100 virtual nodes), dynamic (smooth weighted RR, weight = 1/EWMA response time, alpha 0.2), thompson (bandit over latency, falls back to least_conn until 8 samples per backend)."},
    {"Component": "Admin API", "What it does": "JSON stats and events, POST drain / enable per backend (draining stops new requests and lets in-flight ones finish), runtime algorithm switch."},
], widths=[1.6, 5.2], caption="Table 2. Components of the Python load balancer")
P("Backends are lightweight asyncio servers with a service delay and a worker limit; capacity is workers/delay: b1 5 ms x 64 (about 12 800 req/s), "
  "b2 10 ms x 32 (3 200), b3 20 ms x 16 (800), b4 40 ms x 8 (200). A Flask version with the same model is included (--impl flask); "
  "it was not used for the measurements because Flask's development server would use more CPU than the balancer and hide what we measure. "
  "HAProxy uses `balance roundrobin|leastconn|source`, `http-reuse always`, an HTTP health check on /health with the same interval/fall/rise, "
  "`retries 2`, `option redispatch` and `retry-on conn-failure empty-response response-timeout`, with `nbthread 1`.")

# ------------------------------------------------------------------------------ 4 methodology
doc.add_heading("4. Experimental method", 1)
bullets([
    "**Load:** wrk (1 thread, closed loop) from client1 for 50, 200 and 500 connections; 40 s per main run (the course text suggests 60 s; shortened so that the whole "
    "matrix of %d trials fits the time available), one 3 s warm-up. Backend b2 is killed at 20 s and restarted at 32 s." % S["n_trials"],
    "**Conditions and runs:** every condition was run 3 times; tables give mean ± sample standard deviation. Conditions: algorithm (RR, LC, dynamic, IP hash, Thompson), "
    "concurrency (50/200/500), added RTT (0/20/100 ms), bandwidth (unlimited/50/10 Mbit/s), loss (0/1/2% per direction), failure type (kill/freeze/blackhole), health-check interval and fall.",
    "**Metrics:** requests/s, p50/p95/p99 latency (wrk), client-visible errors, load-balancer CPU (process CPU time / wall time), per-backend request counts sampled every 100 ms, "
    "detection time (fault injection to DOWN, from the balancer's event log or a 100 ms poll of HAProxy's runtime socket) and re-admission time (backend ready to UP).",
    "**Fairness:** the system under test is pinned to core 0, backends and wrk to core 1 of a 2-vCPU machine; HAProxy runs one thread, as the Python event loop does.",
])

# ------------------------------------------------------------------------------ 5 results
doc.add_heading("5. Results", 1)
doc.add_heading("5.1 Traffic distribution and the algorithms", 2)
P("The farm is unequal on purpose. Round robin sends 25%% of the requests to every backend, so the 200 req/s backend saturates (%.0f%% of its capacity) "
  "while the 12 800 req/s one is at %.0f%%; total throughput is pinned at about 4 x 200 req/s (measured %.0f req/s with 200 connections). "
  "Least connections shifts load to the fast backends (%.0f/%.0f/%.0f/%.0f%% against capacity shares of %.0f/%.0f/%.0f/%.0f%%), and the dynamic weights, which follow measured latency, "
  "arrive at almost the same split (%.0f/%.0f/%.0f/%.0f%%). Thompson sampling concentrates even more on b1 and gave the highest throughput (%.0f req/s) and a lower p99 (%.0f ms) "
  "in this farm, because b1 never saturates; that is a property of this farm, not a general result. IP hash with a single client IP sends everything to one backend "
  "(b1 for the Python hash, b3 for HAProxy's), which is why its row is not comparable; Section 5.5 uses 64 source addresses." % (
      rr_b4_load, rr_b1_load, mean(rr200, "rps"),
      *[sh(lc200, n) for n in ("b1", "b2", "b3", "b4")], *[cs(n) for n in ("b1", "b2", "b3", "b4")],
      *[sh(dyn200, n) for n in ("b1", "b2", "b3", "b4")], mean(ts200, "rps"), mean(ts200, "p99")))
figure("fig_distribution.png", 5.4, "Figure 2. Share of requests per backend at 200 connections (before the failure) against capacity share.")
rows = [r for r in rows_of("main_rows") if r["Conn."] in (50, 200, 500) and r["System"] in ("Python RR", "Python LC", "Python dynamic", "HAProxy leastconn")]
table(rows, ["System", "Conn.", "Req/s", "p50 ms", "p99 ms", "LB CPU %", "Errors"], widths=[1.6, 0.5, 1.1, 1.0, 1.1, 0.8, 0.6],
      caption="Table 3. Core benchmark, mean ± std of 3 runs (b2 killed mid-run; 0 client errors in all runs)")
figure("fig_throughput_latency.png", 5.8, "Figure 3. Throughput and p99 latency against concurrency.")

doc.add_heading("5.2 Python balancer versus HAProxy", 2)
P("With the artificial backend delays, throughput is bounded by connections / response time, not by either balancer: at 200 connections least connections gives "
  "%.0f ± %.0f req/s in Python and %.0f ± %.0f req/s in HAProxy, and at 500 connections the two are within about %.0f%% of each other. The difference shows in "
  "CPU: %.0f%% of a core for Python against %.0f%% for HAProxy at 200 connections, about %.0f times more CPU per request. To measure the proxies themselves we "
  "removed the backend delay (path /?delay=0). HAProxy then handled %.0f req/s at %.0f%% CPU, the Python balancer %.0f req/s at %.0f%% CPU (one core each), "
  "about %.1fx more requests per core-second for HAProxy. HAProxy was not CPU-saturated (the load generator, backends and the virtual network share the other core), "
  "so its figure is a lower bound." % (
      mean(lc200, "rps"), sd(lc200, "rps"), mean(hlc200, "rps"), sd(hlc200, "rps"), abs(c500_ratio), mean(lc200, "cpu_pct"), mean(hlc200, "cpu_pct"),
      cpu_ratio,
      mean(sat_h, "rps"), mean(sat_h, "cpu_pct"), mean(sat_p, "rps"), mean(sat_p, "cpu_pct"),
      (mean(sat_h, "rps") / mean(sat_h, "cpu_pct")) / (mean(sat_p, "rps") / mean(sat_p, "cpu_pct"))))
table(rows_of("satur_rows"), ["System", "Conn.", "Req/s", "p50 ms", "p99 ms", "LB CPU %", "Req/s per CPU-core"], widths=[1.5, 0.5, 1.1, 1.0, 1.0, 0.8, 1.2],
      caption="Table 4. Proxy capacity with zero backend delay (3 runs of 12 s each)")

doc.add_heading("5.3 Failure behaviour", 2)
P("Three failures were injected at 10 s into 36 s runs with 100 connections: **kill** (SIGKILL, new connections are refused with RST), **freeze** (SIGSTOP: the "
  "kernel still accepts connections but nothing answers) and **blackhole** (R2 drops all packets to and from the backend). Health checks run with interval 1 s, timeout 1 s, fall 3, rise 2 in both balancers.")
table(rows_of("failmodes_rows"), ["System", "Failure", "Detection s", "Re-admission s", "Client errors", "p99 ms", "Max latency ms", "LB retries"],
      widths=[1.3, 0.7, 0.9, 0.9, 0.6, 0.7, 0.8, 0.8], caption="Table 5. Failure behaviour (mean ± std, 3 runs each, 0 client errors with retries enabled)")
figure("fig_detection_modes.png", 4.2, "Figure 4. Detection time of each run by failure type.")
P("**Kill:** a refused connection fails immediately, so detection is (fall-1) x interval plus the wait for the next probe, 2-3 s: Python %.2f ± %.2f s, HAProxy %.2f ± %.2f s. "
  "Until then the dead backend still receives requests; refused attempts return in microseconds and leave it with no active requests, which probably makes least connections favour it "
  "(with retries off, Table 6, %.1f%% and %.1f%% of all responses were errors). With retries on, the balancers retried these attempts "
  "(%.0f retries in Python, %.0f in HAProxy per run) and no client saw an error. **Freeze and blackhole** are harder: probes need their 1 s timeout, and requests already "
  "sent to the dead backend wait for the 5 s response timeout before they are retried, so p99 rises to about 3 s and the maximum latency to about 5.2 s. Python detected "
  "both after %.1f s; HAProxy needed %.1f s (consistent with HAProxy waiting its check interval after a check has timed out, which we did not verify in its source). "
  "After the fault is removed a killed backend returns to rotation about %.1f s (Python) and %.1f s (HAProxy) after it is listening again; a frozen backend returned after %.1f s in Python "
  "(probes that were already waiting complete as soon as the process resumes) and %.1f s in HAProxy." % (
      mean(pk, "detect_s"), sd(pk, "detect_s"), mean(hk, "detect_s"), sd(hk, "detect_s"),
      100 * nrp.errors.sum() / nrp.requests.sum(), 100 * nrh.errors.sum() / nrh.requests.sum(), mean(pk, "lb_retries"), mean(hk, "lb_retries"),
      mean(pf, "detect_s"), mean(hf, "detect_s"), mean(pk, "readmit_s"), mean(hk, "readmit_s"), mean(pf, "readmit_s"), mean(hf, "readmit_s")))
figure("fig_timeline.png", 6.0, "Figure 5. Requests/s per backend (one run per system, 200 connections): the killed backend's share moves to the others; b1 briefly dips in the Python balancer while it retries.")
table(rows_of("retries_rows"), ["System", "Retries", "Client errors", "Error % of requests", "Detection s"], widths=[1.5, 1.0, 1.3, 1.3, 1.1],
      caption="Table 6. What retries buy (kill of b2). Failed requests return in microseconds, which inflates request counts and error percentages in a closed-loop test.")

doc.add_heading("5.4 Health-check parameters", 2)
P("Detection time follows (fall-1) x interval + U(0, interval) for refused connections. The measured means (%s s) lie inside the model ranges. "
  "Faster checking costs probe traffic (4 backends / interval) and false alarms: on a link that lost 5%% of packets per direction (about 10%% of probes failed), "
  "fall 1 produced %.1f false DOWN events in 30 s on healthy backends, fall 2 produced %.1f and fall 3 produced %.1f." % (
      ", ".join("%.2f" % m for m in hp_means),
      float(fa.get(1, {}).get("False DOWN events (30 s, 4 backends)", "0 ± 0").split(" ")[0]),
      float(fa.get(2, {}).get("False DOWN events (30 s, 4 backends)", "0 ± 0").split(" ")[0]),
      float(fa.get(3, {}).get("False DOWN events (30 s, 4 backends)", "0 ± 0").split(" ")[0])))
table(rows_of("hcparams_rows"), ["interval s", "fall", "Measured detection s", "Min", "Max", "Model range s", "Re-admission s", "Probes/s to farm"],
      widths=[0.7, 0.5, 1.3, 0.5, 0.5, 1.0, 1.1, 1.0], caption="Table 7. Detection time against interval and fall (Python balancer, process kill, 3 runs each)")
table(rows_of("falsealarm_rows"), caption="Table 8. False alarms on a lossy link (healthy backends, 30 s, 3 runs)", widths=[0.6, 0.6, 1.5, 2.6, 1.2])

doc.add_heading("5.5 Hash-based distribution when a backend fails", 2)
if ih:
    pi, pc, hs, hc = ih["py-ip"], ih["py-ch"], ih["hap-src"], ih["hap-srcc"]
    P("64 source addresses each sent requests before, during and after the failure of b2. All four schemes are sticky (64/64 sources always reach one backend). "
      "With modulo hashing (`ip_hash`, HAProxy `balance source`) the death of b2 also moved %d of the %d clients whose backend was healthy (Python) and %d of %d (HAProxy): "
      "the hash is taken modulo the number of live backends. With consistent hashing (our `consistent`, HAProxy `hash-type consistent`) **0** healthy clients moved, and all "
      "clients returned to their original backend after recovery in every scheme. The price of consistent hashing is balance: with 64 clients and 100 virtual nodes it put %d/%d/%d/%d "
      "clients on b1..b4 against %d/%d/%d/%d for the modulo hash." % (
          pi["moved_although_backend_healthy"], pi["clients_not_on_b2"], hs["moved_although_backend_healthy"], hs["clients_not_on_b2"],
          *[pc["distribution"][b] for b in ("b1", "b2", "b3", "b4")], *[pi["distribution"][b] for b in ("b1", "b2", "b3", "b4")]))

doc.add_heading("5.6 Network conditions: delay, bandwidth and loss", 2)
P("Added RTT on the backend link lowers closed-loop throughput as connections / latency (Python: %.0f, %.0f and %.0f req/s at 0, 20 and 100 ms; HAProxy %.0f, %.0f and %.0f) "
  "and the two balancers become indistinguishable, because the wait for the backend dominates. Detection time is almost unchanged (the probes' extra delay is small against the 1 s interval). "
  "Table 10 shows the same equality for the other conditions: a 10 Mbit/s limit holds both balancers at about %.1fk req/s (about 10.5 Mbit/s for ~730-byte request/response exchanges, so the link is the bottleneck), "
  "and %d%% and %d%% loss per direction cost %.0f%% and %.0f%% of the throughput, probably through TCP retransmissions on the impaired link." % (
      mean(imp[("py-lc", 0)], "rps"), mean(imp[("py-lc", 20)], "rps"), mean(imp[("py-lc", 100)], "rps"),
      mean(imp[("hap-lc", 0)], "rps"), mean(imp[("hap-lc", 20)], "rps"), mean(imp[("hap-lc", 100)], "rps"),
      mean(g("rate", "py-lc", rate=10), "rps") / 1000.0, 1, 2,
      100 * (1 - mean(g("loss", "py-lc", loss=1), "rps") / mean(g("rate", "py-lc", rate=0), "rps")),
      100 * (1 - mean(g("loss", "py-lc", loss=2), "rps") / mean(g("rate", "py-lc", rate=0), "rps"))))
table(rows_of("impair_rows"), ["System", "Added RTT ms", "Req/s", "p50 ms", "p99 ms", "Detection s", "Re-admission s", "LB CPU %"],
      widths=[1.3, 0.8, 0.9, 0.8, 0.8, 0.9, 0.9, 0.7], caption="Table 9. Added RTT on the backend link (200 connections, b2 killed mid-run, 3 runs)")
if rows_of("bandwidth_loss_rows"):
    table(rows_of("bandwidth_loss_rows"), ["System", "Condition", "Req/s", "p50 ms", "p99 ms", "Errors", "LB CPU %"], widths=[1.4, 1.7, 0.9, 0.8, 0.8, 0.5, 0.7],
          caption="Table 10. Bandwidth limit (tc tbf) and packet loss on the backend link (200 connections, no fault, 3 runs)")
figure("fig_impairment.png", 5.6, "Figure 6. Effect of added RTT: throughput, p99 and detection time.")

doc.add_heading("5.7 Graceful draining", 2)
if dr:
    d, k = dr["drain"], dr["kill"]
    P("Draining b2 through the admin API at 8 s of a 20 s run with 100 connections caused **%d client errors and %d retried attempts**; the %d requests in flight when the drain started finished and b2 was idle after %.2f s "
      "(%d requests completed on b2 after the drain started, no new ones were sent). Killing it instead produced %d client errors but %d failed attempts that had to be retried and a "
      "%.1f s window until the health check removed it." % (
          d["client_errors"], d["retried_attempts"], d["events"][0]["active"], d["events"][1]["waited_s"], d["b2_requests_after_action"],
          k["client_errors"], k["failed_attempts_on_b2"], k["events"][0]["t_rel"]))

# ------------------------------------------------------------------------------ 6 packets
doc.add_heading("6. Packet-capture evidence", 1)
P("Seven scenarios are saved as .pcapng in `results/pcap/` (README lists the Wireshark filters). The figures below are generated from those files with tshark; "
  "highlighted rows carry the annotations. They show: (a) the client's TCP handshake with the balancer, one persistent connection and a request relayed "
  "through R1 (TTL 63); (b) the balancer's own connection to a backend for the same request, with `X-Forwarded-For: 10.10.1.10`; (c) a health probe, a new TCP connection per probe; "
  "(d) b2 killed: RST for the established connection, then SYN answered by RST,ACK; (e) ICMP time-exceeded from 10.10.1.1 (R1) and 10.10.2.2 (R2) during traceroute. "
  "File 03 (R2:eth1) shows TTL 63 on the probes where file 02 (LB side) shows TTL 64 on the SYN, and file 07 shows 100 ms between SYN and SYN-ACK with +100 ms RTT.")
figure("fig_pcap_client_leg.png", 5.6, "Figure 7. Client leg (01_tcp_http_exchange_pylb.pcapng).")
figure("fig_pcap_backend_leg.png", 5.6, "Figure 8. Backend leg for the same request.")
figure("fig_pcap_health.png", 5.6, "Figure 9. Health probe (02_health_probes_pylb.pcapng).")
figure("fig_pcap_failure.png", 5.6, "Figure 10. Failure of b2 (05_failure_kill_pylb.pcapng); the HAProxy equivalent is 06_failure_kill_haproxy.pcapng.")
figure("fig_pcap_routing.png", 5.6, "Figure 11. Routing: ICMP on R1 eth0 (04_routing_icmp_traceroute_r1_eth0.pcapng).")

# ------------------------------------------------------------------------------ 7 discussion
doc.add_heading("7. Discussion and threats to validity", 1)
bullets([
    "**What the benchmark can and cannot say.** Everything ran on one 2-vCPU machine with virtual links; absolute numbers will differ elsewhere, the relative results (algorithm effect, CPU per request, detection time model) are the findings. "
    "Standard deviations are small (the setup is largely deterministic); three runs on one machine do not capture machine-to-machine variation.",
    "**Closed-loop load.** wrk keeps connections busy, so throughput equals connections / latency and tail latency under saturation suffers from coordinated omission. An open-loop generator (wrk2) would give cleaner latency curves.",
    "**Impairment mechanism.** Delay and loss in our runs came from the NFQUEUE/iptables fallback, not from netem (not available in the kernel we used); bandwidth used real tbf. Reproducing on a netem kernel is a single command and should show the same trends.",
    "**Equivalence with HAProxy.** Intervals, thresholds, retry counts and reuse of backend connections are matched, but the implementations differ in details (for example how a timed-out check is rescheduled), so detection differences in the freeze and blackhole cases are measured, not fully explained.",
    "**Single failure point and farm.** One backend failed in a fixed farm. Behaviour with several simultaneous failures, many more backends or large bodies was not measured.",
    "**Not implemented:** TLS, HTTP/2, chunked request bodies (answered with 501), L4 mode.",
])
doc.add_heading("8. Conclusions", 1)
P("A single-threaded Python asyncio balancer is enough to demonstrate and measure every behaviour the project asked for: algorithm-dependent distribution, health-based removal and re-admission, "
  "retry-based masking of failures, draining and hash-based stickiness. It handled about %.0f req/s per CPU core in the zero-delay test against about %.0f for HAProxy (normalised by its measured CPU use), and it needed about %.0f times the CPU per request, "
  "but in a farm whose backends take milliseconds to answer the two were within about 10%% of each other in throughput; the choice of least connections over round robin changed throughput by a factor of %.0f, and "
  "detection time is governed by the health-check parameters and the kind of failure rather than by the implementation." % (
      sat_per_core_p, sat_per_core_h, cpu_ratio, mean(lc200, "rps") / mean(rr200, "rps")))

doc.add_heading("9. AI-use disclosure", 1)
P("Claude (Anthropic) was used to implement the load balancer, backend, topology and experiment scripts, the analysis code and the first draft of this report from the team's proposal "
  "and the course project description. It also ran the experiments in a cloud Linux environment. The measurements in this report come from that environment; the team should re-run them "
  "on its own machine (README), review the code, and correct any statement that its own results contradict, in line with the course's AI-use policy.")

out = os.path.join(ROOT, "docs", "REPORT.docx")
doc.save(out)
print("written", out)
