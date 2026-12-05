"""Cooperative pause and cancellation for a synchronization queue."""
from threading import Condition
from time import monotonic


class RunControl:
    def __init__(self):
        self._condition = Condition()
        self._requested = False
        self._cancelled = False
        self._paused_at = None
        self._paused_total = 0.0

    @property
    def pause_state(self):
        with self._condition:
            if not self._requested:
                return None
            return 'paused' if self._paused_at is not None else 'pausing'

    def toggle_pause(self):
        with self._condition:
            if self._cancelled:
                return
            self._requested = not self._requested
            if not self._requested:
                self._resume_clock()
                self._condition.notify_all()

    def _resume_clock(self):
        if self._paused_at is not None:
            self._paused_total += monotonic() - self._paused_at
            self._paused_at = None

    def checkpoint(self):
        with self._condition:
            while self._requested and not self._cancelled:
                if self._paused_at is None:
                    self._paused_at = monotonic()
                self._condition.wait()

    def now(self):
        with self._condition:
            current = self._paused_at if self._paused_at is not None else monotonic()
            return current - self._paused_total

    def is_set(self):
        with self._condition:
            return self._cancelled

    def set(self):
        with self._condition:
            self._cancelled = True
            self._requested = False
            self._resume_clock()
            self._condition.notify_all()
