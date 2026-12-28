import math
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from assistant_app import speech_input


class SpeechInputTests(unittest.TestCase):
    def test_transcribes_with_multilingual_whisper_and_automatic_language(self):
        class FakeModel:
            def __init__(self):
                self.options = None

            def transcribe(self, audio, **options):
                self.options = options
                self.audio = audio
                return iter(
                    [
                        SimpleNamespace(text=" Find my current "),
                        SimpleNamespace(text="location."),
                    ]
                ), SimpleNamespace(language="en")

        model = FakeModel()
        audio = np.zeros(16000, dtype=np.float32)
        statuses = []
        with (
            patch.object(speech_input, "_record_microphone", return_value=audio),
            patch.object(speech_input, "_load_model", return_value=model),
        ):
            result = speech_input.recognize_speech(status_callback=statuses.append)

        self.assertEqual(result, "Find my current location.")
        self.assertEqual(
            statuses,
            [
                "Preparing local Whisper model; first use may take a while",
                "Transcribing speech",
            ],
        )
        self.assertIsNone(model.options["language"])
        self.assertEqual(model.options["beam_size"], 5)
        self.assertFalse(model.options["condition_on_previous_text"])
        self.assertIs(model.audio, audio)

    def test_raises_if_whisper_returns_no_transcript(self):
        class FakeModel:
            @staticmethod
            def transcribe(_audio, **_options):
                return iter(()), SimpleNamespace(language=None)

        with (
            patch.object(
                speech_input,
                "_record_microphone",
                return_value=np.zeros(16000, dtype=np.float32),
            ),
            patch.object(speech_input, "_load_model", return_value=FakeModel()),
        ):
            with self.assertRaisesRegex(RuntimeError, "could not recognize speech"):
                speech_input.recognize_speech()

    def test_microphone_capture_stops_after_sustained_silence(self):
        query_kinds = []

        class FakeStream:
            def __init__(self):
                self.read_count = 0

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, frame_size):
                self.read_count += 1
                amplitude = 0.1 if self.read_count <= 3 else 0.0
                frame = np.full((frame_size, 1), amplitude, dtype=np.float32)
                return frame, False

        stream = FakeStream()

        class FakeSoundDevice:
            class PortAudioError(Exception):
                pass

            @staticmethod
            def query_devices(*, kind):
                query_kinds.append(kind)
                return {"default_samplerate": 44100}

            @staticmethod
            def check_input_settings(**_options):
                raise FakeSoundDevice.PortAudioError("unsupported sample rate")

            @staticmethod
            def InputStream(**_options):
                return stream

        with patch.object(
            speech_input,
            "_load_audio_capture",
            return_value=(np, FakeSoundDevice),
        ):
            audio = speech_input._record_microphone()

        silence_frames = math.ceil(
            speech_input.END_SILENCE_SECONDS / speech_input.FRAME_DURATION_SECONDS
        )
        self.assertEqual(stream.read_count, 3 + silence_frames)
        self.assertEqual(query_kinds, ["input"])
        self.assertGreater(float(np.max(audio)), 0)
        self.assertEqual(
            audio.size,
            round(stream.read_count * 4410 * speech_input.SAMPLE_RATE / 44100),
        )

    def test_no_speech_is_reported_after_recording_limit(self):
        class FakeStream:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            @staticmethod
            def read(frame_size):
                return np.zeros((frame_size, 1), dtype=np.float32), False

        class FakeSoundDevice:
            class PortAudioError(Exception):
                pass

            @staticmethod
            def query_devices(*, kind):
                return {"default_samplerate": 16000}

            @staticmethod
            def check_input_settings(**_options):
                return None

            @staticmethod
            def InputStream(**_options):
                return FakeStream()

        with (
            patch.object(speech_input, "MAX_RECORDING_SECONDS", 0.2),
            patch.object(
                speech_input,
                "_load_audio_capture",
                return_value=(np, FakeSoundDevice),
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "No speech was detected"):
                speech_input._record_microphone()


if __name__ == "__main__":
    unittest.main()
