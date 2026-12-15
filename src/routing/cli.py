"""Plan one delivery day: baseline vs optimised routes, priced per day and per year."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .core import baseline_routes, evaluate, make_stops, matrices, solve_vrptw


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stops", type=int, default=80)
    ap.add_argument("--vans", type=int, default=8)
    ap.add_argument("--capacity", type=int, default=60, help="parcel volume units per van")
    ap.add_argument("--cost-per-km", type=float, default=0.65)
    ap.add_argument("--cost-per-van", type=float, default=120.0, help="daily fixed cost (lease, insurance)")
    ap.add_argument("--cost-per-hour", type=float, default=32.0, help="driver wage incl. burden")
    ap.add_argument("--seconds", type=int, default=20, help="solver time limit")
    ap.add_argument("--seeds", type=int, default=3, help="number of different delivery days to test")
    ap.add_argument("--out", default="reports")
    a = ap.parse_args(argv)
    costs = dict(cost_per_km=a.cost_per_km, cost_per_van=a.cost_per_van, cost_per_hour=a.cost_per_hour)

    days, plan = [], None
    for seed in range(a.seeds):
        stops = make_stops(a.stops, seed=seed + 4)
        km, mins = matrices(stops)
        base = evaluate(baseline_routes(stops, km, a.vans, a.capacity), stops, km, mins, **costs)
        routes = solve_vrptw(stops, km, mins, a.vans, a.capacity, seconds=a.seconds)
        opt = evaluate(routes, stops, km, mins, **costs)
        days.append({"day": seed + 1, "baseline": base, "optimised": opt})
        if plan is None:
            plan = [{"van": v + 1, "stops": [stops.iloc[n - 1].stop for n in r], "volume": int(stops.iloc[[n - 1 for n in r]].volume.sum())}
                    for v, r in enumerate(routes) if r]

    avg = lambda key, k: round(sum(d[key][k] for d in days) / len(days), 1)
    fields = ["vans_used", "total_km", "driver_hours", "late_deliveries", "stops_served", "daily_cost"]
    summary = {key: {k: avg(key, k) for k in fields} for key in ("baseline", "optimised")}
    saving = summary["baseline"]["daily_cost"] - summary["optimised"]["daily_cost"]
    summary["daily_saving"] = round(saving)
    summary["annual_saving_250_days"] = round(saving * 250, -2)
    report = {"stops_per_day": a.stops, "fleet": {"vans": a.vans, "capacity": a.capacity}, "average_over_days": summary,
              "per_day": days, "day1_plan": plan}
    out = Path(a.out)
    out.mkdir(exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=2, default=float))
    print(json.dumps({k: v for k, v in report.items() if k != "day1_plan"}, indent=2, default=float))


if __name__ == "__main__":
    main()
