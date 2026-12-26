import subprocess
import tempfile
import unittest
from pathlib import Path

from makemkv_notify.log_parser import FAILED, SUCCESS
from makemkv_notify.watcher import LOG_NAME, Watcher

START = "005014:0000 Saving 1 titles into directory file:///movies/{}\n"
DONE = "005005:0080 1 titles saved\n005036:0104 Copy complete. 1 titles saved.\n"


class FakeMakeMKV:
    """Opens the log like MakeMKV: truncating, never appending, and only once."""

    def __init__(self, home, pid):
        self.pid = pid
        self.running = True
        self.file = (home / LOG_NAME).open("w")
        self.inode = (home / LOG_NAME).stat().st_ino
        self.write("Debug log started at now , written by MakeMKV\n")

    def write(self, text):
        self.file.write(text)
        self.file.flush()

    def exit(self):
        self.file.close()
        self.running = False


class WatcherTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.logs = self.home / "logs"
        self.instances = []
        self.lookup_fails = False

    def start_instance(self):
        instance = FakeMakeMKV(self.home, pid=len(self.instances) + 1)
        self.instances.append(instance)
        self.addCleanup(instance.file.close)
        return instance

    def find_writers(self, directory):
        if self.lookup_fails:
            raise subprocess.TimeoutExpired("lsof", 15)
        writers = {}
        for path in directory.iterdir():
            for instance in self.instances:
                if instance.running and instance.inode == path.stat().st_ino:
                    writers.setdefault(path, set()).add(instance.pid)
        return writers

    def is_running(self, pid):
        return self.instances[pid - 1].running

    def watch(self):
        return Watcher(self.home, self.logs, self.find_writers, self.is_running)

    def assert_titles(self, watcher, *titles):
        self.assertEqual([result.title for result in watcher.poll()], list(titles))

    def test_later_instance_does_not_hide_results_of_an_earlier_one(self):
        watcher = self.watch()
        first = self.start_instance()
        watcher.poll()
        second = self.start_instance()
        watcher.poll()
        second.write("003025:0000 Title skipped\n" * 100 + START.format("B") + DONE)
        self.assert_titles(watcher, "Rip finished: B")
        first.write(START.format("A") + DONE)
        self.assert_titles(watcher, "Rip finished: A")
        second.write(START.format("C") + DONE)
        self.assert_titles(watcher, "Rip finished: C")
        self.assert_titles(watcher)

    def test_closing_an_idle_instance_does_not_affect_a_rip_in_another(self):
        watcher = self.watch()
        idle = self.start_instance()
        watcher.poll()
        ripping = self.start_instance()
        ripping.write(START.format("A"))
        watcher.poll()
        idle.write("Application exited at now\n")
        idle.exit()
        self.assert_titles(watcher)
        ripping.write(DONE)
        self.assert_titles(watcher, "Rip finished: A")

    def test_rips_finished_before_startup_are_not_reported(self):
        self.start_instance().write(START.format("Old") + DONE)
        self.assert_titles(self.watch())

    def test_rip_in_progress_survives_a_watcher_restart(self):
        instance = self.start_instance()
        instance.write(START.format("A"))
        self.watch()
        restarted = self.watch()
        instance.write(DONE)
        self.assert_titles(restarted, "Rip finished: A")

    def test_line_written_in_two_parts_is_read_whole(self):
        watcher = self.watch()
        instance = self.start_instance()
        instance.write(START.format("A") + DONE[:20])
        self.assert_titles(watcher)
        instance.write(DONE[20:])
        self.assertEqual([r.status for r in watcher.poll()], [SUCCESS])

    def test_crash_is_reported_once(self):
        watcher = self.watch()
        instance = self.start_instance()
        instance.write(START.format("A"))
        watcher.poll()
        instance.exit()
        self.assertEqual([r.status for r in watcher.poll()], [FAILED])
        self.assert_titles(watcher)

    def test_result_logged_just_before_exit_is_not_a_crash(self):
        watcher = self.watch()
        instance = self.start_instance()
        instance.write(START.format("A"))
        watcher.poll()
        instance.write(DONE)
        instance.exit()
        self.assertEqual([r.status for r in watcher.poll()], [SUCCESS])

    def test_failed_process_lookup_is_retried(self):
        watcher = self.watch()
        self.start_instance().write(START.format("A") + DONE)
        self.lookup_fails = True
        with self.assertLogs("makemkv_notify.watcher", "WARNING"):
            self.assert_titles(watcher)
        self.lookup_fails = False
        self.assert_titles(watcher, "Rip finished: A")

    def test_warns_when_instances_already_share_a_log(self):
        self.start_instance()
        self.start_instance()
        with self.assertLogs("makemkv_notify.watcher", "WARNING"):
            self.watch()
