import io  # Capture terminal output without writing to the real console.
import os  # Test the standard NO_COLOR setting.
import unittest  # Standard-library test runner.
from unittest.mock import patch  # Replace the terminal stream and environment temporarily.

from utils.logger import configure_logging, logger, test_index  # Actual shared logging.


class Terminal(io.StringIO):  # A fake terminal that supports ANSI colors.
    def isatty(self) -> bool:  # Real terminals return True here.
        return True  # Distinguish this stream from a pipe or redirected file.


class LoggerTests(unittest.TestCase):  # Check colors, verbosity, and handler replacement.
    def tearDown(self) -> None:  # Leave no logger pointing to a test stream.
        logger.handlers.clear()  # The CLI will configure its own handler on the next run.

    def test_terminal_uses_distinct_severity_colors(self) -> None:  # Human-readable status colors.
        output = Terminal()  # Simulate an interactive terminal.
        with patch("sys.stderr", output), patch.dict(os.environ):  # Restore state afterward.
            os.environ.pop("NO_COLOR", None)  # This test explicitly enables terminal colors.
            configure_logging()  # Apply the real configuration.
            logger.info("Starting")  # Cyan progress.
            logger.info("Passed", extra={"passed": True})  # Green passed answer.
            logger.warning("Partial")  # Yellow unresolved answer.
            logger.error("API error")  # Red operational failure.
        text = output.getvalue()  # Inspect emitted ANSI codes and visible labels.
        for code in ("36", "32", "33", "31"):  # Cyan, green, yellow, and red.
            self.assertIn(f"\x1b[{code}m", text)  # Each severity has its expected color.
        self.assertIn("INFO", text)  # Standard levels work without extra logging packages.

    def test_fixed_index_is_in_header(self) -> None:  # Every step keeps the same test identity.
        output = io.StringIO()  # Inspect the visible log format.
        token = test_index.set("17/126")  # One fixed job index.
        try:  # Restore the original context even if an assertion fails.
            with patch("sys.stderr", output):  # Capture built-in logging output.
                configure_logging(verbose=True)  # Show both step and result messages.
                logger.debug("Search started")  # The header supplies the index.
                logger.info("Search finished")  # The index does not change on completion.
        finally:  # Keep later tests independent.
            test_index.reset(token)  # Restore the run-level context.
        self.assertEqual(output.getvalue().count("[17/126]"), 2)  # Stable across messages.
        self.assertNotIn("try 1", output.getvalue())  # No extra repeat text.

    def test_redirected_output_and_no_color_use_plain_text(self) -> None:  # Clean saved output.
        for output, no_color in ((io.StringIO(), False), (Terminal(), True)):  # Both use cases.
            with self.subTest(no_color=no_color):  # Identify a failing output mode.
                with patch("sys.stderr", output), patch.dict(os.environ):  # Isolated settings.
                    os.environ.pop("NO_COLOR", None)  # Establish a known environment.
                    if no_color:  # Users can explicitly disable color in a capable terminal.
                        os.environ["NO_COLOR"] = "1"  # Honor the user's preference.
                    configure_logging()  # Use the actual terminal detection.
                    logger.warning("Needs review")  # A severity that normally has color.
                self.assertNotIn("\x1b[", output.getvalue())  # No ANSI codes in plain text.
                self.assertIn("WARNING", output.getvalue())  # Preserve useful status labels.

    def test_verbose_is_optional_and_reconfiguration_does_not_duplicate(self) -> None:  # Defaults.
        output = io.StringIO()  # A redirected stream also keeps assertions easy to read.
        with patch("sys.stderr", output):  # Capture both logger configurations.
            configure_logging()  # Normal terminal output.
            logger.debug("Hidden stage detail")  # Debug messages should be suppressed.
            configure_logging(verbose=True)  # Replace the old handler, rather than adding one.
            logger.debug("Visible stage detail")  # Verbose mode exposes stage diagnostics.
            logger.info("One progress message")  # Reconfiguration must not duplicate output.
        self.assertNotIn("Hidden stage detail", output.getvalue())  # Quiet default behavior.
        self.assertIn("Visible stage detail", output.getvalue())  # Verbose mode works.
        self.assertEqual(output.getvalue().count("One progress message"), 1)  # One handler.


if __name__ == "__main__":  # Allow this test module to run directly.
    unittest.main()  # Execute the logger checks.
