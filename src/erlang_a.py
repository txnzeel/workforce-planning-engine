"""Erlang A (M/M/s+M) staffing maths: queueing with caller abandonment.

Erlang C assumes callers wait forever, so it overstates queues and overstaffs.
Erlang A gives each caller an exponential patience. Service level is computed
exactly from the birth-death chain:
  * stationary distribution of calls in system for arrival rate lambda and s agents;
  * for an arrival that finds k callers queued ahead, the probability it is
    answered within t seconds, from the matrix exponential of the
    'position-in-queue' chain (ahead callers leave by service or abandonment).
Tables are precomputed for every (calls per interval, agents) pair.
"""
import numpy as np
from scipy.linalg import expm

from config import INTERVAL_S, SL_SECONDS, SL_TARGET


def _answered_by_t(s, mu, theta, K, t):
    """P(answered within t | k callers ahead), k = 0..K."""
    M = K + 3
    SERVED, GONE = K + 1, K + 2
    Q = np.zeros((M, M))
    for k in range(K + 1):
        move = s * mu + k * theta            # someone ahead served/abandons
        Q[k, k - 1 if k else SERVED] += move
        Q[k, GONE] += theta                  # this caller abandons
        Q[k, k] = -(move + theta)
    return expm(Q * t)[:K + 1, SERVED]


class ErlangA:
    def __init__(self, aht, patience, max_calls=400, max_agents=90, K=250, t=SL_SECONDS):
        self.aht, self.patience = aht, patience
        mu, th = 1 / aht, 1 / patience
        calls = np.arange(max_calls + 1)
        lam = calls[1:] / INTERVAL_S
        shape = (max_calls + 1, max_agents + 1)
        sl, ab, occ = np.ones(shape), np.zeros(shape), np.zeros(shape)
        for s in range(max_agents + 1):
            served = _answered_by_t(s, mu, th, K, t)
            n = np.arange(s + K + 1)
            death = np.minimum(n, s) * mu + np.maximum(n - s, 0) * th
            logd = np.concatenate([[0.0], np.cumsum(np.log(death[1:]))])
            logp = n[None, :] * np.log(lam)[:, None] - logd[None, :]
            logp -= logp.max(1, keepdims=True)
            p = np.exp(logp)
            p /= p.sum(1, keepdims=True)
            w = np.ones(n.size)
            w[s:] = served
            sl[1:, s] = p @ w
            ab[1:, s] = th * (p @ np.maximum(n - s, 0)) / lam
            if s:
                occ[1:, s] = (p @ np.minimum(n, s)) / s
        self.sl, self.ab, self.occ = sl, ab, occ
        self.max_calls, self.max_agents = max_calls, max_agents

    def _lookup(self, table, calls, agents):
        """Bilinear lookup; works on arrays of fractional calls and agents."""
        c = np.clip(np.asarray(calls, float), 0, self.max_calls)
        a = np.clip(np.asarray(agents, float), 0, self.max_agents)
        c0 = np.minimum(np.floor(c).astype(int), self.max_calls - 1)
        a0 = np.minimum(np.floor(a).astype(int), self.max_agents - 1)
        fc, fa = c - c0, a - a0
        return ((1 - fc) * (1 - fa) * table[c0, a0] + fc * (1 - fa) * table[c0 + 1, a0]
                + (1 - fc) * fa * table[c0, a0 + 1] + fc * fa * table[c0 + 1, a0 + 1])

    def service_level(self, calls, agents):
        return self._lookup(self.sl, calls, agents)

    def abandon_rate(self, calls, agents):
        return self._lookup(self.ab, calls, agents)

    def required(self, calls, target=SL_TARGET):
        """Minimum agents on the phones so that SL >= target (calls rounded up)."""
        c = np.clip(np.ceil(np.asarray(calls, float)).astype(int), 0, self.max_calls)
        ok = self.sl[c] >= target
        return np.where(c > 0, ok.argmax(-1), 0)


def erlang_c_required(calls, aht, target=SL_TARGET, t=SL_SECONDS):
    """Classic Erlang C requirement (no abandonment), for comparison."""
    out = np.zeros(np.shape(calls), int)
    for idx, c in np.ndenumerate(np.asarray(calls, float)):
        if c <= 0:
            continue
        A = c * aht / INTERVAL_S
        s = int(np.floor(A)) + 1
        while True:
            b = 1.0
            for k in range(1, s + 1):
                b = A * b / (k + A * b)
            pw = s * b / (s - A * (1 - b))
            if 1 - pw * np.exp(-(s - A) * t / aht) >= target:
                break
            s += 1
        out[idx] = s
    return out
