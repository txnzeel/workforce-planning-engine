"""Forecasting: three models, rolling-origin backtest, per-queue model choice,
and an error model (day-level + interval-level) used for risk simulation."""
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from config import *


def load_cube():
    """calls[q, week, day, slot] for weeks 1-17 plus holiday / campaign flags."""
    h = pd.read_csv(f"{DATA}/acd_history.csv")
    a = pd.read_csv(f"{DATA}/week17_actual_volume.csv")
    df = pd.concat([h, a])[["week", "dow", "interval", "queue", "offered", "is_holiday", "is_campaign"]]
    df["q"] = df.queue.map({q: i for i, q in enumerate(QUEUE_NAMES)})
    df["d"] = df.dow.map({d: i for i, d in enumerate(DAY_NAMES)})
    df["k"] = df.interval.map({slot_label(k): k for k in range(SLOTS)})
    cube = np.zeros((len(QUEUES), WEEKS, DAYS, SLOTS))
    hol = np.zeros_like(cube)
    camp = np.zeros_like(cube)
    idx = (df.q.values, df.week.values - 1, df.d.values, df.k.values)
    cube[idx], hol[idx], camp[idx] = df.offered, df.is_holiday, df.is_campaign
    return cube, hol, camp


def seasonal_naive(cube, hol, camp, w):
    """Same half-hour last week."""
    return cube[:, w - 2].copy()


def profile_median(cube, hol, camp, w, n=4):
    """Median of the last n weeks, skipping holiday/campaign-distorted days."""
    hist = cube[:, w - 1 - n:w - 1].copy()
    bad = (hol[:, w - 1 - n:w - 1] + camp[:, w - 1 - n:w - 1]) > 0
    hist[bad] = np.nan
    return np.nan_to_num(np.nanmedian(hist, axis=1))


def _features(cube, hol, camp, weeks):
    rows = []
    for w in weeks:
        for q in range(cube.shape[0]):
            lag1, lag2 = cube[q, w - 2], cube[q, w - 3]
            prof = profile_median(cube, hol, camp, w)[q]
            for d in range(DAYS):
                for k in range(SLOTS):
                    rows.append((q, d, k, w, hol[q, w - 1, d, k], camp[q, w - 1, d, k],
                                 lag1[d, k], lag2[d, k], prof[d, k],
                                 hol[q, w - 2, d, k] + camp[q, w - 2, d, k], cube[q, w - 1, d, k]))
    cols = ["q", "d", "k", "w", "hol", "camp", "lag1", "lag2", "prof", "lag1_distorted", "y"]
    return pd.DataFrame(rows, columns=cols)


def gradient_boosting(cube, hol, camp, w):
    """Poisson gradient boosting on calendar + lag features, trained on weeks 6..w-1."""
    train = _features(cube, hol, camp, range(6, w))
    test = _features(cube, hol, camp, [w])
    X = [c for c in train.columns if c != "y"]
    m = HistGradientBoostingRegressor(loss="poisson", max_iter=300, learning_rate=0.05,
                                      max_leaf_nodes=31, categorical_features=[0, 1], random_state=0)
    m.fit(train[X], train.y)
    return m.predict(test[X]).reshape(cube.shape[0], DAYS, SLOTS)


MODELS = {"Last week": seasonal_naive, "4-week median profile": profile_median,
          "Gradient boosting": gradient_boosting}


def wape(a, f):
    return np.abs(a - f).sum() / a.sum()


def backtest(cube, hol, camp):
    rows, preds = [], {}
    for name, fn in MODELS.items():
        for w in BACKTEST_WEEKS:
            f = fn(cube, hol, camp, w)
            preds[(name, w)] = f
            a = cube[:, w - 1]
            for qi, q in enumerate(QUEUE_NAMES):
                daily_a, daily_f = a[qi].sum(-1), f[qi].sum(-1)
                rows.append(dict(model=name, week=w, queue=q, interval_wape=wape(a[qi], f[qi]),
                                 daily_mape=np.mean(np.abs(daily_a - daily_f) / daily_a)))
    res = pd.DataFrame(rows)
    summary = res.groupby(["queue", "model"])[["interval_wape", "daily_mape"]].mean().reset_index()
    best = summary.loc[summary.groupby("queue").interval_wape.idxmin()].set_index("queue").model.to_dict()
    return res, summary, best, preds


def error_model(cube, preds, best):
    """Split log forecast error into a day-level and an interval-level part per queue."""
    out = {}
    for qi, q in enumerate(QUEUE_NAMES):
        day_e, int_e = [], []
        for w in BACKTEST_WEEKS:
            a, f = cube[qi, w - 1], np.maximum(preds[(best[q], w)][qi], 0.5)
            de = np.log(a.sum(-1) / f.sum(-1))
            day_e.extend(de)
            ie = np.log((a + 1) / (f + 1)) - de[:, None]
            int_e.extend((ie - ie.mean(-1, keepdims=True)).ravel())
        sd_day = float(np.std(day_e))
        # interval error includes Poisson noise; keep the over-dispersion only
        pois = np.mean(1 / np.maximum(cube[qi, BACKTEST_WEEKS[0] - 1:BACKTEST_WEEKS[-1]], 1))
        sd_int = float(np.sqrt(max(np.var(int_e) - pois, 0.0004)))
        out[q] = dict(sd_day=sd_day, sd_int=sd_int, bias=float(np.mean(day_e)))
    return out


def plan_forecast(cube, hol, camp, best):
    f = np.zeros((len(QUEUES), DAYS, SLOTS))
    for qi, q in enumerate(QUEUE_NAMES):
        f[qi] = MODELS[best[q]](cube, hol, camp, PLAN_WEEK)[qi]
    return np.maximum(f, 0)


if __name__ == "__main__":
    cube, hol, camp = load_cube()
    res, summary, best, preds = backtest(cube, hol, camp)
    print(summary.round(3).to_string(index=False))
    print(best)
    print(error_model(cube, preds, best))
    f = plan_forecast(cube, hol, camp, best)
    for qi, q in enumerate(QUEUE_NAMES):
        print(q, "week-17 WAPE", round(wape(cube[qi, 16], f[qi]), 3),
              "weekly bias", round(f[qi].sum() / cube[qi, 16].sum() - 1, 3))
