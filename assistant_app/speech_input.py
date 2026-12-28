import math
import os
from functools import lru_cache


MODEL_SIZE = "small"
SAMPLE_RATE = 16_000
FRAME_DURATION_SECONDS = 0.1
END_SILENCE_SECONDS = 1.5
MAX_RECORDING_SECONDS = 30
SPEECH_RMS_THRESHOLD = 0.005


def _load_audio_capture():
    try:
        import numpy as np
        import sounddevice as sd
    except ImportError as exc:
        raise RuntimeError(
            "Local voice recognition dependencies are missing. "
            "Install them with: python -m pip install -r requirements.txt"
        ) from exc
    return np, sd


@lru_cache(maxsize=1)
def _load_model():
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            "Local Whisper is unavailable. Install it with: "
            "python -m pip install -r requirements.txt"
        ) from exc

    return WhisperModel(
        MODEL_SIZE,
        device="cpu",
        compute_type="int8",
        cpu_threads=max(1, min(os.cpu_count() or 1, 4)),
    )


def _record_microphone():
    """Capture speech until 1.5 seconds of silence or a 30-second limit."""
    np, sd = _load_audio_capture()
    try:
        device_info = sd.query_devices(kind="input")
        default_rate = int(round(device_info["default_samplerate"]))
    except sd.PortAudioError as exc:
        raise RuntimeError(f"Could not access the default microphone: {exc}") from exc
    if default_rate <= 0:
        raise RuntimeError("The default microphone reported an invalid sample rate.")
    try:
        sd.check_input_settings(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
        )
        input_rate = SAMPLE_RATE
    except sd.PortAudioError:
        input_rate = default_rate

    frame_size = max(1, round(input_rate * FRAME_DURATION_SECONDS))
    required_silence_frames = math.ceil(
        END_SILENCE_SECONDS * input_rate / frame_size
    )
    maximum_frames = math.ceil(
        MAX_RECORDING_SECONDS * input_rate / frame_size
    )
    frames = []
    speech_started = False
    consecutive_speech_frames = 0
    trailing_silence_frames = 0

    try:
        with sd.InputStream(
            samplerate=input_rate,
            channels=1,
            dtype="float32",
            blocksize=frame_size,
        ) as stream:
            for _ in range(maximum_frames):
                frame, overflowed = stream.read(frame_size)
                if overflowed:
                    raise RuntimeError(
                        "Microphone audio was interrupted. Try speaking again."
                    )
                frame = frame[:, 0].copy()
                frames.append(frame)
                rms = float(np.sqrt(np.mean(np.square(frame))))

                if rms >= SPEECH_RMS_THRESHOLD:
                    consecutive_speech_frames += 1
                    trailing_silence_frames = 0
                    if consecutive_speech_frames >= 2:
                        speech_started = True
                else:
                    consecutive_speech_frames = 0
                    if speech_started:
                        trailing_silence_frames += 1
                        if trailing_silence_frames >= required_silence_frames:
                            break
    except sd.PortAudioError as exc:
        raise RuntimeError(f"Microphone recording failed: {exc}") from exc

    if not speech_started:
        raise RuntimeError(
            "No speech was detected. Check your microphone and try again."
        )

    audio = np.concatenate(frames).astype(np.float32, copy=False)
    if input_rate != SAMPLE_RATE:
        target_length = round(audio.size * SAMPLE_RATE / input_rate)
        source_positions = np.arange(audio.size, dtype=np.float64)
        target_positions = (
            np.arange(target_length, dtype=np.float64) * input_rate / SAMPLE_RATE
        )
        audio = np.interp(target_positions, source_positions, audio).astype(
            np.float32
        )
    return audio


def recognize_speech(status_callback=None):
    """Transcribe one utterance locally with multilingual Whisper."""
    audio = _record_microphone()
    if status_callback:
        status_callback("Preparing local Whisper model; first use may take a while")
    model = _load_model()
    if status_callback:
        status_callback("Transcribing speech")
    segments, _info = model.transcribe(
        audio,
        language=None,
        beam_size=5,
        condition_on_previous_text=False,
    )
    transcript = "".join(segment.text for segment in segments).strip()
    if not transcript:
        raise RuntimeError(
            "Whisper could not recognize speech. Try speaking closer to the microphone."
        )
    return transcript
