"""Load and validate a policy. Strict on purpose: a typo must not weaken it."""

import json
import math
import os

ALLOW = "allow"
DENY = "deny"
ASK = "ask"
ACTIONS = (ALLOW, DENY, ASK)

TOP_KEYS = {"default", "audit_log", "circuit_breaker", "mask_args", "rules", "note"}
BREAKER_KEYS = {"max_identical_failures", "state_file"}
RULE_KEYS = {"tool", "action", "reason", "limits", "when_args", "only_args", "note"}
LIMIT_KEYS = {"min", "max", "unit", "if_over"}
UNITS = ("rupiah",)


class PolicyError(ValueError):
    """The policy file or dict is missing, unreadable or invalid."""


def load(source):
    """Return (policy dict, base folder for relative paths)."""
    if isinstance(source, (str, os.PathLike)):
        path = os.fspath(source)
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            raise PolicyError(f"file kebijakan tidak ditemukan: {path}") from None
        except json.JSONDecodeError as e:
            raise PolicyError(
                f"file kebijakan bukan JSON yang valid ({path}, baris {e.lineno} kolom {e.colno}): {e.msg}"
            ) from None
        except (OSError, UnicodeDecodeError) as e:
            raise PolicyError(f"file kebijakan tidak bisa dibaca ({path}): {e}") from None
        base = os.path.dirname(os.path.abspath(path))
    elif isinstance(source, dict):
        data = json.loads(json.dumps(source))  # deep copy, and proves it is plain JSON
        base = os.getcwd()
    else:
        raise PolicyError("kebijakan harus berupa path file JSON atau dict")
    validate(data)
    return data, base


def is_number(value):
    """A finite int or float. True/False, NaN, infinity and ints beyond float range are not."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _reject_unknown_keys(data, allowed, where):
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise PolicyError(
            f"kunci tidak dikenal di {where}: {', '.join(unknown)} (yang boleh: {', '.join(sorted(allowed))})"
        )


def check_state_file(path):
    # "" (an unset shell variable, say) must not silently mean "in memory only".
    if not isinstance(path, (str, os.PathLike)) or not os.fspath(path):
        raise PolicyError("'state_file' harus berupa path (teks)")


def validate(data):
    if not isinstance(data, dict):
        raise PolicyError("kebijakan harus berupa objek JSON {...}")
    _reject_unknown_keys(data, TOP_KEYS, "kebijakan")

    default = data.get("default", DENY)
    if default not in ACTIONS:
        raise PolicyError(f"'default' tidak dikenal: {default!r} (pilih: {', '.join(ACTIONS)})")

    log = data.get("audit_log")
    if log is not None and (not isinstance(log, str) or not log):
        raise PolicyError("'audit_log' harus berupa path (teks)")

    breaker = data.get("circuit_breaker", {})
    if not isinstance(breaker, dict):
        raise PolicyError("'circuit_breaker' harus berupa objek")
    _reject_unknown_keys(breaker, BREAKER_KEYS, "circuit_breaker")
    max_failures = breaker.get("max_identical_failures", 3)
    if isinstance(max_failures, bool) or not isinstance(max_failures, int) or max_failures < 1:
        raise PolicyError("'max_identical_failures' harus bilangan bulat >= 1")
    if "state_file" in breaker:
        check_state_file(breaker["state_file"])

    masked = data.get("mask_args", [])
    if not isinstance(masked, list) or not all(isinstance(k, str) for k in masked):
        raise PolicyError("'mask_args' harus berupa daftar nama argumen")

    if "rules" not in data:
        raise PolicyError("kebijakan wajib punya daftar 'rules'")
    rules = data["rules"]
    if not isinstance(rules, list):
        raise PolicyError("'rules' harus berupa daftar [...]")
    for number, rule in enumerate(rules, start=1):
        _validate_rule(rule, number)


def _validate_rule(rule, number):
    where = f"aturan #{number}"
    if not isinstance(rule, dict):
        raise PolicyError(f"{where} harus berupa objek")
    _reject_unknown_keys(rule, RULE_KEYS, where)
    if not isinstance(rule.get("tool"), str) or not rule["tool"]:
        raise PolicyError(f"{where} wajib punya 'tool' (nama atau pola, misal 'delete_*')")
    if rule.get("action") not in ACTIONS:
        raise PolicyError(f"{where}: 'action' tidak dikenal: {rule.get('action')!r} (pilih: {', '.join(ACTIONS)})")
    if "reason" in rule and not isinstance(rule["reason"], str):
        raise PolicyError(f"{where}: 'reason' harus berupa teks")

    when_args = rule.get("when_args", {})
    if not isinstance(when_args, dict):
        raise PolicyError(f"{where}: 'when_args' harus berupa objek")

    only_args = rule.get("only_args", [])
    if not isinstance(only_args, list) or not all(isinstance(name, str) for name in only_args):
        raise PolicyError(f"{where}: 'only_args' harus berupa daftar nama argumen")

    limits = rule.get("limits", {})
    if not isinstance(limits, dict):
        raise PolicyError(f"{where}: 'limits' harus berupa objek")
    for name, limit in limits.items():
        where_limit = f"{where}, limits.{name}"
        if not isinstance(limit, dict):
            raise PolicyError(f"{where_limit} harus berupa objek")
        _reject_unknown_keys(limit, LIMIT_KEYS, where_limit)
        if not is_number(limit.get("max")):
            raise PolicyError(f"{where_limit}: 'max' wajib berupa angka")
        if "min" in limit and not (is_number(limit["min"]) and limit["min"] <= limit["max"]):
            raise PolicyError(f"{where_limit}: 'min' harus berupa angka, paling besar sama dengan 'max'")
        if limit.get("if_over", ASK) not in (ASK, DENY):
            raise PolicyError(f"{where_limit}: 'if_over' harus 'ask' atau 'deny'")
        if "unit" in limit and limit["unit"] not in UNITS:
            raise PolicyError(f"{where_limit}: 'unit' tidak dikenal: {limit['unit']!r}")
