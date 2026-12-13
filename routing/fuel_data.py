import csv
from pathlib import Path
from django.conf import settings


# Cache loaded stations in memory so we do not reread the CSV on every request
_cached_stations = None
_cached_by_city_state = None


def get_csv_file():
    return Path(settings.BASE_DIR) / "fuel-prices-for-be-assessment.csv"


def load_fuel_stations():
    global _cached_stations, _cached_by_city_state

    if _cached_stations is not None and _cached_by_city_state is not None:
        return _cached_stations, _cached_by_city_state

    csv_file = get_csv_file()
    unique_stops = {}

    with csv_file.open("r", encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)

        for row in reader:
            raw_price = row.get("Retail Price")
            try:
                price = float(raw_price)
            except (TypeError, ValueError):
                continue

            if price <= 0:
                continue

            opis_id = (row.get("OPIS Truckstop ID") or "").strip()
            name = (row.get("Truckstop Name") or "").strip()
            address = (row.get("Address") or "").strip()
            city = (row.get("City") or "").strip()
            state = (row.get("State") or "").strip().upper()

            if not city or not state:
                continue

            stop_key = (opis_id, address.lower(), city.lower(), state)

            stop = {
                "opis_id": opis_id,
                "name": name,
                "address": address,
                "city": city,
                "state": state,
                "price": price,
            }

            # Keep the cheaper price if the same stop appears more than once
            if stop_key not in unique_stops or price < unique_stops[stop_key]["price"]:
                unique_stops[stop_key] = stop

    stations = list(unique_stops.values())
    by_city_state = {}

    for stop in stations:
        key = (stop["city"].lower(), stop["state"])
        if key not in by_city_state:
            by_city_state[key] = []
        by_city_state[key].append(stop)

    for key in by_city_state:
        by_city_state[key].sort(key=lambda item: item["price"])

    _cached_stations = stations
    _cached_by_city_state = by_city_state

    return stations, by_city_state