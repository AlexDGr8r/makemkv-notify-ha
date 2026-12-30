# makemkv-notify-ha

Sends a phone notification through [Home Assistant](https://www.home-assistant.io/) when a [MakeMKV](https://www.makemkv.com/) rip or disc backup finishes, partly fails, fails, or is cut short because MakeMKV exited. MakeMKV is used as normal, and any number of instances can run at once.

It only reads and moves MakeMKV's log files. It does not rip, decrypt, or control MakeMKV. This is an unofficial project, not affiliated with MakeMKV or Home Assistant.

**Status:** a personal tool for macOS, used on one Apple Silicon Mac with MakeMKV 2.1.0. Success notifications are proven on real rips, but failure and crash notifications have only been tested with simulated logs.

## Why

Ripping a disc can take hours, and MakeMKV has no built-in way to alert a phone when it is done. This project fills that gap while staying as local as possible: the watcher runs on the Mac and talks only to your own Home Assistant server. There is no separate notification service to sign up for and no extra account or API key.

The last step depends on Home Assistant's companion app, which normally delivers notifications through Apple's or Google's push service. The app's [local push](https://companion.home-assistant.io/docs/notifications/notification-local/) option can avoid that while the phone is on the home network.

## How it works

With debug logging on, MakeMKV writes its messages to `~/MakeMKV_log.txt`. On macOS all instances write to that same file and overwrite each other's lines. MakeMKV opens the file only once, at startup, so a background process moves it to `~/Library/Logs/makemkv-notify/` as soon as it appears. The running instance keeps writing to the moved file, and the next instance creates a new one.

The background process reads new lines from each instance's file every second, recognizes the start and end of a rip by MakeMKV's numeric message codes, and posts the result to a Home Assistant webhook. An automation there forwards it to the phone.

If Home Assistant cannot be reached, the result is shown as a macOS notification and delivery is retried every minute for two hours.

| Module | Responsibility |
|---|---|
| `log_parser.py` | Turns log lines into rip results |
| `watcher.py` | Separates and follows the instances' logs, and detects crashes |
| `notifier.py` | Delivers results, with retries and the macOS fallback |
| `launch_agent.py` | Installs and removes the login item |
| `config.py` | Loads and validates settings |

## Prerequisites

- macOS with the Xcode command line tools, which provide `/usr/bin/python3` (3.9 or later). There are no other dependencies.
- MakeMKV
- Home Assistant reachable from the Mac, and its companion app on the phone

## Setup

Download the project and open its folder:

```bash
git clone https://github.com/AlexDGr8r/makemkv-notify-ha.git
```

```bash
cd makemkv-notify-ha
```

1. **Turn on MakeMKV's log.** When no rip is running, enable *Log debug messages* in MakeMKV's preferences, then quit and reopen every instance. The setting only takes effect at startup.

2. **Create a webhook ID.** Anyone on the network who knows it can trigger the notification, so use a random value:

   ```bash
   openssl rand -hex 32
   ```

3. **Add the automation.** In Home Assistant, create an automation, choose *Edit in YAML*, paste [`home-assistant/automation.yaml`](home-assistant/automation.yaml), and replace the two `REPLACE_WITH_` placeholders.

4. **Create the configuration** at `~/.config/makemkv-notify/config.json`:

   ```json
   {
     "webhook_url": "http://homeassistant.local:8123/api/webhook/<webhook-id>"
   }
   ```

   Make the file readable only by you, because it contains the webhook ID:

   ```bash
   chmod 600 ~/.config/makemkv-notify/config.json
   ```

5. **Send a test notification** from the project folder:

   ```bash
   python3 -m makemkv_notify test
   ```

6. **Install the watcher** so it runs now and at every login:

   ```bash
   python3 -m makemkv_notify install
   ```

   Allow local network access if macOS asks. The login item points at the project folder, so run `install` again after moving it.

## Usage

| Command | Effect |
|---|---|
| `python3 -m makemkv_notify run` | Watch in the foreground |
| `python3 -m makemkv_notify test` | Send a test notification |
| `python3 -m makemkv_notify install` | Install or restart the background watcher |
| `python3 -m makemkv_notify uninstall` | Stop and remove the background watcher |

Run `install` again after changing the code or configuration.

## Troubleshooting

The background watcher writes to `~/Library/Logs/makemkv-notify.log`.

- **The test reports success but nothing arrives:** Home Assistant accepts requests for unknown webhook IDs, so compare the ID in both places and check that the automation is enabled.
- **The test works but the watcher logs "not reachable":** allow Python under *System Settings > Privacy & Security > Local Network*.
- **Rips are not detected:** starting MakeMKV should add a "Following" line to the watcher's log. If it does not, repeat step 1.
- **The watcher logs that instances share a log:** quit those instances and start them again a few seconds apart.

## Limitations

- Instances started within a second of each other, or before the watcher, share a log, and their results may be missed.
- MakeMKV's logs are kept in `~/Library/Logs/makemkv-notify/` and are never deleted. Logs of instances that have exited can be removed at any time.
- Rips that end while the watcher is not running are not reported.
- Failing to open or scan a disc is not reported, because no rip has started.
- A rip that is waiting on a MakeMKV prompt, such as an overwrite confirmation, or that has stalled is not reported.
- Folder names are read correctly only when MakeMKV's interface is in English. Results are detected in every language.

## Tests

```bash
python3 -m unittest
```

## License

[MIT](LICENSE)
