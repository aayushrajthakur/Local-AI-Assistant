import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from assistant_app import settings
from assistant_app.ui import build_system_prompt


class AssistantNameSettingsTests(unittest.TestCase):
    def test_assistant_name_is_saved_and_restored(self):
        with tempfile.TemporaryDirectory() as directory:
            settings_file = Path(directory) / "settings.json"
            with patch.object(settings, "SETTINGS_FILE", settings_file):
                settings.save_settings(
                    "http://localhost:11434",
                    "model",
                    False,
                    "",
                    "  Nova   Assistant  ",
                )
                loaded = settings.load_settings()
        self.assertEqual(loaded["assistant_name"], "Nova Assistant")

    def test_older_settings_files_receive_the_default_name(self):
        with tempfile.TemporaryDirectory() as directory:
            settings_file = Path(directory) / "settings.json"
            settings_file.write_text(
                json.dumps({"url": "http://localhost:11434", "model": "model"}),
                encoding="utf-8",
            )
            with patch.object(settings, "SETTINGS_FILE", settings_file):
                loaded = settings.load_settings()
        self.assertEqual(loaded["assistant_name"], "Assistant")

    def test_system_prompt_includes_the_saved_assistant_name(self):
        prompt = build_system_prompt("Nova")
        self.assertIn('configured name is "Nova"', prompt)
        self.assertIn("When asked your name", prompt)


if __name__ == "__main__":
    unittest.main()
