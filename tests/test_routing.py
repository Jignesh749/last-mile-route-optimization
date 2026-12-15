import numpy as np

from routing.core import (SHIFT_END, baseline_routes, evaluate, haversine_km, make_stops, matrices, solve_vrptw)

COSTS = dict(cost_per_km=0.65, cost_per_van=120, cost_per_hour=32)


def test_haversine_toronto_to_mississauga():
    assert 20 < haversine_km((43.6532, -79.3832), (43.5890, -79.6441)) < 25


def test_solver_respects_capacity_windows_and_visits_everyone():
    stops = make_stops(25, seed=1)
    km, mins = matrices(stops)
    routes = solve_vrptw(stops, km, mins, n_vans=4, capacity=60, seconds=2)
    visited = sorted(n for r in routes for n in r)
    assert visited == list(range(1, 26))
    for r in routes:
        assert stops.iloc[[n - 1 for n in r]].volume.sum() <= 60
    assert evaluate(routes, stops, km, mins, **COSTS)["late_deliveries"] == 0


def test_optimised_is_cheaper_than_baseline():
    stops = make_stops(30, seed=2)
    km, mins = matrices(stops)
    opt = evaluate(solve_vrptw(stops, km, mins, 4, 60, seconds=3), stops, km, mins, **COSTS)
    base = evaluate(baseline_routes(stops, km, 4, 60), stops, km, mins, **COSTS)
    assert opt["total_km"] < base["total_km"]


def test_evaluator_counts_late_arrival():
    stops = make_stops(1, seed=0).assign(tw_start=480, tw_end=480)
    km = np.array([[0, 50.0], [50.0, 0]])
    mins = np.array([[0, 100], [100, 0]])
    assert evaluate([[1]], stops, km, mins, **COSTS)["late_deliveries"] == 1
