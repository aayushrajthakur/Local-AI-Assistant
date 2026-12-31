# Features

This document describes the functionality currently present in the source tree. The desktop interface uses a left navigation bar with Chat, Weather, Maps, Images, Device info, MCP tools, and Settings pages.

## Chat and assistant behavior

- Streams chat responses from the configured Ollama model.
- Keeps conversation history in memory for the current app session and sends recent messages as context. Chat history is not written to disk.
- Lets the model call the bundled MCP tools for current information and device/map operations. Tool use is limited to five rounds per chat turn.
- Retries an Ollama request on CPU for recognized GPU/server-termination errors.
- Converts common LaTeX math notation in answers to plain Unicode symbols. Inline and fenced code are left alone by the formatter.
- Adds a pulsing blue orb while the model is responding.
- Shows image-search results inline, including thumbnails, license/attribution, and buttons to open the image or its source.
- Supports Enter to send and Shift+Enter for a new line.
- Shows only the current local time in 12-hour format above the chat transcript (for example, `3:32 PM`). When asked for the time, chat uses the local-time MCP tool so the reply includes the configured timezone, UTC offset, and part of day (for example, late afternoon as evening approaches).

## Voice

- **Voice input:** Captures audio from the default microphone and transcribes locally with the multilingual Whisper small model, running on CPU with int8 computation and automatic language detection. The transcript is inserted into the composer for review; it is not sent automatically.
- The recorder stops after about 1.5 seconds of silence or a 30-second maximum. It uses the 16 kHz mono format when the microphone supports it.
- The Whisper model is downloaded once on first use and cached locally. Microphone audio is not uploaded.
- **Spoken replies:** The “Speak AI replies aloud” checkbox controls reply speech. Speech synthesis uses Windows `System.Speech`. The preference is saved in `settings.json`.

## Personalization and settings

The Settings page allows the user to configure:

- Ollama address, defaulting to `http://localhost:11434`.
- Ollama model name, defaulting to `qwen3.5:4b`.
- Assistant name, which is included in the chat prompt and used when the model is asked its name.
- Whether assistant replies are spoken.
- A saved weather-location text field used by the Weather page.

Settings are stored in the project-root `settings.json`. The in-session chat transcript is not persisted there.

The Settings page has two update actions:

- **Reload MCP tools** restarts only the bundled MCP server and refreshes chat's tool list. Wait for active tool/chat requests to finish first; the desktop UI and other app services stay running.
- **Restart desktop app** relaunches the app to load UI or Python code changes. This closes the current chat, which is kept only in memory.

## Weather

- The Weather page accepts a city or place and retrieves current conditions.
- The chat can request weather at the user's current location.
- Current conditions include local time, condition/daylight, temperature, feels-like temperature, humidity, cloud cover, wind and gusts, precipitation, and pressure.
- Weather and geocoding use the public Open-Meteo services and require internet access. Network and provider errors are shown instead of silently returning sample data.

## News

- Chat can fetch current top headlines using the `get_top_news` MCP tool.
- The tool returns up to 20 compact headlines by default, grouped into world, India, and Nepal sections. It omits source labels, publication times, and links from the chat output. Requests can ask for 1–20 headlines.
- Headlines combine Google News' World and India feeds with RSS from The Kathmandu Post and OnlineKhabar English for Nepal. Requests are made in parallel; if a feed is unavailable, the tool returns available headlines and identifies the unavailable feed. No API key or user-specific query is sent.
- Successful news results are displayed directly in chat instead of being sent back to Ollama for a second response, and the full headline list is excluded from later chat context.

## Location and maps

- Windows Location services provide current coordinates. The app enables its location-tool gate at startup, automatically requests one fix when the MCP server connects, and provides a refresh button on the Maps page. There is no in-app location checkbox.
- Chat can show an inline static OpenStreetMap view with a marker when asked to map a named place or the current location. Tile requests run in the background, map tiles are cached locally for at least seven days, and the map displays OpenStreetMap attribution.
- The Maps page shows the current place/coordinates when available and can estimate straight-line distance from the current location to a named destination.
- Chat tools can search for a place, measure straight-line distance between two named places, or measure distance from the current location.
- Place lookup and reverse geocoding use OpenStreetMap Nominatim. Distances use a great-circle calculation; the app does not calculate driving or walking routes.

## Image search

- Searches Openverse first and falls back to Wikimedia Commons if Openverse returns no usable results.
- Supports inline chat results and a dedicated Images page.
- Displays thumbnails, title, license, attribution, and source/image links. Results include at most 12 items; the normal tool request defaults to 8.
- Search text and thumbnail requests go to the selected image provider. Provider quotas and availability can change.
- Repeated identical provider searches are cached in memory during the app process.

## Device information

The Device info page and MCP tool report read-only:

- Operating system and architecture.
- Logical processor count, sampled CPU utilization, and CPU frequency when available.
- Memory and system-drive usage.
- Battery percentage, power state, and estimated remaining time when supported.
- Python version.

The tool does not inspect files, running processes, usernames, or network identifiers.

## Bundled MCP tools

The local MCP server currently registers these tools:

| Tool | Purpose |
| --- | --- |
| `get_current_weather` | Current weather for a named city/place |
| `get_current_weather_at_current_location` | Current weather for the Windows location |
| `get_system_info` | Read-only device metrics |
| `get_current_time` | Current time in the computer's configured local timezone |
| `get_top_news` | Live world, India, and Nepal headlines from Google News and regional publishers (defaults to 20; accepts 1–20) |
| `get_current_location` | Current coordinates and reverse-geocoded place |
| `show_map` | Display a map for a named place directly in chat |
| `show_map_at_current_location` | Display a map of the consented current location directly in chat |
| `search_images` | Attributed image search |
| `search_place` | Place search and coordinates |
| `measure_distance_between_places` | Straight-line distance between named places |
| `measure_distance_from_current_location` | Straight-line distance to a place from current coordinates |

The tools are hosted locally over stdio and are read-only. The app does not start any external MCP servers.

## Data and privacy notes

| Data/action | Where it goes |
| --- | --- |
| Chat prompt and context | The configured Ollama address. By default this is local at `localhost`; a user-configured remote Ollama server would receive the prompt. |
| Microphone audio | Local Whisper inference only; the first-use model files are downloaded from Hugging Face. |
| Spoken replies | Local Windows speech synthesis. |
| Current-location coordinates for weather | Open-Meteo. |
| Coordinates for reverse geocoding/place names | OpenStreetMap Nominatim. |
| Place/destination text | OpenStreetMap Nominatim. |
| Map tile coordinates | OpenStreetMap tile service; map tiles are cached in the local application data folder. |
| Image search query and thumbnails | Openverse and, when used, Wikimedia Commons. |
| News headlines | Google News World and India RSS feeds, The Kathmandu Post RSS, and OnlineKhabar English RSS; requests include no user-specific data. |
| Device metrics | Read locally by the bundled tool; they are returned to the local chat model only when requested. |
| Chat history | In memory only; it is not persisted by this application. |
| Settings | `settings.json` in the project root. |

The app automatically requests current location at startup. Windows privacy settings can still deny access. See [Troubleshooting](TROUBLESHOOTING.md) for location and speech setup.

## Current limitations

- Chat maps are static views; maps do not support panning, route planning, or turn-by-turn directions.
- Image search finds existing online images; it does not generate images.
- Chat history is lost when the app closes.
- News, weather, map, and image features depend on internet access and third-party service availability.
- Local speech recognition requires a one-time model download and local disk/CPU capacity.
- The bundled MCP tools are the only MCP server integration currently configured.
