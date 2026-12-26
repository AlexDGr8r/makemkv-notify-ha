"""Turns MakeMKV debug log lines into rip results.

Log lines look like ``005036:0000 Copy complete. 1 titles saved.``. The leading
message code identifies the event in every interface language, so events are
matched by code and never by their text.
"""

import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Optional
from urllib.parse import unquote

MESSAGE_LINE = re.compile(r"^(\d{6}):[0-9a-fA-F]{4} (.*)$")
SESSION_START_PREFIX = "Debug log started at "
SESSION_END_PREFIX = "Application exited at "

SAVE_STARTED = {5014, 5015}
BACKUP_STARTED = {5072}
# MakeMKV may log a short summary, a "Copy complete" message, or both. The first
# one ends the rip and any later one is ignored because no rip is active.
SAVE_FINISHED = {5004, 5005, 5036, 5037}
BACKUP_SUCCEEDED = {5070, 5081}
BACKUP_FAILED = {5069, 5080}
BACKUP_HASH_MISMATCH = {5079, 5082}
# Read error, write error, file creation error, too many hash check errors.
ERROR_DETAILS = {2003, 2018, 2019, 5077}

SUCCESS = "success"
PARTIAL = "partial"
FAILED = "failed"

TITLES = {
    SUCCESS: "Rip finished",
    PARTIAL: "Rip finished with errors",
    FAILED: "Rip failed",
}


@dataclass(frozen=True)
class RipResult:
    status: str
    title: str
    message: str


@dataclass
class ActiveRip:
    directory: Optional[str]
    last_error: Optional[str] = None


class LogParser:
    """Tracks the rip in progress in one MakeMKV instance's log."""

    def __init__(self) -> None:
        self.active: Optional[ActiveRip] = None

    def feed(self, line: str) -> Optional[RipResult]:
        """Process one log line and return a result if it ends a rip."""
        if line.startswith((SESSION_START_PREFIX, SESSION_END_PREFIX)):
            return self.interrupt()

        match = MESSAGE_LINE.match(line)
        if not match:
            return None
        code, text = int(match.group(1)), match.group(2)

        if code in SAVE_STARTED or code in BACKUP_STARTED:
            self.active = ActiveRip(_find_directory(text))
            return None
        if self.active is None:
            return None
        if code in ERROR_DETAILS:
            self.active.last_error = text
            return None
        if code in SAVE_FINISHED:
            return self._finish(*_summarize_save(text))
        if code in BACKUP_SUCCEEDED:
            return self._finish(SUCCESS, "Backup done")
        if code in BACKUP_FAILED:
            return self._finish(FAILED, "Backup failed")
        if code in BACKUP_HASH_MISMATCH:
            return self._finish(PARTIAL, text)
        return None

    def interrupt(self) -> Optional[RipResult]:
        """End the active rip, if any, because MakeMKV stopped before finishing it."""
        if self.active is None:
            return None
        return self._finish(FAILED, "MakeMKV exited before the rip finished")

    def _finish(self, status: str, summary: str) -> RipResult:
        rip, self.active = self.active, None
        title = TITLES[status]
        details = [summary]
        if rip.directory:
            title += f": {PurePosixPath(rip.directory).name}"
            details.append(f"Folder: {rip.directory}")
        if status != SUCCESS and rip.last_error:
            details.append(f"Last error: {rip.last_error}")
        return RipResult(status, title, "\n".join(details))


def _summarize_save(text: str) -> "tuple[str, str]":
    counts = [int(number) for number in re.findall(r"\d+", text)]
    saved = counts[0] if counts else 0
    failed = counts[1] if len(counts) > 1 else 0
    summary = f"{saved} {'title' if saved == 1 else 'titles'} saved"
    if failed:
        summary += f", {failed} failed"
    if saved == 0:
        return FAILED, summary
    return (PARTIAL if failed else SUCCESS), summary


def _find_directory(text: str) -> Optional[str]:
    """Extract the output directory, which MakeMKV writes as a path or a file URL."""
    match = re.search(r"(file://)?(/.*)", text)
    if not match:
        return None
    is_url, path = match.groups()
    path = path.split(" using profile '")[0].rstrip("\"'/ ")
    return (unquote(path) if is_url else path) or None
