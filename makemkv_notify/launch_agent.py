"""Installs the watcher as a launchd agent that starts at login."""

import os
import plistlib
import subprocess
import time
from pathlib import Path

LABEL = "local.makemkv-notify"
PLIST_PATH = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"
OUTPUT_PATH = Path.home() / "Library/Logs/makemkv-notify.log"
PROJECT_DIRECTORY = Path(__file__).resolve().parent.parent
DOMAIN = f"gui/{os.getuid()}"
SERVICE = f"{DOMAIN}/{LABEL}"
UNLOAD_TIMEOUT_SECONDS = 15


def build_plist() -> bytes:
    return plistlib.dumps(
        {
            "Label": LABEL,
            "ProgramArguments": ["/usr/bin/python3", "-m", "makemkv_notify", "run"],
            "WorkingDirectory": str(PROJECT_DIRECTORY),
            "RunAtLoad": True,
            "KeepAlive": True,
            "ThrottleInterval": 30,
            "StandardOutPath": str(OUTPUT_PATH),
            "StandardErrorPath": str(OUTPUT_PATH),
        }
    )


def install() -> None:
    _unload()
    PLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
    PLIST_PATH.write_bytes(build_plist())
    subprocess.run(["/bin/launchctl", "bootstrap", DOMAIN, str(PLIST_PATH)], check=True)


def uninstall() -> None:
    _unload()
    PLIST_PATH.unlink(missing_ok=True)


def _unload() -> None:
    if not _is_loaded():
        return
    subprocess.run(["/bin/launchctl", "bootout", SERVICE], check=True)
    # bootout can return before the service is gone, and bootstrap fails until it is.
    deadline = time.monotonic() + UNLOAD_TIMEOUT_SECONDS
    while _is_loaded():
        if time.monotonic() > deadline:
            raise TimeoutError(f"{SERVICE} did not stop")
        time.sleep(0.2)


def _is_loaded() -> bool:
    return (
        subprocess.run(
            ["/bin/launchctl", "print", SERVICE],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode
        == 0
    )
