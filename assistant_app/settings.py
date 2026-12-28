import json
from pathlib import Path


APP_DIR = Path(__file__).resolve().parent.parent
SETTINGS_FILE = APP_DIR / "settings.json"
DEFAULT_SETTINGS = {
    "url": "http://localhost:11434",
    "model": "qwen3.5:4b",
    "assistant_name": "Assistant",
    "voice": False,
    "weather_location": "",
}


def load_settings():
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return DEFAULT_SETTINGS.copy()
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Could not read {SETTINGS_FILE.name}: {exc}") from exc

    settings = DEFAULT_SETTINGS.copy()
    if isinstance(saved, dict):
        settings.update({key: saved[key] for key in settings if key in saved})
    settings["voice"] = bool(settings["voice"])
    assistant_name = settings["assistant_name"]
    if not isinstance(assistant_name, str):
        raise RuntimeError("The saved assistant name must be text.")
    settings["assistant_name"] = " ".join(assistant_name.split()) or "Assistant"
    return settings


def save_settings(url, model, voice, weather_location, assistant_name="Assistant"):
    data = {
        "url": url,
        "model": model,
        "assistant_name": " ".join(assistant_name.split()) or "Assistant",
        "voice": voice,
        "weather_location": weather_location,
    }
    try:
        SETTINGS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"Could not save {SETTINGS_FILE.name}: {exc}") from exc
