"""Hash chain for the audit log: every line carries the hash of the line before it.

prev_hash = sha256 over the canonical JSON of the previous line, or GENESIS on
the first line of a new log. verify() finds edited, removed, inserted and moved
lines. On its own it cannot see lines cut from the end, an edited last line, or
a chain that was recomputed from the changed line on: for that, keep the head
hash somewhere else and pass it as verify(path, head=...).
"""

import hashlib
import json
import os
import re
from dataclasses import dataclass
from typing import Optional

from .filelock import locked

PREV_HASH = "prev_hash"
GENESIS = "0" * 64

INTACT = "intact"
BROKEN = "broken"
UNCHAINED = "unchained"

_BLOCK = 8192


@dataclass(frozen=True)
class VerifyResult:
    status: str                   # intact | broken | unchained (no line has a hash)
    chained: int                  # lines with a hash (when broken: before the break)
    unchained: int                # older lines without a hash, before the chain
    line: Optional[int] = None    # where the chain breaks, counted from 1; the
                                  # last line when only the kept head is missing
    reason: Optional[str] = None  # Bahasa Indonesia, only when broken
    head: Optional[str] = None    # hash of the last line, unless broken
    head_line: Optional[int] = None   # the line the kept head belongs to
    after_head: Optional[int] = None  # lines after it, which it does not cover

    @property
    def ok(self):
        return self.status != BROKEN


def _pairs(pairs):
    # A repeated key stays visible as a list of pairs; a dict would drop all but
    # the last one, and an added duplicate would not change the hash.
    result = dict(pairs)
    return result if len(result) == len(pairs) else [list(p) for p in pairs]


def _parse(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs)


def _hash_object(obj):
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _hash_raw(raw):
    try:
        return _hash_object(_parse(raw))
    except ValueError:
        # Not JSON: keep logging, verify() reports that line.
        return hashlib.sha256(raw).hexdigest()


# --- writing ------------------------------------------------------------


def _read_tail(f):
    """The last non-blank line, and whether the file ends in the middle of a line."""
    position = f.seek(0, os.SEEK_END)
    tail = b""
    while position > 0:
        start = max(0, position - _BLOCK)
        f.seek(start)
        block = f.read(position - start)
        while len(block) < position - start:
            more = f.read(position - start - len(block))
            if not more:
                raise OSError("audit log changed while reading")
            block += more
        tail = block + tail
        position = start
        if b"\n" in tail.rstrip():
            break
    last = tail.rstrip().rpartition(b"\n")[2].strip()
    return last, bool(tail) and not tail.endswith(b"\n")


def append(path, entry):
    """Append one entry (a dict) to the log, linked to the line before it."""
    with open(path, "a+b", buffering=0) as f, locked(f):
        last, partial = _read_tail(f)
        entry = {**entry, PREV_HASH: _hash_raw(last) if last else GENESIS}
        text = json.dumps(entry, ensure_ascii=False, default=repr) + "\n"
        data = (b"\n" if partial else b"") + text.encode("utf-8")
        if f.write(data) != len(data):
            raise OSError("audit log line was only partly written")


# --- verifying ----------------------------------------------------------


def _normalize_head(head):
    head = head.strip().lower()
    if not re.fullmatch("[0-9a-f]{64}", head):
        raise ValueError("hash harus berupa 64 digit heksadesimal (SHA-256)")
    return head


def verify(path, head=None):
    """Check the chain of a log file. Raises OSError if it can't be read.

    head: the hash of the last line, kept elsewhere from an earlier verify().
    The log may have grown since, so it has to belong to some line, not to the
    last one. Raises ValueError if it is not a SHA-256 hash.
    """
    if head is not None:
        head = _normalize_head(head)
    with open(path, "rb", buffering=0) as f, locked(f):
        # Lines added from here on are left out, so none is read half-written.
        size = f.seek(0, os.SEEK_END)

    chained = unchained = 0
    previous_hash = None
    previous_number = None
    head_line = after_head = None

    def broken(number, reason):
        return VerifyResult(BROKEN, chained, unchained, number, reason)

    with open(path, "rb") as f:
        offset = 0
        for number, raw in enumerate(f, start=1):
            if offset >= size:
                break
            offset += len(raw)
            raw = raw.strip()
            if not raw:
                continue
            try:
                entry = _parse(raw)
            except ValueError:
                entry = None
            if not isinstance(entry, dict):
                return broken(number, f"baris {number} bukan objek JSON yang valid")
            if PREV_HASH in entry:
                if entry[PREV_HASH] != (previous_hash or GENESIS):
                    if previous_number is None:
                        return broken(number, f"baris {number} bukan awal rantai: "
                                              "ada baris sebelumnya yang dihapus, atau hash-nya diubah")
                    return broken(number, f"rantai putus di baris {number}: hash baris {previous_number} "
                                          f"tidak cocok (baris {previous_number} diubah, atau ada baris "
                                          "yang dihapus, disisipkan, atau dipindah)")
                chained += 1
            elif chained:
                return broken(number, f"baris {number} tidak punya hash, padahal rantai sudah dimulai")
            else:
                unchained += 1
            previous_hash = _hash_object(entry)
            previous_number = number
            if previous_hash == head:
                head_line, after_head = number, 0
            elif head_line is not None:
                after_head += 1

    if head is not None and head_line is None:
        if previous_number is None:
            return broken(None, "hash simpanan tidak ada di log: log kosong, semua baris sudah dihapus")
        return broken(previous_number, "hash simpanan tidak ada di log: ada baris yang dipotong sesudah "
                                       f"baris {previous_number}, baris {previous_number} (terakhir) diubah, "
                                       "atau seluruh rantai dihitung ulang")
    status = UNCHAINED if unchained and not chained else INTACT
    return VerifyResult(status, chained, unchained, head=previous_hash,
                        head_line=head_line, after_head=after_head)
