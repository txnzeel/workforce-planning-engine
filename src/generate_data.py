"""Synthetic ACD (call-system) export: 17 weeks x 3 queues x 7 days x 28 half-hours.

Volumes follow each queue's intraday peaks and weekday pattern with growth,
day-level and interval-level noise, a public holiday and a Sales campaign.
Weeks 1-16 also get the performance the centre actually delivered under its
legacy staffing method (two fixed shifts sized with Erlang C on a 4-week
average), so the history looks like a real ACD export: offered, answered,
abandoned, answered within 20s, AHT and agents on the phones.
"""
import numpy as np
import pandas as pd

from config import *
from erlang_a import ErlangA, erlang_c_required

rng = np.random.default_rng(42)


def intraday_shape(peaks):
    h = OPEN_HOUR + np.arange(SLOTS) * 0.5 + 0.25
    s = 0.25 + sum(a * np.exp(-0.5 * ((h - c) / w) ** 2) for c, a, w in peaks)
    return s / s.sum()


def volumes():
    """Returns true expected calls [q, week, day, slot], actual calls and AHT."""
    lam = np.zeros((len(QUEUES), WEEKS, DAYS, SLOTS))
    aht = np.zeros_like(lam)
    for qi, (q, p) in enumerate(QUEUES.items()):
        shape = intraday_shape(p["peaks"])
        day = np.array(p["day"]) / np.mean(p["day"])
        for w in range(WEEKS):
            base = p["weekly"] / 7 * (1 + p["trend"]) ** w
            lam[qi, w] = base * day[:, None] * shape[None, :]
            k = np.arange(SLOTS)
            aht[qi, w] = p["aht"] * (1 + 0.06 * np.sin(2 * np.pi * (k - 6) / SLOTS))[None, :]
        if q == CAMPAIGN["queue"]:
            for w in CAMPAIGN["weeks"]:
                lam[qi, w - 1] *= CAMPAIGN["lift"]
    hw, hd = HOLIDAY
    lam[:, hw - 1, hd] *= 0.45
    day_noise = np.exp(rng.normal(-0.05 ** 2 / 2, 0.05, lam.shape[:3]))[..., None]
    int_noise = np.exp(rng.normal(-0.04 ** 2 / 2, 0.04, lam.shape))
    calls = rng.poisson(lam * day_noise * int_noise)
    aht_obs = aht * np.exp(rng.normal(0, 0.05, lam.shape))
    return lam, calls, aht_obs


def legacy_staffing(calls):
    """How the centre staffed historically: Erlang C on a trailing 4-week mean,
    two fixed 9h shifts (08:00 and 13:00), each sized to the 75th-percentile
    requirement of its own hours - the usual spreadsheet method."""
    on_phone = np.zeros(calls.shape)
    scheduled = np.zeros(calls.shape)
    for qi, p in enumerate(QUEUES.values()):
        for w in range(WEEKS):
            hist = calls[qi, max(0, w - 4):w] if w else calls[qi, :1]
            fc = hist.mean(0)
            req = erlang_c_required(fc, p["aht"])
            heads = np.ceil(req / (1 - TOTAL_SHRINK))
            early = np.ceil(np.quantile(heads[:, :10], 0.75, axis=1))
            late = np.ceil(np.quantile(heads[:, 18:], 0.75, axis=1))
            sched = np.zeros((DAYS, SLOTS))
            sched[:, :18] += early[:, None]
            sched[:, 10:] += late[:, None]
            scheduled[qi, w] = sched
            absent = rng.beta(4, 36, DAYS)[:, None]
            on_phone[qi, w] = sched * (1 - absent) * (1 - PLANNED_SHRINK)
    return scheduled, on_phone


def main():
    lam, calls, aht = volumes()
    np.save(f"{DATA}/true_lambda.npy", lam)
    scheduled, on_phone = legacy_staffing(calls)
    rows = []
    for qi, (q, p) in enumerate(QUEUES.items()):
        ea = ErlangA(p["aht"], p["patience"])
        for w in range(WEEKS):
            for d in range(DAYS):
                date = START_DATE + np.timedelta64(w * 7 + d, 'D')
                c = calls[qi, w, d]
                hist = w < PLAN_WEEK - 1
                if hist:
                    sl = ea.service_level(c, on_phone[qi, w, d])
                    abn = ea.abandon_rate(c, on_phone[qi, w, d])
                    abandoned = rng.binomial(c, np.clip(abn, 0, 1))
                    in_sl = np.minimum(rng.binomial(c, np.clip(sl, 0, 1)), c - abandoned)
                for k in range(SLOTS):
                    r = dict(date=str(date), week=w + 1, dow=DAY_NAMES[d], interval=slot_label(k),
                             queue=q, offered=int(c[k]), aht_s=round(float(aht[qi, w, d, k]), 1),
                             is_holiday=int((w + 1, d) == HOLIDAY),
                             is_campaign=int(q == CAMPAIGN["queue"] and (w + 1) in CAMPAIGN["weeks"]))
                    if hist:
                        r.update(answered=int(c[k] - abandoned[k]), abandoned=int(abandoned[k]),
                                 answered_within_20s=int(in_sl[k]),
                                 agents_scheduled=int(scheduled[qi, w, d, k]),
                                 agents_on_phone=round(float(on_phone[qi, w, d, k]), 1))
                    rows.append(r)
    df = pd.DataFrame(rows)
    df[df.week < PLAN_WEEK].to_csv(f"{DATA}/acd_history.csv", index=False)
    df[df.week == PLAN_WEEK][["date", "week", "dow", "interval", "queue", "offered", "aht_s",
                              "is_holiday", "is_campaign"]].to_csv(f"{DATA}/week17_actual_volume.csv", index=False)
    h = df[df.week < PLAN_WEEK]
    print(f"history rows {len(h):,}; calls {h.offered.sum():,}; legacy SL "
          f"{h.answered_within_20s.sum() / h.offered.sum():.1%}; abandon {h.abandoned.sum() / h.offered.sum():.1%}")
    print(h.groupby("queue")[["offered", "answered_within_20s", "abandoned"]].sum()
          .assign(sl=lambda x: x.answered_within_20s / x.offered, ab=lambda x: x.abandoned / x.offered).round(3))


if __name__ == "__main__":
    main()
