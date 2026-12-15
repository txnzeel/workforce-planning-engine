"""Sanity tests for the staffing maths and the roster optimiser.  Run: pytest -q"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from erlang_a import ErlangA, erlang_c_required  # noqa: E402
from risk import des_check  # noqa: E402
from roster import solve  # noqa: E402


def test_erlang_a_reduces_to_erlang_c_when_callers_never_hang_up():
    patient = ErlangA(aht=300, patience=1e7, max_calls=200, max_agents=40)
    assert patient.required(120) == erlang_c_required(np.array([120]), 300)[0]


def test_erlang_a_needs_no_more_agents_than_erlang_c():
    ea = ErlangA(aht=300, patience=150, max_calls=200, max_agents=50)
    for calls in (20, 60, 120, 180):
        assert ea.required(calls) <= erlang_c_required(np.array([calls]), 300)[0]


def test_service_level_rises_with_agents():
    ea = ErlangA(aht=540, patience=240, max_calls=100, max_agents=40)
    sl = ea.service_level(np.full(30, 60), np.arange(30))
    assert np.all(np.diff(sl) >= -1e-9)


def test_erlang_a_matches_discrete_event_simulation():
    ea = ErlangA(aht=300, patience=150, max_calls=150, max_agents=30)
    s = int(ea.required(86))
    sim_sl, sim_ab = des_check(86, s, 300, 150, n_arrivals=100_000)
    assert abs(ea.service_level(86, s) - sim_sl) < 0.01
    assert abs(ea.abandon_rate(86, s) - sim_ab) < 0.01


def test_roster_covers_every_interval_and_part_time_beats_full_time():
    rng = np.random.default_rng(0)
    req = np.ceil(20 + 15 * np.sin(np.linspace(0, 6.28, 28))[None, :] + rng.integers(0, 5, (7, 28)))
    _, _, cover_ft, hours_ft = solve(req, "ft_staggered")
    _, _, cover_pt, hours_pt = solve(req, "ft_pt")
    assert (cover_ft >= req).all() and (cover_pt >= req).all()
    assert hours_pt <= hours_ft
