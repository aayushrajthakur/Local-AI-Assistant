from concurrent.futures import ThreadPoolExecutor, as_completed
from email.utils import parsedate_to_datetime
import socket
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET


NEWS_FEEDS = (
    (
        "World",
        "Google News World",
        "https://news.google.com/rss/headlines/section/topic/WORLD"
        "?hl=en-US&gl=US&ceid=US:en",
    ),
    (
        "India",
        "Google News India",
        "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en",
    ),
    ("Nepal", "The Kathmandu Post", "https://kathmandupost.com/rss"),
    ("Nepal", "OnlineKhabar English", "https://english.onlinekhabar.com/feed"),
)
MAX_FEED_BYTES = 1_000_000
FEED_TIMEOUT_SECONDS = 10


class NewsProviderError(RuntimeError):
    """A user-actionable error from a live news provider."""


def _fetch_feed(url, source):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "LocalAssistant/1.0"},
    )
    try:
        with urllib.request.urlopen(
            request,
            timeout=FEED_TIMEOUT_SECONDS,
        ) as response:
            payload = response.read(MAX_FEED_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise NewsProviderError(
            f"{source} returned HTTP {exc.code}."
        ) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (socket.timeout, TimeoutError)):
            raise NewsProviderError(f"{source} request timed out.") from exc
        raise NewsProviderError(f"Couldn't reach {source}.") from exc
    except (socket.timeout, TimeoutError) as exc:
        raise NewsProviderError(f"{source} request timed out.") from exc
    except OSError as exc:
        raise NewsProviderError(f"Couldn't reach {source}.") from exc

    if len(payload) > MAX_FEED_BYTES:
        raise NewsProviderError(f"{source} returned an unexpectedly large feed.")
    return payload


def _published_timestamp(value):
    if not value:
        return 0
    try:
        return parsedate_to_datetime(value).timestamp()
    except (OverflowError, OSError, TypeError, ValueError):
        return 0


def _parse_feed(payload, source):
    if source == "The Kathmandu Post":
        # Its RSS endpoint appends an analytics script after the closing RSS element.
        closing_tag = b"</rss>"
        closing_index = payload.lower().find(closing_tag)
        if closing_index >= 0:
            payload = payload[:closing_index + len(closing_tag)]
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as exc:
        raise NewsProviderError(f"{source} returned invalid feed data.") from exc

    headlines = []
    for item in root.findall("./channel/item"):
        title = (item.findtext("title") or "").strip()
        if not title:
            continue
        publisher = (item.findtext("source") or source).strip()
        suffix = f" - {publisher}"
        if title.endswith(suffix):
            title = title[:-len(suffix)].rstrip()
        published = (item.findtext("pubDate") or "").strip()
        headlines.append(
            {
                "title": title,
                "timestamp": _published_timestamp(published),
            }
        )

    if not headlines:
        raise NewsProviderError(f"{source} did not return any headlines.")
    return headlines


def _headline_limits(limit):
    regions = ("World", "India", "Nepal")
    if limit < len(regions):
        return {
            region: int(region in regions[-limit:])
            for region in regions
        }

    allocations = {region: 1 for region in regions}
    for index in range(limit - len(regions)):
        allocations[regions[index % len(regions)]] += 1
    return allocations


def get_top_news(limit: int = 20) -> str:
    """Get live world headlines plus dedicated India and Nepal coverage."""
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 20:
        raise ValueError("The headline limit must be an integer from 1 to 20.")

    headlines = {region: {} for region in ("World", "India", "Nepal")}
    failures = []
    with ThreadPoolExecutor(max_workers=len(NEWS_FEEDS)) as executor:
        futures = {
            executor.submit(_fetch_feed, url, source): (region, source)
            for region, source, url in NEWS_FEEDS
        }
        for future in as_completed(futures):
            region, source = futures[future]
            try:
                payload = future.result()
                headlines[region][source] = _parse_feed(payload, source)
            except NewsProviderError as exc:
                failures.append(str(exc))

    for region, source_entries in headlines.items():
        source_order = [
            source for feed_region, source, _url in NEWS_FEEDS
            if feed_region == region
        ]
        queues = {
            source: sorted(
                source_entries.get(source, []),
                key=lambda item: item["timestamp"],
                reverse=True,
            )
            for source in source_order
        }
        seen = set()
        unique_entries = []
        while any(queues.values()):
            for source in source_order:
                if not queues[source]:
                    continue
                entry = queues[source].pop(0)
                key = entry["title"].casefold()
                if key not in seen:
                    seen.add(key)
                    unique_entries.append(entry)
        headlines[region] = unique_entries

    if not any(headlines.values()):
        details = "; ".join(failures) or "No news feeds returned headlines."
        raise NewsProviderError(f"Couldn't retrieve news. {details}")

    allocations = _headline_limits(limit)
    sections = [f"Latest headlines (up to {limit}):"]
    for region in ("World", "India", "Nepal"):
        entries = headlines[region][:allocations[region]]
        sections.append(f"\n{region}:")
        if not entries:
            sections.append("No headlines available.")
            continue
        for entry in entries:
            sections.append(f"- {entry['title']}")

    if failures:
        sections.append("\nSome feeds were unavailable: " + "; ".join(failures))
    return "\n".join(sections)
