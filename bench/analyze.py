#!/usr/bin/env python3
"""Turn results/raw/*.json into tables (results/tables/*.csv, *.md), figures (docs/figures/*.png)
and one summary file (results/summary.json) that the report generator reads.

    python3 bench/analyze.py
"""
import glob
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C  # noqa: E402

ROOT = C.ROOT
TAB = os.path.join(ROOT, "results", "tables")
FIG = os.path.join(ROOT, "docs", "figures")
os.makedirs(TAB, exist_ok=True)
os.makedirs(FIG, exist_ok=True)

CAP = {b["name"]: b["capacity"] for b in C.BACKENDS}
CAP_SHARE = {k: v / sum(CAP.values()) for k, v in CAP.items()}
NAMES = [b["name"] for b in C.BACKENDS]

LABEL = {"py-rr": "Python RR", "py-lc": "Python LC", "py-dyn": "Python dynamic", "py-ip": "Python IP-hash",
         "py-ts": "Python Thompson", "py-ch": "Python consistent", "hap-lc": "HAProxy leastconn",
         "hap-rr": "HAProxy RR", "hap-src": "HAProxy source", "hap-srcc": "HAProxy source+consistent"}
COLOR = {"py-rr": "#9ecae1", "py-lc": "#2171b5", "py-dyn": "#08306b", "py-ip": "#6baed6", "py-ts": "#41ab5d",
         "hap-lc": "#d94801", "hap-rr": "#fdae6b", "hap-src": "#fd8d3c"}

plt.rcParams.update({"figure.dpi": 130, "font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.alpha": 0.25, "axes.axisbelow": True})


def load():
    rows = []
    for f in sorted(glob.glob(os.path.join(C.RAW, "*.json"))):
        r = json.load(open(f))
        s = r["spec"]
        w = r.get("wrk")
        row = {"name": r["name"], "exp": s["exp"], "system": s["system"], "kind": r["kind"], "conc": s["conc"],
               "rtt": s["rtt"], "loss": s["loss"], "fail": s["fail"] or "none", "interval": s["interval"],
               "fall": s["fall"], "retries_cfg": s["retries"], "rate": s.get("rate", 0), "tag": s.get("tag", ""), "run": s["run"], "duration": s["duration"],
               "cpu_pct": r["cpu_pct"], "detect_s": r.get("detect_s"), "readmit_s": r.get("readmit_s"),
               "lb_retries": r["counters"].get("retries", 0) + (r["counters"].get("redispatches", 0) if r["kind"] == "hap" else 0)}
        if w:
            dur = w["duration_us"] / 1e6
            row.update(rps=w["requests"] / dur, requests=w["requests"], p50=w["p50_us"] / 1e3, p90=w["p90_us"] / 1e3,
                       p95=w["p95_us"] / 1e3, p99=w["p99_us"] / 1e3, lat_max=w["lat_max_us"] / 1e3,
                       lat_mean=w["lat_mean_us"] / 1e3,
                       errors=sum(w[k] for k in w if k.startswith("err_")), err_status=w["err_status"])
        tot = r["totals"]
        ssum = sum(tot.values()) or 1
        for n in NAMES:
            row["share_" + n] = tot.get(n, 0) / ssum
        pc = r.get("phase_counts")
        if pc and pc.get("pre") and r["t_fault"]:
            pre_dur = r["t_fault"] - (r["t0"] + 0.3)
            out_dur = r["t_restore"] - r["t_fault"]
            post_dur = r["t_end"] - r["t_restore"]
            row["pre_rps"] = sum(pc["pre"].values()) / pre_dur
            row["outage_rps"] = sum(pc["outage"].values()) / out_dur
            row["post_rps"] = sum(pc["post"].values()) / post_dur if post_dur > 0 else np.nan
            for n in NAMES:
                row["pre_share_" + n] = pc["pre"][n] / (sum(pc["pre"].values()) or 1)
                row["pre_rps_" + n] = pc["pre"][n] / pre_dur
            ad = pc.get("after_detect")
            if ad:
                row["afterdetect_b2"] = ad.get("b2", 0)
        evs = r.get("events", [])
        row["down_events"] = sum(1 for e in evs if e["event"] == "DOWN")
        row["up_events"] = sum(1 for e in evs if e["event"] == "UP")
        row["probe_failures"] = sum(r.get("probe_failures", {}).values()) if r.get("probe_failures") else 0
        rows.append(row)
    return pd.DataFrame(rows)


