"""Demo: an "agent" for an online shop makes tool calls; the gate decides.

Run from the repo root:  python examples/demo.py
The policy is copied to a temporary folder. Its audit log and circuit breaker
state land next to it, so the demo leaves no files behind.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agent_gate import BlockedByGate, Gate, guarded, verify  # noqa: E402

POLICY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "policy.json")


def heading(text):
    print()
    print(f"== {text}")


def run_cli(folder, *argv):
    """Run the CLI as a new process in that folder; print the command and what it said."""
    shown = " ".join(f"'{a}'" if " " in a or '"' in a else a for a in argv)
    print(f"$ python -m agent_gate {shown}")
    r = subprocess.run([sys.executable, "-m", "agent_gate", *argv], cwd=folder,
                       env={**os.environ, "PYTHONPATH": ROOT}, capture_output=True, text=True)
    print(f"{r.stdout}{r.stderr}exit {r.returncode}")
    return r


def main():
    with tempfile.TemporaryDirectory() as tmp:
        policy = shutil.copy(POLICY, tmp)
        gate = Gate(policy)
        log = gate.audit_log

        heading("1. check() langsung")
        calls = [
            ("read_product", {"id": 42}),
            ("pay", {"amount": 50000, "recipient": "courier"}),
            ("pay", {"amount": 100000, "recipient": "courier"}),
            ("pay", {"amount": 250000, "recipient": "supplier"}),
            ("pay", {"amount": -250000, "recipient": "supplier"}),
            ("pay", {"amount": 100000, "recipient": "supplier", "currency": "USD"}),
            ("delete_customer", {"id": 7}),
            ("drop_table", {"name": "orders"}),
            ("git_push", {"branch": "feature/discount"}),
            ("git_push", {"branch": "main"}),
            ("git_push", {"branch": "refs/heads/main"}),
            ("git_push", {}),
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

        heading("4. Proses baru masih ingat (state pemutus sirkuit di file)")
        check = ("check", "--policy", "policy.json", "--tool", "check_shipping",
                 "--args", '{"city": "Bandung"}')
        run_cli(tmp, *check)
        with open(gate.state_file, "w", encoding="utf-8") as f:
            f.write("{rusak")
        print("   [file state dirusak]")
        run_cli(tmp, *check)
        print("   [manusia sudah mengecek, lalu mereset]")
        run_cli(tmp, "reset", "--policy", "policy.json")
        run_cli(tmp, *check)

        heading("5. Audit log (JSONL, hanya ditambah)")
        with open(log, encoding="utf-8") as f:
            lines = [json.loads(line) for line in f]
        kinds = {}
        for line in lines:
            kinds[line["kind"]] = kinds.get(line["kind"], 0) + 1
        print("per kind: " + ", ".join(f"{k}={n}" for k, n in sorted(kinds.items())))
        print("contoh baris: " + json.dumps(lines[3], ensure_ascii=False))
        print(f"Selesai: {len(lines)} baris tercatat di audit log.")

        heading("6. Rantai hash: ada yang mengubah audit log")
        run_cli(tmp, "verify", "audit.jsonl")
        head = verify(log).head  # kept somewhere else
        with open(log, encoding="utf-8") as f:
            raw = f.readlines()

        def rewrite_log(lines):
            with open(log, "w", encoding="utf-8") as f:
                f.writelines(lines)

        rewrite_log(raw[:3] + [raw[3].replace("250000", "25000")] + raw[4:])
        print("   [baris 4 diubah diam-diam: amount 250000 -> 25000]")
        run_cli(tmp, "verify", "audit.jsonl")

        heading("7. Ujung log dipotong: ketahuan dengan hash yang disimpan di tempat lain")
        rewrite_log(raw[:-2])
        print("   [2 baris terakhir dihapus]")
        run_cli(tmp, "verify", "audit.jsonl")
        run_cli(tmp, "verify", "audit.jsonl", "--head", head)


if __name__ == "__main__":
    main()
