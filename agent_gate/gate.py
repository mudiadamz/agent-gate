"""The gate: one decision per tool call, every decision written to the audit log."""

import functools
import hashlib
import inspect
import json
import os
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from fnmatch import fnmatchcase

from . import chain as _chain
from . import policy as _policy
from .breaker import FileCounts, MemoryCounts
from .policy import ALLOW, ASK, DENY
from .rupiah import format_number, format_rupiah

_STRICTNESS = {ALLOW: 0, ASK: 1, DENY: 2}
_EXIT_CODES = {ALLOW: 0, DENY: 1, ASK: 2}


@dataclass(frozen=True)
class Decision:
    outcome: str  # allow | deny | ask
    reason: str   # always Bahasa Indonesia

    @property
    def allowed(self):
        return self.outcome == ALLOW

    @property
    def exit_code(self):
        return _EXIT_CODES[self.outcome]

    def __str__(self):
        return f"{self.outcome.upper()}: {self.reason}"


class BlockedByGate(Exception):
    """A guarded tool call was not run."""

    def __init__(self, decision):
        super().__init__(str(decision))
        self.decision = decision


class DeniedByGate(BlockedByGate):
    """The policy said no."""


class ApprovalRequired(BlockedByGate):
    """The policy wants a human to approve, and nobody did."""


def _stricter(a, b):
    return _STRICTNESS[a] > _STRICTNESS[b]


def _format(value, unit):
    return format_rupiah(value) if unit == "rupiah" else format_number(value)


