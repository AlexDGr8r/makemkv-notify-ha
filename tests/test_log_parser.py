import unittest

from makemkv_notify.log_parser import FAILED, PARTIAL, SUCCESS, LogParser

START = "005014:0000 Saving 2 titles into directory /Volumes/Media/movies/Alien (1979)"


def feed_all(*lines):
    parser = LogParser()
    return [result for result in map(parser.feed, lines) if result]


class LogParserTest(unittest.TestCase):
    def test_success_is_reported_once_despite_two_summary_messages(self):
        results = feed_all(
            START, "005005:0000 2 titles saved", "005036:0000 Copy complete. 2 titles saved."
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, SUCCESS)
        self.assertEqual(results[0].title, "Rip finished: Alien (1979)")
        self.assertEqual(
            results[0].message,
            "2 titles saved\nFolder: /Volumes/Media/movies/Alien (1979)",
        )

    def test_partial_failure_includes_last_error(self):
        [result] = feed_all(
            START,
            "002003:0000 Error 'MEDIUM ERROR' occurred while reading '/x' at offset '1'",
            "005037:0000 Copy complete. 1 titles saved, 1 failed.",
        )
        self.assertEqual(result.status, PARTIAL)
        self.assertIn("1 title saved, 1 failed", result.message)
        self.assertIn("MEDIUM ERROR", result.message)

    def test_no_saved_titles_is_a_failure(self):
        [result] = feed_all(START, "005004:0000 0 titles saved, 2 failed")
        self.assertEqual(result.status, FAILED)

    def test_recovered_read_error_is_not_mentioned_on_success(self):
        [result] = feed_all(START, "002003:0000 Error 'x'", "005005:0000 2 titles saved")
        self.assertNotIn("Error", result.message)

    def test_errors_do_not_leak_into_the_next_rip(self):
        results = feed_all(
            START,
            "002003:0000 Error 'first disc'",
            "005004:0000 0 titles saved, 1 failed",
            START,
            "005004:0000 0 titles saved, 1 failed",
        )
        self.assertIn("first disc", results[0].message)
        self.assertNotIn("first disc", results[1].message)

    def test_session_end_or_restart_during_a_rip_is_a_failure(self):
        for line in ("Application exited at today", "Debug log started at today"):
            with self.subTest(line):
                [result] = feed_all(START, line)
                self.assertEqual(result.status, FAILED)

    def test_messages_outside_a_rip_are_ignored(self):
        self.assertEqual(
            feed_all("005036:0000 Copy complete. 1 titles saved.", "Application exited at x"),
            [],
        )

    def test_directory_formats(self):
        for directory in (
            "file:///Volumes/Media/movies/Alien%20(1979)",
            "/Volumes/Media/movies/Alien (1979) using profile 'FLAC' from file 'a.xml'",
        ):
            with self.subTest(directory):
                [result] = feed_all(
                    f"005015:0000 Saving 1 titles into directory {directory}",
                    "005005:0000 1 titles saved",
                )
                self.assertEqual(result.title, "Rip finished: Alien (1979)")

    def test_codes_are_recognized_in_other_languages(self):
        [result] = feed_all(
            "005014:0000 1 Titel werden in Verzeichnis /x gespeichert",
            "005037:0000 Das Kopieren wurde abgeschlossen. 1 Titel wurden gesichert, 1 schlugen fehl.",
        )
        self.assertEqual(result.status, PARTIAL)

    def test_backup_results(self):
        start = '005072:0000 Backing up disc into folder "/Volumes/Media/backup/Alien"'
        for line, status in (
            ("005081:0000 Backup done.", SUCCESS),
            ("005080:0000 Backup failed.", FAILED),
            ("005082:0000 Backup done but 3 files failed hash check.", PARTIAL),
        ):
            with self.subTest(line):
                [result] = feed_all(start, line)
                self.assertEqual(result.status, status)
                self.assertTrue(result.title.endswith(": Alien"))
