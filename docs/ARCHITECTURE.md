# Architecture and project structure

## Runtime overview

```text
app.py
  -> assistant_app.main.main()
  -> Tkinter DesktopAssistant (assistant_app.ui)
       -> Ollama HTTP chat stream (assistant_app.ollama)
       -> MCPToolHost (assistant_app.mcp_host)
            -> child process: python -m assistant_app.mcp_tools.server
                 -> tool modules under assistant_app.mcp_tools/
       -> local Whisper microphone transcription
       -> Windows System.Speech reply synthesis
```

The UI starts background threads for network, MCP, and speech work. Worker results are posted to a thread-safe event queue and applied by the Tkinter event loop. The bundled MCP server communicates with its host using stdio; no browser interface or separate image window is used.

## Source tree

| Path | Responsibility |
| --- | --- |
| `app.py` | Small executable entry point |
| `assistant_app/main.py` | Creates the Tkinter root and starts the desktop UI |
| `assistant_app/ui.py` | Navigation, chat, settings, weather/maps/device pages, async event handling |
| `assistant_app/ollama.py` | Ollama connection check, streaming responses, MCP tool-call loop, CPU retry |
| `assistant_app/mcp_host.py` | Starts/restarts the bundled MCP subprocess, exposes its tools to Ollama, enforces location access and call timeouts |
| `assistant_app/mcp_tools/server.py` | Registers each MCP tool and runs the FastMCP stdio server |
| `assistant_app/mcp_tools/weather.py` | City and current-location weather via Open-Meteo |
| `assistant_app/mcp_tools/location.py` | Windows Location coordinate acquisition and place description |
| `assistant_app/mcp_tools/maps.py` | OpenStreetMap search/reverse geocoding and straight-line distance calculations |
| `assistant_app/map_view.py` | Cached OpenStreetMap tile download, composition, and place marker for inline chat maps |
| `assistant_app/mcp_tools/image_search.py` | Openverse search, Wikimedia Commons fallback, and in-process result cache |
| `assistant_app/mcp_tools/system_info.py` | Read-only OS, CPU, memory, storage, battery, and Python metrics |
| `assistant_app/mcp_tools/time.py` | Current local time in the computer's configured timezone |
| `assistant_app/mcp_tools/news.py` | Live world and India headlines from Google News, plus Nepal headlines from local publishers |
| `assistant_app/speech_input.py` | Microphone capture, sample-rate preparation, and local Whisper transcription |
| `assistant_app/speech_output.py` | Windows PowerShell/System.Speech reply synthesis |
| `assistant_app/image_gallery.py` | Image search gallery, thumbnail validation/rendering, and source links |
| `assistant_app/settings.py` | Defaults and persistence for `settings.json` |
| `assistant_app/math_format.py` | Common math notation conversion to plain Unicode |
| `assistant_app/windows_support.py` | Windows PowerShell executable discovery |
| `tests/` | Unit tests for application features, settings, and speech paths |

## Request and tool flow

1. The desktop UI sends chat messages to the configured Ollama `/api/chat` endpoint.
2. Ollama streams text back to the UI. If it requests a tool, `ollama.py` passes the call to `MCPToolHost`.
3. The host validates that the tool exists and, for current-location operations, that the app's session-level location gate is enabled.
4. The host sends the call over its MCP stdio session to `assistant_app.mcp_tools.server`.
5. The registered tool calls its feature module. News and map results are displayed directly in chat without a follow-up model call; other results or errors return through the host to the model/UI.
6. Chat image results and map previews are rendered inline; image and tile downloads run asynchronously.

The Weather, Maps, Device info, and Images pages can also call relevant MCP tools directly through the same host.

## Voice flow

- **Input:** `ui.py` starts a worker; `speech_input.py` captures from the default microphone, uses 16 kHz mono when supported, and passes audio to the cached Whisper small model. Language detection is automatic. The resulting text is inserted into the composer for review.
- **Output:** A persistent UI worker consumes queued assistant replies. `speech_output.py` starts a separate PowerShell/System.Speech process for each utterance.

## Configuration and state

- `assistant_app/settings.py` reads/writes project-root `settings.json`.
- Settings include Ollama URL/model, assistant name, spoken-reply preference, and weather location.
- Chat history and image-search cache are process memory only.
- The Whisper model is cached by Hugging Face under the current user's cache directory; it is not stored in the source tree.

## External services and local services

| Service | Use |
| --- | --- |
| Ollama | Chat and MCP tool selection; local by default at `http://localhost:11434` |
| Open-Meteo | Geocoding and weather |
| OpenStreetMap Nominatim | Place search and reverse geocoding |
| Openverse | Primary image search and thumbnails |
| Wikimedia Commons | Image-search fallback |
| Google News | World and India RSS headline feeds |
| The Kathmandu Post | Nepal headlines RSS feed |
| OnlineKhabar English | Nepal headlines RSS feed |
| OpenStreetMap tile server | Map tiles rendered in chat, with attribution and a persistent local cache |
| Hugging Face | First-use download of the local Whisper model files |
| Windows Location | Local current-coordinate provider |
| Windows System.Speech | Local spoken replies |

External-provider requests are described in [Features](FEATURES.md#data-and-privacy-notes).

## Adding another bundled MCP feature

1. Add a descriptively named module under `assistant_app/mcp_tools/`.
2. Define a function with a clear name, input types, and a concise docstring; validate user-provided arguments and surface provider failures explicitly.
3. Register the function in `assistant_app/mcp_tools/server.py`.
4. Add focused tests under `tests/`, mocking external services and local device access.
5. If the tool reads current location, add it to `MCPToolHost.LOCATION_TOOLS` so the existing location gate and extended timeout apply.
6. If the feature needs a dedicated screen or action, integrate it in `assistant_app/ui.py`; document new network/data flows in `FEATURES.md`.
7. Run the checks in [Getting started](GETTING_STARTED.md#run-checks).

Keep provider-specific logic in its own tool module rather than moving it into `ui.py` or `app.py`.
