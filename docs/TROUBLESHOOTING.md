# Troubleshooting

## App does not start

1. Start it from PowerShell in the project root so startup errors remain visible:

   ```powershell
   python app.py
   ```

2. Confirm the required packages are installed:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Confirm Tkinter is available:

   ```powershell
   python -m tkinter
   ```

The app requires Windows for its Tkinter desktop workflow, PowerShell speech/location integration, and Windows Location services.

## Chat cannot connect to Ollama

- Start the Ollama application/service. If it is not running, try `ollama serve`.
- Check that the configured model exists with `ollama list`. The default is `qwen3.5:4b`; install it with `ollama pull qwen3.5:4b` if necessary.
- In the app's Settings page, verify the address (default `http://localhost:11434`) and model name, then use **Save and check connection**.
- A user-configured remote Ollama address must be reachable from this computer.

## Voice input does not respond or returns an error

- Check Windows **Settings → Privacy & security → Microphone** and allow microphone access for desktop apps. Confirm the correct input device is the Windows default and test its level in Windows sound settings.
- The app listens for up to 30 seconds and ends capture after about 1.5 seconds of silence. Speak clearly after pressing **Voice**.
- On first use, the Whisper small model must download. The chat status changes to **Preparing local Whisper model** and then **Transcribing speech**; the first preparation can take longer than later uses.
- Microphone audio is processed locally. The model weights, not the microphone recording, are downloaded from Hugging Face.
- If Hugging Face reports that the cache cannot use symlinks, this is a warning, not a recognition error. The download still works but may use more disk space. Enabling Windows Developer Mode can allow symlinks; it is not required to run the app.
- Read the full **Speech recognition failed: ...** message displayed in chat. It distinguishes missing speech, device errors, and model errors.

Voice input and spoken replies are separate: the checkbox controls reply audio only. Spoken replies use Windows `System.Speech`; voice input uses Whisper.

## Current location is unavailable

- In Windows Location settings, turn on **Location services** and allow desktop applications to access location.
- The app tries one location lookup after its MCP tools connect. The first Windows location fix can take time; use **Refresh current location** on the Maps page to retry.
- Windows may deny location even though the app's own location-tool gate is enabled.
- Weather, place naming, and distance lookups also need internet access. Coordinates are sent to Open-Meteo for current-location weather and to OpenStreetMap for reverse geocoding.

## Weather, map, or image search fails

- Confirm the computer is online. These features use Open-Meteo, OpenStreetMap Nominatim, Openverse, and Wikimedia Commons.
- Provider throttling or outages can be temporary. Image search falls back from Openverse to Wikimedia Commons; if both fail, retry later.
- Place lookup returns straight-line distances only; it does not provide driving or walking directions.

## Run automated checks

From the project root:

```powershell
python -m unittest discover -s tests -v
python -m compileall -q assistant_app tests
python -m pip check
```

Tests use mocks and synthetic audio. They do not request real coordinates, record microphone audio, or play speech.
