import requests


NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OSRM_ROUTE_URL = "http://router.project-osrm.org/route/v1/driving"
METERS_PER_MILE = 1609.344

# nominatim asks for a real user-agent so requests do not get rejected
HEADERS = {
    "User-Agent": "spotter-fuel-route-check/1.0"
}

# simple in-memory cache so repeat calls for the same cities are instant
_geocode_cache = {}
_route_cache = {}


def geocode_us_place(place_text):
    cleaned = (place_text or "").strip()
    if not cleaned:
        raise ValueError("Location text cannot be empty.")

    cache_key = cleaned.lower()
    if cache_key in _geocode_cache:
        return _geocode_cache[cache_key]

    # bias towards the US so city names do not accidentally match another country
    query = cleaned if "usa" in cleaned.lower() or "united states" in cleaned.lower() else f"{cleaned}, USA"
    params = {
        "q": query,
        "format": "json",
        "limit": 1,
        "countrycodes": "us",
    }

    resp = requests.get(NOMINATIM_URL, params=params, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    results = resp.json()

    if not results:
        raise ValueError(f"Could not find US location: {cleaned}")

    lat = float(results[0]["lat"])
    lon = float(results[0]["lon"])
    coords = (lat, lon)

    _geocode_cache[cache_key] = coords
    return coords


def get_driving_route(start_coords, end_coords):
    start_lat, start_lon = start_coords
    end_lat, end_lon = end_coords

    route_key = (
        round(start_lat, 5),
        round(start_lon, 5),
        round(end_lat, 5),
        round(end_lon, 5),
    )
    if route_key in _route_cache:
        return _route_cache[route_key]

    # osrm expects lon,lat separated by a semicolon
    coord_str = f"{start_lon},{start_lat};{end_lon},{end_lat}"
    url = f"{OSRM_ROUTE_URL}/{coord_str}"
    params = {
        "overview": "full",
        "geometries": "geojson",
    }

    resp = requests.get(url, params=params, timeout=20)
    resp.raise_for_status()
    data = resp.json()

    routes = data.get("routes") or []
    if data.get("code") != "Ok" or not routes:
        raise RuntimeError("No driving route returned by OSRM.")

    best_route = routes[0]
    distance_miles = float(best_route["distance"]) / METERS_PER_MILE
    raw_coords = best_route["geometry"]["coordinates"]

    # geojson gives [lon, lat], so flip to (lat, lon) to match geocode_us_place
    path_points = [(float(pt[1]), float(pt[0])) for pt in raw_coords]

    result = {
        "distance_miles": round(distance_miles, 2),
        "path_points": path_points,
    }
    _route_cache[route_key] = result
    return result