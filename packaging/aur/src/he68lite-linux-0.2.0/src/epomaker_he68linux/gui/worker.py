"""Background thread that sends packets so USB I/O never blocks the UI.

Jobs are keyed: submitting a job with a key that is still queued replaces it,
so dragging the color wheel sends only the latest color instead of a backlog.
"""

from __future__ import annotations

import threading
from collections import OrderedDict

from gi.repository import GLib


class DeviceWorker:
    def __init__(self, on_error):
        self._on_error = on_error
        self._jobs: OrderedDict = OrderedDict()
        self._cond = threading.Condition()
        self._stopping = False
        self._thread = threading.Thread(target=self._run, name="he68-usb", daemon=True)
        self._thread.start()

    def submit(self, key: str, fn, done=None) -> None:
        with self._cond:
            self._jobs.pop(key, None)
            self._jobs[key] = (fn, done)
            self._cond.notify()

    def clear(self) -> None:
        with self._cond:
            self._jobs.clear()

    def stop(self, timeout: float = 3.0) -> None:
        with self._cond:
            self._stopping = True
            self._cond.notify()
        self._thread.join(timeout)

    def _run(self) -> None:
        while True:
            with self._cond:
                while not self._jobs and not self._stopping:
                    self._cond.wait()
                if self._stopping and not self._jobs:
                    return
                _, (fn, done) = self._jobs.popitem(last=False)
            try:
                fn()
            except Exception as e:  # report on the UI thread, keep the worker alive
                GLib.idle_add(_once, self._on_error, e)
                continue
            if done:
                GLib.idle_add(_once, done)


def _once(fn, *args):
    fn(*args)
    return GLib.SOURCE_REMOVE
