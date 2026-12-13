import json
import math
from pathlib import Path
import requests
from django.conf import settings
from .fuel_data import load_fuel_stations


MAX_RANGE_MILES = 500.0
MPG = 10.0
REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"
HEADERS = {"User-Agent": "spotter-fuel-route-check/1.0"}

# saving reverse lookups in a local json file so we don't keep hitting nominatim for the same area
_CACHE_FILE = Path(settings.BASE_DIR) / "reverse_geo_cache.json"
_reverse_cache = None


def _load_reverse_cache():
    global _reverse_cache
    if _reverse_cache is not None:
        return _reverse_cache

    if _CACHE_FILE.exists():
        try:
            _reverse_cache = json.loads(_CACHE_FILE.read_text(encoding="utf-8"))
            return _reverse_cache
        except Exception:
            pass

    _reverse_cache = {}
    return _reverse_cache


def _save_reverse_cache():
    if _reverse_cache is None:
        return
    try:
        _CACHE_FILE.write_text(json.dumps(_reverse_cache), encoding="utf-8")
    except Exception:
        pass


def haversine_miles(lat1, lon1, lat2, lon2):
    # straight-line distance in miles between two lat/lon points
    r = 3958.8
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)

    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _reverse_city_state(lat, lon):
    cache = _load_reverse_cache()

    # round slightly so points close together reuse the cached city/state
    key = f"{round(lat, 2)},{round(lon, 2)}"
    if key in cache:
        return cache[key]

    params = {
        "lat": lat,
        "lon": lon,
        "format": "json",
        "zoom": 10,
    }
    try:
        resp = requests.get(REVERSE_URL, params=params, headers=HEADERS, timeout=12)
        resp.raise_for_status()
        addr = resp.json().get("address") or {}

        city = (
            addr.get("city")
            or addr.get("town")
            or addr.get("village")
            or addr.get("county")
            or ""
        ).strip()

        # nominatim puts state codes like "US-TX" in ISO3166-2-lvl4
        state_code = (addr.get("ISO3166-2-lvl4") or "").split("-")[-1].strip().upper()
        if len(state_code) != 2:
            state_code = ""

        val = [city.lower(), state_code]
    except Exception:
        val = ["", ""]

    cache[key] = val
    _save_reverse_cache()
    return val


def build_cumulative_points(path_points):
    if not path_points:
        return []

    points_with_miles = [{"lat": path_points[0][0], "lon": path_points[0][1], "mile": 0.0}]
    total = 0.0

    for i in range(1, len(path_points)):
        prev_lat, prev_lon = path_points[i - 1]
        cur_lat, cur_lon = path_points[i]
        total += haversine_miles(prev_lat, prev_lon, cur_lat, cur_lon)
        points_with_miles.append({"lat": cur_lat, "lon": cur_lon, "mile": total})

    return points_with_miles


def find_stations_near_mile(target_mile, cum_points, by_city_state, all_stations):
    if not cum_points:
        return []

    closest = min(cum_points, key=lambda pt: abs(pt["mile"] - target_mile))
    city_l, state_u = _reverse_city_state(closest["lat"], closest["lon"])

    matches = []
    if city_l and state_u and (city_l, state_u) in by_city_state:
        for st in by_city_state[(city_l, state_u)]:
            item = dict(st)
            item["mile_along_route"] = round(closest["mile"], 1)
            matches.append(item)

    # if exact city isn't in our csv, fall back to cheapest stops in that state
    if not matches and state_u:
        state_matches = [dict(st) for st in all_stations if st["state"] == state_u]
        state_matches.sort(key=lambda x: x["price"])
        for st in state_matches[:5]:
            st["mile_along_route"] = round(closest["mile"], 1)
            matches.append(st)

    return matches


def plan_fuel_for_route(distance_miles, path_points):
    all_stations, by_city_state = load_fuel_stations()
    cum_points = build_cumulative_points(path_points)

    total_gallons_needed = distance_miles / MPG

    if distance_miles <= MAX_RANGE_MILES:
        # fits on one tank so we don't need fuel stops
        near_start = find_stations_near_mile(25.0, cum_points, by_city_state, all_stations)
        price_per_gal = near_start[0]["price"] if near_start else 3.50
        total_cost = round(total_gallons_needed * price_per_gal, 2)

        return {
            "max_range_miles": MAX_RANGE_MILES,
            "mpg": MPG,
            "total_gallons_needed": round(total_gallons_needed, 2),
            "fuel_stops": [],
            "total_fuel_cost": total_cost,
        }

    stops = []
    current_mile = 0.0
    range_remaining = MAX_RANGE_MILES
    total_cost = 0.0

    # keep looping until current position + remaining tank range reaches the destination
    while current_mile + range_remaining < distance_miles:
        max_reachable_mile = current_mile + range_remaining

        # look for stops in a window before we run out of range
        window_start = max(current_mile + 150.0, max_reachable_mile - 120.0)
        window_end = max(window_start + 10.0, max_reachable_mile - 15.0)
        probe_miles = [window_start, (window_start + window_end) / 2, window_end]

        candidates = []
        for probe_mile in probe_miles:
            if probe_mile <= current_mile or probe_mile > max_reachable_mile:
                continue
            for st in find_stations_near_mile(probe_mile, cum_points, by_city_state, all_stations):
                dist_to_st = max(0.0, st["mile_along_route"] - current_mile)
                if dist_to_st <= range_remaining:
                    st_copy = dict(st)
                    st_copy["distance_from_prev_mile"] = round(dist_to_st, 1)
                    candidates.append(st_copy)

        if not candidates:
            fallback = find_stations_near_mile(
                max_reachable_mile - 10.0, cum_points, by_city_state, all_stations
            )
            chosen = fallback[0] if fallback else {
                "opis_id": "",
                "name": "Estimated Highway Stop",
                "address": "",
                "city": "",
                "state": "",
                "price": 3.75,
                "mile_along_route": round(max_reachable_mile - 10.0, 1),
                "distance_from_prev_mile": round(
                    max(0.0, (max_reachable_mile - 10.0) - current_mile), 1
                ),
            }
        else:
            # pick the lowest price per gallon among reachable stops in that window
            chosen = min(candidates, key=lambda x: x["price"])

        stop_mile = float(chosen.get("mile_along_route", current_mile))
        driven_since_last = max(0.0, stop_mile - current_mile)
        range_remaining = max(0.0, range_remaining - driven_since_last)
        current_mile = stop_mile

        miles_needed_for_rest = distance_miles - current_mile
        if range_remaining >= miles_needed_for_rest:
            miles_to_buy = 0.0
        else:
            # fill back up toward the full 500-mile tank
            miles_to_buy = MAX_RANGE_MILES - range_remaining

        gallons_bought = round(miles_to_buy / MPG, 2)
        stop_cost = round(gallons_bought * chosen["price"], 2)

        total_cost += stop_cost
        range_remaining = min(MAX_RANGE_MILES, range_remaining + miles_to_buy)

        stops.append({
            "mile": round(current_mile, 1),
            "truckstop_name": chosen["name"],
            "address": chosen["address"],
            "city": chosen["city"],
            "state": chosen["state"],
            "price_per_gallon":  round( chosen["price"], 3),
            "gallons_purchased": gallons_bought,
            "stop_cost": stop_cost,
        })

    return {
        "max_range_miles": MAX_RANGE_MILES,
        "mpg": MPG,
        "total_gallons_needed": round(total_gallons_needed, 2),
        "fuel_stops": stops,
        "total_fuel_cost": round(total_cost, 2),
    }