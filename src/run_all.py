"""End-to-end pipeline: forecast -> requirement -> roster -> risk test -> report."""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import norm

from config import *
from erlang_a import ErlangA, erlang_c_required
from forecast import backtest, error_model, load_cube, plan_forecast, profile_median, wape
from risk import des_check, simulate, summarise
from roster import roster_table, solve

C = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"]
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": GRID,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
                     "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
                     "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True})
log = []


def say(*a):
    s = " ".join(str(x) for x in a)
    print(s)
    log.append(s)


def heads_from(on_phone):
    return np.ceil(on_phone / (1 - TOTAL_SHRINK))


def main():
    os.makedirs(OUT, exist_ok=True)
    tables = {q: ErlangA(p["aht"], p["patience"]) for q, p in QUEUES.items()}

    # 1. Forecast
    cube, hol, camp = load_cube()
    bt, summary, best, preds = backtest(cube, hol, camp)
    summary.to_csv(f"{OUT}/forecast_backtest.csv", index=False)
    err = error_model(cube, preds, best)
    fc = plan_forecast(cube, hol, camp, best)
    actual17 = cube[:, PLAN_WEEK - 1]
    say("Chosen models:", best)
    for qi, q in enumerate(QUEUE_NAMES):
        say(f"  {q}: backtest WAPE {summary[(summary.queue == q) & (summary.model == best[q])].interval_wape.item():.1%}, "
            f"week-17 WAPE {wape(actual17[qi], fc[qi]):.1%}, error sd day {err[q]['sd_day']:.3f} interval {err[q]['sd_int']:.3f}")

    # 2. Requirements at forecast quantiles
    def fc_quantile(p):
        out = np.zeros_like(fc)
        for qi, q in enumerate(QUEUE_NAMES):
            e = err[q]
            out[qi] = fc[qi] * np.exp(e["bias"] + norm.ppf(p) * np.hypot(e["sd_day"], e["sd_int"]))
        return out

    def req_A(f):
        return np.stack([tables[q].required(f[qi]) for qi, q in enumerate(QUEUE_NAMES)])

    def req_C(f):
        return np.stack([erlang_c_required(f[qi], QUEUES[q]["aht"]) for qi, q in enumerate(QUEUE_NAMES)])

    f50, f75, f90 = fc_quantile(0.5), fc_quantile(0.75), fc_quantile(0.9)
    rA50, rC50 = req_A(f50), req_C(f50)
    say(f"Erlang C asks for {rC50.sum() / rA50.sum() - 1:.1%} more agent-intervals than Erlang A at the median forecast")

    # 3. Plans
    legacy = np.zeros_like(fc)
    for qi, q in enumerate(QUEUE_NAMES):     # what the centre would do: legacy heuristic on 4-week mean
        heads = heads_from(erlang_c_required(cube[qi, PLAN_WEEK - 5:PLAN_WEEK - 1].mean(0), QUEUES[q]["aht"]))
        early = np.ceil(np.quantile(heads[:, :10], 0.75, axis=1))
        late = np.ceil(np.quantile(heads[:, 18:], 0.75, axis=1))
        legacy[qi, :, :18] += early[:, None]
        legacy[qi, :, 10:] += late[:, None]
    legacy_hours = legacy.sum() / 2

    def req_A_at(f, target):
        return np.stack([tables[q].required(f[qi], target) for qi, q in enumerate(QUEUE_NAMES)])

    def build(policy, req):
        cover, hours, tabs = np.zeros_like(fc), 0.0, []
        for qi, q in enumerate(QUEUE_NAMES):
            x, tl, cov, h = solve(heads_from(req[qi]), policy)
            cover[qi], hours = cov, hours + h
            tabs += roster_table(x, tl, q)
        return cover, hours, tabs

    def score(cover, hours):
        s = summarise(simulate(cover, fc, err, tables))
        on = cover * (1 - ABSENT_MEAN) * (1 - PLANNED_SHRINK)
        sl17 = [tables[q].service_level(actual17[qi], on[qi]) for qi, q in enumerate(QUEUE_NAMES)]
        day17 = np.stack([(sl17[qi] * actual17[qi]).sum(-1) / actual17[qi].sum(-1) for qi in range(3)])
        a = s["All queues"]
        return dict(paid_hours_week=hours, monthly_cost_lakh=hours * COST_PER_HOUR * WEEKS_PER_MONTH / 1e5,
                    expected_weekly_sl=a["weekly_sl"], queue_days_meeting_80=a["p_day_hits"],
                    p_clean_week=a["p_all_days"], abandon_rate=a["abandon"],
                    intervals_below_80=a["intervals_missed"],
                    week17_actual_sl=sum((sl17[qi] * actual17[qi]).sum() for qi in range(3)) / actual17.sum(),
                    week17_queue_days_missed=int((day17 < SL_TARGET).sum()))

    # Risk-calibrated grid: forecast quantile x interval-level target, full + part-time tours
    grid = []
    for pq, fq in [(50, f50), (75, f75), (90, f90)]:
        for tau in [0.65, 0.70, 0.75, 0.80]:
            cover, hours, _ = build("ft_pt", req_A_at(fq, tau))
            grid.append(dict(forecast_quantile=pq, interval_target=tau, **score(cover, hours)))
    grid = pd.DataFrame(grid)
    grid.to_csv(f"{OUT}/risk_grid.csv", index=False)
    say(grid.round(3).to_string(index=False))
    ok = grid[grid.p_clean_week >= 0.90]
    pick = ok.loc[ok.monthly_cost_lakh.idxmin()]
    PQ, TAU = int(pick.forecast_quantile), float(pick.interval_target)
    say(f"Recommended: P{PQ} forecast, interval target {TAU:.0%}")
    fpick = {50: f50, 75: f75, 90: f90}[PQ]

    plans = {"Current method": (legacy, legacy_hours)}
    specs = [("Staggered full-time", "ft_staggered", req_A_at(f75, 0.80)),
             ("Full + part-time, Erlang C", "ft_pt", req_C(f75)),
             ("Full + part-time, Erlang A", "ft_pt", req_A_at(f75, 0.80)),
             ("Recommended (risk-calibrated)", "ft_pt", req_A_at(fpick, TAU))]
    for name, policy, req in specs:
        cover, hours, tabs = build(policy, req)
        plans[name] = (cover, hours)
        if name.startswith("Recommended"):
            pd.DataFrame(tabs).to_csv(f"{OUT}/recommended_roster.csv", index=False)
            rec_req = req
    res = pd.DataFrame([dict(plan=n, **score(c, h)) for n, (c, h) in plans.items()])
    res["hours_vs_current"] = res.paid_hours_week / res.paid_hours_week.iloc[0] - 1
    res.to_csv(f"{OUT}/plan_comparison.csv", index=False)
    say(res.round(3).to_string(index=False))

    # 5. Validate Erlang A with discrete-event simulation
    val = []
    for qi, q in enumerate(QUEUE_NAMES):
        p = QUEUES[q]
        for calls in np.percentile(f50[qi][f50[qi] > 5], [25, 60, 95]).round():
            s = int(tables[q].required(calls))
            sim_sl, sim_ab = des_check(calls, s, p["aht"], p["patience"])
            val.append(dict(queue=q, calls=calls, agents=s, erlang_a_sl=float(tables[q].service_level(calls, s)),
                            simulated_sl=sim_sl, erlang_a_abandon=float(tables[q].abandon_rate(calls, s)),
                            simulated_abandon=sim_ab))
    val = pd.DataFrame(val)
    val["gap_pp"] = (val.erlang_a_sl - val.simulated_sl).abs() * 100
    val.to_csv(f"{OUT}/erlang_a_vs_simulation.csv", index=False)
    say(val.round(3).to_string(index=False))

    np.save(f"{DATA}/plan_forecast.npy", fc)
    np.save(f"{DATA}/recommended_cover.npy", plans["Recommended (risk-calibrated)"][0])
    charts(summary, res, grid, plans, rec_req, rA50, rC50, PQ, TAU)
    rec = res.set_index("plan").loc["Recommended (risk-calibrated)"]
    base = res.iloc[0]
    head = dict(chosen_models=best, erlang_c_extra=float(rC50.sum() / rA50.sum() - 1),
                recommended_quantile=PQ, recommended_interval_target=TAU,
                validation_mean_gap_pp=float(val.gap_pp.mean()),
                recommended=rec.to_dict(), current=base.to_dict(),
                monthly_saving_lakh=float(base.monthly_cost_lakh - rec.monthly_cost_lakh))
    json.dump(head, open(f"{OUT}/headline.json", "w"), indent=2, default=float)
    open(f"{OUT}/run_log.txt", "w").write("\n".join(log))


