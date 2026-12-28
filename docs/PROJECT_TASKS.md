# Project task list

This list separates completed capabilities from planned work. Unchecked planned items are not implemented yet; check them off only after implementation and verification.

## Implemented work

### Desktop app and chat

- [x] Start the application from `app.py` and provide a single Tkinter desktop interface.
- [x] Add navigation for Chat, Weather, Maps, Images, Device info, MCP tools, and Settings.
- [x] Connect chat to a configurable Ollama server/model and stream responses.
- [x] Allow Ollama to request tools from the bundled MCP server.
- [x] Retry recognized Ollama GPU/server failures on CPU.
- [x] Keep the active chat transcript in memory and include recent turns in chat context.
- [x] Convert common LaTeX math notation to plain Unicode in displayed answers.
- [x] Animate a blue response orb while the assistant is working.

### Personalization and audio

- [x] Save the assistant's configured name and include it in the chat instructions.
- [x] Add local multilingual Whisper voice input with automatic language detection.
- [x] Stop voice recording after silence or the recording time limit; show model-preparation and transcription status.
- [x] Insert the recognized transcript into the composer so the user can review it before sending.
- [x] Add optional spoken replies with a persistent checkbox preference.

### Information and integrations

- [x] Add current weather for a named city and for the current location.
- [x] Add automatic current-location lookup at startup and a Maps-page refresh action.
- [x] Add place search, reverse geocoding, and straight-line distance tools.
- [x] Add read-only OS, CPU, memory, drive, battery, and Python information.
- [x] Add attributed Openverse image search with Wikimedia Commons fallback.
- [x] Show image results inline in chat and in a dedicated gallery page.
- [x] Keep MCP tools in separate, descriptively named modules.
- [x] Add explicit errors for unavailable weather, map, image, location, and speech operations.

### Quality and documentation

- [x] Add unit tests for features, settings, and speech behavior using mocks/synthetic audio.
- [x] Document setup, features, architecture, privacy, and troubleshooting in separate Markdown files.

## Checklist for running the project

- [ ] Install the declared Python packages from `requirements.txt`.
- [ ] Start Ollama and install the model configured in Settings (default: `qwen3.5:4b`).
- [ ] Run `python app.py` from the project root.
- [ ] To use voice input, allow microphone access and allow the first-use Whisper model download.
- [ ] To use current location, enable Windows Location services and desktop-app location access.
- [ ] To use weather, maps, and online image search, connect to the internet.

See [Getting started](GETTING_STARTED.md) for the commands and [Troubleshooting](TROUBLESHOOTING.md) for setup problems.

## Planned for tomorrow — 2026-12-29

- [ ] **Evaluate alternative voice models** for speech input and spoken replies. Compare language support, recognition/voice quality, local resource requirements, setup, and privacy.
- [ ] **Add selectable voice models** in Settings and connect the selected backend to voice input and/or spoken replies. Preserve local processing as the default unless an online option is explicitly chosen.
- [ ] **Expand system MCP tools.** First define the additional system information or actions needed and their permission boundaries; keep tools narrowly scoped, validate inputs, and require explicit confirmation before any system-changing action.
- [ ] **Add a web/browser MCP integration** that can search for and access user-requested websites, return useful page content to chat, and report unavailable or blocked pages clearly. Avoid submitting forms, downloading files, or taking other consequential actions without explicit user confirmation.
- [ ] **Test and document the new integrations**, including offline/provider failures, permissions, and any data sent to external services.

## Future MCP task intake

For MCP additions, use separate, descriptively named modules under `assistant_app/mcp_tools/`, register each in `server.py`, add focused tests, and update [Features](FEATURES.md) and [Architecture](ARCHITECTURE.md).

## Known product limits

- Distance results are straight-line estimates; route directions are not implemented.
- Image search does not generate images.
- Chat history is not persisted between app runs.
- Online information tools depend on third-party availability and network access.
