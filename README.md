# Local Python Assistant

A Windows desktop assistant with a local Ollama chat model and a bundled MCP server. It includes chat, voice input/output, live news, weather, maps and location, image search, device information, and configurable assistant identity.

The chat model and speech recognition run locally. News, weather, map lookup, image search, and the first Whisper model download require internet access; see the privacy notes in [Features](docs/FEATURES.md).

## Quick start

1. Install Python and [Ollama](https://ollama.com/).
2. Start Ollama and make sure the configured model is installed. The default is `qwen3.5:4b`.
3. From this project folder, install the Python packages and start the app:

   ```powershell
   python -m pip install -r requirements.txt
   python app.py
   ```

For an isolated Python environment and the full setup steps, see [Getting started](docs/GETTING_STARTED.md).

## Documentation

- [Getting started](docs/GETTING_STARTED.md) — prerequisites, installation, launch, and first-run setup
- [Features](docs/FEATURES.md) — current capabilities, tools, privacy, and limits
- [Architecture](docs/ARCHITECTURE.md) — modules, data flow, integrations, and adding MCP tools
- [Project task list](docs/PROJECT_TASKS.md) — implemented work and operational checklist
- [Troubleshooting](docs/TROUBLESHOOTING.md) — common setup, voice, location, and network issues

## Project entry points

- `app.py` starts the desktop application.
- `assistant_app/` contains the desktop UI and application services.
- `assistant_app/mcp_tools/` contains the separately named bundled MCP tool modules.
- `tests/` contains the automated test suite.
