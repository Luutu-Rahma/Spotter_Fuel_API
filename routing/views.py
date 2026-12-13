from django.http import JsonResponse
from .fuel_planner import plan_fuel_for_route
from .map_client import geocode_us_place, get_driving_route


def route_fuel_view(request):
    start = (request.GET.get("start") or "").strip()
    finish = (request.GET.get("finish") or "").strip()

    if not start or not finish:
        return JsonResponse(
            {"error": "Please provide both 'start' and 'finish' query parameters."},
            status=400,
        )

    try:
        start_coords = geocode_us_place(start)
        finish_coords = geocode_us_place(finish)
        route = get_driving_route(start_coords, finish_coords)
        fuel_plan = plan_fuel_for_route(route["distance_miles"], route["path_points"])
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except Exception as exc:
        return JsonResponse({"error": f"Routing failed: {exc}"}, status=502)

    # format route coords as [lat, lon] pairs for easy use on a map or frontend
    route_coords = [[lat, lon] for lat, lon in route["path_points"]]

    return JsonResponse(
        {
            "start": {
                "query": start,
                "lat": start_coords[0],
                "lon": start_coords[1],
            },
            "finish": {
                "query": finish,
                "lat": finish_coords[0],
                "lon": finish_coords[1],
            },
            "distance_miles": route["distance_miles"],
            "route_coordinates": route_coords,
            "fuel_plan": fuel_plan,
        }
    )