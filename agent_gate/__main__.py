"""CLI.

python -m agent_gate check --policy policy.json --tool pay --args '{"amount": 250000}'
    Exit codes: 0 allow, 1 deny, 2 ask, 3 error (bad policy or arguments).
    Any non-zero code means: do not run the tool.

python -m agent_gate record --policy policy.json --tool pay --args '{...}' --result failure
python -m agent_gate reset --policy policy.json
    Tell the circuit breaker how a call went (failure or success), or clear it.
    Both need a state file ("state_file" in the policy, or --state).
    A reset is written to the audit log too. Exit codes: 0 done, 3 error.

python -m agent_gate verify audit.jsonl [--head HASH]
    Exit codes: 0 chain intact (or an old log without hashes), 1 broken, 3 error.
    --head: the last hash from an earlier run, kept elsewhere; not in the log
    any more means broken (1), not a hash at all means error (3).
"""

import argparse
import json
import sys

from .chain import BROKEN, UNCHAINED, verify
from .gate import Gate
from .policy import PolicyError

EXIT_ERROR = 3


class _CliError(Exception):
    """The command could not do its job: print the message, exit 3."""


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
    c = sub.add_parser("check", help="periksa satu tool call terhadap kebijakan",
                       description="Keluar 0 allow, 1 deny, 2 ask, 3 galat.")
    r = sub.add_parser("record", help="catat hasil tool call untuk pemutus sirkuit",
                       description="Keluar 0 tercatat, 3 galat.")
    z = sub.add_parser("reset", help="hapus semua hitungan gagal, setelah dicek manusia",
                       description="Keluar 0 terhapus, 3 galat.")
    for p in (c, r, z):
        p.add_argument("--policy", required=True, help="path file kebijakan JSON")
        p.add_argument("--state", help="path file state pemutus sirkuit (menimpa 'state_file' di kebijakan)")
        p.add_argument("--audit", help="path audit log JSONL (menimpa 'audit_log' di kebijakan)")
    for p in (c, r):
        p.add_argument("--tool", required=True, help="nama tool")
        p.add_argument("--args", default="{}", help="argumen tool sebagai objek JSON")
    r.add_argument("--result", required=True, choices=("failure", "success"), help="hasil tool call")
    r.add_argument("--error", help="pesan error, untuk audit log")
    v = sub.add_parser("verify", help="periksa rantai hash audit log",
                       description="Keluar 0 utuh (atau log lama tanpa hash), 1 rusak, 3 galat.")
    v.add_argument("logfile", help="path audit log JSONL")
    v.add_argument("--head", metavar="HASH",
                   help="hash baris terakhir dari verify sebelumnya, yang disimpan di tempat lain")
    ns = parser.parse_args(argv)
    command = {"check": _check, "record": _record, "reset": _reset, "verify": _verify}[ns.command]
    try:
        return command(ns)
    except _CliError as e:
        print(e, file=sys.stderr)
        return EXIT_ERROR


def _verify(ns):
    try:
        result = verify(ns.logfile, head=ns.head)
    except OSError as e:
        raise _CliError(f"galat: audit log tidak bisa dibaca: {e.strerror or e}") from None
    except ValueError as e:
        raise _CliError(f"galat: --head: {e}") from None
    if result.status == BROKEN:
        print(f"RUSAK: {result.reason}")
        return 1
    if result.status == UNCHAINED:
        print(f"TANPA RANTAI: {result.unchained} baris lama tanpa hash; perubahan tidak bisa dideteksi")
    else:
        old = f", {result.unchained} baris lama tanpa hash" if result.unchained else ""
        print(f"UTUH: {result.chained} baris berantai{old}")
        if result.head:
            print(f"hash baris terakhir: {result.head}")
    if result.after_head:
        print(f"hash simpanan cocok di baris {result.head_line}; "
              f"{result.after_head} baris sesudahnya belum dijamin olehnya, simpan hash yang terbaru")
    elif result.head_line:
        print(f"hash simpanan cocok di baris {result.head_line} (baris terakhir)")
    return 0


def _load_args(ns):
    try:
        args = json.loads(ns.args)
    except json.JSONDecodeError as e:
        raise _CliError(f"galat: --args bukan JSON yang valid: {e}") from None
    if not isinstance(args, dict):
        raise _CliError("galat: --args harus berupa objek JSON {...}")
    return args


def _load_gate(ns, needs_state=False):
    try:
        gate = Gate(ns.policy, audit_log=ns.audit, state_file=ns.state)
    except PolicyError as e:
        raise _CliError(f"galat kebijakan: {e}") from None
    if needs_state and not gate.state_file:
        # The count would only live in this process, which is about to end.
        raise _CliError("galat: butuh file state: isi 'circuit_breaker.state_file' di kebijakan, "
                        "atau pakai --state")
    return gate


def _check(ns):
    args = _load_args(ns)
    decision = _load_gate(ns).check(ns.tool, args)
    print(decision)
    return decision.exit_code


def _record(ns):
    args = _load_args(ns)
    gate = _load_gate(ns, needs_state=True)
    try:
        if ns.result == "success":
            gate.record_success(ns.tool, args)
            print(f"TERCATAT: '{ns.tool}' sukses, hitungan gagalnya dihapus")
        else:
            count = gate.record_failure(ns.tool, args, ns.error)
            print(f"TERCATAT: '{ns.tool}' gagal {count} kali berturut-turut dengan argumen yang sama")
    except OSError as e:
        raise _CliError(f"galat: hasil tidak bisa dicatat: {e.strerror or e}") from None
    return 0


def _reset(ns):
    gate = _load_gate(ns, needs_state=True)
    try:
        gate.reset_circuit()
    except OSError as e:
        raise _CliError(f"galat: reset gagal: {e.strerror or e}") from None
    print("DIRESET: semua hitungan gagal dihapus")
    return 0


if __name__ == "__main__":
    sys.exit(main())
