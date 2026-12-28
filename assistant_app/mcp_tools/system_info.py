import os
import platform

import psutil


def _format_size(byte_count):
    return f"{byte_count / (1024 ** 3):.1f} GiB"


def _format_duration(seconds):
    minutes = int(seconds // 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours} h {minutes} min"
    return f"{minutes} min"


def _battery_status():
    try:
        battery = psutil.sensors_battery()
    except (NotImplementedError, OSError) as exc:
        return f"Battery: Unavailable ({type(exc).__name__})"
    if battery is None:
        return "Battery: Not detected"

    if battery.power_plugged is True:
        power_state = "plugged in"
    elif battery.power_plugged is False:
        power_state = "on battery"
    else:
        power_state = "power state unavailable"
    status = f"Battery: {battery.percent:.0f}% · {power_state}"
    if (
        battery.power_plugged is False
        and battery.secsleft is not None
        and battery.secsleft >= 0
    ):
        status += f" · estimated {_format_duration(battery.secsleft)} remaining"
    return status


def get_system_info() -> str:
    """Read OS, CPU, memory, storage, and battery metrics without personal data."""
    cpu_percent = psutil.cpu_percent(interval=0.25)
    cpu_frequency = psutil.cpu_freq()
    memory = psutil.virtual_memory()
    try:
        disk = psutil.disk_usage(os.path.abspath(os.sep))
        disk_line = (
            f"System drive: {_format_size(disk.free)} free / "
            f"{_format_size(disk.total)} total"
        )
    except OSError as exc:
        disk_line = f"System drive: Unavailable ({type(exc).__name__})"

    if cpu_frequency and cpu_frequency.current:
        frequency_line = f"CPU frequency: {cpu_frequency.current:.0f} MHz"
    else:
        frequency_line = "CPU frequency: Unavailable"

    return "\n".join(
        (
            f"Operating system: {platform.system()} {platform.release()}",
            f"Architecture: {platform.machine()}",
            f"Logical processors: {os.cpu_count() or 'unknown'}",
            f"CPU utilization: {cpu_percent:.1f}%",
            frequency_line,
            f"Memory: {_format_size(memory.used)} used / {_format_size(memory.total)} total "
            f"({memory.percent:.0f}% used)",
            disk_line,
            _battery_status(),
            f"Python version: {platform.python_version()}",
        )
    )
