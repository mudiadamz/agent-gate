"""Failure counts for the circuit breaker: in memory, or in a file shared by processes.

FileCounts never guesses. A state file it can't read, write or fully understand
is an OSError, and the gate turns that into deny. Only a missing file means "no
failures yet"; it is created right away, which also proves it can be written.
"""

import contextlib
import json
import os
import re

from .filelock import locked

_VERSION = 1


class CorruptState(OSError):
    """The state file exists, but its content is not a valid state."""


class MemoryCounts:
    def __init__(self):
        self._counts = {}

    def get(self, key):
        return self._counts.get(key, 0)

    def add(self, key):
        self._counts[key] = self._counts.get(key, 0) + 1
        return self._counts[key]

    def remove(self, key):
        self._counts.pop(key, None)

    def clear(self):
        self._counts.clear()


class FileCounts:
    """Same methods as MemoryCounts; every one of them may raise OSError."""

    def __init__(self, path):
        self._path = path
        self._unsaved = {}  # failures that could not be written yet

    def get(self, key):
        with self._exclusive():
            return self._update().get(key, 0)

    def add(self, key):
        self._unsaved[key] = self._unsaved.get(key, 0) + 1
        with self._exclusive():
            return self._update()[key]

    def remove(self, key):
        with self._exclusive():
            self._update(lambda counts: counts.pop(key, None))

    def clear(self):
        """Start again from zero. A corrupt file is kept next to the new one."""
        with self._exclusive():
            try:
                self._update(dict.clear)
            except CorruptState:
                os.replace(self._path, self._path + ".corrupt")
                self._update(dict.clear)

    @contextlib.contextmanager
    def _exclusive(self):
        # The lock has its own file, so an empty state file always means damage
        # and never "another process is just creating it".
        with open(self._path + ".lock", "a+b", buffering=0) as f, locked(f):
            yield

    def _update(self, change=None):
        """Read the counts, add unsaved failures, apply the change, save if needed."""
        try:
            f, is_new = open(self._path, "r+b", buffering=0), False
        except FileNotFoundError:
            f, is_new = open(self._path, "x+b", buffering=0), True
        with f:
            old = f.read()
            saved = {} if is_new else _parse(old)
            counts = dict(saved)
            for key, count in self._unsaved.items():
                counts[key] = counts.get(key, 0) + count
            if change:
                change(counts)
            if is_new or counts != saved:
                _save(f, counts, len(old))
        self._unsaved.clear()
        return counts


def _save(f, counts, old_size):
    data = (json.dumps({"version": _VERSION, "failures": counts}) + "\n").encode("ascii")
    # Padded to the old size, so the file is valid JSON before the truncate too.
    padded = data.ljust(old_size)
    f.seek(0)
    if f.write(padded) != len(padded):
        raise OSError("circuit breaker state was only partly written")
    f.truncate(len(data))


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def _parse(raw):
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        data = None
    if not _is_valid(data):
        raise CorruptState("isi file state rusak")
    return data["failures"]


def _is_valid(data):
    return (isinstance(data, dict) and set(data) == {"version", "failures"}
            and type(data["version"]) is int and data["version"] == _VERSION
            and isinstance(data["failures"], dict)
            and all(re.fullmatch("[0-9a-f]{64}", key) and type(count) is int and count > 0
                    for key, count in data["failures"].items()))
