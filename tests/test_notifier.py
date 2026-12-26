import json
import logging
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from makemkv_notify.log_parser import SUCCESS, RipResult
from makemkv_notify.notifier import (
    MAX_ATTEMPTS,
    RETRY_INTERVAL_SECONDS,
    Notifier,
    send_to_home_assistant,
)

RESULT = RipResult(SUCCESS, "Rip finished: Amélie", "1 title saved")


class NotifierTest(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.now = 0
        self.online = False
        self.attempts = 0
        self.fallbacks = []
        self.notifier = Notifier(
            self.send, lambda *text: self.fallbacks.append(text), lambda: self.now
        )

    def send(self, result):
        self.attempts += 1
        if not self.online:
            raise ConnectionRefusedError

    def test_retries_until_delivered_and_falls_back_once(self):
        self.notifier.add(RESULT)
        self.notifier.deliver_due()
        self.notifier.deliver_due()
        self.assertEqual(self.attempts, 1)
        self.now += RETRY_INTERVAL_SECONDS
        self.notifier.deliver_due()
        self.online = True
        self.now += RETRY_INTERVAL_SECONDS
        self.notifier.deliver_due()
        self.now += RETRY_INTERVAL_SECONDS
        self.notifier.deliver_due()
        self.assertEqual(self.attempts, 3)
        self.assertEqual(self.fallbacks, [(RESULT.title, RESULT.message)])

    def test_gives_up_eventually(self):
        self.notifier.add(RESULT)
        for _ in range(MAX_ATTEMPTS + 5):
            self.notifier.deliver_due()
            self.now += RETRY_INTERVAL_SECONDS
        self.assertEqual(self.attempts, MAX_ATTEMPTS)


class HomeAssistantRequestTest(unittest.TestCase):
    def test_posts_json(self):
        received = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                received.append((self.path, self.headers["Content-Type"], json.loads(body)))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.handle_request)
        thread.start()
        send_to_home_assistant(
            f"http://127.0.0.1:{server.server_port}/api/webhook/abc", RESULT
        )
        thread.join()
        self.assertEqual(
            received,
            [
                (
                    "/api/webhook/abc",
                    "application/json",
                    {
                        "status": SUCCESS,
                        "title": "Rip finished: Amélie",
                        "message": "1 title saved",
                    },
                )
            ],
        )
