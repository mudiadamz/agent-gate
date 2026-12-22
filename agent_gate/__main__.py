"""CLI.

python -m agent_gate check --policy policy.json --tool pay --args '{"amount": 250000}'
    Exit codes: 0 allow, 1 deny, 2 ask, 3 error (bad policy or arguments).
    Any non-zero code means: do not run the tool.

python -m agent_gate verify audit.jsonl
    Exit codes: 0 chain intact (or an old log without hashes), 1 broken, 3 error.
"""

import argparse
import json
import sys

from .chain import BROKEN, UNCHAINED, verify
from .gate import Gate
from .policy import PolicyError

EXIT_ERROR = 3


class _Parser(argparse.ArgumentParser):
    # argparse exits 2 on usage errors, which here would mean "ask a human".
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(EXIT_ERROR, f"galat: {message}\n")


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    parser = _Parser(prog="python -m agent_gate",
                     description="Gerbang kebijakan untuk tool call AI agent.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("check", help="periksa satu tool call terhadap kebijakan",
                       description="Keluar 0 allow, 1 deny, 2 ask, 3 galat.")
    p.add_argument("--policy", required=True, help="path file kebijakan JSON")
    p.add_argument("--tool", required=True, help="nama tool")
    p.add_argument("--args", default="{}", help="argumen tool sebagai objek JSON")
    p.add_argument("--audit", help="path audit log JSONL (menimpa 'audit_log' di kebijakan)")
    v = sub.add_parser("verify", help="periksa rantai hash audit log",
                       description="Keluar 0 utuh (atau log lama tanpa hash), 1 rusak, 3 galat.")
    v.add_argument("logfile", help="path audit log JSONL")
    ns = parser.parse_args(argv)
    return _verify(ns) if ns.command == "verify" else _check(ns)


def _verify(ns):
    try:
        result = verify(ns.logfile)
    except OSError as e:
        print(f"galat: audit log tidak bisa dibaca: {e.strerror or e}", file=sys.stderr)
        return EXIT_ERROR
    if result.status == BROKEN:
        print(f"RUSAK: {result.reason}")
        return 1
    if result.status == UNCHAINED:
        print(f"TANPA RANTAI: {result.unchained} baris lama tanpa hash; perubahan tidak bisa dideteksi")
        return 0
    old = f", {result.unchained} baris lama tanpa hash" if result.unchained else ""
    print(f"UTUH: {result.chained} baris berantai{old}")
    if result.head:
        print(f"hash baris terakhir: {result.head}")
    return 0


def _check(ns):
    try:
        args = json.loads(ns.args)
    except json.JSONDecodeError as e:
        print(f"galat: --args bukan JSON yang valid: {e}", file=sys.stderr)
        return EXIT_ERROR
    if not isinstance(args, dict):
        print("galat: --args harus berupa objek JSON {...}", file=sys.stderr)
        return EXIT_ERROR

    try:
        gate = Gate(ns.policy, audit_log=ns.audit)
    except PolicyError as e:
        print(f"galat kebijakan: {e}", file=sys.stderr)
        return EXIT_ERROR

    decision = gate.check(ns.tool, args)
    print(decision)
    return decision.exit_code


if __name__ == "__main__":
    sys.exit(main())