def ms(series, digits=1):
    m, s = series.mean(), series.std(ddof=1) if len(series) > 1 else 0.0
    return "%.*f ± %.*f" % (digits, m, digits, s)


def save_table(df, name, caption=""):
    df.to_csv(os.path.join(TAB, name + ".csv"), index=False)
    cols = list(df.columns)
    lines = ["| " + " | ".join(str(c) for c in cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join(str(r[c]) for c in cols) + " |")
    open(os.path.join(TAB, name + ".md"), "w").write(("**%s**\n\n" % caption if caption else "") + "\n".join(lines) + "\n")


def savefig(name):
    plt.tight_layout()
    plt.savefig(os.path.join(FIG, name + ".png"), dpi=150)
    plt.close()


def agg(df, by):
    return df.groupby(by, sort=False)


def main():
    df = load()
    summary = {"n_trials": int(len(df))}
    if df.empty:
        print("no results yet")
        return

    # ------------------------------------------------------------------ main benchmark
    main_df = df[df.exp == "main"]
    if not main_df.empty:
        rows = []
        for (system, conc), g in agg(main_df, ["system", "conc"]):
            rows.append({"System": LABEL[system], "Conn.": conc, "Runs": len(g), "Req/s": ms(g.rps, 0),
                         "p50 ms": ms(g.p50), "p95 ms": ms(g.p95), "p99 ms": ms(g.p99),
                         "LB CPU %": ms(g.cpu_pct, 0), "Errors": int(g.errors.sum()),
                         "Req/s before kill": ms(g.pre_rps, 0), "Req/s during outage": ms(g.outage_rps, 0)})
        t = pd.DataFrame(rows).sort_values(["Conn.", "System"])
        save_table(t, "main_benchmark", "Core benchmark (mean ± std over runs); backend b2 killed mid-run")
        summary["main_rows"] = t.to_dict("records")

        # figure: throughput + p99 vs concurrency
        systems = [s for s in ("py-rr", "py-lc", "py-dyn", "hap-lc") if s in set(main_df.system)]
        concs = sorted(main_df.conc.unique())
        fig, ax = plt.subplots(1, 2, figsize=(9.5, 3.6))
        w = 0.8 / len(systems)
        for i, s in enumerate(systems):
            m = [main_df[(main_df.system == s) & (main_df.conc == c)].rps for c in concs]
            ax[0].bar(np.arange(len(concs)) + i * w, [x.mean() for x in m], w,
                      yerr=[x.std(ddof=1) if len(x) > 1 else 0 for x in m], color=COLOR[s], label=LABEL[s], capsize=2)
            m = [main_df[(main_df.system == s) & (main_df.conc == c)].p99 for c in concs]
            ax[1].bar(np.arange(len(concs)) + i * w, [x.mean() for x in m], w,
                      yerr=[x.std(ddof=1) if len(x) > 1 else 0 for x in m], color=COLOR[s], capsize=2)
        for a_, yl in zip(ax, ("requests per second", "p99 latency (ms)")):
            a_.set_xticks(np.arange(len(concs)) + w * (len(systems) - 1) / 2)
            a_.set_xticklabels([str(c) for c in concs])
            a_.set_xlabel("concurrent connections")
            a_.set_ylabel(yl)
        ax[0].legend(frameon=False, fontsize=8)
        ax[0].set_title("Throughput (one backend killed mid-run)")
        ax[1].set_title("Tail latency")
        savefig("fig_throughput_latency")

        # distribution vs capacity (c = 200, before the kill)
        d200 = main_df[main_df.conc == 200]
        systems2 = [s for s in ("py-rr", "py-lc", "py-dyn", "py-ts", "py-ip", "hap-rr", "hap-lc", "hap-src") if s in set(d200.system)]
        if systems2:
            fig, ax = plt.subplots(figsize=(9, 3.6))
            bcol = ["#08519c", "#3182bd", "#9ecae1", "#fb6a4a"]
            labels = ["capacity share"] + [LABEL[s] for s in systems2]
            data = [[CAP_SHARE[n] for n in NAMES]] + [[d200[d200.system == s]["pre_share_" + n].mean() for n in NAMES] for s in systems2]
            bottom = np.zeros(len(labels))
            for j, n in enumerate(NAMES):
                vals = np.array([row[j] for row in data]) * 100
                ax.bar(range(len(labels)), vals, bottom=bottom, color=bcol[j], label="%s (%d req/s cap.)" % (n, CAP[n]))
                for k, v in enumerate(vals):
                    if v > 4:
                        ax.text(k, bottom[k] + v / 2, "%.0f" % v, ha="center", va="center", color="white" if j in (0, 1, 3) else "black", fontsize=8)
                bottom += vals
            ax.set_xticks(range(len(labels)))
            ax.set_xticklabels(labels, rotation=20, ha="right")
            ax.set_ylabel("% of requests (200 connections, before the failure)")
            ax.legend(frameon=False, fontsize=7, ncol=4, loc="upper center", bbox_to_anchor=(0.5, 1.14))
            savefig("fig_distribution")
            rows = []
            for s in systems2:
                g = d200[d200.system == s]
                r = {"System": LABEL[s]}
                for n in NAMES:
                    r["%s share %%" % n] = "%.1f" % (100 * g["pre_share_" + n].mean())
                for n in NAMES:
                    r["%s load/cap %%" % n] = "%.0f" % (100 * g["pre_rps_" + n].mean() / CAP[n])
                rows.append(r)
            r = {"System": "capacity share"}
            for n in NAMES:
                r["%s share %%" % n] = "%.1f" % (100 * CAP_SHARE[n])
            rows.append(r)
            save_table(pd.DataFrame(rows).fillna(""), "distribution_c200", "Share of requests per backend and load relative to capacity (c=200, before failure)")

        # timelines: one run per system at c = 200
        tl_sys = [s for s in ("py-rr", "py-lc", "py-dyn", "hap-lc") if s in set(d200.system)]
        if tl_sys:
            fig, axs = plt.subplots(1, len(tl_sys), figsize=(3.3 * len(tl_sys), 3.2), sharey=True)
            axs = np.atleast_1d(axs)
            for ax, s in zip(axs, tl_sys):
                name = d200[(d200.system == s) & (d200.run == 1)].name.iloc[0]
                r = json.load(open(os.path.join(C.RAW, name + ".json")))
                tl = r["timeline"]
                t = np.array([x["t"] for x in tl])
                for j, n in enumerate(NAMES):
                    tot = np.array([x["b"][n][1] for x in tl], dtype=float)
                    rate = (tot[10:] - tot[:-10]) / (t[10:] - t[:-10])
                    ax.plot(t[10:], rate, color=bcol[j], label=n, lw=1.2)
                ax.axvline(r["t_fault"] - r["t0"], color="k", ls="--", lw=0.8)
                ax.axvline(r["t_restore"] - r["t0"], color="gray", ls=":", lw=0.8)
                ax.set_title(LABEL[s], fontsize=9)
                ax.set_xlabel("time (s)")
                ax.set_xlim(0, r["spec"]["duration"])
            axs[0].set_ylabel("requests/s per backend (1 s window)")
            axs[0].legend(frameon=False, fontsize=7)
            fig.suptitle("b2 killed (dashed) and restarted (dotted), 200 connections", fontsize=9)
            savefig("fig_timeline")

    # ------------------------------------------------------------------ failure behaviour
    fm = df[df.exp.isin(["failmodes"]) | ((df.exp == "main") & (df.conc == 100))]
    fm = df[df.exp == "failmodes"]
    if not fm.empty:
        rows = []
        for (system, mode), g in agg(fm, ["system", "fail"]):
            rows.append({"System": LABEL[system], "Failure": mode, "Runs": len(g), "Detection s": ms(g.detect_s, 2),
                         "Re-admission s": ms(g.readmit_s, 2), "Client errors": int(g.errors.sum()),
                         "p99 ms": ms(g.p99, 0), "Max latency ms": ms(g.lat_max, 0),
                         "LB retries": ms(g.lb_retries, 0), "Req/s before": ms(g.pre_rps, 0),
                         "Req/s during outage": ms(g.outage_rps, 0)})
        order = {"kill": 0, "freeze": 1, "blackhole": 2}
        t = pd.DataFrame(rows)
        t["o"] = t.Failure.map(order)
        t = t.sort_values(["o", "System"]).drop(columns="o")
        save_table(t, "failure_modes", "Failure behaviour: one backend killed / frozen / blackholed (100 connections)")
        summary["failmodes_rows"] = t.to_dict("records")

        fig, ax = plt.subplots(figsize=(6.2, 3.4))
        modes = ["kill", "freeze", "blackhole"]
        for i, s in enumerate(["py-lc", "hap-lc"]):
            for j, m in enumerate(modes):
                v = fm[(fm.system == s) & (fm.fail == m)].detect_s.dropna()
                ax.scatter(np.full(len(v), j + (i - 0.5) * 0.25) + np.linspace(-0.03, 0.03, len(v)), v, color=COLOR[s], s=28,
                           label=LABEL[s] if j == 0 else None, zorder=3)
                if len(v):
                    ax.hlines(v.mean(), j + (i - 0.5) * 0.25 - 0.1, j + (i - 0.5) * 0.25 + 0.1, color=COLOR[s], lw=2)
        ax.set_xticks(range(3))
        ax.set_xticklabels(["process killed\n(connection refused)", "process frozen\n(accepts, no reply)", "link blackholed\n(packets dropped)"])
        ax.set_ylabel("failure detection time (s)")
        ax.set_ylim(0)
        ax.legend(frameon=False)
        ax.set_title("interval 1 s, fall 3, timeout 1 s")
        savefig("fig_detection_modes")

    nr = df[df.exp == "noretry"]
    if not nr.empty:
        rows = []
        base = df[(df.exp == "failmodes") & (df.fail == "kill")]
        for s in ("py-lc", "hap-lc"):
            for label, g in (("retries on", base[base.system == s]), ("retries off", nr[nr.system == s])):
                if g.empty:
                    continue
                rows.append({"System": LABEL[s], "Retries": label, "Runs": len(g), "Client errors": ms(g.errors, 0),
                             "Error % of requests": "%.3f" % (100 * g.errors.sum() / g.requests.sum()),
                             "Detection s": ms(g.detect_s, 2), "Requests": ms(g.requests, 0)})
        t = pd.DataFrame(rows)
        save_table(t, "retries_ablation", "What request retries buy: kill of b2, 100 connections")
        summary["retries_rows"] = t.to_dict("records")

    # ------------------------------------------------------------------ health-check parameters
    hp = df[(df.exp.isin(["hcparams", "failmodes"])) & (df.fail == "kill") & (df.system == "py-lc")]
    if not hp.empty:
        rows = []
        for (interval, fall), g in agg(hp, ["interval", "fall"]):
            lo, hi = (fall - 1) * interval, fall * interval
            rows.append({"interval s": interval, "fall": fall, "Runs": len(g), "Measured detection s": ms(g.detect_s, 2),
                         "Min": "%.2f" % g.detect_s.min(), "Max": "%.2f" % g.detect_s.max(),
                         "Model range s": "%.2f - %.2f" % (lo, hi), "Model mean s": "%.2f" % ((fall - 0.5) * interval),
                         "Re-admission s": ms(g.readmit_s, 2), "Probes/s to farm": "%.1f" % (4 / interval)})
        t = pd.DataFrame(rows).sort_values(["interval s", "fall"])
        save_table(t, "health_params", "Detection time versus health-check parameters (Python LB, process kill)")
        summary["hcparams_rows"] = t.to_dict("records")
        fig, ax = plt.subplots(figsize=(5.6, 3.4))
        for (interval, fall), g in agg(hp, ["interval", "fall"]):
            x = (fall - 0.5) * interval
            ax.scatter(np.full(len(g), x), g.detect_s, color="#2171b5", s=26, zorder=3)
            ax.vlines(x, (fall - 1) * interval, fall * interval, color="#bdbdbd", lw=6, zorder=1)
            ax.annotate("i=%gs, f=%d" % (interval, fall), (x, fall * interval), textcoords="offset points", xytext=(3, 4), fontsize=7)
        xs = np.linspace(0, 6, 10)
        ax.plot(xs, xs, color="k", lw=0.8, ls="--")
        ax.set_xlabel("model mean (fall - 1/2) × interval  (s)")
        ax.set_ylabel("measured detection time (s)")
        ax.set_title("grey bar: model range (fall-1)·i … fall·i")
        savefig("fig_health_params")

    fa = df[df.exp == "falsealarm"]
    if not fa.empty:
        rows = []
        for fall, g in agg(fa, ["fall"]):
            fall = fall[0] if isinstance(fall, tuple) else fall
            rows.append({"fall": int(fall), "Runs": len(g), "Failed probes": ms(g.probe_failures, 1),
                         "False DOWN events (30 s, 4 backends)": ms(g.down_events, 1),
                         "Probe loss %": "%.1f" % (100 * g.probe_failures.sum() / (len(g) * 4 * (g.duration.iloc[0] + 1)))})
        t = pd.DataFrame(rows).sort_values("fall")
        save_table(t, "false_alarms", "False alarms on a lossy link (5 % loss per direction, healthy backends)")
        summary["falsealarm_rows"] = t.to_dict("records")

    # ------------------------------------------------------------------ impairment
    im = df[(df.conc == 200) & (df.system.isin(["py-lc", "hap-lc"])) & (df.exp.isin(["main", "impair"]))]
    if not im.empty and (im.exp == "impair").any():
        rows = []
        for (system, rtt), g in agg(im, ["system", "rtt"]):
            rows.append({"System": LABEL[system], "Added RTT ms": rtt, "Runs": len(g), "Req/s": ms(g.rps, 0),
                         "p50 ms": ms(g.p50), "p99 ms": ms(g.p99), "Detection s": ms(g.detect_s, 2),
                         "Re-admission s": ms(g.readmit_s, 2), "Errors": int(g.errors.sum()), "LB CPU %": ms(g.cpu_pct, 0)})
        t = pd.DataFrame(rows).sort_values(["System", "Added RTT ms"])
        save_table(t, "impairment", "Effect of added RTT on the backend link (200 connections, b2 killed mid-run)")
        summary["impair_rows"] = t.to_dict("records")
        fig, ax = plt.subplots(1, 3, figsize=(10, 3.2))
        for s in ("py-lc", "hap-lc"):
            g = im[im.system == s].groupby("rtt")
            for a_, col, yl in zip(ax, ("rps", "p99", "detect_s"), ("requests per second", "p99 latency (ms)", "failure detection (s)")):
                a_.errorbar(g[col].mean().index, g[col].mean().values, yerr=g[col].std(ddof=1).fillna(0).values, marker="o",
                            color=COLOR[s], label=LABEL[s], capsize=3)
                a_.set_xlabel("added RTT on backend link (ms)")
                a_.set_ylabel(yl)
        ax[0].legend(frameon=False)
        savefig("fig_impairment")

    # bandwidth (tc tbf) and loss conditions share the 'rate0' baseline (no impairment, 200 connections, no fault)
    ra = df[df.exp == "rate"]
    lo = df[df.exp == "loss"]
    if not ra.empty:
        base = ra[ra.rate == 0].copy()
        cond = []
        for label, g in (("none", base),) + tuple(("tbf %d Mbit/s" % r, ra[ra.rate == r]) for r in (50, 10)) + \
                tuple(("loss %d%% per direction" % l, lo[lo.loss == l]) for l in (1, 2)):
            if g.empty:
                continue
            for system, gg in agg(g, ["system"]):
                system = system[0] if isinstance(system, tuple) else system
                cond.append({"System": LABEL[system], "Condition": label, "Runs": len(gg), "Req/s": ms(gg.rps, 0),
                             "p50 ms": ms(gg.p50), "p99 ms": ms(gg.p99), "Errors": int(gg.errors.sum()),
                             "LB CPU %": ms(gg.cpu_pct, 0)})
        t = pd.DataFrame(cond)
        save_table(t, "bandwidth_loss", "Bandwidth limit (tc tbf) and packet loss on the backend link, 200 connections, no fault")
        summary["bandwidth_loss_rows"] = t.to_dict("records")

    # ------------------------------------------------------------------ LB saturation
    sa = df[df.exp == "satur"]
    if not sa.empty:
        rows = []
        for (system, conc), g in agg(sa, ["system", "conc"]):
            rows.append({"System": LABEL[system], "Conn.": conc, "Runs": len(g), "Req/s": ms(g.rps, 0), "p50 ms": ms(g.p50, 2),
                         "p99 ms": ms(g.p99, 1), "LB CPU %": ms(g.cpu_pct, 0),
                         "Req/s per CPU-core": "%.0f" % (g.rps.mean() / (g.cpu_pct.mean() / 100))})
        t = pd.DataFrame(rows).sort_values(["Conn.", "System"])
        save_table(t, "saturation", "Proxy capacity with zero backend delay (single thread/core)")
        summary["satur_rows"] = t.to_dict("records")
        fig, ax = plt.subplots(1, 2, figsize=(8, 3.2))
        concs = sorted(sa.conc.unique())
        for s in ("py-lc", "hap-lc"):
            g = sa[sa.system == s].groupby("conc")
            ax[0].errorbar(concs, g.rps.mean().values, yerr=g.rps.std(ddof=1).fillna(0).values, marker="o", color=COLOR[s], label=LABEL[s], capsize=3)
            ax[1].errorbar(concs, g.cpu_pct.mean().values, yerr=g.cpu_pct.std(ddof=1).fillna(0).values, marker="o", color=COLOR[s], capsize=3)
        ax[0].set_ylabel("requests per second")
        ax[1].set_ylabel("load-balancer CPU (% of one core)")
        for a_ in ax:
            a_.set_xlabel("concurrent connections")
        ax[0].legend(frameon=False)
        savefig("fig_saturation")

    # ------------------------------------------------------------------ other json results
    for name in ("iphash_stability", "drain"):
        p = os.path.join(ROOT, "results", name + ".json")
        if os.path.exists(p):
            summary[name] = json.load(open(p))

    summary["trials_by_exp"] = {k: int(v) for k, v in df.groupby("exp").size().items()}
    json.dump(summary, open(os.path.join(ROOT, "results", "summary.json"), "w"), indent=1, default=str)
    df.to_csv(os.path.join(TAB, "all_trials.csv"), index=False)
    print("analysed %d trials; tables in %s, figures in %s" % (len(df), TAB, FIG))


if __name__ == "__main__":
    main()
