import asyncio  # Run the real async test runner.
import logging  # Silence logs through a standard logging handler.
import threading  # Check that test helpers can work at the same time.
import unittest  # Standard test tools; no extra packages.
from unittest.mock import MagicMock, patch  # Use fake web clients instead of paid API calls.

import requests  # The real client type used by each test helper.

from src.eval import run_tests  # Test the same runner used by the command line.
from utils.logger import logger, test_index  # Quiet output and threaded test identity.


class AsyncTests(unittest.TestCase):  # Check overlap, order, and separate connections.
    def setUp(self) -> None:  # Do not leave a logger tied to another test's output stream.
        logger.handlers.clear()  # Remove previous output captures.
        logger.addHandler(logging.NullHandler())  # No output is needed for these checks.

    def test_jobs_overlap_and_results_keep_their_order(self) -> None:  # Prove real overlap.
        first_can_finish = threading.Event()  # The first job waits for the second one.
        clients = []  # One connection for each job.
        lock = threading.Lock()  # Protect the small list shared by worker threads.
        session_type = requests.Session  # Keep the class before replacing its constructor.

        def new_session() -> MagicMock:  # Each worker gets its own fake web client.
            client = MagicMock(spec=session_type)  # No network calls.
            client.__enter__.return_value = client  # Return the same client inside its context.
            client.owner = threading.get_ident()  # Remember the thread that made this client.
            with lock:  # Helpers may reach this line at the same time.
                clients.append(client)  # Save the client for later checks.
            return client  # Each call makes a fresh object.

        def fake_case(client, keys, case, mode, repeat) -> dict:  # Replace only the API work.
            self.assertEqual(client.owner, threading.get_ident())  # The owner uses its client.
            index = (repeat - 1) * 2 + (1 if case["id"] == "first" else 2)  # Planned job ID.
            self.assertEqual(test_index.get(), f"{index}/6")  # Context follows the worker thread.
            if case["id"] == "first":  # This job starts first but must finish second.
                self.assertTrue(first_can_finish.wait(3))  # Fails if tests run one at a time.
            else:  # The second job can run while the first waits.
                first_can_finish.set()  # Let the first job finish.
            return {  # Only fields needed by the runner and its progress logger.
                "case": case, "mode": mode, "repeat": repeat, "settings": {},  # Test identity.
                "resolved": True, "outcome": "Correct", "error": None,  # Passed test.
                "task_seconds": 0.01,  # A small fake answer time.
            }  # End fake result.

        cases = [{"id": "first"}, {"id": "second"}]  # Keep a clear planned order.
        with (  # Exercise real threads and the real async runner.
            patch("src.eval.requests.Session", side_effect=new_session),  # Private fake clients.
            patch("src.eval.run_case", side_effect=fake_case),  # Controlled waiting, no API calls.
        ):  # End patched API work.
            rows = asyncio.run(run_tests({}, cases, ["fast"], 3))  # Three tries per question.
        self.assertEqual(len(rows), 6)  # Do not lose any try.
        self.assertEqual([row["index"] for row in rows], list(range(1, 7)))  # Match log indexes.
        self.assertEqual(  # Saved rows keep the plan order even when finish times differ.
            [(row["repeat"], row["case"]["id"]) for row in rows],  # Actual saved order.
            [(1, "first"), (1, "second"), (2, "first"), (2, "second"),  # Expected first two tries.
             (3, "first"), (3, "second")],  # Expected last try.
        )  # End order check.
        self.assertEqual(len({id(client) for client in clients}), 6)  # No shared clients.
        self.assertTrue(all(client.__exit__.called for client in clients))  # All closed.


if __name__ == "__main__":  # Allow this file to run on its own.
    unittest.main()  # Run the checks.
