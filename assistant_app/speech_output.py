import base64
import json
import subprocess

from .windows_support import find_powershell_executable


POWERSHELL_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$synthesizer = $null
try {
    [Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
    [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
    Add-Type -AssemblyName System.Speech
    $synthesizer = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $request = ConvertFrom-Json -InputObject ([Console]::In.ReadToEnd())
    $text = [string]$request.text
    if ([string]::IsNullOrWhiteSpace($text)) {
        throw 'No speech text was provided.'
    }
    $synthesizer.Speak($text)
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
} finally {
    if ($null -ne $synthesizer) {
        $synthesizer.Dispose()
    }
}
"""


def speak_text(text):
    """Speak one utterance through Windows System.Speech."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("There is no text to speak.")
    executable = find_powershell_executable()
    if not executable:
        raise RuntimeError("Windows PowerShell is required for speech output.")

    encoded_script = base64.b64encode(
        POWERSHELL_SCRIPT.encode("utf-16le")
    ).decode("ascii")
    timeout = min(300, max(60, 30 + len(text) // 12))
    try:
        result = subprocess.run(
            [
                executable,
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-EncodedCommand",
                encoded_script,
            ],
            input=json.dumps({"text": text}, ensure_ascii=False),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Windows speech output timed out.") from exc
    except OSError as exc:
        raise RuntimeError(f"Could not start Windows speech output: {exc}") from exc
    if result.returncode:
        raise RuntimeError(
            result.stderr.strip() or "Windows speech synthesis failed."
        )
