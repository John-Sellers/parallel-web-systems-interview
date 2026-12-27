"""Readable, colored terminal output using Python's logging package."""  # Shared logger.

import logging  # Python's built-in logger; no extra package needed.
import os  # Respect NO_COLOR.
import sys  # Write logs to the terminal's error stream.
from contextvars import ContextVar  # Keep each test's index with its async and threaded work.

logger = logging.getLogger("parallel_eval")  # Keep one logger for the project.
test_index = ContextVar("test_index", default="-")  # Run messages have no test index.
logger.addHandler(logging.NullHandler())  # Stay quiet until the command sets up logging.
logger.propagate = False  # Do not print again through the root logger.


class TerminalFormatter(logging.Formatter):  # Add a test index and optional terminal colors.
    def __init__(self, color: bool) -> None:  # Pick colors once when logging starts.
        super().__init__(  # Use logging's normal time and message formatting.
            "%(asctime)s | %(levelname)-7s | [%(test_index)s] %(message)s",  # Clear columns.
            datefmt="%H:%M:%S",  # Short local time.
        )  # End normal format setup.
        self.color = color  # Plain text when output is redirected.

    def format(self, record: logging.LogRecord) -> str:  # Format one message from any worker.
        record.test_index = test_index.get()  # The same index follows every step of one test.
        text = super().format(record)  # Let logging fill in values and the timestamp.
        if not self.color:  # Files and pipes should not contain color codes.
            return text  # Keep the readable labels.
        code = {logging.DEBUG: 90, logging.INFO: 36, logging.WARNING: 33}.get(  # Basic colors.
            record.levelno, 31,  # Errors are red.
        )  # End color lookup.
        if getattr(record, "passed", False):  # Successful answers remain easy to spot.
            code = 32  # Green for a passed answer.
        return f"\033[{code}m{text}\033[0m"  # Reset the color after each line.


def configure_logging(verbose: bool = False) -> None:  # Configure once at command startup.
    for handler in logger.handlers[:]:  # Replace previous handlers, including test captures.
        logger.removeHandler(handler)  # Avoid repeated messages.
        handler.close()  # Release the old handler.
    handler = logging.StreamHandler(sys.stderr)  # Keep dry-run JSON on standard output.
    color = sys.stderr.isatty() and "NO_COLOR" not in os.environ  # Standard color preference.
    handler.setFormatter(TerminalFormatter(color))  # One small layout for every log.
    logger.addHandler(handler)  # Use the new terminal output.
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)  # Show extra steps on request.


def log_result(row: dict, completed: int, total: int) -> None:  # One result per finished test.
    from utils.evaluation import outcome_label  # Load after API helpers to avoid an import loop.

    level = logging.INFO if row["resolved"] else logging.WARNING  # Keep failed checks visible.
    if row["error"] is not None:  # An API failure is different from an answer that did not pass.
        level = logging.ERROR  # Red for a failed API step.
    label = row["case"].get("label", row["case"]["id"])  # Short question name.
    logger.log(  # The header supplies the test index, so no extra try number is needed.
        level, "%s | %s | %s | answer time=%.3fs | done=%s/%s",  # Clear result and progress.
        label, row["mode"], outcome_label(row["outcome"]),  # Question, mode, and result.
        row["task_seconds"], completed, total, extra={"passed": row["resolved"]},  # Time and color.
    )  # End result message.
    if row["error"] is not None:  # Errors have already had credentials removed by the runner.
        detail = " ".join(row["error"].split())[:300]  # Keep the terminal line short.
        step = "answer check" if row["error_stage"] == "judge" else row["error_stage"]  # Step.
        logger.error("%s failed: %s", step, detail)  # Full details stay in the saved files.
