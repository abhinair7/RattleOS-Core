import threading
import time
import unittest

from launcher.model_queue import ModelQueue


class Scheduling(unittest.TestCase):
    def setUp(self):
        self.queue = ModelQueue()
        self.log = []

    def submit(self, name, background=False):
        def work():
            try:
                with self.queue.use(name, background=background):
                    self.log.append(name)
            except ValueError:
                self.log.append("cancelled")
        worker = threading.Thread(target=work)
        worker.start()
        self.addCleanup(worker.join, 2)
        end = time.monotonic() + 2
        while name not in self.queue.status()["waiting"]:
            self.assertLess(time.monotonic(), end)
            time.sleep(.005)
        return worker

    def test_people_before_background_and_fifo_within_priority(self):
        with self.queue.use("Agent"):
            jobs = [self.submit("Test", True), self.submit("Assistant"), self.submit("Workflow")]
            self.assertEqual(self.log, [])
        for job in jobs:
            job.join(2)
        self.assertEqual(self.log, ["Assistant", "Workflow", "Test"])

    def test_a_run_that_asks_a_person_holds_up_nobody(self):
        turn = self.queue.turn("Agent")
        turn.take()
        waits = self.submit("Workflow")
        turn.rest()  # The person is asked now.
        waits.join(2)
        self.assertEqual((self.log, self.queue.status()["active"]), (["Workflow"], None))
        turn.take()
        self.assertEqual(self.queue.status()["active"], "Agent")
        turn.over()
        turn.over()
        with self.assertRaises(ValueError):
            turn.take()  # It has ended, so it can't take a turn that nobody would give back.
        self.assertEqual(self.queue.status(), {"active": None, "waiting": []})
        far = self.queue.turn("Agent", needed=False)
        with self.queue.use("Test"):
            far.take()  # A model elsewhere doesn't wait for this computer.
        far.over()

    def test_revocation_timeout_and_release(self):
        with self.queue.use("Test"):
            job = self.submit("Workflow")
            self.queue.invalidate()
            job.join(2)
            with self.assertRaisesRegex(ValueError, "Test is still using the model"):
                self.queue.enter("Assistant", timeout=0)
        self.assertEqual(self.log, ["cancelled"])
        with self.assertRaises(RuntimeError), self.queue.use("Agent"):
            raise RuntimeError()
        self.assertEqual(self.queue.status(), {"active": None, "waiting": []})
