import json
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from .location import get_current_coordinates


NOMINATIM_URL = "https://nominatim.openstreetmap.org"
NOMINATIM_INTERVAL_SECONDS = 1.0
_request_lock = threading.Lock()
_last_request_at = 0.0
_search_cache = {}


class MapDataError(RuntimeError):
    """A user-actionable error from the OpenStreetMap geocoder."""


def _nominatim(endpoint, parameters):
    global _last_request_at
    cache_key = (endpoint, tuple(sorted(parameters.items())))
    with _request_lock:
        if cache_key in _search_cache:
            return _search_cache[cache_key]
        delay = NOMINATIM_INTERVAL_SECONDS - (time.monotonic() - _last_request_at)
        if delay > 0:
            time.sleep(delay)
        query = urllib.parse.urlencode(parameters)
        request = urllib.request.Request(
            f"{NOMINATIM_URL}/{endpoint}?{query}",
            headers={"User-Agent": "LocalAssistant/1.0 (desktop application)"},
        )
        _last_request_at = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=12) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise MapDataError(
                f"OpenStreetMap returned HTTP {exc.code}. Please try again later."
            ) from exc
        except urllib.error.URLError as exc:
            raise MapDataError(
                "Couldn't reach OpenStreetMap. Check your internet connection and try again."
            ) from exc
        except (TimeoutError, OSError) as exc:
            raise MapDataError(
                "The OpenStreetMap request failed. Check your connection and try again."
            ) from exc
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise MapDataError(
                "OpenStreetMap returned invalid data. Please try again later."
            ) from exc
        _search_cache[cache_key] = result
        return result


def _coordinates(latitude, longitude):
    try:
        latitude = float(latitude)
        longitude = float(longitude)
    except (TypeError, ValueError) as exc:
        raise MapDataError("The place service returned invalid coordinates.") from exc
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise MapDataError("The place service returned out-of-range coordinates.")
    return latitude, longitude


def _find_place(query):
    query = query.strip()
    if not query:
        raise ValueError("Enter a place name or address.")
    results = _nominatim(
        "search",
        {"q": query, "format": "jsonv2", "limit": 1},
    )
    if not results:
        raise ValueError(f"No place found for {query!r}.")
    if not isinstance(results, list):
        raise MapDataError("OpenStreetMap returned an unexpected search result.")
    result = results[0]
    latitude, longitude = _coordinates(result.get("lat"), result.get("lon"))
    return {
        "display_name": result.get("display_name") or query,
        "latitude": latitude,
        "longitude": longitude,
    }


def reverse_geocode(latitude, longitude):
    latitude, longitude = _coordinates(latitude, longitude)
    result = _nominatim(
        "reverse",
        {
            "lat": latitude,
            "lon": longitude,
            "format": "jsonv2",
            "zoom": 16,
        },
    )
    if not isinstance(result, dict):
        raise MapDataError("OpenStreetMap returned an unexpected location result.")
    if not result.get("display_name"):
        raise MapDataError("No nearby place name was returned.")
    return {
        "display_name": result["display_name"],
        "latitude": latitude,
        "longitude": longitude,
    }


def _distance_km(origin, destination):
    radius_km = 6371.0088
    lat1, lon1 = map(math.radians, origin)
    lat2, lon2 = map(math.radians, destination)
    delta_lat = lat2 - lat1
    delta_lon = lon2 - lon1
    haversine = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    )
    return radius_km * 2 * math.asin(math.sqrt(min(1.0, haversine)))


def _distance_report(origin_name, origin, destination_name, destination):
    distance = _distance_km(
        (origin["latitude"], origin["longitude"]),
        (destination["latitude"], destination["longitude"]),
    )
    return (
        "Straight-line distance\n"
        f"From: {origin_name}\n"
        f"To: {destination_name}\n"
        f"Distance: {distance:.2f} km ({distance * 0.621371:.2f} mi)\n"
        "Source: OpenStreetMap place search"
    )


def search_place(query: str) -> str:
    """Find a place name or address using OpenStreetMap."""
    place = _find_place(query)
    return (
        f"Place: {place['display_name']}\n"
        f"Coordinates: {place['latitude']:.5f}, {place['longitude']:.5f}\n"
        "Source: OpenStreetMap"
    )


def _validate_map_zoom(zoom):
    if not isinstance(zoom, int) or isinstance(zoom, bool) or not 3 <= zoom <= 18:
        raise ValueError("Map zoom must be an integer from 3 to 18.")
    return zoom


def _map_payload(place, latitude, longitude, zoom):
    return json.dumps(
        {
            "place": place,
            "latitude": latitude,
            "longitude": longitude,
            "zoom": zoom,
        },
        ensure_ascii=False,
    )


def show_map(place: str, zoom: int = 14) -> str:
    """Show a named place inline; use a lower zoom to fit a country or region."""
    place = place.strip()
    if not place:
        raise ValueError("Enter a place name or address to show on the map.")
    zoom = _validate_map_zoom(zoom)
    result = _find_place(place)
    return _map_payload(
        result["display_name"],
        result["latitude"],
        result["longitude"],
        zoom,
    )


def show_map_at_current_location(zoom: int = 14) -> str:
    """Show the consented current location inline, with optional map zoom."""
    zoom = _validate_map_zoom(zoom)
    coordinates = get_current_coordinates()
    return _map_payload(
        "Your current location",
        coordinates["latitude"],
        coordinates["longitude"],
        zoom,
    )


def measure_distance_between_places(origin: str, destination: str) -> str:
    """Measure straight-line distance between two named places."""
    start = _find_place(origin)
    end = _find_place(destination)
    return _distance_report(
        start["display_name"],
        start,
        end["display_name"],
        end,
    )


def measure_distance_from_current_location(destination: str) -> str:
    """Measure straight-line distance from the consented current location."""
    current = get_current_coordinates()
    end = _find_place(destination)
    origin = {
        "latitude": current["latitude"],
        "longitude": current["longitude"],
    }
    return _distance_report("your current location", origin, end["display_name"], end)
