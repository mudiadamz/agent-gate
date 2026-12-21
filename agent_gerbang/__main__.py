"""CLI: python -m agent_gerbang periksa --policy kebijakan.json --tool bayar --args '{"jumlah": 250000}'

Exit codes: 0 izinkan, 1 tolak, 2 minta_persetujuan, 3 error (bad policy or arguments).
Any non-zero code means: do not run the tool.
"""

import argparse
import json
import sys

from .gerbang import Gerbang
from .kebijakan import KebijakanError

KELUAR_GALAT = 3


class _Parser(argparse.ArgumentParser):
    # argparse exits 2 on usage errors, which here would mean "ask a human".
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(KELUAR_GALAT, f"galat: {message}\n")


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    parser = _Parser(prog="python -m agent_gerbang",
                     description="Gerbang kebijakan untuk tool call AI agent.")
    sub = parser.add_subparsers(dest="perintah", required=True)
    p = sub.add_parser("periksa", help="periksa satu tool call terhadap kebijakan",
                       description="Keluar 0 izinkan, 1 tolak, 2 minta_persetujuan, 3 galat.")
    p.add_argument("--policy", required=True, help="path file kebijakan JSON")
    p.add_argument("--tool", required=True, help="nama tool")
    p.add_argument("--args", default="{}", help="argumen tool sebagai objek JSON")
    p.add_argument("--audit", help="path audit log JSONL (menimpa 'audit_log' di kebijakan)")
    ns = parser.parse_args(argv)

    try:
        args = json.loads(ns.args)
    except json.JSONDecodeError as e:
        print(f"galat: --args bukan JSON yang valid: {e}", file=sys.stderr)
        return KELUAR_GALAT
    if not isinstance(args, dict):
        print("galat: --args harus berupa objek JSON {...}", file=sys.stderr)
        return KELUAR_GALAT

    try:
        gerbang = Gerbang(ns.policy, audit_log=ns.audit)
    except KebijakanError as e:
        print(f"galat kebijakan: {e}", file=sys.stderr)
        return KELUAR_GALAT

    keputusan = gerbang.periksa(ns.tool, args)
    print(keputusan)
    return keputusan.kode_keluar


if __name__ == "__main__":
    sys.exit(main())
