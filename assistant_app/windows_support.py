import os
import shutil
from pathlib import Path


def find_powershell_executable():
    executable = shutil.which("powershell.exe")
    if executable:
        return executable
    system_root = os.environ.get("SystemRoot")
    if system_root:
        candidate = (
            Path(system_root)
            / "System32"
            / "WindowsPowerShell"
            / "v1.0"
            / "powershell.exe"
        )
        if candidate.is_file():
            return str(candidate)
    return None