class Gate:
    def __init__(self, policy, audit_log=None, state_file=None):
        data, base = _policy.load(policy)
        self._rules = data["rules"]
        self._default = data.get("default", DENY)
        breaker = data.get("circuit_breaker", {})
        self._max_failures = breaker.get("max_identical_failures", 3)
        self._masked = {name.casefold() for name in data.get("mask_args", [])}
        log = audit_log if audit_log is not None else data.get("audit_log")
        self.audit_log = os.path.join(base, log) if log else None
        if state_file is None:
            state_file = breaker.get("state_file")
        else:
            _policy.check_state_file(state_file)
        self.state_file = os.path.join(base, state_file) if state_file else None
        self._failures = FileCounts(self.state_file) if self.state_file else MemoryCounts()
        self._lock = threading.Lock()

    # --- deciding -------------------------------------------------------

    def check(self, tool, args=None):
        """Decide on one tool call. Never raises for bad input: it says deny."""
        args = {} if args is None else args
        if not isinstance(tool, str) or not tool:
            decision = Decision(DENY, "nama tool tidak valid")
        elif not isinstance(args, dict):
            decision = Decision(DENY, "argumen tool harus berupa objek/dict")
        else:
            decision = self._circuit(tool, args) or self._evaluate(tool, args)
        try:
            self._write("decision", tool, args, outcome=decision.outcome, reason=decision.reason)
        except OSError as e:
            # No record, no action.
            return Decision(DENY, f"audit log tidak bisa ditulis ({e.strerror or e}); tool call ditolak")
        return decision

    def _circuit(self, tool, args):
        try:
            with self._lock:
                failures = self._failures.get(self._call_key(tool, args))
        except OSError as e:
            # Unknown number of failures: assume too many.
            return Decision(DENY, f"status pemutus sirkuit tidak bisa dipakai ({e.strerror or e}); "
                                  "tool call ditolak, perlu dicek manusia")
        if failures >= self._max_failures:
            return Decision(
                DENY,
                f"pemutus sirkuit terbuka: '{tool}' sudah gagal {failures} kali berturut-turut "
                "dengan argumen yang sama; perlu dicek manusia",
            )
        return None

    def _evaluate(self, tool, args):
        chosen = None
        for number, rule in enumerate(self._rules, start=1):
            if not self._matches(rule, tool, args):
                continue
            candidate = self._evaluate_rule(number, rule, args)
            if chosen is None or _stricter(candidate.outcome, chosen.outcome):
                chosen = candidate
        if chosen is None:
            return Decision(self._default, f"tidak ada aturan yang cocok untuk tool '{tool}' dengan argumen ini; "
                                           f"default: {self._default}")
        return chosen

    @staticmethod
    def _matches(rule, tool, args):
        if not fnmatchcase(tool, rule["tool"]):
            return False
        for name, expected in rule.get("when_args", {}).items():
            options = expected if isinstance(expected, list) else [expected]
            if name not in args or args[name] not in options:
                return False
        return True

    @staticmethod
    def _evaluate_rule(number, rule, args):
        outcome = rule["action"]
        where = f"aturan #{number}"
        if "reason" in rule:
            reason = f"{rule['reason']} ({where})"
        else:
            reason = {
                ALLOW: "diizinkan",
                DENY: "ditolak",
                ASK: "perlu persetujuan manusia",
            }[outcome] + f" oleh {where} ({rule['tool']})"
        if outcome == DENY:
            return Decision(outcome, reason)
        if "only_args" in rule:
            others = [f"'{name}'" for name in args if name not in rule["only_args"]]
            if others:
                return Decision(DENY, f"argumen {', '.join(others)} tidak ada di 'only_args' ({where})")
        for name, limit in rule.get("limits", {}).items():
            if name not in args:
                return Decision(DENY, f"argumen '{name}' wajib ada untuk memeriksa batas ({where})")
            value = args[name]
            if not _policy.is_number(value):
                return Decision(DENY, f"argumen '{name}' harus berupa angka, bukan {value!r} ({where})")
            unit = limit.get("unit")
            if "min" in limit and value < limit["min"]:
                return Decision(DENY, f"{name} {_format(value, unit)} di bawah minimum "
                                      f"{_format(limit['min'], unit)} ({where})")
            if value > limit["max"]:
                if_over = limit.get("if_over", ASK)
                if _stricter(if_over, outcome):
                    outcome = if_over
                    reason = (f"{name} {_format(value, unit)} melebihi batas "
                              f"{_format(limit['max'], unit)} ({where})")
        return Decision(outcome, reason)

    # --- circuit breaker --------------------------------------------------

    def _call_key(self, tool, args):
        if not self.state_file:
            return json.dumps([tool, args], sort_keys=True, default=repr)
        # Arguments don't belong on disk, so the state file gets a hash. Masked
        # ones are left out even of that: a short password can be guessed from it.
        text = json.dumps([tool, self._mask(args)], sort_keys=True, default=repr)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def record_failure(self, tool, args=None, error=None):
        """Record a failed call and return its count. After N identical failures, check says deny.

        Raises OSError if the count or the audit line can't be written. This gate
        keeps an unsaved failure and saves it with its next call.
        """
        args = args or {}
        count = None
        try:
            with self._lock:
                count = self._failures.add(self._call_key(tool, args))
        finally:
            self._write("failure", tool, args, error=repr(error) if error is not None else None,
                        failure_count=count)
        return count

    def record_success(self, tool, args=None):
        """Forget the failures of this call. Raises OSError if that can't be saved."""
        with self._lock:
            self._failures.remove(self._call_key(tool, args or {}))

    def record_approval(self, tool, args, approved):
        self._write("approval", tool, args, approved=bool(approved))

    def reset_circuit(self):
        """Forget all failures, for a human who checked them. Also repairs a corrupt state file.

        Raises OSError if the audit line can't be written (then nothing is reset)
        or if the state file can't.
        """
        # Logged first: there must be no reset without a record.
        self._append("reset")
        try:
            with self._lock:
                self._failures.clear()
        except OSError as e:
            self._append("reset_failed", error=repr(e))
            raise

    # --- audit log --------------------------------------------------------

    def _mask(self, args):
        if not isinstance(args, dict):
            return args
        return {k: ("***" if str(k).casefold() in self._masked else v) for k, v in args.items()}

    def _write(self, kind, tool, args, **extra):
        self._append(kind, tool=tool, args=self._mask(args), **extra)

    def _append(self, kind, **fields):
        if not self.audit_log:
            return
        line = {
            "time": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "kind": kind,
            **fields,
        }
        with self._lock:
            _chain.append(self.audit_log, line)


def guarded(gate, tool=None, approver=None):
    """Decorator: the tool function runs only if the gate allows it.

    approver(tool, args, decision) -> bool is asked when a human must approve.
    Without it, such calls raise ApprovalRequired.
    """

    def wrap(func):
        name = tool or func.__name__
        signature = inspect.signature(func)

        @functools.wraps(func)
        def guarded_call(*a, **kw):
            bound = signature.bind(*a, **kw)
            bound.apply_defaults()
            args = dict(bound.arguments)
            for param_name, param in signature.parameters.items():
                if param.kind is inspect.Parameter.VAR_KEYWORD and param_name in args:
                    args.update(args.pop(param_name))

            decision = gate.check(name, args)
            if decision.outcome == DENY:
                raise DeniedByGate(decision)
            if decision.outcome == ASK:
                if approver is None:
                    raise ApprovalRequired(decision)
                approved = bool(approver(name, args, decision))
                gate.record_approval(name, args, approved)
                if not approved:
                    raise ApprovalRequired(decision)

            try:
                result = func(*a, **kw)
            except Exception as e:
                gate.record_failure(name, args, e)
                raise
            try:
                gate.record_success(name, args)
            except OSError:
                # The tool did run, so its result counts. The old failures stay,
                # and check says deny for as long as the state can't be used.
                pass
            return result

        return guarded_call

    return wrap
