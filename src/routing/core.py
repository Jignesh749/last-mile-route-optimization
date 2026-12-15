"""Problem generation, travel-time model, an OR-Tools CVRPTW solver and a
dispatcher-style baseline, plus a common route evaluator."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from ortools.constraint_solver import pywrapcp, routing_enums_pb2

DEPOT = (43.7615, -79.4111)   # North York-ish
SPEED_KMH = 28.0              # urban average incl. lights
ROAD_FACTOR = 1.35            # road distance / straight-line distance
SERVICE_MIN = 5
SHIFT_START, SHIFT_END = 8 * 60, 18 * 60     # minutes after midnight


def haversine_km(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def make_stops(n: int = 80, seed: int = 4) -> pd.DataFrame:
    """Deliveries across the GTA with parcel volume and customer time windows:
    most are 'any time', some are AM-only (businesses), some PM/evening (residential)."""
    rng = np.random.default_rng(seed)
    centres = [(43.65, -79.38), (43.77, -79.26), (43.59, -79.64), (43.86, -79.31), (43.71, -79.52)]
    rows = []
    for i in range(n):
        c = centres[rng.integers(len(centres))]
        lat, lon = c[0] + rng.normal(0, 0.035), c[1] + rng.normal(0, 0.05)
        kind = rng.choice(["anytime", "am", "pm"], p=[0.55, 0.25, 0.20])
        tw = {"anytime": (SHIFT_START, SHIFT_END), "am": (SHIFT_START, 12 * 60), "pm": (14 * 60, SHIFT_END)}[kind]
        rows.append({"stop": f"S{i:03d}", "lat": round(lat, 5), "lon": round(lon, 5), "volume": int(rng.integers(1, 9)),
                     "window": kind, "tw_start": tw[0], "tw_end": tw[1]})
    return pd.DataFrame(rows)


def matrices(stops: pd.DataFrame):
    pts = [DEPOT] + list(zip(stops.lat, stops.lon))
    n = len(pts)
    km = np.zeros((n, n))
    for i in range(n):
        for j in range(n):
            km[i, j] = haversine_km(pts[i], pts[j]) * ROAD_FACTOR
    minutes = np.ceil(km / SPEED_KMH * 60).astype(int)
    return km, minutes


def evaluate(routes: list[list[int]], stops: pd.DataFrame, km: np.ndarray, minutes: np.ndarray,
             cost_per_km: float, cost_per_van: float, cost_per_hour: float) -> dict:
    """Drive each route from the shift start, waiting if early; count late arrivals."""
    total_km = late = served = 0
    hours = 0.0
    for r in routes:
        if not r:
            continue
        t, prev = SHIFT_START, 0
        for node in r:
            total_km += km[prev, node]
            t += minutes[prev, node]
            s = stops.iloc[node - 1]
            t = max(t, s.tw_start)
            late += t > s.tw_end
            t += SERVICE_MIN
            served += 1
            prev = node
        total_km += km[prev, 0]
        t += minutes[prev, 0]
        hours += (t - SHIFT_START) / 60
    vans = sum(1 for r in routes if r)
    return {"vans_used": vans, "total_km": round(total_km, 1), "driver_hours": round(hours, 1), "late_deliveries": int(late),
            "stops_served": int(served), "daily_cost": round(total_km * cost_per_km + vans * cost_per_van + hours * cost_per_hour)}


def baseline_routes(stops: pd.DataFrame, km: np.ndarray, n_vans: int, capacity: int) -> list[list[int]]:
    """How many dispatchers do it: split the map into pie slices around the depot (one per van),
    then within each slice drive to the nearest unvisited stop. AM-window stops go first."""
    ang = np.degrees(np.arctan2(stops.lat - DEPOT[0], stops.lon - DEPOT[1]))
    order = np.argsort(ang.to_numpy())
    slices = np.array_split(order, n_vans)
    routes = []
    for sl in slices:
        todo = [int(i) + 1 for i in sl]
        todo.sort(key=lambda node: stops.iloc[node - 1].window != "am")
        route, load, cur = [], 0, 0
        am = [x for x in todo if stops.iloc[x - 1].window == "am"]
        rest = [x for x in todo if x not in am]
        for group in (am, rest):
            while group:
                nxt = min(group, key=lambda x: km[cur, x])
                group.remove(nxt)
                if load + stops.iloc[nxt - 1].volume > capacity:
                    continue          # does not fit: left for a second wave (counted as not served)
                route.append(nxt)
                load += stops.iloc[nxt - 1].volume
                cur = nxt
        routes.append(route)
    return routes


def solve_vrptw(stops: pd.DataFrame, km: np.ndarray, minutes: np.ndarray, n_vans: int, capacity: int,
                cost_per_van_in_km: float = 60.0, seconds: int = 20) -> list[list[int]]:
    n = len(stops) + 1
    mgr = pywrapcp.RoutingIndexManager(n, n_vans, 0)
    model = pywrapcp.RoutingModel(mgr)

    dist_cb = model.RegisterTransitCallback(lambda i, j: int(km[mgr.IndexToNode(i), mgr.IndexToNode(j)] * 1000))
    model.SetArcCostEvaluatorOfAllVehicles(dist_cb)
    model.SetFixedCostOfAllVehicles(int(cost_per_van_in_km * 1000))       # discourage using extra vans

    vol = [0] + stops.volume.tolist()
    dem_cb = model.RegisterUnaryTransitCallback(lambda i: vol[mgr.IndexToNode(i)])
    model.AddDimensionWithVehicleCapacity(dem_cb, 0, [capacity] * n_vans, True, "Capacity")

    def travel(i, j):
        a, b = mgr.IndexToNode(i), mgr.IndexToNode(j)
        return int(minutes[a, b]) + (SERVICE_MIN if a != 0 else 0)
    time_cb = model.RegisterTransitCallback(travel)
    model.AddDimension(time_cb, 120, SHIFT_END, False, "Time")
    tdim = model.GetDimensionOrDie("Time")
    for node in range(1, n):
        s = stops.iloc[node - 1]
        tdim.CumulVar(mgr.NodeToIndex(node)).SetRange(int(s.tw_start), int(s.tw_end))
    for v in range(n_vans):
        tdim.CumulVar(model.Start(v)).SetRange(SHIFT_START, SHIFT_START)
        tdim.CumulVar(model.End(v)).SetRange(SHIFT_START, SHIFT_END)

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    params.time_limit.seconds = seconds
    sol = model.SolveWithParameters(params)
    if sol is None:
        raise RuntimeError("no feasible plan: add vans or relax windows")
    routes = []
    for v in range(n_vans):
        idx, r = model.Start(v), []
        while not model.IsEnd(idx):
            node = mgr.IndexToNode(idx)
            if node:
                r.append(node)
            idx = sol.Value(model.NextVar(idx))
        routes.append(r)
    return routes
