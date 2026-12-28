# Getting started

This is a Windows desktop application. It uses Tkinter for its interface, Ollama for chat, and Windows services for voice output and current location.

## Prerequisites

- Windows with Python installed. Python 3.12 was used for project validation.
- Ollama installed and running.
- An Ollama model available locally. The default configured model is `qwen3.5:4b`.
- Internet access for weather, map and image providers, and the first local Whisper model download.

## Install Python dependencies

Open PowerShell in the project root (`C:\Users\aayus\Desktop\Brain`). A virtual environment is recommended:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If Python 3.12 is not registered with the `py` launcher, use the Python version installed on the computer instead.

## Prepare Ollama

If Ollama is not already running, start its service:

```powershell
ollama serve
```

Install the default model if needed:

```powershell
ollama pull qwen3.5:4b
```

The default Ollama address is `http://localhost:11434`. The model name and address can be changed in the app's **Settings** page.

## Start the desktop app

With the virtual environment above:

```powershell
.\.venv\Scripts\python.exe app.py
```

Without a virtual environment, run:

```powershell
python app.py
```

The app opens directly to its desktop chat interface. There is no web index page.

## First-run notes

- **Voice input:** The first voice request downloads the multilingual Whisper small model from Hugging Face. This is a one-time model download for the local cache. Microphone audio is processed on the computer and is not sent to Hugging Face or another speech-recognition service.
- **Microphone:** Allow desktop applications to use the microphone in Windows privacy settings. The voice button records until about 1.5 seconds of silence, or a 30-second maximum.
- **Current location:** The app requests a location fix once after its bundled MCP tools connect. Windows Location services and permission for desktop apps must be enabled. The Maps page can refresh the location.
- **Network features:** Weather, place lookup, distance lookup, image search, image thumbnails, and the first Whisper model download need an internet connection.
- **Preferences:** The app creates or updates `settings.json` in the project root. It stores the Ollama address/model, assistant name, spoken-reply preference, and weather location.

For the full feature and privacy list, see [Features](FEATURES.md). If startup or a feature fails, see [Troubleshooting](TROUBLESHOOTING.md).

## Run checks

From the project root:

```powershell
python -m unittest discover -s tests -v
python -m compileall -q assistant_app tests
python -m pip check
```

The automated tests use mocks for external services and speech paths; they do not read a real location, record microphone audio, or play speech.
