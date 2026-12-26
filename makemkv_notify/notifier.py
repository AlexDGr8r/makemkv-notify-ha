"""Delivers rip results to Home Assistant, with a macOS notification as fallback."""

import http.client
import json
import logging
import subprocess
import time
import urllib.request
from dataclasses import asdict, dataclass
from typing import Callable, List

from .log_parser import RipResult

REQUEST_TIMEOUT_SECONDS = 10
RETRY_INTERVAL_SECONDS = 60
MAX_ATTEMPTS = 120

# HTTPException covers malformed replies, which are not OSErrors.
DELIVERY_ERRORS = (OSError, http.client.HTTPException)

log = logging.getLogger(__name__)


def send_to_home_assistant(webhook_url: str, result: RipResult) -> None:
    request = urllib.request.Request(
        webhook_url,
        data=json.dumps(asdict(result)).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS):
        pass


def check_home_assistant(webhook_url: str) -> None:
    """Raise one of DELIVERY_ERRORS if Home Assistant is unreachable.

    Home Assistant answers HEAD requests to a webhook without triggering it.
    """
    request = urllib.request.Request(webhook_url, method="HEAD")
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS):
        pass


def show_mac_notification(title: str, message: str) -> None:
    # Text is passed as arguments so that quotes in it cannot alter the script.
    script = (
        "on run argv\n"
        "display notification (item 2 of argv) with title (item 1 of argv)\n"
        "end run"
    )
    completed = subprocess.run(["/usr/bin/osascript", "-e", script, title, message])
    if completed.returncode != 0:
        log.error("Could not show a macOS notification")


@dataclass
class PendingDelivery:
    result: RipResult
    attempts: int = 0
    next_attempt: float = 0.0


class Notifier:
    """Queues results so that an outage delays notifications but not log watching."""

    def __init__(
        self,
        send: Callable[[RipResult], None],
        fallback: Callable[[str, str], None] = show_mac_notification,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._send = send
        self._fallback = fallback
        self._clock = clock
        self._pending: List[PendingDelivery] = []

    def add(self, result: RipResult) -> None:
        log.info("%s | %s", result.title, result.message.replace("\n", " | "))
        self._pending.append(PendingDelivery(result, next_attempt=self._clock()))

    def deliver_due(self) -> None:
        self._pending = [
            delivery for delivery in self._pending if not self._is_settled(delivery)
        ]

    def _is_settled(self, delivery: PendingDelivery) -> bool:
        if self._clock() < delivery.next_attempt:
            return False
        delivery.attempts += 1
        try:
            self._send(delivery.result)
            return True
        except DELIVERY_ERRORS as error:
            log.warning("Home Assistant attempt %d failed: %s", delivery.attempts, error)
        if delivery.attempts == 1:
            self._fallback(delivery.result.title, delivery.result.message)
        if delivery.attempts == MAX_ATTEMPTS:
            log.error("Giving up on notifying Home Assistant: %s", delivery.result.title)
            return True
        delivery.next_attempt = self._clock() + RETRY_INTERVAL_SECONDS
        return False
