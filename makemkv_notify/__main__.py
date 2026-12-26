import argparse
import logging
import sys
import time
from pathlib import Path

from . import launch_agent
from .config import ConfigError, is_debug_logging_enabled, load_webhook_url
from .log_parser import SUCCESS, RipResult
from .notifier import DELIVERY_ERRORS, Notifier, check_home_assistant, send_to_home_assistant
from .watcher import Watcher

# Short, because two instances started within one interval share a log.
POLL_INTERVAL_SECONDS = 1
INSTANCE_LOG_DIRECTORY = Path.home() / "Library/Logs/makemkv-notify"

log = logging.getLogger("makemkv_notify")


def run(webhook_url: str) -> None:
    warn_if_debug_logging_is_off()
    # Checking at startup makes macOS ask for local network access during setup
    # instead of when the first rip ends.
    try:
        check_home_assistant(webhook_url)
        log.info("Home Assistant is reachable")
    except DELIVERY_ERRORS as error:
        log.warning("Home Assistant is not reachable: %s", error)

    watcher = Watcher(Path.home(), INSTANCE_LOG_DIRECTORY)
    notifier = Notifier(lambda result: send_to_home_assistant(webhook_url, result))
    log.info("Watching for MakeMKV rips")
    while True:
        for result in watcher.poll():
            notifier.add(result)
        notifier.deliver_due()
        time.sleep(POLL_INTERVAL_SECONDS)


def send_test(webhook_url: str) -> None:
    send_to_home_assistant(
        webhook_url,
        RipResult(SUCCESS, "MakeMKV test", "Notifications from makemkv-notify work"),
    )
    print("Sent. If nothing arrives, check the webhook ID and the automation:")
    print("Home Assistant accepts requests for unknown webhook IDs without an error.")


def warn_if_debug_logging_is_off() -> None:
    if not is_debug_logging_enabled():
        log.warning(
            'MakeMKV debug logging appears to be off. Enable "Log debug messages" in '
            "its preferences and restart MakeMKV, or no rip will be detected."
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="makemkv_notify",
        description="Send a Home Assistant notification when a MakeMKV rip ends.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run", help="watch for rips in the foreground")
    commands.add_parser("test", help="send a test notification")
    commands.add_parser("install", help="start the watcher now and at every login")
    commands.add_parser("uninstall", help="stop the watcher and remove it from login")
    command = parser.parse_args().command

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        if command == "run":
            run(load_webhook_url())
        elif command == "test":
            send_test(load_webhook_url())
        elif command == "install":
            load_webhook_url()
            warn_if_debug_logging_is_off()
            launch_agent.install()
            print(f"Installed. Output goes to {launch_agent.OUTPUT_PATH}")
        else:
            launch_agent.uninstall()
            print("Uninstalled.")
    except ConfigError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        return 1
    except DELIVERY_ERRORS as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
