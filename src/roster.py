"""Weekly tour scheduling as an integer programme (SciPy / HiGHS).

Each agent works one 'tour': a shift start (same every working day), a shift
length (9h full-time or 4.5h part-time) and 2 consecutive days off. Decide how
many agents to put on each tour so that every half-hour of the week has at
least the required heads, minimising paid hours.
"""
import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from config import *


def tours(policy):
    """List of (kind, start_slot, first_day_off) allowed under a policy."""
    if policy == "two_shift":
        ft_starts, pt_starts = [0, SLOTS - FT_SLOTS], []
    elif policy == "ft_staggered":
        ft_starts, pt_starts = range(SLOTS - FT_SLOTS + 1), []
    elif policy == "ft_pt":
        ft_starts, pt_starts = range(SLOTS - FT_SLOTS + 1), range(SLOTS - PT_SLOTS + 1)
    else:
        raise ValueError(policy)
    out = [("FT", s, o) for s in ft_starts for o in range(DAYS)]
    out += [("PT", s, o) for s in pt_starts for o in range(DAYS)]
    return out


def coverage(tlist):
    A = np.zeros((len(tlist), DAYS, SLOTS))
    for i, (kind, s, off) in enumerate(tlist):
        L = FT_SLOTS if kind == "FT" else PT_SLOTS
        for d in range(DAYS):
            if d not in (off, (off + 1) % DAYS):
                A[i, d, s:s + L] = 1
    return A.reshape(len(tlist), -1)


def solve(heads_req, policy, time_limit=30):
    """heads_req: [7, 28] required scheduled heads. Returns (counts, tours, cover[7,28], paid_hours)."""
    tl = tours(policy)
    A = coverage(tl)
    hours = np.array([(FT_SLOTS if k == "FT" else PT_SLOTS) * 5 / 2 for k, _, _ in tl])
    is_pt = np.array([k == "PT" for k, _, _ in tl], float)
    cons = [LinearConstraint(A.T, lb=heads_req.ravel(), ub=np.inf)]
    if is_pt.any():
        cons.append(LinearConstraint((is_pt - MAX_PT_SHARE) * hours, -np.inf, 0))
    res = milp(c=hours, constraints=cons, integrality=np.ones(len(tl)),
               bounds=Bounds(0, np.inf), options=dict(time_limit=time_limit, mip_rel_gap=0.005))
    if res.x is None:
        raise RuntimeError(res.message)
    x = np.round(res.x).astype(int)
    cover = (A.T @ x).reshape(DAYS, SLOTS)
    return x, tl, cover, float(hours @ x)


def roster_table(x, tl, queue):
    rows = []
    for n, (kind, s, off) in zip(x, tl):
        if n:
            L = FT_SLOTS if kind == "FT" else PT_SLOTS
            rows.append(dict(queue=queue, agents=int(n), contract="Full-time 9h" if kind == "FT" else "Part-time 4.5h",
                             start=slot_label(s), end=slot_label(s + L) if s + L < SLOTS else "22:00",
                             days_off=f"{DAY_NAMES[off]}+{DAY_NAMES[(off + 1) % DAYS]}"))
    return rows
