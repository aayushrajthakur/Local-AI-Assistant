import json
import socket
import urllib.error
import urllib.parse
import urllib.request

from .location import get_current_coordinates


class WeatherProviderError(RuntimeError):
    """A user-actionable error from the current-weather provider."""


WEATHER_CODES = {
    0: "clear sky",
    1: "mainly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "depositing rime fog",
    51: "light drizzle",
    53: "moderate drizzle",
    55: "dense drizzle",
    61: "slight rain",
    63: "moderate rain",
    65: "heavy rain",
    71: "slight snow",
    73: "moderate snow",
    75: "heavy snow",
    80: "rain showers",
    81: "moderate rain showers",
    82: "violent rain showers",
    95: "thunderstorm",
    96: "thunderstorm with hail",
    99: "thunderstorm with heavy hail",
}


def _get_json(url):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "LocalAssistant/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            payload = response.read()
    except urllib.error.HTTPError as exc:
        raise WeatherProviderError(
            f"The weather service returned HTTP {exc.code}. Please try again later."
        ) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (socket.timeout, TimeoutError)):
            raise WeatherProviderError(
                "The weather request timed out. Check your internet connection and try again."
            ) from exc
        raise WeatherProviderError(
            "Couldn't reach the weather service. Check that your system is online and try again."
        ) from exc
    except (socket.timeout, TimeoutError) as exc:
        raise WeatherProviderError(
            "The weather request timed out. Check your internet connection and try again."
        ) from exc
    except OSError as exc:
        raise WeatherProviderError(
            "Couldn't reach the weather service. Check that your system is online and try again."
        ) from exc

    try:
        return json.loads(payload.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise WeatherProviderError(
            "The weather service returned invalid data. Please try again later."
        ) from exc


def _measurement(value, unit):
    if value is None:
        return "Unavailable"
    return f"{value} {unit}".strip()


def get_current_weather(location: str) -> str:
    """Get current conditions for a city using the Open-Meteo public API."""
    location = location.strip()
    if not location:
        raise ValueError("Enter a city or location.")

    query = urllib.parse.urlencode(
        {"name": location, "count": 1, "language": "en", "format": "json"}
    )
    places = _get_json(f"https://geocoding-api.open-meteo.com/v1/search?{query}")
    results = places.get("results") or []
    if not results:
        raise ValueError(f"No weather location found for {location!r}.")

    place = results[0]
    if "latitude" not in place or "longitude" not in place:
        raise WeatherProviderError(
            "The location service returned incomplete location data. Please try another city."
        )

    name = ", ".join(
        part for part in (place.get("name"), place.get("admin1"), place.get("country")) if part
    )
    return _get_weather_for_coordinates(
        place["latitude"],
        place["longitude"],
        name,
    )


def get_current_weather_at_current_location() -> str:
    """Get weather for the consented Windows location using Open-Meteo."""
    coordinates = get_current_coordinates()
    return _get_weather_for_coordinates(
        coordinates["latitude"],
        coordinates["longitude"],
        "your current location",
    )


def _get_weather_for_coordinates(latitude, longitude, name):
    query = urllib.parse.urlencode(
        {
            "latitude": latitude,
            "longitude": longitude,
            "current": (
                "temperature_2m,relative_humidity_2m,apparent_temperature,"
                "is_day,precipitation,rain,showers,snowfall,weather_code,"
                "cloud_cover,pressure_msl,surface_pressure,wind_speed_10m,"
                "wind_direction_10m,wind_gusts_10m"
            ),
            "timezone": "auto",
        }
    )
    data = _get_json(f"https://api.open-meteo.com/v1/forecast?{query}")
    current = data.get("current")
    if not current:
        raise WeatherProviderError(
            "The weather service did not return current conditions. Please try again later."
        )

    condition = WEATHER_CODES.get(current.get("weather_code"), "unknown conditions")
    units = data.get("current_units", {})
    timezone = data.get("timezone_abbreviation") or data.get("timezone")
    local_time = current.get("time", "Unavailable")
    if timezone and local_time != "Unavailable":
        local_time = f"{local_time} ({timezone})"
    daylight = {0: "Night", 1: "Day"}.get(current.get("is_day"), "Unavailable")
    wind = _measurement(
        current.get("wind_speed_10m"),
        units.get("wind_speed_10m", "km/h"),
    )
    direction = current.get("wind_direction_10m")
    if direction is not None:
        wind += f", direction {direction}°"
    gusts = _measurement(
        current.get("wind_gusts_10m"),
        units.get("wind_gusts_10m", "km/h"),
    )
    temperature = _measurement(
        current.get("temperature_2m"),
        units.get("temperature_2m", "°C"),
    )
    feels_like = _measurement(
        current.get("apparent_temperature"),
        units.get("apparent_temperature", "°C"),
    )
    humidity = _measurement(
        current.get("relative_humidity_2m"),
        units.get("relative_humidity_2m", "%"),
    )
    cloud_cover = _measurement(
        current.get("cloud_cover"),
        units.get("cloud_cover", "%"),
    )
    sea_level_pressure = _measurement(
        current.get("pressure_msl"),
        units.get("pressure_msl", "hPa"),
    )
    surface_pressure = _measurement(
        current.get("surface_pressure"),
        units.get("surface_pressure", "hPa"),
    )
    precipitation = "; ".join(
        (
            "total " + _measurement(
                current.get("precipitation"),
                units.get("precipitation", "mm"),
            ),
            "rain " + _measurement(current.get("rain"), units.get("rain", "mm")),
            "showers " + _measurement(
                current.get("showers"),
                units.get("showers", "mm"),
            ),
            "snowfall " + _measurement(
                current.get("snowfall"),
                units.get("snowfall", "cm"),
            ),
        )
    )
    return "\n".join(
        (
            f"Current weather — {name}",
            f"Local time: {local_time}",
            f"Conditions: {condition} · {daylight}",
            f"Temperature: {temperature}",
            f"Feels like: {feels_like}",
            f"Humidity: {humidity}",
            f"Cloud cover: {cloud_cover}",
            f"Wind: {wind}; gusts {gusts}",
            f"Precipitation: {precipitation}",
            f"Pressure: {sea_level_pressure} sea level; {surface_pressure} surface",
            "Source: Open-Meteo",
        )
    )