def charts(summary, res, grid, plans, rec_req, rA50, rC50, PQ, TAU):
    x = np.arange(SLOTS)
    # Cost vs risk frontier
    fig, ax = plt.subplots(figsize=(9, 5.2))
    for i, pq in enumerate([50, 75, 90]):
        g = grid[grid.forecast_quantile == pq].sort_values("monthly_cost_lakh")
        ax.plot(g.monthly_cost_lakh, g.p_clean_week * 100, "-o", color=C[i], lw=2, ms=7,
                mec="white", mew=2, label=f"Plan to P{pq} forecast")
    cur = res.iloc[0]
    ax.scatter(cur.monthly_cost_lakh, cur.p_clean_week * 100, s=70, color=MUTED, edgecolor="white", lw=2, zorder=4)
    ax.annotate("Current method", (cur.monthly_cost_lakh, cur.p_clean_week * 100), xytext=(-8, -16),
                textcoords="offset points", ha="right", fontsize=9, color=INK)
    r = res.set_index("plan").loc["Recommended (risk-calibrated)"]
    ax.scatter(r.monthly_cost_lakh, r.p_clean_week * 100, s=180, facecolor="none", edgecolor=INK, lw=1.5, zorder=5)
    ax.annotate(f"Recommended: P{PQ}, {TAU:.0%} interval target", (r.monthly_cost_lakh, r.p_clean_week * 100),
                xytext=(14, 2), textcoords="offset points", fontsize=9, color=INK, va="bottom")
    ax.axhline(90, color=MUTED, lw=1, ls=":")
    ax.set_xlabel("Agent cost per month (₹ lakh)")
    ax.set_ylabel("Chance every queue hits 80/20 every day (%)")
    ax.set_ylim(-3, 103)
    ax.legend(frameon=False, loc="lower right")
    ax.set_title("Cost vs risk: 1,000 simulated weeks per roster", loc="left", color=INK, fontsize=12)
    fig.tight_layout()
    fig.savefig(f"{OUT}/cost_vs_risk.png", dpi=150)
    plt.close(fig)

    # Recommended roster vs requirement, Monday
    cover = plans["Recommended (risk-calibrated)"][0]
    legacy = plans["Current method"][0]
    fig, axes = plt.subplots(1, 3, figsize=(13, 4), sharex=True)
    for qi, (q, ax) in enumerate(zip(QUEUE_NAMES, axes)):
        ax.step(x, legacy[qi, 0], where="mid", color=MUTED, lw=2, label="Current method")
        ax.step(x, cover[qi, 0], where="mid", color=C[0], lw=2, label="Optimised roster")
        ax.step(x, heads_from(rec_req[qi, 0]), where="mid", color=C[1], lw=2, ls="--", label="Heads needed")
        ax.set_title(q, loc="left", color=INK)
        ax.set_xticks(x[::4], [slot_label(k) for k in x[::4]], fontsize=8)
    axes[0].set_ylabel("Agents scheduled")
    axes[0].legend(frameon=False, fontsize=8)
    fig.suptitle("Monday: scheduled agents vs requirement", x=0.01, ha="left", color=INK, fontsize=12)
    fig.tight_layout()
    fig.savefig(f"{OUT}/monday_roster.png", dpi=150)
    plt.close(fig)

    # Forecast backtest
    fig, ax = plt.subplots(figsize=(9, 4))
    w = 0.26
    for i, m in enumerate(summary.model.unique()):
        v = [summary[(summary.queue == q) & (summary.model == m)].interval_wape.item() * 100 for q in QUEUE_NAMES]
        ax.bar(np.arange(3) + (i - 1) * w, v, w - 0.03, color=C[i], label=m)
    ax.set_xticks(np.arange(3), QUEUE_NAMES)
    ax.set_ylabel("Half-hourly error, WAPE (%)")
    ax.legend(frameon=False, ncol=3, fontsize=9)
    ax.set_title("Forecast backtest, 4 held-out weeks (lower is better)", loc="left", color=INK, fontsize=12)
    fig.tight_layout()
    fig.savefig(f"{OUT}/forecast_backtest.png", dpi=150)
    plt.close(fig)

    # Erlang C vs A
    fig, ax = plt.subplots(figsize=(9, 4))
    qi = QUEUE_NAMES.index("Sales")
    ax.step(x, rC50[qi, 4], where="mid", color=C[1], lw=2, label="Erlang C (callers never hang up)")
    ax.step(x, rA50[qi, 4], where="mid", color=C[0], lw=2, label="Erlang A (callers abandon)")
    ax.set_xticks(x[::4], [slot_label(k) for k in x[::4]])
    ax.set_ylabel("Agents on phones for 80/20")
    ax.legend(frameon=False)
    ax.set_title("Sales, Friday: Erlang C overstates the requirement", loc="left", color=INK, fontsize=12)
    fig.tight_layout()
    fig.savefig(f"{OUT}/erlang_c_vs_a.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    main()
