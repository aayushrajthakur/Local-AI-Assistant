from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import lru_cache
from io import BytesIO
import math
import os
from pathlib import Path
import socket
import time
import urllib.error
import urllib.request

from PIL import Image, ImageDraw


TILE_URL_TEMPLATE = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
TILE_SIZE = 256
MAP_VIEW_SIZE = (640, 380)
MAX_TILE_BYTES = 1_000_000
TILE_CACHE_SECONDS = 7 * 24 * 60 * 60
TILE_TIMEOUT_SECONDS = 12
MAX_ZOOM = 18
MIN_ZOOM = 3
WEB_MERCATOR_MAX_LATITUDE = 85.05112878
_LOCAL_DATA = Path(
    os.environ.get("LOCALAPPDATA") or str(Path.home() / ".cache")
)
MAP_TILE_CACHE_DIR = _LOCAL_DATA / "Local-AI-Assistant" / "map-tiles"


class MapViewError(RuntimeError):
    """A user-actionable error while downloading or rendering a chat map."""


def _decode_tile(payload):
    try:
        with Image.open(BytesIO(payload)) as source:
            if source.size != (TILE_SIZE, TILE_SIZE):
                raise MapViewError("OpenStreetMap returned an unexpected tile size.")
            return source.convert("RGB").copy()
    except (OSError, Image.DecompressionBombError) as exc:
        raise MapViewError("OpenStreetMap returned an unreadable map tile.") from exc


def _download_tile(zoom, x, y):
    request = urllib.request.Request(
        TILE_URL_TEMPLATE.format(z=zoom, x=x, y=y),
        headers={"User-Agent": "Local-AI-Assistant/1.0 (desktop map view)"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TILE_TIMEOUT_SECONDS) as response:
            payload = response.read(MAX_TILE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise MapViewError(
            f"The map tile service returned HTTP {exc.code}."
        ) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (socket.timeout, TimeoutError)):
            raise MapViewError("The map tile request timed out.") from exc
        raise MapViewError(
            "Couldn't reach the OpenStreetMap tile service. Check your connection."
        ) from exc
    except (socket.timeout, TimeoutError) as exc:
        raise MapViewError("The map tile request timed out.") from exc
    except OSError as exc:
        raise MapViewError(
            "Couldn't reach the OpenStreetMap tile service. Check your connection."
        ) from exc

    if len(payload) > MAX_TILE_BYTES:
        raise MapViewError("The map tile service returned an oversized tile.")
    return payload


def _tile_cache_path(zoom, x, y):
    return MAP_TILE_CACHE_DIR / str(zoom) / str(x) / f"{y}.png"


@lru_cache(maxsize=128)
def _get_tile(zoom, x, y):
    path = _tile_cache_path(zoom, x, y)
    payload = None
    try:
        cached_at = path.stat().st_mtime
    except FileNotFoundError:
        payload = None
    except OSError as exc:
        raise MapViewError("Couldn't read the local map tile cache.") from exc
    else:
        if time.time() - cached_at < TILE_CACHE_SECONDS:
            try:
                return _decode_tile(path.read_bytes())
            except OSError as exc:
                raise MapViewError("Couldn't read the local map tile cache.") from exc

    if payload is None:
        payload = _download_tile(zoom, x, y)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
        except OSError as exc:
            raise MapViewError("Couldn't save map tiles to the local cache.") from exc
    return _decode_tile(payload)


def _world_pixel(latitude, longitude, zoom):
    latitude = max(
        -WEB_MERCATOR_MAX_LATITUDE,
        min(WEB_MERCATOR_MAX_LATITUDE, latitude),
    )
    scale = TILE_SIZE * (1 << zoom)
    x = (longitude + 180.0) / 360.0 * scale
    latitude_radians = math.radians(latitude)
    y = (
        1.0
        - math.asinh(math.tan(latitude_radians)) / math.pi
    ) / 2.0 * scale
    return x, y


def render_map(latitude, longitude, zoom=14, width=None, height=None):
    """Download, cache, and render an attributed-resolution OSM map with a pin."""
    try:
        latitude = float(latitude)
        longitude = float(longitude)
    except (TypeError, ValueError) as exc:
        raise MapViewError("The map coordinates are invalid.") from exc
    if (
        not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
        or not math.isfinite(latitude)
        or not math.isfinite(longitude)
    ):
        raise MapViewError("The map coordinates are outside the supported range.")
    if not isinstance(zoom, int) or isinstance(zoom, bool) or not MIN_ZOOM <= zoom <= MAX_ZOOM:
        raise MapViewError(f"Map zoom must be from {MIN_ZOOM} to {MAX_ZOOM}.")

    width = MAP_VIEW_SIZE[0] if width is None else width
    height = MAP_VIEW_SIZE[1] if height is None else height
    if (
        not isinstance(width, int)
        or not isinstance(height, int)
        or isinstance(width, bool)
        or isinstance(height, bool)
        or not 256 <= width <= 1024
        or not 160 <= height <= 768
    ):
        raise MapViewError("The requested map dimensions are invalid.")

    center_x, center_y = _world_pixel(latitude, longitude, zoom)
    left = math.floor(center_x - width / 2)
    top = math.floor(center_y - height / 2)
    first_tile_x = math.floor(left / TILE_SIZE)
    last_tile_x = math.floor((left + width - 1) / TILE_SIZE)
    first_tile_y = math.floor(top / TILE_SIZE)
    last_tile_y = math.floor((top + height - 1) / TILE_SIZE)
    tile_count = 1 << zoom
    map_image = Image.new("RGB", (width, height), "#e8e6df")

    tile_positions = []
    for tile_y in range(first_tile_y, last_tile_y + 1):
        if not 0 <= tile_y < tile_count:
            continue
        for tile_x in range(first_tile_x, last_tile_x + 1):
            tile_positions.append(
                (
                    tile_x,
                    tile_y,
                    tile_x % tile_count,
                    tile_y,
                )
            )

    with ThreadPoolExecutor(max_workers=6) as executor:
        futures = {
            executor.submit(_get_tile, zoom, x, y): (tile_x, tile_y)
            for tile_x, tile_y, x, y in tile_positions
        }
        for future in as_completed(futures):
            tile_x, tile_y = futures[future]
            tile = future.result()
            map_image.paste(
                tile,
                (
                    tile_x * TILE_SIZE - left,
                    tile_y * TILE_SIZE - top,
                ),
            )

    center = (round(center_x - left), round(center_y - top))
    draw = ImageDraw.Draw(map_image)
    pin_x, pin_y = center
    draw.polygon(
        (
            (pin_x - 11, pin_y - 5),
            (pin_x + 11, pin_y - 5),
            (pin_x, pin_y + 15),
        ),
        fill="#c62828",
        outline="white",
    )
    draw.ellipse(
        (pin_x - 11, pin_y - 19, pin_x + 11, pin_y + 3),
        fill="#c62828",
        outline="white",
        width=3,
    )
    draw.ellipse(
        (pin_x - 4, pin_y - 12, pin_x + 4, pin_y - 4),
        fill="white",
    )
    return map_image
