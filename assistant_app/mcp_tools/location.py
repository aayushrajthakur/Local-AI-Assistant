import base64
import json
import subprocess

from ..windows_support import find_powershell_executable


LOCATION_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$watcher = $null
try {
    Add-Type -AssemblyName System.Device
    $watcher = New-Object System.Device.Location.GeoCoordinateWatcher
    $watcher.Start()
    $deadline = [DateTime]::UtcNow.AddSeconds(18)
    $position = $null
    while ([DateTime]::UtcNow -lt $deadline) {
        if ($watcher.Status -eq 'Disabled') {
            throw 'Windows Location is disabled. Turn on Location services and allow desktop apps.'
        }
        if ($watcher.Status -eq 'Ready') {
            $candidate = $watcher.Position.Location
            if ($null -ne $candidate -and -not $candidate.IsUnknown) {
                $position = $candidate
                break
            }
        }
        Start-Sleep -Milliseconds 250
    }
    if ($null -eq $position -and $watcher.Status -ne 'Ready') {
        throw "Windows Location is unavailable (status: $($watcher.Status)). Turn on Location services and allow desktop apps."
    }
    if ($null -eq $position) {
        throw 'Windows Location became ready but did not provide a position within 18 seconds. Try refreshing after Location services finish initializing.'
    }
    $report = @{
        latitude = [double]$position.Latitude
        longitude = [double]$position.Longitude
        accuracy_meters = [double]$position.HorizontalAccuracy
    }
    [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
    [Console]::Write(($report | ConvertTo-Json -Compress))
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
} finally {
    if ($null -ne $watcher) {
        $watcher.Stop()
    }
}
"""


class LocationUnavailableError(RuntimeError):
    """Current location could not be read from Windows Location services."""


def get_current_coordinates():
    """Read one location fix from Windows after the app's consent gate."""
    executable = find_powershell_executable()
    if not executable:
        raise LocationUnavailableError(
            "Windows PowerShell is required to access Windows Location services."
        )
    encoded_script = base64.b64encode(
        LOCATION_SCRIPT.encode("utf-16le")
    ).decode("ascii")
    try:
        result = subprocess.run(
            [
                executable,
                "-NoProfile",
                "-NonInteractive",
                "-EncodedCommand",
                encoded_script,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise LocationUnavailableError(
            "Windows Location timed out. Check Location services and try again."
        ) from exc
    except OSError as exc:
        raise LocationUnavailableError(
            f"Could not start Windows Location: {exc}"
        ) from exc

    if result.returncode:
        raise LocationUnavailableError(
            result.stderr.strip()
            or "Windows Location could not determine your position."
        )
    try:
        report = json.loads(result.stdout)
        latitude = float(report["latitude"])
        longitude = float(report["longitude"])
        accuracy = float(report["accuracy_meters"])
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise LocationUnavailableError(
            "Windows Location returned an invalid position."
        ) from exc
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise LocationUnavailableError(
            "Windows Location returned coordinates outside valid ranges."
        )
    return {
        "latitude": latitude,
        "longitude": longitude,
        "accuracy_meters": accuracy,
    }


def get_current_location() -> str:
    """Describe the current location after user consent in the desktop app."""
    coordinates = get_current_coordinates()
    from .maps import MapDataError, reverse_geocode

    try:
        place = reverse_geocode(
            coordinates["latitude"],
            coordinates["longitude"],
        )
        place_description = place["display_name"]
    except MapDataError as exc:
        place_description = f"Place name unavailable ({exc})"
    return (
        f"Current location: {place_description}\n"
        f"Coordinates: {coordinates['latitude']:.5f}, "
        f"{coordinates['longitude']:.5f}\n"
        f"Location accuracy: approximately {coordinates['accuracy_meters']:.0f} m\n"
        "Place lookup: OpenStreetMap"
    )
