import json
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from assistant_app.speech_output import speak_text


class SpeechOutputTests(unittest.TestCase):
    @patch(
        "assistant_app.speech_output.find_powershell_executable",
        return_value="powershell.exe",
    )
    @patch(
        "assistant_app.speech_output.subprocess.run",
        return_value=SimpleNamespace(returncode=0, stdout="", stderr=""),
    )
    def test_sends_utterance_to_windows_speech_synthesis(self, run_process, _find):
        speak_text("Hello there")
        arguments = run_process.call_args
        self.assertEqual(
            json.loads(arguments.kwargs["input"]),
            {"text": "Hello there"},
        )
        command = arguments.args[0]
        self.assertIn("-NoLogo", command)
        self.assertIn("-EncodedCommand", command)
        self.assertGreaterEqual(arguments.kwargs["timeout"], 60)

    @patch(
        "assistant_app.speech_output.find_powershell_executable",
        return_value="powershell.exe",
    )
    @patch(
        "assistant_app.speech_output.subprocess.run",
        return_value=SimpleNamespace(
            returncode=1,
            stdout="",
            stderr="No default voice is installed.",
        ),
    )
    def test_surfaces_windows_speech_errors(self, _run, _find):
        with self.assertRaisesRegex(RuntimeError, "No default voice"):
            speak_text("Hello there")

    @patch(
        "assistant_app.speech_output.find_powershell_executable",
        return_value="powershell.exe",
    )
    @patch(
        "assistant_app.speech_output.subprocess.run",
        side_effect=subprocess.TimeoutExpired("powershell.exe", 60),
    )
    def test_reports_synthesis_timeout(self, _run, _find):
        with self.assertRaisesRegex(RuntimeError, "timed out"):
            speak_text("Hello there")


if __name__ == "__main__":
    unittest.main()
