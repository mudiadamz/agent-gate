"""Demo: an "agent" for an online shop makes tool calls; the gate decides.

Run from the repo root:  python examples/demo.py
The audit log goes to a temporary folder, so the demo leaves no files behind.
"""

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent_gate import BlockedByGate, Gate, guarded  # noqa: E402
from agent_gate.__main__ import main as cli  # noqa: E402

POLICY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "policy.json")


def heading(text):
    print()
    print(f"== {text}")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        log = os.path.join(tmp, "audit.jsonl")
        gate = Gate(POLICY, audit_log=log)

        heading("1. check() langsung")
        calls = [
            ("read_product", {"id": 42}),
            ("pay", {"amount": 50000, "recipient": "courier"}),
            ("pay", {"amount": 100000, "recipient": "courier"}),
            ("pay", {"amount": 250000, "recipient": "supplier"}),
            ("delete_customer", {"id": 7}),
            ("drop_table", {"name": "orders"}),
            ("git_push", {"branch": "feature/discount"}),
            ("git_push", {"branch": "main"}),
            ("send_mass_email", {"to": "all_customers"}),
            ("format_disk", {}),
        ]
        for tool, args in calls:
            d = gate.check(tool, args)
            print(f"{tool}({json.dumps(args)}) -> {d}")

        heading("2. @guarded dengan penyetuju manusia (disimulasikan: menolak di atas Rp 200.000)")

        def approver(tool, args, decision):
            approved = args.get("amount", 0) <= 200000
            print(f"   [manusia ditanya] {decision.reason} -> {'SETUJU' if approved else 'TIDAK'}")
            return approved

        @guarded(gate, approver=approver)
        def pay(amount, recipient):
            return f"terbayar ke {recipient}"

        for amount in (75000, 150000, 250000):
            try:
                print(f"pay({amount}) -> {pay(amount, 'supplier')}")
            except BlockedByGate as e:
                print(f"pay({amount}) -> DIBLOKIR: {e}")

        heading("3. Pemutus sirkuit: API ongkir mati, agent terus mencoba")
        attempts = {"n": 0}

        @guarded(gate)
        def check_shipping(city):
            attempts["n"] += 1
            raise ConnectionError("server ongkir tidak menjawab")

        for attempt in range(1, 6):
            try:
                check_shipping("Bandung")
            except BlockedByGate as e:
                print(f"percobaan {attempt}: DIBLOKIR: {e}")
            except ConnectionError as e:
                print(f"percobaan {attempt}: gagal: {e}")
        print(f"fungsi benar-benar dijalankan {attempts['n']} kali dari 5 percobaan")

        heading("4. Audit log (JSONL, hanya ditambah)")
        with open(log, encoding="utf-8") as f:
            lines = [json.loads(line) for line in f]
        kinds = {}
        for line in lines:
            kinds[line["kind"]] = kinds.get(line["kind"], 0) + 1
        print("per kind: " + ", ".join(f"{k}={n}" for k, n in sorted(kinds.items())))
        print("contoh baris: " + json.dumps(lines[3], ensure_ascii=False))
        print(f"Selesai: {len(lines)} baris tercatat di audit log.")

        heading("5. Rantai hash: ada yang mengubah audit log")
        print("$ python -m agent_gate verify audit.jsonl")
        print(f"exit {cli(['verify', log])}")
        with open(log, encoding="utf-8") as f:
            raw = f.readlines()
        raw[3] = raw[3].replace("250000", "25000")
        with open(log, "w", encoding="utf-8") as f:
            f.writelines(raw)
        print("   [baris 4 diubah diam-diam: amount 250000 -> 25000]")
        print("$ python -m agent_gate verify audit.jsonl")
        print(f"exit {cli(['verify', log])}")


if __name__ == "__main__":
    main()
