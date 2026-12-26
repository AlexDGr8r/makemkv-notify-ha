"""Follows the debug log of every MakeMKV instance and reports rip results.

On macOS every MakeMKV instance opens the same ~/MakeMKV_log.txt and writes at its
own position, so instances overwrite each other's lines. MakeMKV opens the log once,
at startup, and keeps it open. Moving the file therefore leaves the running instance
writing to the moved file and makes the next instance create a new one, which gives
each instance a log of its own.
"""

import logging
import os
import subprocess
import time
from pathlib import Path
from typing import Callable, Dict, List, Set

from .log_parser import LogParser, RipResult

LOG_NAME = "MakeMKV_log.txt"

log = logging.getLogger(__name__)


def find_log_writers(directory: Path) -> Dict[Path, Set[int]]:
    """Map each log in the directory that MakeMKV holds open to the writing PIDs."""
    output = subprocess.run(
        ["/usr/sbin/lsof", "-nPw", "-a", "-c", "makemkv", "-d", "0-999", "-Fpn"],
        stdout=subprocess.PIPE,
        timeout=15,
    ).stdout.decode("utf-8", errors="replace")
    # lsof reports paths with symbolic links resolved.
    resolved_directory = directory.resolve()
    writers: Dict[Path, Set[int]] = {}
    pid = 0
    for line in output.splitlines():
        field, value = line[:1], line[1:]
        if field == "p":
            pid = int(value)
        elif field == "n" and Path(value).parent == resolved_directory:
            writers.setdefault(directory / Path(value).name, set()).add(pid)
    return writers


def process_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class LogFollower:
    """Reads new lines from one instance's log until that instance exits."""

    def __init__(
        self, path: Path, writers: Set[int], is_running: Callable[[int], bool]
    ) -> None:
        self.path = path
        self._writers = writers
        self._is_running = is_running
        self._parser = LogParser()
        self._offset = 0
        self._partial_line = b""
        self.finished = False

    def poll(self) -> List[RipResult]:
        # Liveness is sampled before reading, so a result logged just before the
        # process exits is read first and is not mistaken for a crash.
        self.finished = not any(map(self._is_running, self._writers))
        results = [self._parser.feed(line) for line in self._read_new_lines()]
        if self.finished:
            results.append(self._parser.interrupt())
        return [result for result in results if result is not None]

    def _read_new_lines(self) -> List[str]:
        with self.path.open("rb") as file:
            file.seek(self._offset)
            data = file.read()
        self._offset += len(data)
        *lines, self._partial_line = (self._partial_line + data).split(b"\n")
        return [line.decode("utf-8", errors="replace").rstrip("\r") for line in lines]


class Watcher:
    """Gives every MakeMKV instance its own log and follows all of them."""

    def __init__(
        self,
        source_directory: Path,
        log_directory: Path,
        find_writers: Callable[[Path], Dict[Path, Set[int]]] = find_log_writers,
        is_running: Callable[[int], bool] = process_exists,
    ) -> None:
        self._source = source_directory / LOG_NAME
        self._log_directory = log_directory
        self._find_writers = find_writers
        self._is_running = is_running
        self._followers: List[LogFollower] = []
        self._has_unmatched_logs = False

        log_directory.mkdir(parents=True, exist_ok=True)
        self._move_new_log()
        self._follow(self._find_writers(log_directory))
        # Rips that ended before startup are old news, so their results are
        # dropped. A rip still in progress stays active and is reported later.
        self._poll_followers()

    def poll(self) -> List[RipResult]:
        if self._move_new_log():
            self._has_unmatched_logs = True
        if self._has_unmatched_logs:
            try:
                self._follow(self._find_writers(self._log_directory))
                self._has_unmatched_logs = False
            except subprocess.TimeoutExpired:
                log.warning("Timed out looking for MakeMKV processes; trying again")
        return self._poll_followers()

    def _move_new_log(self) -> bool:
        target = self._log_directory / f"MakeMKV_{time.time_ns()}.txt"
        try:
            self._source.rename(target)
        except FileNotFoundError:
            return False
        return True

    def _follow(self, writers: Dict[Path, Set[int]]) -> None:
        followed = {follower.path for follower in self._followers}
        for path, pids in writers.items():
            if path in followed:
                continue
            log.info("Following %s", path)
            if len(pids) > 1:
                log.warning(
                    "%d MakeMKV instances share %s, so results may be missed until "
                    "they are restarted one at a time",
                    len(pids),
                    path,
                )
            self._followers.append(LogFollower(path, pids, self._is_running))

    def _poll_followers(self) -> List[RipResult]:
        results = [result for follower in self._followers for result in follower.poll()]
        self._followers = [f for f in self._followers if not f.finished]
        return results
