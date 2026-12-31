import json
import queue
import threading
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

from assistant_app.math_format import format_math_text
from assistant_app import map_view
from assistant_app.mcp_host import MCPToolHost
from assistant_app.mcp_tools import (
    image_search,
    location,
    maps,
    news,
    system_info,
    time as time_tool,
    weather,
)
from assistant_app.ollama import stream_chat


class MathFormattingTests(unittest.TestCase):
    def test_common_math_notation_uses_unicode(self):
        self.assertEqual(
            format_math_text(r"$\frac{1}{2} + x^2 + y_1 \leq \sqrt{9}$"),
            "1⁄2 + x² + y₁ ≤ √(9)",
        )

    def test_inline_code_and_unmatched_currency_are_preserved(self):
        self.assertEqual(
            format_math_text("`x^{2}` costs $5; $x^2$"),
            "`x^{2}` costs $5; x²",
        )


class MCPToolTests(unittest.TestCase):
    def setUp(self):
        image_search._search_providers.cache_clear()

    def test_current_time_reports_local_time_and_timezone(self):
        class LocalMoment:
            hour = 15

            def astimezone(self):
                return self

            def tzname(self):
                return "IST"

            def strftime(self, format_string):
                return {
                    "%z": "+0530",
                    "%I:%M %p": "03:26 PM",
                    "%Y-%m-%d": "2026-12-29",
                }[format_string]

        class FixedDateTime:
            @staticmethod
            def now():
                return LocalMoment()

        with patch.object(time_tool, "datetime", FixedDateTime):
            result = time_tool.get_current_time()

        self.assertEqual(
            result,
            "Current local time (IST, UTC+0530): 2026-12-29, "
            "3:26 PM (late afternoon; evening is approaching)",
        )

    def test_time_of_day_description_tracks_day_period_boundaries(self):
        self.assertEqual(time_tool.describe_day_period(11), "morning")
        self.assertEqual(time_tool.describe_day_period(12), "afternoon")
        self.assertEqual(
            time_tool.describe_day_period(15),
            "late afternoon; evening is approaching",
        )
        self.assertEqual(time_tool.describe_day_period(17), "evening")
        self.assertEqual(time_tool.describe_day_period(21), "night")

    def test_top_news_returns_compact_headlines_grouped_by_region(self):
        entries = {
            "Google News World": [(
                "Major world headline - Reuters",
                "https://example.com/world",
                "Reuters",
                "Wed, 30 Dec 2026 03:00:00 GMT",
            )],
            "Google News India": [(
                "India headline - The Hindu",
                "https://example.com/india",
                "The Hindu",
                "Wed, 30 Dec 2026 04:00:00 GMT",
            )],
            "The Kathmandu Post": [
                (
                    "Nepal headline",
                    "https://example.com/nepal",
                    "The Kathmandu Post",
                    None,
                ),
                (
                    "Second Kathmandu Post headline",
                    "https://example.com/nepal-second",
                    "The Kathmandu Post",
                    None,
                ),
            ],
            "OnlineKhabar English": [
                (
                    "OnlineKhabar headline",
                    "https://example.com/onlinekhabar",
                    None,
                    "Wed, 30 Dec 2026 06:00:00 GMT",
                ),
                (
                    "Second OnlineKhabar headline",
                    "https://example.com/onlinekhabar-second",
                    None,
                    "Tue, 29 Dec 2026 06:00:00 GMT",
                ),
                (
                    "Third OnlineKhabar headline",
                    "https://example.com/onlinekhabar-third",
                    None,
                    "Mon, 28 Dec 2026 06:00:00 GMT",
                ),
            ],
        }

        def fetch_feed(_url, source):
            items = []
            for title, link, publisher, published in entries[source]:
                source_element = f"<source>{publisher}</source>" if publisher else ""
                date_element = f"<pubDate>{published}</pubDate>" if published else ""
                items.append(
                    "<item>"
                    f"<title>{title}</title><link>{link}</link>"
                    f"{date_element}{source_element}</item>"
                )
            return f"<rss><channel>{''.join(items)}</channel></rss>".encode()

        with patch.object(news, "_fetch_feed", side_effect=fetch_feed):
            result = news.get_top_news(limit=9)

        self.assertIn("Latest headlines (up to 9):", result)
        self.assertIn("\nWorld:", result)
        self.assertIn("\nIndia:", result)
        self.assertIn("\nNepal:", result)
        self.assertIn("- Major world headline", result)
        self.assertIn("India headline", result)
        self.assertIn("Nepal headline", result)
        self.assertIn("Second Kathmandu Post headline", result)
        self.assertIn("OnlineKhabar headline", result)
        self.assertNotIn("Source:", result)
        self.assertNotIn("Published:", result)
        self.assertNotIn("Link:", result)
        self.assertNotIn("https://example.com", result)
        self.assertNotIn("- Reuters", result)

    def test_kathmandu_post_feed_ignores_trailing_analytics_script(self):
        payload = (
            b"<rss><channel><item><title>Latest Nepal headline</title>"
            b"<link>https://example.com/nepal</link></item></channel></rss>"
            b"<script>analytics()</script>"
        )
        parsed = news._parse_feed(payload, "The Kathmandu Post")
        self.assertEqual(parsed[0]["title"], "Latest Nepal headline")

    def test_top_news_validates_headline_limit_and_reports_feed_errors(self):
        for limit in (0, 21, True, "5"):
            with self.subTest(limit=limit):
                with self.assertRaisesRegex(ValueError, "integer from 1 to 20"):
                    news.get_top_news(limit=limit)

        with patch.object(news, "_fetch_feed", return_value=b"not xml"):
            with self.assertRaisesRegex(
                news.NewsProviderError,
                "Google News World returned invalid feed data",
            ):
                news.get_top_news()

    def test_weather_uses_geocoding_and_current_conditions(self):
        responses = [
            {"results": [{"name": "Paris", "country": "France", "latitude": 48.8, "longitude": 2.3}]},
            {
                "current": {
                    "time": "2026-12-28T14:00",
                    "temperature_2m": 16,
                    "relative_humidity_2m": 60,
                    "apparent_temperature": 15,
                    "is_day": 1,
                    "precipitation": 0,
                    "rain": 0,
                    "showers": 0,
                    "snowfall": 0,
                    "weather_code": 0,
                    "cloud_cover": 10,
                    "pressure_msl": 1012,
                    "surface_pressure": 1000,
                    "wind_speed_10m": 8,
                    "wind_direction_10m": 180,
                    "wind_gusts_10m": 12,
                },
                "timezone_abbreviation": "CET",
                "current_units": {
                    "temperature_2m": "°C",
                    "apparent_temperature": "°C",
                    "relative_humidity_2m": "%",
                    "cloud_cover": "%",
                    "pressure_msl": "hPa",
                    "surface_pressure": "hPa",
                    "wind_speed_10m": "km/h",
                    "wind_direction_10m": "°",
                    "wind_gusts_10m": "km/h",
                    "precipitation": "mm",
                    "rain": "mm",
                    "showers": "mm",
                    "snowfall": "cm",
                },
            },
        ]
        with patch.object(weather, "_get_json", side_effect=responses):
            result = weather.get_current_weather("Paris")
        lines = result.splitlines()
        self.assertEqual(lines[0], "Current weather — Paris, France")
        self.assertEqual(lines[1], "Local time: 2026-12-28T14:00 (CET)")
        self.assertIn("Conditions: clear sky · Day", lines)
        self.assertIn("Temperature: 16 °C", lines)
        self.assertIn("Wind: 8 km/h, direction 180°; gusts 12 km/h", lines)
        self.assertIn("Precipitation: total 0 mm; rain 0 mm; showers 0 mm; snowfall 0 cm", lines)
        self.assertEqual(lines[-1], "Source: Open-Meteo")

    def test_weather_reports_offline_errors_clearly(self):
        for network_error in (
            weather.urllib.error.URLError("network unavailable"),
            ConnectionError("network unavailable"),
        ):
            with self.subTest(network_error=type(network_error).__name__):
                with patch(
                    "assistant_app.mcp_tools.weather.urllib.request.urlopen",
                    side_effect=network_error,
                ):
                    with self.assertRaisesRegex(
                        weather.WeatherProviderError,
                        "system is online",
                    ):
                        weather.get_current_weather("Paris")

    def test_weather_reports_timeouts_clearly(self):
        with patch(
            "assistant_app.mcp_tools.weather.urllib.request.urlopen",
            side_effect=weather.socket.timeout,
        ):
            with self.assertRaisesRegex(
                weather.WeatherProviderError,
                "timed out",
            ):
                weather.get_current_weather("Paris")

    def test_current_location_weather_uses_consented_coordinates(self):
        payload = {
            "current": {"time": "2026-12-28T16:00", "weather_code": 0},
            "current_units": {},
            "timezone": "Asia/Kolkata",
        }
        with (
            patch.object(
                weather,
                "get_current_coordinates",
                return_value={"latitude": 19.076, "longitude": 72.8777},
            ),
            patch.object(weather, "_get_json", return_value=payload) as get_json,
        ):
            result = weather.get_current_weather_at_current_location()
        request_url = get_json.call_args.args[0]
        self.assertIn("latitude=19.076", request_url)
        self.assertIn("longitude=72.8777", request_url)
        self.assertIn("Current weather — your current location", result)
        self.assertIn("Source: Open-Meteo", result)

    def test_current_location_formats_coordinates_and_place(self):
        with (
            patch.object(
                location,
                "get_current_coordinates",
                return_value={
                    "latitude": 48.8566,
                    "longitude": 2.3522,
                    "accuracy_meters": 25,
                },
            ),
            patch.object(
                maps,
                "reverse_geocode",
                return_value={"display_name": "Paris, France"},
            ),
        ):
            result = location.get_current_location()
        self.assertIn("Current location: Paris, France", result)
        self.assertIn("Coordinates: 48.85660, 2.35220", result)
        self.assertIn("Location accuracy: approximately 25 m", result)

    def test_location_reader_parses_a_windows_coordinate_fix(self):
        powershell_result = SimpleNamespace(
            returncode=0,
            stdout=json.dumps(
                {
                    "latitude": 27.123,
                    "longitude": 85.456,
                    "accuracy_meters": 40,
                }
            ),
            stderr="",
        )
        with (
            patch.object(
                location,
                "find_powershell_executable",
                return_value="powershell.exe",
            ),
            patch.object(
                location.subprocess,
                "run",
                return_value=powershell_result,
            ),
        ):
            result = location.get_current_coordinates()
        self.assertEqual(result["latitude"], 27.123)
        self.assertEqual(result["longitude"], 85.456)
        self.assertEqual(result["accuracy_meters"], 40)

    def test_location_still_reports_coordinates_when_place_lookup_is_offline(self):
        with (
            patch.object(
                location,
                "get_current_coordinates",
                return_value={
                    "latitude": 40.7128,
                    "longitude": -74.006,
                    "accuracy_meters": 80,
                },
            ),
            patch.object(
                maps,
                "reverse_geocode",
                side_effect=maps.MapDataError("offline"),
            ),
        ):
            result = location.get_current_location()
        self.assertIn("Coordinates: 40.71280, -74.00600", result)
        self.assertIn("Place name unavailable (offline)", result)

    def test_distance_is_reported_as_straight_line(self):
        origin = {
            "display_name": "Origin",
            "latitude": 0,
            "longitude": 0,
        }
        destination = {
            "display_name": "Destination",
            "latitude": 0,
            "longitude": 1,
        }
        with patch.object(
            maps,
            "_find_place",
            side_effect=[origin, destination],
        ):
            result = maps.measure_distance_between_places("Origin", "Destination")
        self.assertIn("Straight-line distance", result)
        self.assertIn("Distance: 111.20 km", result)
        self.assertIn("mi)", result)

    def test_show_map_returns_place_coordinates_for_the_inline_view(self):
        place = {
            "display_name": "Paris, France",
            "latitude": 48.8566,
            "longitude": 2.3522,
        }
        with patch.object(maps, "_find_place", return_value=place):
            result = json.loads(maps.show_map("Paris"))
        self.assertEqual(
            result,
            {
                "place": "Paris, France",
                "latitude": 48.8566,
                "longitude": 2.3522,
                "zoom": 14,
            },
        )

        with patch.object(
            maps,
            "get_current_coordinates",
            return_value={"latitude": 27.7, "longitude": 85.3},
        ):
            current = json.loads(maps.show_map_at_current_location())
        self.assertEqual(current["place"], "Your current location")
        self.assertEqual(current["latitude"], 27.7)
        with self.assertRaisesRegex(ValueError, "zoom must be an integer"):
            maps.show_map("Paris", zoom=20)

    def test_map_renderer_composes_tiles_and_marks_the_requested_coordinates(self):
        tile = Image.new("RGB", (map_view.TILE_SIZE, map_view.TILE_SIZE), "#91b875")
        with patch.object(map_view, "_get_tile", return_value=tile):
            result = map_view.render_map(27.7, 85.3, zoom=12)
        self.assertEqual(result.size, map_view.MAP_VIEW_SIZE)
        red, green, blue = result.getpixel(
            (map_view.MAP_VIEW_SIZE[0] // 2, map_view.MAP_VIEW_SIZE[1] // 2)
        )
        self.assertGreater(red, green)
        self.assertGreater(red, blue)

    def test_map_tiles_are_persistently_cached(self):
        tile = Image.new("RGB", (map_view.TILE_SIZE, map_view.TILE_SIZE), "#91b875")
        payload = BytesIO()
        tile.save(payload, format="PNG")
        map_view._get_tile.cache_clear()
        with tempfile.TemporaryDirectory() as cache_directory:
            with (
                patch.object(
                    map_view,
                    "MAP_TILE_CACHE_DIR",
                    Path(cache_directory),
                ),
                patch.object(
                    map_view,
                    "_download_tile",
                    return_value=payload.getvalue(),
                ) as download,
            ):
                map_view._get_tile(12, 1000, 1500)
                map_view._get_tile.cache_clear()
                map_view._get_tile(12, 1000, 1500)
        self.assertEqual(download.call_count, 1)
        map_view._get_tile.cache_clear()

    def test_maps_reports_offline_lookup_errors(self):
        with patch(
            "assistant_app.mcp_tools.maps.urllib.request.urlopen",
            side_effect=maps.urllib.error.URLError("network unavailable"),
        ):
            with self.assertRaisesRegex(maps.MapDataError, "Check your internet"):
                maps.search_place("Paris")

    def test_image_search_prefers_openverse_results_with_attribution(self):
        payload = {
            "results": [
                {
                    "title": "Cat portrait",
                    "thumbnail": "https://api.openverse.org/v1/images/cat/thumb/",
                    "url": "https://images.example.org/cat.jpg",
                    "foreign_landing_url": "https://photos.example.org/cat",
                    "license": "by-sa",
                    "license_version": "2.0",
                    "creator": "Alex",
                    "license_url": "https://creativecommons.org/licenses/by-sa/2.0/",
                }
            ],
        }
        with patch.object(image_search, "_get_json", return_value=payload) as get_json:
            result = json.loads(image_search.search_images("cat", limit=2))
        self.assertEqual(result["source"], "Openverse")
        self.assertEqual(result["results"][0]["title"], "Cat portrait")
        self.assertEqual(result["results"][0]["license"], "CC BY-SA 2.0")
        self.assertEqual(result["results"][0]["attribution"], "Alex")
        request = get_json.call_args.args[0]
        self.assertIn("q=cat", request)
        self.assertIn("page_size=2", request)

    def test_image_search_falls_back_to_commons_when_openverse_is_busy(self):
        commons_payload = {
            "query": {
                "pages": [
                    {
                        "title": "File:Cat portrait.jpg",
                        "imageinfo": [
                            {
                                "mime": "image/jpeg",
                                "thumburl": "https://upload.wikimedia.org/thumb.jpg",
                                "url": "https://upload.wikimedia.org/original.jpg",
                                "descriptionurl": "https://commons.wikimedia.org/wiki/File:Cat",
                                "extmetadata": {
                                    "LicenseShortName": {"value": "CC BY-SA 4.0"},
                                    "Artist": {"value": "<a>Alex</a>"},
                                },
                            }
                        ],
                    }
                ]
            }
        }
        with patch.object(
            image_search,
            "_get_json",
            side_effect=[
                image_search.ImageSearchError("Openverse is busy"),
                commons_payload,
            ],
        ):
            result = json.loads(image_search.search_images("cat"))
        self.assertEqual(result["source"], "Wikimedia Commons fallback")
        self.assertEqual(result["results"][0]["license"], "CC BY-SA 4.0")
        self.assertEqual(result["results"][0]["attribution"], "Alex")

    def test_image_search_caches_repeated_queries(self):
        payload = {
            "results": [
                {
                    "title": "Aurora",
                    "thumbnail": "https://api.openverse.org/v1/images/aurora/thumb/",
                    "url": "https://images.example.org/aurora.jpg",
                    "foreign_landing_url": "https://photos.example.org/aurora",
                    "license": "cc0",
                    "creator": "Photographer",
                }
            ],
        }
        with patch.object(image_search, "_get_json", return_value=payload) as get_json:
            first = json.loads(image_search.search_images("Aurora"))
            second = json.loads(image_search.search_images("  aurora  "))
        self.assertEqual(first["results"], second["results"])
        self.assertEqual(get_json.call_count, 1)

    def test_image_search_reports_offline_errors(self):
        with patch(
            "assistant_app.mcp_tools.image_search.urllib.request.urlopen",
            side_effect=image_search.urllib.error.URLError("network unavailable"),
        ):
            with self.assertRaisesRegex(image_search.ImageSearchError, "Check your internet"):
                image_search.search_images("mountains")

    def test_chat_executes_mcp_tool_and_returns_final_answer(self):
        class FakeResponse:
            def __init__(self, parts):
                self.parts = parts

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def __iter__(self):
                return iter(self.parts)

        class FakeToolHost:
            def call_tool(self, name, arguments):
                self.call = (name, arguments)
                return "Current weather: clear."

        tool_part = json.dumps(
            {
                "message": {
                    "tool_calls": [
                        {
                            "id": "call_weather",
                            "function": {
                                "name": "get_current_weather",
                                "arguments": {"location": "Paris"},
                            },
                        }
                    ]
                },
                "done": True,
            }
        ).encode()
        answer_part = json.dumps(
            {"message": {"content": "It is clear."}, "done": True}
        ).encode()
        tool_host = FakeToolHost()
        with patch(
            "assistant_app.ollama._open_chat",
            side_effect=[FakeResponse([tool_part]), FakeResponse([answer_part])],
        ):
            answer = stream_chat(
                "http://localhost:11434",
                "model",
                [{"role": "user", "content": "Weather in Paris?"}],
                queue.Queue(),
                threading.Event(),
                tools=[{"type": "function"}],
                tool_host=tool_host,
            )
        self.assertEqual(answer, "It is clear.")
        self.assertEqual(
            tool_host.call,
            ("get_current_weather", {"location": "Paris"}),
        )

    def test_chat_forwards_image_search_results_to_inline_gallery(self):
        class FakeResponse:
            def __init__(self, parts):
                self.parts = parts

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def __iter__(self):
                return iter(self.parts)

        class FakeToolHost:
            def call_tool(self, name, arguments):
                self.call = (name, arguments)
                return json.dumps(
                    {"query": "aurora", "source": "Wikimedia Commons", "results": []}
                )

        tool_part = json.dumps(
            {
                "message": {
                    "tool_calls": [
                        {
                            "id": "call_images",
                            "function": {
                                "name": "search_images",
                                "arguments": {"query": "aurora"},
                            },
                        }
                    ]
                },
                "done": True,
            }
        ).encode()
        answer_part = json.dumps(
            {"message": {"content": "I found image results."}, "done": True}
        ).encode()
        events = queue.Queue()
        tool_host = FakeToolHost()
        with patch(
            "assistant_app.ollama._open_chat",
            side_effect=[FakeResponse([tool_part]), FakeResponse([answer_part])],
        ):
            answer = stream_chat(
                "http://localhost:11434",
                "model",
                [{"role": "user", "content": "Show me aurora pictures"}],
                events,
                threading.Event(),
                tools=[{"type": "function"}],
                tool_host=tool_host,
            )
        self.assertEqual(answer, "I found image results.")
        queued_events = []
        while not events.empty():
            queued_events.append(events.get_nowait())
        self.assertIn(
            (
                "image_search_results",
                json.dumps(
                    {"query": "aurora", "source": "Wikimedia Commons", "results": []}
                ),
            ),
            queued_events,
        )

    def test_news_tool_result_is_displayed_without_a_follow_up_model_call(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def __iter__(self):
                return iter(
                    [
                        json.dumps(
                            {
                                "message": {
                                    "tool_calls": [
                                        {
                                            "id": "call_news",
                                            "function": {
                                                "name": "get_top_news",
                                                "arguments": {"limit": 5},
                                            },
                                        }
                                    ]
                                },
                                "done": True,
                            }
                        ).encode()
                    ]
                )

        class FakeToolHost:
            def call_tool(self, name, arguments):
                self.call = (name, arguments)
                return "Latest world, India, and Nepal headlines"

        events = queue.Queue()
        tool_host = FakeToolHost()
        with patch(
            "assistant_app.ollama._open_chat",
            return_value=FakeResponse(),
        ) as open_chat:
            answer = stream_chat(
                "http://localhost:11434",
                "model",
                [{"role": "user", "content": "What is the latest news?"}],
                events,
                threading.Event(),
                tools=[{"type": "function"}],
                tool_host=tool_host,
            )

        self.assertEqual(answer, "")
        self.assertEqual(tool_host.call, ("get_top_news", {"limit": 5}))
        open_chat.assert_called_once()
        self.assertEqual(
            events.get_nowait(),
            ("clear_stream", None),
        )
        self.assertEqual(events.get_nowait(), ("tool_status", "get_top_news"))
        self.assertEqual(
            events.get_nowait(),
            ("direct_tool_result", "Latest world, India, and Nepal headlines"),
        )

    def test_map_tool_result_is_shown_inline_without_a_follow_up_model_call(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def __iter__(self):
                return iter(
                    [
                        json.dumps(
                            {
                                "message": {
                                    "tool_calls": [
                                        {
                                            "id": "call_map",
                                            "function": {
                                                "name": "show_map",
                                                "arguments": {"place": "Paris", "zoom": 14},
                                            },
                                        }
                                    ]
                                },
                                "done": True,
                            }
                        ).encode()
                    ]
                )

        map_payload = json.dumps(
            {
                "place": "Paris, France",
                "latitude": 48.8566,
                "longitude": 2.3522,
                "zoom": 14,
            }
        )

        class FakeToolHost:
            def call_tool(self, name, arguments):
                self.call = (name, arguments)
                return map_payload

        events = queue.Queue()
        tool_host = FakeToolHost()
        with patch(
            "assistant_app.ollama._open_chat",
            return_value=FakeResponse(),
        ) as open_chat:
            answer = stream_chat(
                "http://localhost:11434",
                "model",
                [{"role": "user", "content": "Show me a map of Paris"}],
                events,
                threading.Event(),
                tools=[{"type": "function"}],
                tool_host=tool_host,
            )

        self.assertEqual(answer, "")
        self.assertEqual(tool_host.call, ("show_map", {"place": "Paris", "zoom": 14}))
        open_chat.assert_called_once()
        self.assertEqual(events.get_nowait(), ("clear_stream", None))
        self.assertEqual(events.get_nowait(), ("tool_status", "show_map"))
        self.assertEqual(events.get_nowait(), ("chat_map_result", map_payload))

    def test_bundled_mcp_server_starts_and_returns_system_info(self):
        host = MCPToolHost()
        try:
            host.start()
            names = {tool["function"]["name"] for tool in host.ollama_tools()}
            self.assertEqual(
                names,
                {
                    "get_current_time",
                    "get_top_news",
                    "get_current_weather",
                    "get_current_weather_at_current_location",
                    "search_images",
                    "get_system_info",
                    "get_current_location",
                    "search_place",
                    "show_map",
                    "show_map_at_current_location",
                    "measure_distance_between_places",
                    "measure_distance_from_current_location",
                },
            )
            info = host.call_tool("get_system_info", {})
            self.assertIn("Operating system:", info)
            self.assertIn("Architecture:", info)
            current_time = host.call_tool("get_current_time", {})
            self.assertIn("Current local time (", current_time)
            self.assertIn("UTC", current_time)
            with self.assertRaisesRegex(PermissionError, "Location access is disabled"):
                host.call_tool("get_current_location", {})
            with self.assertRaisesRegex(PermissionError, "Location access is disabled"):
                host.call_tool("measure_distance_from_current_location", {"destination": "Paris"})
            with self.assertRaisesRegex(PermissionError, "Location access is disabled"):
                host.call_tool("get_current_weather_at_current_location", {})
            with self.assertRaisesRegex(PermissionError, "Location access is disabled"):
                host.call_tool("show_map_at_current_location", {})
            previous_thread = host._thread
            host.set_location_access(True)
            host.restart()
            self.assertFalse(previous_thread.is_alive())
            self.assertIn("Current local time", host.call_tool("get_current_time", {}))
            self.assertTrue(host._location_access_enabled)
        finally:
            host.close()

    def test_current_location_mcp_calls_have_time_for_location_and_geocoding(self):
        host = MCPToolHost()
        host._tools = [SimpleNamespace(name="get_current_location")]
        host._session = SimpleNamespace(call_tool=lambda *_args: None)
        host._loop = object()
        host.set_location_access(True)
        response = SimpleNamespace(
            isError=False,
            content=[SimpleNamespace(text="Location result")],
            structuredContent=None,
        )
        future = Mock()
        future.result.return_value = response
        with patch(
            "assistant_app.mcp_host.asyncio.run_coroutine_threadsafe",
            return_value=future,
        ):
            result = host.call_tool("get_current_location", {})
        self.assertEqual(result, "Location result")
        self.assertEqual(
            future.result.call_args.kwargs["timeout"],
            host.LOCATION_TOOL_TIMEOUT_SECONDS,
        )

    def test_system_info_reports_cpu_memory_storage_and_battery(self):
        gib = 1024 ** 3
        with (
            patch.object(system_info.psutil, "cpu_percent", return_value=23.5),
            patch.object(
                system_info.psutil,
                "cpu_freq",
                return_value=SimpleNamespace(current=3200.0),
            ),
            patch.object(
                system_info.psutil,
                "virtual_memory",
                return_value=SimpleNamespace(used=8 * gib, total=16 * gib, percent=50),
            ),
            patch.object(
                system_info.psutil,
                "disk_usage",
                return_value=SimpleNamespace(free=50 * gib, total=100 * gib),
            ),
            patch.object(system_info.psutil, "sensors_battery", return_value=SimpleNamespace(
                percent=67,
                power_plugged=False,
                secsleft=5400,
            )),
        ):
            result = system_info.get_system_info().splitlines()
        self.assertIn("CPU utilization: 23.5%", result)
        self.assertIn("CPU frequency: 3200 MHz", result)
        self.assertIn("Memory: 8.0 GiB used / 16.0 GiB total (50% used)", result)
        self.assertIn("System drive: 50.0 GiB free / 100.0 GiB total", result)
        self.assertIn("Battery: 67% · on battery · estimated 1 h 30 min remaining", result)

    def test_system_info_reports_when_battery_is_not_detected(self):
        with patch.object(system_info.psutil, "sensors_battery", return_value=None):
            self.assertEqual(system_info._battery_status(), "Battery: Not detected")


if __name__ == "__main__":
    unittest.main()
