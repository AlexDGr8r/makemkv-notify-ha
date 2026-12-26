import tempfile
import unittest
from pathlib import Path

from makemkv_notify.config import ConfigError, is_debug_logging_enabled, load_webhook_url


class ConfigTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "file"

    def test_valid_url(self):
        url = "http://homeassistant.local:8123/api/webhook/abc"
        self.path.write_text(f'{{"webhook_url": "{url}"}}')
        self.assertEqual(load_webhook_url(self.path), url)

    def test_invalid_config(self):
        with self.assertRaises(ConfigError):
            load_webhook_url(self.path)
        for text in (
            "not json",
            "[]",
            "{}",
            '{"webhook_url": 1}',
            '{"webhook_url": "homeassistant.local:8123/api/webhook/abc"}',
            '{"webhook_url": "http://homeassistant.local:8123/"}',
        ):
            with self.subTest(text):
                self.path.write_text(text)
                with self.assertRaises(ConfigError):
                    load_webhook_url(self.path)

    def test_debug_logging_setting(self):
        self.assertFalse(is_debug_logging_enabled(self.path))
        self.path.write_text('app_ShowDebug = "0"\n')
        self.assertFalse(is_debug_logging_enabled(self.path))
        self.path.write_text('app_Java = ""\napp_ShowDebug = "1"\n')
        self.assertTrue(is_debug_logging_enabled(self.path))
