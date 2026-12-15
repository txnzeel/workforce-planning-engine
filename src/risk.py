"""Monte Carlo risk test of a roster: simulate many possible weeks of demand
and absence, score each with Erlang A, and report the odds of hitting target."""
import heapq

import numpy as np

from config import *


def simulate(cover, fc, err, tables, n=1000, seed=7):
    """cover, fc: [q, 7, 28]. Returns per-queue arrays of simulated weekly KPIs."""
    rng = np.random.default_rng(seed)
    out = {}
    for qi, q in enumerate(QUEUE_NAMES):
        e = err[q]
        day = rng.normal(e["bias"] - e["sd_day"] ** 2 / 2, e["sd_day"], (n, DAYS, 1))
        itv = rng.normal(-e["sd_int"] ** 2 / 2, e["sd_int"], (n, DAYS, SLOTS))
        calls = rng.poisson(fc[qi] * np.exp(day + itv))
        absent = rng.beta(4, 36, (n, DAYS, 1))
        on_phone = cover[qi] * (1 - absent) * (1 - PLANNED_SHRINK)
        sl = tables[q].service_level(calls, on_phone)
        ab = tables[q].abandon_rate(calls, on_phone)
        good = sl * calls
        out[q] = dict(calls=calls.sum((1, 2)), good=good.sum((1, 2)), aband=(ab * calls).sum((1, 2)),
                      day_sl=good.sum(-1) / np.maximum(calls.sum(-1), 1),
                      miss_int=((sl < SL_TARGET) & (calls > 0)).mean((1, 2)))
    return out


def summarise(sim):
    rows = {}
    tot_calls = sum(v["calls"] for v in sim.values())
    tot_good = sum(v["good"] for v in sim.values())
    for q, v in sim.items():
        wsl = v["good"] / v["calls"]
        rows[q] = dict(weekly_sl=wsl.mean(), p_week_hits=(wsl >= SL_TARGET).mean(),
                       p_day_hits=(v["day_sl"] >= SL_TARGET).mean(),
                       p_all_days=(v["day_sl"] >= SL_TARGET).all(-1).mean(),
                       abandon=(v["aband"] / v["calls"]).mean(), intervals_missed=v["miss_int"].mean())
    allsl = tot_good / tot_calls
    every = np.all([(v["day_sl"] >= SL_TARGET).all(-1) for v in sim.values()], axis=0)
    rows["All queues"] = dict(weekly_sl=allsl.mean(), p_week_hits=(allsl >= SL_TARGET).mean(),
                              p_day_hits=np.mean([r["p_day_hits"] for r in rows.values()]),
                              p_all_days=every.mean(),
                              abandon=np.mean([(v["aband"] / v["calls"]).mean() for v in sim.values()]),
                              intervals_missed=np.mean([r["intervals_missed"] for r in rows.values()]))
    return rows


def des_check(calls, agents, aht, patience, n_arrivals=150_000, seed=1, t=SL_SECONDS):
    """Discrete-event simulation of an FCFS queue with abandonment (validates Erlang A)."""
    rng = np.random.default_rng(seed)
    lam = calls / INTERVAL_S
    arr = np.cumsum(rng.exponential(1 / lam, n_arrivals))
    svc = rng.exponential(aht, n_arrivals)
    pat = rng.exponential(patience, n_arrivals)
    free = [0.0] * agents
    heapq.heapify(free)
    good = aband = 0
    warm = n_arrivals // 10
    for i in range(n_arrivals):
        start = max(arr[i], free[0])
        wait = start - arr[i]
        if wait > pat[i]:
            aband += i >= warm
            continue
        heapq.heapreplace(free, start + svc[i])
        good += (i >= warm) and wait <= t
    m = n_arrivals - warm
    return good / m, aband / m
