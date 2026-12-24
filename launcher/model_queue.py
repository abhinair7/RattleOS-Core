"""One model at a time on this computer: who may use it now, and who waits. Which model may be used, and for what, is decided elsewhere.

Two models at once would push each other out of memory, and both would crawl. People go before tests, and nobody waits for longer than
five minutes. A model on somebody else's computer doesn't need a turn.
"""

from contextlib import contextmanager
import threading
import time


class ModelQueue:
    def __init__(self):
        self.ready = threading.Condition()
        self.active = None
        self.waiting = []
        self.generation = 0

    def invalidate(self):
        """Drop pending requests built under permissions which have since changed."""
        with self.ready:
            self.generation += 1
            self.ready.notify_all()

    def status(self):
        with self.ready:
            return {"active": self.active, "waiting": [name for _, name, _ in self.waiting]}

    def enter(self, name, *, background=False, cancelled=lambda: False, state=None, timeout=300):
        ticket = (int(background), name, object())
        end = time.monotonic() + timeout
        with self.ready:
            epoch = self.generation
            self.waiting.append(ticket)
            self.waiting.sort(key=lambda item: item[0])
            try:
                while True:
                    if epoch != self.generation or cancelled():
                        raise ValueError("Model request cancelled. Review the current permissions before trying again.")
                    if self.active is None and self.waiting[0] is ticket:
                        self.active = name
                        return
                    left = end - time.monotonic()
                    if left <= 0:
                        raise ValueError(f"{self.active or 'Something else'} is still using the model on this computer. Stop that, or try again later. Nothing was sent.")
                    if state is not None:
                        state["queued"] = True
                    self.ready.wait(min(.1, left))
            finally:
                self.waiting.remove(ticket)
                if state is not None:
                    state["queued"] = False
                self.ready.notify_all()

    def release(self):
        with self.ready:
            self.active = None
            self.ready.notify_all()

    @contextmanager
    def use(self, name, **options):
        self.enter(name, **options)
        try:
            yield
        finally:
            self.release()

    def turn(self, name, needed=True, **options):
        return Turn(self, name, needed, options)


class Turn:
    """The turn of a run that may stop to ask a person. While they think, others go ahead, so an unanswered question holds up nobody."""

    def __init__(self, queue, name, needed, options):
        self.queue, self.name, self.needed, self.options = queue, name, needed, options
        self.lock, self.held, self.closed, self.waited = threading.Lock(), False, False, 0.0

    def take(self):
        if not self.needed or self.held:
            return
        cancelled, began = self.options.get("cancelled", lambda: False), time.monotonic()
        self.queue.enter(self.name, **{**self.options, "cancelled": lambda: self.closed or cancelled()})
        self.waited += time.monotonic() - began
        with self.lock:
            self.held = not self.closed
        if self.closed and not self.held:  # It ended while it waited.
            self.queue.release()
            raise ValueError("It isn't running any more.")

    def stood(self):
        """The seconds that it stood in line since somebody last asked."""
        waited, self.waited = self.waited, 0.0
        return waited

    def rest(self):
        with self.lock:
            held, self.held = self.held, False
        if held:
            self.queue.release()

    def over(self):
        with self.lock:
            self.closed = True
        self.rest()


models = ModelQueue()
