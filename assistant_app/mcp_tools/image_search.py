import json
import socket
import urllib.error
import urllib.parse
import urllib.request
from functools import lru_cache
from html.parser import HTMLParser


OPENVERSE_API = "https://api.openverse.org/v1/images/"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
MAX_RESULTS = 12


class ImageSearchError(RuntimeError):
    """A user-actionable image search or provider error."""


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def get_text(self):
        return " ".join(" ".join(self.parts).split())


def _plain_text(value, maximum=300):
    if not value:
        return ""
    parser = _TextExtractor()
    parser.feed(str(value))
    return parser.get_text()[:maximum]


def _get_json(url, provider):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "LocalAssistant/1.0 (desktop image search)"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = response.read(2_000_001)
    except urllib.error.HTTPError as exc:
        raise ImageSearchError(
            f"{provider} returned HTTP {exc.code}. Please try again later."
        ) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (socket.timeout, TimeoutError)):
            raise ImageSearchError(
                "Image search timed out. Check your internet connection and try again."
            ) from exc
        raise ImageSearchError(
            f"Couldn't reach {provider}. Check your internet connection and try again."
        ) from exc
    except (socket.timeout, TimeoutError) as exc:
        raise ImageSearchError(
            "Image search timed out. Check your internet connection and try again."
        ) from exc
    except OSError as exc:
        raise ImageSearchError(
            f"Couldn't reach {provider}. Check your internet connection and try again."
        ) from exc
    if len(payload) > 2_000_000:
        raise ImageSearchError(f"{provider} returned an unexpectedly large response.")
    try:
        data = json.loads(payload.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ImageSearchError(
            f"{provider} returned invalid data. Please try again later."
        ) from exc
    if not isinstance(data, dict):
        raise ImageSearchError(f"{provider} returned an unexpected response format.")
    if data.get("error"):
        error = data["error"]
        detail = _plain_text(error.get("info") if isinstance(error, dict) else error)
        detail = detail or "unknown API error"
        raise ImageSearchError(f"{provider} search failed: {detail}")
    return data


def _commons_results(query, limit):
    parameters = urllib.parse.urlencode(
        {
            "action": "query",
            "generator": "search",
            "gsrsearch": query,
            "gsrnamespace": 6,
            "gsrlimit": limit,
            "prop": "imageinfo",
            "iiprop": "url|extmetadata",
            "iiurlwidth": 480,
            "format": "json",
            "formatversion": 2,
        }
    )
    data = _get_json(f"{COMMONS_API}?{parameters}", "Wikimedia Commons")
    pages = (data.get("query") or {}).get("pages") or []
    if isinstance(pages, dict):
        pages = list(pages.values())
    if not isinstance(pages, list):
        raise ImageSearchError("Wikimedia Commons returned unexpected image results.")

    results = []
    for page in pages:
        if not isinstance(page, dict):
            continue
        imageinfo = page.get("imageinfo") or []
        if not imageinfo:
            continue
        image = imageinfo[0]
        mime = image.get("mime", "")
        if mime and not mime.startswith("image/"):
            continue
        thumbnail_url = image.get("thumburl")
        page_url = image.get("descriptionurl")
        image_url = image.get("url")
        if not thumbnail_url or not page_url or not image_url:
            continue
        metadata = image.get("extmetadata") or {}
        license_name = _plain_text(
            (metadata.get("LicenseShortName") or {}).get("value"),
            maximum=100,
        )
        attribution = _plain_text(
            (metadata.get("Artist") or {}).get("value")
            or (metadata.get("Credit") or {}).get("value"),
        )
        license_url = _plain_text(
            (metadata.get("LicenseUrl") or {}).get("value"),
            maximum=500,
        )
        results.append(
            {
                "title": _plain_text(page.get("title", "Untitled image"), maximum=240),
                "thumbnail_url": thumbnail_url,
                "image_url": image_url,
                "page_url": page_url,
                "license": license_name or "See source page",
                "attribution": attribution or "See source page",
                "license_url": license_url,
            }
        )
        if len(results) >= limit:
            break

    return results


def _openverse_results(query, limit):
    parameters = urllib.parse.urlencode(
        {"q": query, "page_size": limit, "mature": "false"}
    )
    data = _get_json(f"{OPENVERSE_API}?{parameters}", "Openverse")
    items = data.get("results") or []
    if not isinstance(items, list):
        raise ImageSearchError("Openverse returned unexpected image results.")
    results = []
    for item in items:
        if not isinstance(item, dict):
            continue
        thumbnail_url = item.get("thumbnail")
        image_url = item.get("url")
        page_url = item.get("foreign_landing_url") or item.get("detail_url")
        if not thumbnail_url or not image_url or not page_url:
            continue
        license_slug = (item.get("license") or "unknown").lower()
        license_name = {
            "cc0": "CC0",
            "pdm": "Public Domain Mark",
        }.get(license_slug, f"CC {license_slug.upper()}")
        license_version = item.get("license_version")
        if license_version and license_slug not in {"cc0", "pdm"}:
            license_name = f"{license_name} {license_version}"
        results.append(
            {
                "title": _plain_text(item.get("title") or "Untitled image", maximum=240),
                "thumbnail_url": thumbnail_url,
                "image_url": image_url,
                "page_url": page_url,
                "license": license_name,
                "attribution": _plain_text(
                    item.get("creator") or item.get("attribution") or "See source page"
                ),
                "license_url": item.get("license_url") or "",
            }
        )
        if len(results) >= limit:
            break
    return results


@lru_cache(maxsize=64)
def _search_providers(query, limit):
    results = []
    source = ""
    openverse_error = None
    try:
        results = _openverse_results(query, limit)
        if results:
            source = "Openverse"
        else:
            openverse_error = ImageSearchError("Openverse returned no matching images.")
    except ImageSearchError as exc:
        openverse_error = exc

    if not results:
        try:
            results = _commons_results(query, limit)
        except ImageSearchError as commons_error:
            raise ImageSearchError(
                f"Openverse failed ({openverse_error}); Wikimedia Commons fallback "
                f"failed ({commons_error})."
            ) from commons_error
        source = "Wikimedia Commons fallback"

    if not results and openverse_error:
        raise ImageSearchError(
            f"Openverse failed ({openverse_error}); Wikimedia Commons returned no matches."
        )
    return source, results


def search_images(query: str, limit: int = 8) -> str:
    """Search Openverse, then Wikimedia Commons, for attributed image results."""
    if not isinstance(query, str):
        raise ValueError("Enter a subject to search for images.")
    query = " ".join(query.split())
    if not query:
        raise ValueError("Enter a subject to search for images.")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_RESULTS:
        raise ValueError(f"Image result limit must be between 1 and {MAX_RESULTS}.")
    source, results = _search_providers(query.casefold(), limit)
    return json.dumps(
        {"query": query, "source": source, "results": results},
        ensure_ascii=False,
    )
