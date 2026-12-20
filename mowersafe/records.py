"""Records and alerts.

* RecordLog   : per-step and per-event records seen by the gateway. A sink
                may fail; normal commands require a successful write before
                they execute, stop records are queued and retried so that
                logging never delays a stop and every stop is logged eventually.
* GroundTruthLog : written by the simulator only, into a separate file. The
                gateway and filter never receive a reference to it.
* AlertChannel : alerts to a person, with a per-reason rate limit and retry
                 of undelivered alerts. Alerts are for information; the
                 automatic stop is what provides protection.
"""
from __future__ import annotations

import json
from collections import deque


class LogSinkError(Exception):
    pass


class MemorySink:
    def __init__(self):
        self.records = []
        self.fail = False

    def write(self, rec: dict):
        if self.fail:
            raise LogSinkError("sink unavailable")
        self.records.append(rec)


class FileSink(MemorySink):
    def __init__(self, path):
        super().__init__()
        self.path = path
        self._f = open(path, "w")

    def write(self, rec):
        if self.fail:
            raise LogSinkError("sink unavailable")
        self._f.write(json.dumps(rec, separators=(",", ":"), default=_jsonable) + "\n")

    def close(self):
        self._f.close()


def _jsonable(o):
    try:
        return float(o)
    except Exception:
        return str(o)


class RecordLog:
    def __init__(self, sink, seed=None, keep_steps=True):
        self.sink = sink
        self.seed = seed
        self.pending: deque = deque()
        self.keep_steps = keep_steps
        self.n_written = 0

    def write_now(self, rec: dict) -> bool:
        """Synchronous write for normal commands. Returns False on failure."""
        rec.setdefault("seed", self.seed)
        try:
            self.flush()
            if self.pending:
                return False
            self.sink.write(rec)
            self.n_written += 1
            return True
        except Exception:
            return False

    def defer(self, rec: dict):
        """For stop records: never touches the sink on the stop path."""
        rec.setdefault("seed", self.seed)
        self.pending.append(rec)

    def flush(self):
        while self.pending:
            try:
                self.sink.write(self.pending[0])
            except Exception:
                return False
            self.pending.popleft()
            self.n_written += 1
        return True


class GroundTruthLog:
    def __init__(self, sink=None):
        self.sink = sink if sink is not None else MemorySink()

    def write(self, rec):
        self.sink.write(rec)


class AlertChannel:
    def __init__(self, min_interval: float, deliver=None):
        self.min_interval = min_interval
        self._deliver = deliver or (lambda msg: True)
        self.last_sent: dict = {}
        self.undelivered: deque = deque()
        self.delivered: list = []
        self.suppressed = 0

    def set_delivery(self, fn):
        self._deliver = fn

    def alert(self, now: float, reason: str, message: str) -> bool:
        last = self.last_sent.get(reason)
        if last is not None and now - last < self.min_interval:
            self.suppressed += 1
            return False
        self.last_sent[reason] = now
        msg = {"t": now, "reason": reason, "message": message}
        self._try(msg)
        return True

    def _try(self, msg):
        try:
            ok = bool(self._deliver(msg))
        except Exception:
            ok = False
        if ok:
            self.delivered.append(msg)
        else:
            self.undelivered.append(msg)
        return ok

    def retry(self, now):
        n = len(self.undelivered)
        for _ in range(n):
            msg = self.undelivered.popleft()
            self._try(msg)
