#!/usr/bin/env python3
"""Draws the architecture / topology diagram and the annotated packet-capture figures.

    python3 bench/make_diagrams.py            (needs matplotlib and tshark; results/pcap from bench/capture.py)

Output (docs/figures): fig_topology.png, fig_pcap_client_leg.png, fig_pcap_backend_leg.png,
fig_pcap_health.png, fig_pcap_failure.png, fig_pcap_routing.png
The annotated figures are generated from the .pcapng files with tshark. For the report you should also
take your own Wireshark screenshots of the same files (see README, "Packet captures").
"""
import os
import subprocess
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C  # noqa: E402

FIG = os.path.join(C.ROOT, "docs", "figures")
os.makedirs(FIG, exist_ok=True)


# ----------------------------------------------------------------------------- topology
def box(ax, x, y, w, h, text, fc="#deebf7", ec="#3182bd", fs=8, bold=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08", fc=fc, ec=ec, lw=1.2, zorder=2))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, fontweight="bold" if bold else "normal")


def topology():
    fig, ax = plt.subplots(figsize=(11, 5.6))
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 5.6)
    ax.axis("off")
    # subnet backgrounds
    for x0, w, label in ((0.1, 2.5, "Subnet A  10.10.1.0/24"), (3.6, 3.0, "Subnet B  10.10.2.0/24"), (7.6, 3.3, "Subnet C  10.10.3.0/24")):
        ax.add_patch(FancyBboxPatch((x0, 0.2), w, 4.9, boxstyle="round,pad=0.02,rounding_size=0.1", fc="#fafafa", ec="#bdbdbd", ls="--", zorder=0))
        ax.text(x0 + w / 2, 4.9, label, ha="center", fontsize=9, fontweight="bold", color="#555")
    box(ax, 0.4, 3.5, 1.9, 0.7, "client1\n10.10.1.10 (+64 aliases)")
    box(ax, 0.4, 2.5, 1.9, 0.7, "client2\n10.10.1.11")
    box(ax, 0.6, 1.2, 1.5, 0.5, "switch swA", fc="#f0f0f0", ec="#969696")
    box(ax, 3.9, 3.5, 2.4, 0.7, "Python LB 10.10.2.10:8080\nadmin :9090", fc="#fff5eb", ec="#d94801", bold=True)
    box(ax, 3.9, 2.6, 2.4, 0.7, "HAProxy 10.10.2.20:8081\nstats :8404", fc="#fee6ce", ec="#a63603", bold=True)
    box(ax, 4.3, 1.2, 1.5, 0.5, "switch swB", fc="#f0f0f0", ec="#969696")
    box(ax, 7.9, 1.2, 1.5, 0.5, "switch swC", fc="#f0f0f0", ec="#969696")
    for i, b in enumerate(C.BACKENDS):
        box(ax, 7.9 + (i % 2) * 1.5, 3.55 - (i // 2) * 0.95, 1.4, 0.75,
            "%s %s\n%dms × %d workers\n≈%d req/s" % (b["name"], b["ip"], b["delay_ms"], b["workers"], b["capacity"]), fs=6.5)
    # routers between subnets
    box(ax, 2.75, 0.3, 0.75, 0.55, "R1\n.1 | .1", fc="#e5f5e0", ec="#31a354", fs=7, bold=True)
    box(ax, 6.7, 0.3, 0.8, 0.55, "R2\n.2 | .1", fc="#e5f5e0", ec="#31a354", fs=7, bold=True)
    ax.text(3.12, 0.05, "R1: eth0 10.10.1.1 | eth1 10.10.2.1", fontsize=6.5, ha="center")
    ax.text(7.2, 0.05, "R2: eth0 10.10.2.2 | eth1 10.10.3.1", fontsize=6.5, ha="center", color="#31a354")
    # links
    for (x1, y1, x2, y2) in ((1.35, 3.5, 1.35, 1.7), (1.35, 2.5, 1.35, 1.7), (1.35, 1.2, 2.75, 0.62),
                             (3.5, 0.62, 5.05, 1.2), (5.05, 1.7, 5.05, 2.6), (5.05, 1.7, 5.0, 3.5),
                             (5.8, 1.35, 6.7, 0.6), (7.5, 0.62, 8.65, 1.2)):
        ax.plot([x1, x2], [y1, y2], color="#636363", lw=1.2, zorder=1)
    ax.plot([8.65, 8.65], [1.7, 3.3], color="#636363", lw=1.2, zorder=1)
    ax.plot([8.65, 8.65 + 1.5], [2.4, 2.4], color="#636363", lw=1.2, alpha=0)
    ax.annotate("", xy=(3.9, 3.85), xytext=(2.3, 3.85), arrowprops=dict(arrowstyle="->", color="#2171b5", lw=1.6))
    ax.text(3.1, 3.98, "①", color="#2171b5", fontsize=11, ha="center")
    ax.annotate("", xy=(7.9, 3.9), xytext=(6.3, 3.85), arrowprops=dict(arrowstyle="->", color="#d94801", lw=1.6, connectionstyle="arc3,rad=-0.1"))
    ax.text(7.1, 4.25, "②", color="#d94801", fontsize=11, ha="center")
    ax.text(7.1, 3.0, "③ health probes\nGET /health every 1 s", color="#756bb1", fontsize=7, ha="center")
    ax.text(5.5, 5.35, "① client → LB (via R1)    ② LB → backend (via R2, TTL-1)    ③ active health checks    "
            "⚡ netem/tbf impairments on R2's backend-facing link", ha="center", fontsize=8)
    ax.text(9.1, 0.78, "⚡ impairments here\n(delay, loss, rate)", color="#cb181d", fontsize=7.5, ha="center")
    ax.text(0.2, 0.55, "static routes: hosts → default via R1/R2;\nR1: 10.10.3.0/24 via 10.10.2.2;  R2: 10.10.1.0/24 via 10.10.2.1", fontsize=6.5, va="top")
    plt.savefig(os.path.join(FIG, "fig_topology.png"), dpi=170, bbox_inches="tight")
    plt.close()


# ----------------------------------------------------------------------------- annotated packets
FIELDS = ["frame.number", "frame.time_relative", "ip.src", "tcp.srcport", "ip.dst", "tcp.dstport", "ip.ttl",
          "tcp.flags.str", "tcp.seq_raw", "_ws.col.Info"]


def tshark(pcap, display_filter, limit=14, extra=()):
    cmd = ["tshark", "-r", pcap, "-Y", display_filter, "-T", "fields", "-E", "separator=|"]
    for f in FIELDS:
        cmd += ["-e", f]
    cmd += list(extra)
    out = subprocess.run(cmd, capture_output=True, text=True).stdout.strip().splitlines()
    return [l.split("|") for l in out][:limit]


def render(rows, title, notes, fname, t_origin=None):
    """rows: tshark rows; notes: {row_index: text} callouts shown on the right."""
    fig_h = 1.2 + 0.32 * len(rows)
    fig, ax = plt.subplots(figsize=(14, fig_h))
    ax.axis("off")
    ax.set_xlim(0, 14)
    ax.set_ylim(0, len(rows) + 1.6)
    ax.text(0.05, len(rows) + 1.2, title, fontsize=10, fontweight="bold")
    hdr = "%-4s %-9s %-15s %-5s   %-15s %-5s %-4s %-9s %s" % ("No.", "time s", "source", "port", "destination", "port", "TTL", "flags", "Info")
    ax.text(0.05, len(rows) + 0.6, hdr, family="monospace", fontsize=7, color="#555")
    t0 = float(rows[0][1]) if t_origin is None and rows else (t_origin or 0.0)
    for i, r in enumerate(rows):
        y = len(rows) - i - 0.1
        t = float(r[1]) - t0
        line = "%-4s %9.4f %-15s %-5s → %-15s %-5s %-4s %-9s %s" % (r[0], t, r[2], r[3], r[4], r[5], r[6], r[7].replace("·", "."), r[9][:56])
        if i in notes:
            ax.add_patch(plt.Rectangle((0, y - 0.35), 14, 0.8, fc="#fff7bc", ec="none", alpha=0.7))
            ax.text(13.9, y + 0.05, notes[i], ha="right", fontsize=7, color="#a50f15", style="italic")
        ax.text(0.05, y, line, family="monospace", fontsize=6.6, va="center")
    plt.savefig(os.path.join(FIG, fname), dpi=150, bbox_inches="tight")
    plt.close()


def pcap(name):
    return os.path.join(C.PCAP, name)


def packets():
    p01 = pcap("01_tcp_http_exchange_pylb.pcapng")
    if os.path.exists(p01):
        rows = tshark(p01, "ip.addr==10.10.1.10 && tcp.port==8080 && tcp.stream>=0", limit=40)
        # first client connection only: take rows until the first FIN-ACK pair
        first = rows[0][3] if rows else None
        conn = [r for r in rows if first in (r[3], r[5])][:12]
        render(conn, "Client leg: client1 → load balancer (10.10.2.10:8080), one persistent connection, three requests",
               {0: "SYN: client opens TCP to the LB's service port", 1: "SYN-ACK: handshake continues, TTL 63 = one router (R1) crossed",
                3: "GET /a on the new connection", 5: "200 OK relayed from a backend"}, "fig_pcap_client_leg.png")
        # backend leg of the first request
        rq = tshark(p01, "http.request.uri==\"/a\" && ip.dst==10.10.3.11 || http.request.uri==\"/a\" && ip.dst==10.10.3.12 || http.request.uri==\"/a\" && ip.dst==10.10.3.13", limit=1)
        if rq:
            sport = rq[0][3]
            dst = rq[0][4]
            rows = tshark(p01, "tcp.port==%s && ip.addr==%s" % (sport, dst), limit=14)
            render(rows, "Backend leg: LB → %s for the same request (X-Forwarded-For added, connection kept open for reuse)" % dst,
                   {0: "SYN from the LB (10.10.2.10) towards subnet C", 3: "GET /a with X-Forwarded-For: 10.10.1.10", 5: "response; connection stays open (keep-alive)"},
                   "fig_pcap_backend_leg.png")
    p02 = pcap("02_health_probes_pylb.pcapng")
    if os.path.exists(p02):
        first = tshark(p02, "tcp.flags.syn==1 && tcp.flags.ack==0", limit=1)
        if first:
            sport = first[0][3]
            rows = tshark(p02, "tcp.port==%s" % sport, limit=12)
            render(rows, "Active health probe: a new TCP connection per probe, GET /health, Connection: close",
                   {0: "SYN of a health probe (new connection every second per backend)", 3: "GET /health HTTP/1.1", 5: "200 OK = probe succeeded"},
                   "fig_pcap_health.png")
    p05 = pcap("05_failure_kill_pylb.pcapng")
    txt = p05 + ".txt"
    if os.path.exists(p05) and os.path.exists(txt):
        t_kill = float(open(txt).read().split("at unix time")[1].split()[0])
        flt = "frame.time_epoch >= %.3f && frame.time_epoch <= %.3f && ip.addr==10.10.3.12 && (tcp.flags.reset==1 || (tcp.flags.syn==1 && tcp.flags.ack==0))" % (t_kill - 0.01, t_kill + 3.0)
        rows = tshark(p05, flt, limit=12)
        # rows hold relative times of the capture; show relative to the first row
        render(rows, "Backend b2 killed: new connection attempts from the LB are answered with RST (connection refused)",
               {0: "RST: the killed process tears down an established connection", 2: "new SYN from the LB (retry or probe) → RST,ACK = connection refused"},
               "fig_pcap_failure.png")
    p04 = pcap("04_routing_icmp_traceroute_r1_eth0.pcapng")
    if os.path.exists(p04):
        cmd = ["tshark", "-r", p04, "-Y", "icmp", "-T", "fields", "-E", "separator=|", "-e", "frame.number", "-e", "frame.time_relative",
               "-e", "ip.src", "-e", "ip.dst", "-e", "ip.ttl", "-e", "icmp.type", "-e", "_ws.col.Info"]
        out = [l.split("|") for l in subprocess.run(cmd, capture_output=True, text=True).stdout.strip().splitlines()][:14]
        rows = [[r[0], r[1], r[2], "", r[3], "", r[4], "ICMP %s" % r[5], "", r[6]] for r in out]
        notes = {i: "Time-to-live exceeded generated by a router (hop discovered)" for i, r in enumerate(out) if r[5].split(",")[0] == "11"}
        render(rows, "Routing evidence on R1 (eth0): ping and traceroute from client1 to backend 1 (10.10.3.11)", notes, "fig_pcap_routing.png")


if __name__ == "__main__":
    topology()
    packets()
    print("figures written to", FIG)
