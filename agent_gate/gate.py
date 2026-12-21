"""The gate: one decision per tool call, every decision written to the audit log."""

import functools
import inspect
import json
import math
import os
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from fnmatch import fnmatchcase

from . import policy as _policy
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
    def __init__(self, policy, audit_log=None):
        data, base = _policy.load(policy)
        self._rules = data["rules"]
        self._default = data.get("default", DENY)
        self._max_failures = data.get("circuit_breaker", {}).get("max_identical_failures", 3)
        self._masked = set(data.get("mask_args", []))
        log = audit_log if audit_log is not None else data.get("audit_log")
        self.audit_log = os.path.join(base, log) if log else None
        self._failures = {}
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
        with self._lock:
            failures = self._failures.get(self._call_key(tool, args), 0)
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
            return Decision(self._default, f"tidak ada aturan untuk tool '{tool}'; default: {self._default}")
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
        for name, limit in rule.get("limits", {}).items():
            if name not in args:
                return Decision(DENY, f"argumen '{name}' wajib ada untuk memeriksa batas ({where})")
            value = args[name]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                return Decision(DENY, f"argumen '{name}' harus berupa angka, bukan {value!r} ({where})")
            if value > limit["max"]:
                if_over = limit.get("if_over", ASK)
                if _stricter(if_over, outcome):
                    unit = limit.get("unit")
                    outcome = if_over
                    reason = (f"{name} {_format(value, unit)} melebihi batas "
                              f"{_format(limit['max'], unit)} ({where})")
        return Decision(outcome, reason)

    # --- circuit breaker --------------------------------------------------

    @staticmethod
    def _call_key(tool, args):
        return json.dumps([tool, args], sort_keys=True, default=repr)

    def record_failure(self, tool, args=None, error=None):
        """Record a failed call. After N identical failures, check says deny."""
        args = args or {}
        with self._lock:
            key = self._call_key(tool, args)
            self._failures[key] = self._failures.get(key, 0) + 1
            count = self._failures[key]
        self._write("failure", tool, args, error=repr(error) if error is not None else None,
                    failure_count=count)

    def record_success(self, tool, args=None):
        with self._lock:
            self._failures.pop(self._call_key(tool, args or {}), None)

    def record_approval(self, tool, args, approved):
        self._write("approval", tool, args, approved=bool(approved))

    def reset_circuit(self):
        with self._lock:
            self._failures.clear()

    # --- audit log --------------------------------------------------------

    def _mask(self, args):
        if not isinstance(args, dict):
            return args
        return {k: ("***" if k in self._masked else v) for k, v in args.items()}

    def _write(self, kind, tool, args, **extra):
        if not self.audit_log:
            return
        line = {
            "time": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "kind": kind,
            "tool": tool,
            "args": self._mask(args),
            **extra,
        }
        text = json.dumps(line, ensure_ascii=False, default=repr) + "\n"
        with self._lock, open(self.audit_log, "a", encoding="utf-8") as f:
            f.write(text)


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
            gate.record_success(name, args)
            return result

        return guarded_call

    return wrap
