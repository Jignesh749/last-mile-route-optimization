# Last-Mile Delivery Route Optimisation

Plans a day of parcel deliveries across the GTA for a fleet of vans, respecting **van capacity** and **customer delivery windows** (businesses AM only, residential PM). It uses Google OR-Tools, compares the plan with how dispatchers often route by hand, and prices the difference.

## The problem

Last-mile delivery is the most expensive leg of shipping. Small and mid-size carriers, grocery delivery, building-supply yards and pharmacies often plan routes by splitting the map into zones and letting each driver go stop to stop. That burns kilometres, needs more vans than necessary, and leaves parcels behind when a van fills up. The underlying problem is the Capacitated Vehicle Routing Problem with Time Windows (CVRPTW).

## Approach

| Part | Detail |
|---|---|
| Problem | 80 stops/day across five GTA clusters (downtown, Scarborough, Mississauga, Markham, Etobicoke), parcel volume 1–8 units each, 55% any-time / 25% AM-only / 20% PM-only windows; depot in North York; 8 vans × 60 units; 8:00–18:00 shift |
| Travel model | Haversine distance × 1.35 road factor at 28 km/h urban speed, plus 5 minutes per stop |
| Baseline | Dispatcher-style: pie-slice zones around the depot (one per van), AM stops first, then nearest-next. Parcels that don't fit wait for tomorrow |
| Optimiser | OR-Tools routing: capacity dimension, time-window dimension, a fixed cost per van to discourage using an extra one, guided local search (20 s limit) |
| Pricing | $0.65/km, $120/van-day fixed, $32/driver-hour |

## Results (average of 3 different delivery days)

| | Baseline | **Optimised** |
|---|---|---|
| Vans used | 8 | **7** (6–8 by day) |
| Kilometres | 733 | **552 (−25%)** |
| Driver hours | 61.8 | **50.7** |
| Stops delivered (of 80) | 78.7 | **80** |
| Late deliveries | 0 | 0 |
| Daily cost | $3,414 | **$2,822** |

**≈ $590 a day, or about $148,000 a year over 250 delivery days**, for one 8-van depot. It also delivers every parcel instead of leaving one or two behind each day. The optimised day-1 plan (van → stop sequence → load) is saved to `reports/report.json`.

Notes from building it: the first solver setup failed instantly. Every van's clock was pinned to zero *and* to 8:00 AM, a contradiction the solver reports only as "fail". A unit test now checks that every stop is visited, every van stays within capacity, and nothing arrives late.

## Run it

```bash
pip install -e ".[dev]"
last-mile-route-optimization --stops 80 --vans 8 --capacity 60 --seconds 20
pytest -q
```

## Taking it further

Swap the haversine estimate for a real road-network matrix (OSRM, Google Distance Matrix) with time-of-day traffic. Add driver breaks, multiple depots, pickup-and-delivery pairs, and re-optimisation during the day when new orders arrive.

## Tech

Python · Google OR-Tools (constraint-programming routing solver) · NumPy · pandas · pytest · GitHub Actions
